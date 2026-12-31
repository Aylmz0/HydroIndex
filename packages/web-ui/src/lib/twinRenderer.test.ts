/**
 * Node tests for pure twin geometry, terracing, placement, optics, scenario
 * h-A-V interpolation, fallback diagram and evidence-chain adapters.
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import {
	TWIN_CAMERA_DISTANCE,
	TWIN_CLEAR_ALPHA,
	TWIN_CLEAR_COLOR,
	TWIN_CONTOUR_LAND_ALPHA,
	TWIN_CONTOUR_WATER_ALPHA,
	TWIN_FLAT_ENTITY_IDS,
	TWIN_FLAT_ENTITY_LIFT,
	TWIN_MAX_CONTOUR_SEGMENTS,
	TWIN_MAX_ZOOM,
	TWIN_MIN_ZOOM,
	TWIN_WORLD_SPAN,
	bathymetryIntervalM,
	buildCutawayBuffers,
	buildDepthSliceBuffers,
	buildEntityBuffers,
	buildFallbackDiagram,
	buildTerrainBuffers,
	buildTwinSceneBuffers,
	buildWaterBuffers,
	clamp,
	colorToRgb,
	composeMatrix,
	computeTwinLayout,
	defaultPresetName,
	entityApplicableToArchetype,
	entityOrientation,
	elevationStratumLabel,
	marchingSquaresSegments,
	parseHexColor,
	rgbToLinear,
	resolvePalettePreset,
	rotationMatrixY,
	scenarioMetrics,
	scenarioSliderBounds,
	selectWaterOptics,
	terraceHeightM,
	terraceStepIndex,
	twinFogRange
} from './twinRenderer.ts';
import { TWIN_SEASONS, buildFallbackRecipe, seasonWeather } from './twinAssembler.ts';
import {
	bundleDepthDivergenceLabel,
	catalogDepthDivergenceLabel,
	catalogEvidenceBadgeLabel,
	catalogEvidenceStatus,
	catalogObservationCountLabel,
	buildBathymetryRequest,
	buildContradictionRequest,
	buildEntityRequest,
	buildGeologyRequest,
	buildTerrainRequest,
	buildWaterRequest,
	contradictionRows,
	contradictionSummary,
	entityCitationRows,
	entityGateNote,
	entityGapRows,
	geologyObservationRows,
	maxDepthEvidenceRow,
	observationFieldLabel,
	observationToTwinEvidence,
	provenanceBadges,
	provenanceToEvidenceRow
} from './twinEvidence.ts';
import { hasBannedJargon, layerLabel } from './copy.ts';
import {
	TWIN_MAX_INSTANCES,
	decodeTwinGrids,
	hasTwinBathymetry,
	parseTerrainPalettes,
	parseTwinBundle,
	parseWorkshopManifest,
	type TwinBundle
} from './twinSchema.ts';

const staticDir = new URL('../../static/', import.meta.url);
const readJson = (relative: string): unknown =>
	JSON.parse(readFileSync(new URL(relative, staticDir), 'utf8'));

const workshop = parseWorkshopManifest(readJson('entity-workshop/entity-atlas-v4.json'));
const palettes = parseTerrainPalettes(readJson('entity-workshop/terrain-palettes-v1.json'));
const preset = resolvePalettePreset(palettes, defaultPresetName(palettes));
const bundles = new Map<number, TwinBundle>();
for (const id of [1, 5, 17]) {
	bundles.set(id, parseTwinBundle(readJson(`twin/lake-${id}.json`)));
}

test('terrace height is tied to the declared contour interval and monotonic', () => {
	assert.equal(terraceHeightM(0, 50), 0);
	assert.equal(terraceStepIndex(49.9, 50), 0);
	assert.equal(terraceStepIndex(50, 50), 1);
	assert.equal(terraceStepIndex(149, 50), 2);
	const values = [0, 10, 25, 49.9, 50, 75, 99, 100, 140, 200].map((e) => terraceHeightM(e, 50));
	for (let i = 1; i < values.length; i += 1) {
		assert.ok(values[i] >= values[i - 1], 'terrace height must be non-decreasing');
	}
	// Quantized plateaus keep a small bevel but never exceed the raw elevation for positive input.
	for (const e of [10, 49.9, 75, 99]) {
		assert.ok(terraceHeightM(e, 50) <= e);
		assert.ok(terraceHeightM(e, 50) < e + 50);
	}
	assert.throws(() => terraceHeightM(10, 0), /interval/);
	assert.throws(() => terraceHeightM(Number.NaN, 50), /finite/);
	// Transition into each boundary is continuous, not a vertical stair spike.
	assert.ok(50 - terraceHeightM(49.999, 50) < 0.25, 'terrace approaches boundary continuously');
	assert.ok(terraceHeightM(50.001, 50) - terraceHeightM(50, 50) < 0.25);
});

test('bathymetry interval is a bounded metric step ladder', () => {
	assert.equal(bathymetryIntervalM(460), 50);
	assert.equal(bathymetryIntervalM(200), 50);
	assert.equal(bathymetryIntervalM(199), 20);
	assert.equal(bathymetryIntervalM(80), 20);
	assert.equal(bathymetryIntervalM(79), 10);
	assert.equal(bathymetryIntervalM(0), 10);
	assert.throws(() => bathymetryIntervalM(-1), /max depth/);
	assert.throws(() => bathymetryIntervalM(Number.NaN), /finite/);
});

test('marching squares interpolates crossings deterministically with bounds', () => {
	const mapping = { x: (col: number) => col, z: (row: number) => row, y: () => 0 };
	const one = marchingSquaresSegments([0, 2, 0, 0], 2, 2, 1, mapping);
	assert.deepEqual(Array.from(one), [0.5, 0, 0, 1, 0, 0.5]);
	assert.deepEqual(Array.from(marchingSquaresSegments([0, 0, 0, 0], 2, 2, 1, mapping)), []);
	const saddle = marchingSquaresSegments([0, 2, 2, 0], 2, 2, 1, mapping);
	assert.equal(saddle.length, 12);
	const skipped = marchingSquaresSegments([0, 2, 0, 0], 2, 2, 1, {
		...mapping,
		skipCell: () => true
	});
	assert.deepEqual(Array.from(skipped), []);
	assert.throws(() => marchingSquaresSegments([0, 1], 2, 2, 1, mapping), /field length/);
	assert.throws(() => marchingSquaresSegments([0, 1, 0, 0], 1, 4, 1, mapping), /2x2/);
	assert.throws(() => marchingSquaresSegments([0, Number.NaN, 0, 0], 2, 2, 1, mapping), /non-finite/);
	assert.throws(() => marchingSquaresSegments([0, 1, 0, 0], 2, 2, Number.NaN, mapping), /level/);
});

test('billboard matrix is column-major facing camera and flat mode lies on XZ', () => {
	const yawDeg = 35;
	const yaw = (yawDeg * Math.PI) / 180;
	const c = Math.cos(yaw);
	const s = Math.sin(yaw);
	const close = (a: number, b: number): void => {
		assert.ok(Math.abs(a - b) < 1e-9, `${a} != ${b}`);
	};
	const rotation = rotationMatrixY(yaw);
	[rotation[0], rotation[1], rotation[2]].forEach((v, i) => close(v, [c, 0, -s][i]));
	[rotation[8], rotation[9], rotation[10]].forEach((v, i) => close(v, [s, 0, c][i]));

	const billboard = composeMatrix([1, 2, 3], [2, 2, 2], yaw);
	[0, 1, 2].forEach((i) => close(billboard[i] / 2, [c, 0, -s][i]));
	[0, 1, 2].forEach((i) => close(billboard[i + 8] / 2, [s, 0, c][i]));
	assert.equal(billboard[12], 1);
	assert.equal(billboard[13], 2);
	assert.equal(billboard[14], 3);

	const flat = composeMatrix([0, 1, 0], [1, 1, 1], yaw, 'flat');
	[flat[8], flat[9], flat[10]].forEach((v, i) => close(v, [0, 1, 0][i]));
	[flat[0], flat[1], flat[2]].forEach((v, i) => close(v, [c, 0, -s][i]));
	[flat[4], flat[5], flat[6]].forEach((v, i) => close(v, [-s, 0, -c][i]));
	assert.throws(() => rotationMatrixY(Number.NaN), /finite/);
});

test('flat shore/water entities are lifted 0.08 and oriented on XZ; others face camera', async () => {
	const flatIds = new Set<string>(TWIN_FLAT_ENTITY_IDS);
	assert.equal(entityOrientation('geo_hydromagnesite_shelf'), 'flat');
	assert.equal(entityOrientation('geo_salt_crust'), 'flat');
	assert.equal(entityOrientation('aqua_pelagic_shimmer'), 'flat');
	assert.equal(entityOrientation('flora_pinus_nigra'), 'billboard');
	const yaw = (42 * Math.PI) / 180;
	const c = Math.cos(yaw);
	const s = Math.sin(yaw);
	let flatChecked = 0;
	for (const id of [1, 5, 17]) {
		const bundle = bundles.get(id)!;
		const grids = await decodeTwinGrids(bundle);
		const layout = computeTwinLayout(bundle, grids);
		const buffers = buildEntityBuffers(bundle, grids, layout, workshop, {
			waterDeltaM: 0,
			yawDeg: 42
		});
		for (const group of buffers.groups) {
			for (let i = 0; i < group.placements.length; i += 1) {
				const placement = group.placements[i];
				const matrix = group.matrices.subarray(i * 16, i * 16 + 16);
				assert.equal(placement.orientation, entityOrientation(group.canonicalId));
				const zAxis = [matrix[8] / placement.height, matrix[9] / placement.height, matrix[10] / placement.height];
				if (flatIds.has(group.canonicalId)) {
					flatChecked += 1;
					assert.ok(Math.abs(placement.position[1] - placement.anchorWorld[1] - TWIN_FLAT_ENTITY_LIFT) < 1e-5);
					assert.ok(Math.abs(zAxis[0]) < 1e-5 && Math.abs(zAxis[1] - 1) < 1e-5 && Math.abs(zAxis[2]) < 1e-5);
				} else {
					assert.ok(Math.abs(zAxis[0] - s) < 1e-5 && Math.abs(zAxis[1]) < 1e-5 && Math.abs(zAxis[2] - c) < 1e-5);
					assert.ok(Math.abs(placement.position[1] - placement.anchorWorld[1]) < 1e-5);
				}
			}
		}
	}
	assert.ok(flatChecked > 0, 'real bundles contain at least one flat entity');
});

test('contour buffers use smooth metric levels and non-black cutaway strata', async () => {
	for (const id of [1, 5, 17]) {
		const bundle = bundles.get(id)!;
		const grids = await decodeTwinGrids(bundle);
		const layout = computeTwinLayout(bundle, grids);
		const buffers = buildTwinSceneBuffers(bundle, grids, layout, preset, {
			waterDeltaM: 0,
			cutawayOn: false,
			cutawayDepthM: 0
		});
		const contour = buffers.contours;
		assert.equal(contour.colors.length, (contour.positions.length / 3) * 4);
		assert.ok(contour.positions.length / 6 <= TWIN_MAX_CONTOUR_SEGMENTS);
		for (const value of contour.positions) assert.ok(Number.isFinite(value));
		for (const value of contour.colors) assert.ok(value >= 0 && value <= 1);
		const alphas = [...new Set(Array.from({ length: Math.floor(contour.colors.length / 4) }, (_, i) => contour.colors[i * 4 + 3]))];
		assert.ok(alphas.some((a) => Math.abs(a - TWIN_CONTOUR_LAND_ALPHA) < 1e-5), 'land contour alpha present');
		if (hasTwinBathymetry(bundle)) {
			assert.ok(alphas.some((a) => Math.abs(a - TWIN_CONTOUR_WATER_ALPHA) < 1e-5), 'izobat alpha present');
		}
		const cutaway = buffers.cutaway;
		assert.ok(Math.max(...cutaway.colors) > 0.1, 'cutaway strata are not multiplied to black');
	}
});

test('water optics and layouts derive from real lake chemistry and metric grids', async () => {
	const optics = new Map<number, string>();
	const shapes = new Set<string>();
	for (const id of [1, 5, 17]) {
		const bundle = bundles.get(id)!;
		const grids = await decodeTwinGrids(bundle);
		const layout = computeTwinLayout(bundle, grids);
		assert.ok(layout.verticalExaggeration >= 2.5 && layout.verticalExaggeration <= 9);
		assert.ok(layout.verticalScale > 0);
		assert.ok(layout.baseY < 0);
		const selected = selectWaterOptics(bundle, preset);
		optics.set(id, selected.presetKey);
		assert.ok(selected.opacity >= selected.preset.opacity_range[0]);
		assert.ok(selected.opacity <= selected.preset.opacity_range[1]);
		assert.ok(selected.chemistryNote.includes('Secchi/klorofil pakette yok'));
		shapes.add(`${grids.width}x${grids.height}:${Math.round(grids.waterElevationM)}`);
	}
	assert.equal(optics.get(1), 'soda_lake');
	assert.equal(optics.get(5), 'saline_pan');
	assert.equal(optics.get(17), 'oligotrophic_karst');
	assert.equal(shapes.size, 3);
});

test('scene buffers contain finite geometry from real DEM, bathymetry and shoreline', async () => {
	for (const id of [1, 5, 17]) {
		const bundle = bundles.get(id)!;
		const grids = await decodeTwinGrids(bundle);
		const layout = computeTwinLayout(bundle, grids);
		const buffers = buildTwinSceneBuffers(bundle, grids, layout, preset, {
			waterDeltaM: 0,
			cutawayOn: true,
			cutawayDepthM: Math.min(10, (bundle.bathymetry.max_depth_m ?? 0) / 2)
		});
		assert.equal(buffers.terrain.positions.length, grids.width * grids.height * 3);
		assert.equal(buffers.terrain.colors.length, grids.width * grids.height * 4);
		assert.ok(buffers.terrain.indices.length > 0);
		for (const v of buffers.terrain.positions) assert.ok(Number.isFinite(v));
		for (const v of buffers.terrain.colors) assert.ok(v >= 0 && v <= 1);
		assert.ok(buffers.contours.positions.length > 0);
		assert.ok(buffers.cutaway.positions.length > 0);
		assert.ok(buffers.cutaway.indices.length % 3 === 0);
		assert.ok(buffers.water.positions.length > 0);
		assert.ok(buffers.water.indices.length % 3 === 0);
		assert.ok(buffers.slice && buffers.slice.positions.length > 0);
		for (const v of buffers.cutaway.positions) assert.ok(Number.isFinite(v));

		const terrain = buildTerrainBuffers(bundle, grids, layout, preset);
		const cutaway = buildCutawayBuffers(bundle, grids, layout, preset);
		const water = buildWaterBuffers(grids, layout, 0);
		const slice = buildDepthSliceBuffers(grids, layout, preset, layout.maxDepthM * 0.1);
		assert.equal(terrain.indices.length, (grids.width - 1) * (grids.height - 1) * 6);
		assert.ok(cutaway.positions.length > 0);
		assert.ok(water.positions.length > 0);
		assert.ok(slice && slice.positions.length > 0);
		assert.equal(buildDepthSliceBuffers(grids, layout, preset, layout.maxDepthM + 5), null);
	}
});

test('water-level scenario interpolates real h-A-V curves and never invents flooding', () => {
	for (const id of [1, 5, 17]) {
		const bundle = bundles.get(id)!;
		const bounds = scenarioSliderBounds(bundle);
		assert.equal(bounds.max, 0);
		assert.ok(bounds.min < 0);
		const baseline = scenarioMetrics(bundle, 0);
		assert.ok(Math.abs(baseline.areaKm2 - (bundle.bathymetry.curves?.area_m2[0] ?? 0) / 1e6) < 1e-9);
		assert.ok(baseline.volumeLossKm3 <= 1e-12);
		const drawdown = scenarioMetrics(bundle, Math.max(-10, bounds.min / 2));
		assert.ok(drawdown.areaKm2 < baseline.areaKm2);
		assert.ok(drawdown.volumeKm3 < baseline.volumeKm3);
		assert.ok(drawdown.volumeFractionLost > 0 && drawdown.volumeFractionLost <= 1);
		const positive = scenarioMetrics(bundle, 15);
		assert.equal(positive.deltaM, 0);
		assert.equal(positive.areaKm2, baseline.areaKm2);
		const maxDown = scenarioMetrics(bundle, bounds.min * 10);
		assert.ok(maxDown.areaKm2 >= 0);
		assert.ok(maxDown.volumeKm3 >= 0);
		assert.equal(maxDown.atMaxDrawdown, true);
	}
});

test('InstancedMesh entity buffers only include real placed bundle entities', async () => {
	for (const id of [1, 5, 17]) {
		const bundle = bundles.get(id)!;
		const grids = await decodeTwinGrids(bundle);
		const layout = computeTwinLayout(bundle, grids);
		const buffers = buildEntityBuffers(bundle, grids, layout, workshop, {
			waterDeltaM: -5,
			yawDeg: 35
		});
		assert.equal(buffers.total, bundle.entities.items.length);
		assert.ok(buffers.total <= TWIN_MAX_INSTANCES);
		for (const group of buffers.groups) {
			assert.ok(bundle.entities.items.some((item) => item.canonical_id === group.canonicalId));
			assert.equal(group.matrices.length, group.placements.length * 16);
			for (const value of group.matrices) assert.ok(Number.isFinite(value));
			if (group.guild === 'fauna_birds_riparian' || group.guild === 'fauna_underwater') {
				for (const placement of group.placements) {
					assert.equal(placement.item.evidence_gate.status, 'evidence_backed_occurrence');
					assert.ok((placement.item.evidence_gate.evidence_ids ?? []).length > 0);
				}
			}
		}
	}
	// Lake 5 (Burdur) has zero evidenced fauna rows; nothing is invented.
	const burdur = bundles.get(5)!;
	assert.equal(
		burdur.entities.items.filter(
			(item) => item.guild === 'fauna_birds_riparian' || item.guild === 'fauna_underwater'
		).length,
		0
	);
});

test('2D fallback diagram renders terraced cells and real entity anchors without WebGL', async () => {
	const bundle = bundles.get(1)!;
	const grids = await decodeTwinGrids(bundle);
	const layout = computeTwinLayout(bundle, grids);
	const diagram = buildFallbackDiagram(bundle, grids, layout, preset, workshop, { waterDeltaM: -10 });
	assert.ok(diagram.cells.length > 100);
	assert.ok(diagram.cells.some((cell) => cell.kind === 'water'));
	assert.ok(diagram.cells.some((cell) => cell.kind === 'terrain'));
	assert.equal(diagram.entities.length, bundle.entities.items.length);
	for (const cell of diagram.cells) {
		assert.equal(cell.points.length, 4);
		for (const [x, y] of cell.points) assert.ok(Number.isFinite(x) && Number.isFinite(y));
		assert.match(cell.color, /^#[0-9a-f]{6}$/);
	}
	const cellXs = diagram.cells.flatMap((cell) => cell.points.map((p) => p[0]));
	const cellYs = diagram.cells.flatMap((cell) => cell.points.map((p) => p[1]));
	const minCellX = Math.min(...cellXs);
	const maxCellX = Math.max(...cellXs);
	const minCellY = Math.min(...cellYs);
	const maxCellY = Math.max(...cellYs);
	for (const entity of diagram.entities) {
		assert.ok(Number.isFinite(entity.x) && Number.isFinite(entity.y));
		assert.ok(entity.label.length > 0);
		// Entity anchors share the same projection scale as the terrain cells.
		assert.ok(entity.x >= minCellX && entity.x <= maxCellX, 'entity x inside diagram bounds');
		assert.ok(entity.y >= minCellY && entity.y <= maxCellY, 'entity y inside diagram bounds');
	}
	// Lowering the water level changes fallback geometry deterministically.
	const baseline = buildFallbackDiagram(bundle, grids, layout, preset, workshop, { waterDeltaM: 0 });
	assert.notDeepEqual(
		diagram.cells.map((cell) => cell.points),
		baseline.cells.map((cell) => cell.points)
	);
});

test('issue #132: camera-relative fog starts beyond the whole diorama in every season', () => {
	assert.equal(TWIN_CLEAR_COLOR, 0x000000);
	assert.equal(TWIN_CLEAR_ALPHA, 0);
	const recipe = buildFallbackRecipe(bundles.get(1)!);
	// Furthest possible bowl/cutaway corner: half scene diagonal + max pan.
	const maxBowlDepth =
		TWIN_CAMERA_DISTANCE + Math.hypot(TWIN_WORLD_SPAN, TWIN_WORLD_SPAN) / 2 + TWIN_WORLD_SPAN * 0.34;
	const densities = [0, 0.05, 0.18, 0.35, 0.5, 0.75, 1, -0.5, 2.5, Number.NaN, Number.POSITIVE_INFINITY];
	for (const season of TWIN_SEASONS) {
		const weather = seasonWeather(recipe.climate, season);
		for (const density of [...densities, weather.fog_density]) {
			const range = twinFogRange(TWIN_CAMERA_DISTANCE, density);
			assert.ok(Number.isFinite(range.near) && Number.isFinite(range.far));
			assert.ok(range.density >= 0 && range.density <= 1);
			assert.ok(range.near > TWIN_CAMERA_DISTANCE, `${season} near must be beyond camera`);
			assert.ok(range.near >= TWIN_CAMERA_DISTANCE + 90, `${season} near margin >= 90`);
			assert.ok(range.far >= TWIN_CAMERA_DISTANCE + 340, `${season} far margin >= 340`);
			assert.ok(range.far > range.near + 200, `${season} far has horizon depth`);
			assert.ok(range.near > maxBowlDepth, `${season} fog never touches the bowl`);
		}
	}
	const clampedLow = twinFogRange(TWIN_CAMERA_DISTANCE, -4);
	const clampedHigh = twinFogRange(TWIN_CAMERA_DISTANCE, 9);
	assert.equal(clampedLow.density, 0);
	assert.equal(clampedHigh.density, 1);
	assert.ok(clampedHigh.near > clampedLow.near && clampedHigh.far > clampedLow.far);
	assert.equal(twinFogRange(TWIN_CAMERA_DISTANCE, Number.NaN).density, 0);
	assert.throws(() => twinFogRange(0, 0.2), /camera distance/);
	assert.throws(() => twinFogRange(Number.NaN, 0.2), /camera distance/);
});

test('camera bounds and colours are closed and deterministic', () => {
	assert.equal(clamp(5, 0, 3), 3);
	assert.equal(clamp(-5, 0, 3), 0);
	assert.ok(TWIN_MIN_ZOOM < 1 && TWIN_MAX_ZOOM > 1);
	assert.deepEqual(parseHexColor('#7ce2de'), [124, 226, 222]);
	assert.deepEqual(parseHexColor('#fff'), [255, 255, 255]);
	assert.throws(() => parseHexColor('#zzzzzz'), /invalid hex/);
});

test('evidence adapters keep citations, provenance kinds and contradictions separate', async () => {
	const bundle = bundles.get(1)!;
	const badges = provenanceBadges(bundle);
	assert.deepEqual(
		badges.map((b) => b.kind),
		['observation', 'geospatial_measured', 'geospatial_modeled', 'simulated']
	);
	assert.ok(badges.every((b) => b.label.length > 0));
	assert.equal(badges.find((b) => b.kind === 'simulated')?.count, 0);
	assert.ok((badges.find((b) => b.kind === 'geospatial_measured')?.count ?? 0) > 0);
	assert.ok((badges.find((b) => b.kind === 'observation')?.count ?? 0) > 0);

	const paperRow = observationToTwinEvidence(
		bundle.provenance_categories.observation.find((entry) => entry.paper_id != null)!
	);
	assert.ok(paperRow.paper_id != null);
	assert.ok(paperRow.page_no != null);
	assert.ok(paperRow.quote_span && paperRow.quote_span.length > 0);
	assert.ok(paperRow.extraction_method);
	assert.equal(paperRow.provenance_note, undefined);

	const demEntry = bundle.provenance.find((entry) => entry.layer === 'terrain')!;
	const provenanceRow = provenanceToEvidenceRow(demEntry);
	assert.match(provenanceRow.provenance_note ?? '', /Veri kümesi: .*Copernicus/);
	assert.match(provenanceRow.provenance_note ?? '', /Lisans: /);
	assert.match(provenanceRow.provenance_note ?? '', /Çözünürlük: 30 m/);
	assert.equal(provenanceRow.paper_id, undefined);

	const rows = contradictionRows(bundle);
	assert.equal(rows.length, 12);
	assert.ok(rows.every((row) => row.paper_id != null && row.page_no != null));
	const summary = contradictionSummary(bundle);
	assert.equal(summary.total, rows.length);
	assert.ok(summary.conflict > 0);
	const conflictRequest = buildContradictionRequest(bundle);
	assert.equal(conflictRequest.kind, 'rows');
	if (conflictRequest.kind === 'rows') {
		assert.equal(conflictRequest.conflict, true);
		assert.equal(conflictRequest.rows.length, 12);
		assert.match(conflictRequest.note ?? '', /uyumlu · \d+ çelişkili/);
	}

	for (const request of [
		buildWaterRequest(bundle),
		buildTerrainRequest(bundle),
		buildGeologyRequest(bundle),
		buildBathymetryRequest(bundle)
	]) {
		assert.equal(request.kind, 'rows');
		if (request.kind === 'rows') {
			assert.ok(request.rows.length > 0);
			assert.ok(request.rows.some((row) => (row.provenance_note ?? '').includes('Lisans:')));
		}
	}

	const fauna = bundle.entities.items.find((item) => item.canonical_id === 'fauna_waterfowl_flamingo')!;
	const entityRequest = buildEntityRequest(
		bundle,
		fauna,
		workshop.entities.find((entry) => entry.id === fauna.canonical_id)
	);
	assert.equal(entityRequest.kind, 'rows');
	if (entityRequest.kind === 'rows') {
		assert.ok(entityRequest.rows.some((row) => row.source_label === 'GBIF'));
		assert.ok(entityRequest.rows.some((row) => (row.provenance_note ?? '').includes('GBIF tür gözlemi')));
		assert.ok(entityRequest.rows.every((row) => !hasBannedJargon(`${row.title ?? ''} ${row.value_label ?? ''} ${row.provenance_note ?? ''}`)));
		assert.ok(entityRequest.rows.some((row) => !/gerolokalize/.test(row.provenance_note ?? '')));
		assert.ok(!/canonical|fauna_waterfowl_flamingo/.test(entityRequest.rows[0].provenance_note ?? ''));
		assert.ok(entityRequest.rows.some((row) => row.title?.includes('GBIF gözlem')));
		const requestText = `${entityRequest.title} ${entityRequest.note ?? ''} ${entityRequest.sprite?.name ?? ''} ${entityRequest.sprite?.badge ?? ''}`;
		assert.equal(hasBannedJargon(requestText), false, `entity request leaked: ${requestText}`);
		assert.ok(!entityRequest.title.includes(fauna.canonical_id));
		const gateNote = entityGateNote(fauna, workshop.entities.find((entry) => entry.id === fauna.canonical_id));
		assert.match(gateNote, /^Varlık: /);
		assert.match(gateNote, /Grup: /);
		assert.match(gateNote, /Kanıt dayanağı: /);
		assert.match(gateNote, /Kanıt sonucu: /);
		assert.ok(!gateNote.includes('Lonca:'));
		assert.ok(!gateNote.includes('Kanıt ilkesi: flora'));
		assert.ok(!gateNote.includes('Kanıt kimlikleri:'));
		assert.ok(!gateNote.includes('gerolokalize'));
	}

	for (const id of [1, 5, 17]) {
		const lake = bundles.get(id)!;
		const grids = await decodeTwinGrids(lake);
		assert.ok(grids.width > 0);
		const gaps = entityGapRows(lake);
		assert.ok(Array.isArray(gaps));
	}
});

test('no_bathymetry bundles skip depth decode, basin slice and scenario honestly', async () => {
	const raw = JSON.parse(JSON.stringify(readJson('twin/lake-1.json'))) as Record<string, any>;
	raw.bathymetry.status = 'no_bathymetry';
	delete raw.bathymetry.data_b64;
	delete raw.bathymetry.scale;
	delete raw.bathymetry.curves;
	delete raw.bathymetry.max_depth_m;
	raw.bathymetry.fallback_flag = false;
	if (raw.members) delete raw.members['bathy.png'];
	const noBathy = parseTwinBundle(raw);
	assert.equal(hasTwinBathymetry(noBathy), false);
	const grids = await decodeTwinGrids(noBathy);
	assert.ok(grids.depthsM.every((depth) => depth === 0));
	const layout = computeTwinLayout(noBathy, grids);
	assert.equal(layout.maxDepthM, 0);
	const buffers = buildTwinSceneBuffers(noBathy, grids, layout, preset, {
		waterDeltaM: -10,
		cutawayOn: true,
		cutawayDepthM: 5
	});
	assert.equal(buffers.slice, null);
	assert.ok(buffers.terrain.positions.length > 0);
	assert.ok(buffers.water.positions.length > 0);
	assert.ok(buffers.cutaway.positions.length > 0);
	assert.equal(buildDepthSliceBuffers(grids, layout, preset, 0), null);
	const scenario = scenarioMetrics(noBathy, -10);
	assert.equal(scenario.deltaM, 0);
	assert.equal(scenario.areaKm2, 0);
	assert.equal(scenario.volumeLossKm3, 0);
	const bounds = scenarioSliderBounds(noBathy);
	assert.deepEqual(bounds, { min: 0, max: 0, step: 1, initial: 0 });
	const entityBuffers = buildEntityBuffers(noBathy, grids, layout, workshop, {
		waterDeltaM: -10,
		yawDeg: 35
	});
	assert.equal(entityBuffers.total, noBathy.entities.items.length);
	const bathymetryRequest = buildBathymetryRequest(noBathy);
	assert.equal(bathymetryRequest.kind, 'rows');
	if (bathymetryRequest.kind === 'rows') {
		assert.match(bathymetryRequest.note ?? '', /ölçülmüş derinlik bulunmuyor/i);
		assert.match(bathymetryRequest.title, /Ölçülmüş derinlik verisi yok/);
	}
});

test('observation labels are neutral and max-depth label is reserved for bathymetry evidence', () => {
	const van = bundles.get(1)!;
	const salda = bundles.get(17)!;
	const vanDepth = van.provenance_categories.observation.find(
		(entry) => entry.field === 'depth_m'
	)!;
	const depthRow = observationToTwinEvidence(vanDepth);
	assert.match(depthRow.value_label ?? '', /^Derinlik değeri \(makale\):/);
	assert.doesNotMatch(depthRow.value_label ?? '', /Maksimum derinlik/);

	const saldaDepth = salda.provenance_categories.observation.find(
		(entry) => entry.field === 'depth_m' && entry.value === 185
	)!;
	const averageRow = observationToTwinEvidence(saldaDepth);
	assert.match(averageRow.value_label ?? '', /^Derinlik değeri \(makale\):/);
	assert.doesNotMatch(averageRow.value_label ?? '', /Maksimum derinlik/);

	const phRow = observationToTwinEvidence(
		salda.provenance_categories.observation.find((entry) => entry.field === 'ph')!
	);
	assert.match(phRow.value_label ?? '', /^pH \(makale\):/);

	const flowObs = salda.provenance_categories.observation.find(
		(entry) => entry.provenance_id === 'obs:measurement:4052091'
	)!;
	const flowRow = observationToTwinEvidence(flowObs);
	assert.equal(observationFieldLabel(flowObs), 'Jeoloji/habitat kanıtı (makale)');
	assert.equal(flowRow.value_label, 'Jeoloji/habitat kanıtı (makale)');
	assert.equal(flowRow.property_key, null);
	assert.doesNotMatch(flowRow.value_label ?? '', /Sıcaklık|İletkenlik|Maksimum derinlik|reviewed_evidence|1200/);

	const habitatObs = salda.provenance_categories.observation.find((entry) =>
		(entry.provenance_id ?? '').startsWith('obs:habitat:')
	)!;
	assert.equal(observationFieldLabel(habitatObs), 'Jeoloji/habitat kanıtı (makale)');
	const habitatRow = observationToTwinEvidence(habitatObs);
	assert.equal(habitatRow.value_label, 'Jeoloji/habitat kanıtı (makale)');
	assert.doesNotMatch(habitatRow.value_label ?? '', /Maksimum derinlik|Tuzluluk|pH|reviewed_evidence|microbialite/);

	const maxRow = maxDepthEvidenceRow(salda);
	assert.ok(maxRow);
	assert.match(maxRow.value_label ?? '', /^Maksimum derinlik/);
	assert.ok(maxRow.paper_id != null && maxRow.quote_span && maxRow.extraction_method);
	assert.equal(maxRowEvidenceCount(salda), 1);
});

function maxRowEvidenceCount(bundle: TwinBundle): number {
	return bundle.bathymetry.max_depth_evidence ? 1 : 0;
}

test('geology and entity drawers resolve gate evidence ids to real paper citation rows', () => {
	const salda = bundles.get(17)!;
	const karstItems = salda.entities.items.filter((item) => item.canonical_id === 'geo_karst_limestone');
	assert.ok(karstItems.length > 0);
	const karst = karstItems[0];
	const karstCitations = entityCitationRows(salda, karst);
	assert.ok(karstCitations.length >= 2);
	const karstRow = karstCitations.find((row) => row.paper_id === 406714)!;
	assert.ok(karstRow);
	assert.equal(karstRow.page_no, 3);
	assert.ok(karstRow.quote_span && karstRow.quote_span.includes('karstik'));
	assert.equal(karstRow.extraction_method, 'pattern-v1');
	const karstRequest = buildEntityRequest(
		salda,
		karst,
		workshop.entities.find((entry) => entry.id === 'geo_karst_limestone')
	);
	assert.equal(karstRequest.kind, 'rows');
	if (karstRequest.kind === 'rows') {
		const paperRows = karstRequest.rows.filter((row) => row.paper_id != null);
		assert.ok(paperRows.some((row) => row.paper_id === 406714 && row.quote_span));
		assert.ok(paperRows.length <= 8);
	}

	const hydromag = salda.entities.items.find(
		(item) => item.canonical_id === 'geo_hydromagnesite_shelf'
	);
	if (hydromag) {
		const citations = entityCitationRows(salda, hydromag);
		assert.ok(citations.some((row) => row.paper_id === 123159 || row.paper_id === 175526));
		assert.ok(citations.every((row) => row.quote_span && row.page_no != null && row.extraction_method));
	}

	const geologyRequest = buildGeologyRequest(salda);
	assert.equal(geologyRequest.kind, 'rows');
	if (geologyRequest.kind === 'rows') {
		assert.ok(geologyObservationRows(salda).some((row) => row.paper_id === 406714));
		assert.ok(geologyRequest.rows.some((row) => row.paper_id === 406714 && row.quote_span));
		assert.ok(geologyRequest.rows.some((row) => row.source_label === 'Gözlem (makale)'));
	}

	const van = bundles.get(1)!;
	const basalt = van.entities.items.find((item) => item.canonical_id === 'geo_volcanic_basalt')!;
	const basaltCitations = entityCitationRows(van, basalt);
	assert.ok(basaltCitations.length > 0);
	assert.ok(basaltCitations.every((row) => row.paper_id != null && row.quote_span));
});

test('provenance rows map datasets to clean docs links and keep raw artifacts as text', () => {
	const bundle = bundles.get(1)!;
	const demEntry = bundle.provenance.find((entry) => entry.layer === 'terrain')!;
	const demRow = provenanceToEvidenceRow(demEntry);
	assert.equal(demRow.source_link_label, 'Veri kümesi kaynağı');
	assert.equal(demRow.evidence_link, 'https://dataspace.copernicus.eu/');
	assert.ok(!demRow.evidence_link?.includes('.tif'));
	assert.ok(demRow.provenance_note?.includes(demEntry.source_url));

	const worldcoverEntry = bundle.provenance.find((entry) => entry.layer === 'worldcover')!;
	const worldcoverRow = provenanceToEvidenceRow(worldcoverEntry);
	assert.equal(worldcoverRow.evidence_link, 'https://esa-worldcover.org/');
	assert.equal(worldcoverRow.source_link_label, 'Veri kümesi kaynağı');
	assert.ok(worldcoverRow.provenance_note?.includes(worldcoverEntry.source_url));

	const hydrolakesEntry = bundle.provenance.find((entry) => /HydroLAKES/i.test(entry.dataset));
	if (hydrolakesEntry) {
		const row = provenanceToEvidenceRow(hydrolakesEntry);
		assert.equal(row.evidence_link, 'https://www.hydrosheds.org/products/hydrolakes');
		assert.ok(!row.evidence_link?.endsWith('.zip'));
		assert.ok(row.provenance_note?.includes(hydrolakesEntry.source_url));
		assert.ok(row.title?.includes(layerLabel(hydrolakesEntry.layer)));
	}

	for (const scheme of ['sqlite://', 'hydroindex-artifact://']) {
		const entry = bundle.provenance.find((item) => item.source_url.startsWith(scheme))!;
		assert.ok(entry, scheme);
		const row = provenanceToEvidenceRow(entry);
		assert.equal(row.evidence_link, undefined, `${scheme} must not become an href`);
		assert.equal(row.source_link_label, undefined);
		assert.match(row.provenance_note ?? '', /Kaynak adresi: /);
		assert.ok(row.provenance_note?.includes(entry.source_url));
	}
	const sqliteEntry = bundle.provenance.find((item) => item.source_url.startsWith('sqlite://'))!;
	const modeledEntry = {
		...sqliteEntry,
		source_url: 'modeled://modeled_parabolic_from_cited_max_depth/water_body/1'
	};
	const modeledRow = provenanceToEvidenceRow(modeledEntry);
	assert.equal(modeledRow.evidence_link, undefined, 'modeled:// must not become an href');
	assert.match(modeledRow.provenance_note ?? '', /Kaynak adresi: /);
	assert.ok(modeledRow.provenance_note?.includes(modeledEntry.source_url));
});

test('v2 archetypes render metric buffers, honor archetype_tags and marine/no_bathy notes', async () => {
	const sea = parseTwinBundle(readJson('twin/lake-31.json'));
	const wetland = parseTwinBundle(readJson('twin/lake-42.json'));
	const river = parseTwinBundle(readJson('twin/lake-67.json'));
	const reservoir = parseTwinBundle(readJson('twin/lake-36.json'));

	const damDef = workshop.entities.find((entry) => entry.id === 'struct_dam_crest')!;
	assert.equal(entityApplicableToArchetype(damDef, 'reservoir'), true);
	assert.equal(entityApplicableToArchetype(damDef, 'sea'), false);
	const posidoniaDef = workshop.entities.find((entry) => entry.id === 'aqua_seagrass_posidonia')!;
	assert.equal(entityApplicableToArchetype(posidoniaDef, 'sea'), true);
	assert.equal(entityApplicableToArchetype(posidoniaDef, 'lake'), false);

	for (const bundle of [sea, wetland, river, reservoir]) {
		const grids = await decodeTwinGrids(bundle);
		const layout = computeTwinLayout(bundle, grids);
		const buffers = buildTwinSceneBuffers(bundle, grids, layout, preset, {
			waterDeltaM: 0,
			cutawayOn: hasTwinBathymetry(bundle),
			cutawayDepthM: Math.min(5, (bundle.bathymetry.max_depth_m ?? 0) / 2)
		});
		for (const value of buffers.terrain.positions) assert.ok(Number.isFinite(value));
		assert.ok(buffers.terrain.positions.length > 0);
		assert.ok(buffers.water.positions.length > 0);
		const entities = buildEntityBuffers(bundle, grids, layout, workshop, {
			waterDeltaM: 0,
			yawDeg: 35
		});
		assert.equal(entities.total, bundle.entities.items.length);
		for (const group of entities.groups) {
			assert.ok(entityApplicableToArchetype(group.workshop, bundle.archetype));
		}
		const diagram = buildFallbackDiagram(bundle, grids, layout, preset, workshop, {
			waterDeltaM: 0
		});
		assert.equal(diagram.entities.length, bundle.entities.items.length);
	}
	const seaOptics = selectWaterOptics(sea, preset);
	assert.equal(seaOptics.presetKey, 'mesotrophic_freshwater');
	assert.equal(seaOptics.clarityLabel, 'deniz suyu');
	const wetlandOptics = selectWaterOptics(wetland, preset);
	assert.equal(wetlandOptics.presetKey, 'wetland');
	assert.equal(wetlandOptics.clarityLabel, 'sulak alan suyu');
	const seaBath = buildBathymetryRequest(sea);
	assert.equal(seaBath.kind, 'rows');
	if (seaBath.kind === 'rows') {
		assert.match(seaBath.note ?? '', /Deniz tabanı derinlik haritası/);
		assert.match(seaBath.note ?? '', /raster tabanlı kaynaktır, alan ölçümü değildir/);
		assert.match(seaBath.note ?? '', /Alıntılı maksimum derinlik gözlemi yoktur/);
	}
	const reservoirBath = buildBathymetryRequest(reservoir);
	assert.equal(reservoirBath.kind, 'rows');
	if (reservoirBath.kind === 'rows') {
		assert.equal(reservoirBath.rows.some((row) => /Maksimum derinlik/.test(row.value_label ?? '')), false);
		assert.match(reservoirBath.note ?? '', /Alıntılı maksimum derinlik gözlemi yoktur/);
	}
	const geology = buildGeologyRequest(river);
	assert.equal(geology.kind, 'rows');
	if (geology.kind === 'rows') {
		assert.match(geology.title, /Akarsu Koridor Kesiti/);
		assert.match(geology.note ?? '', /Temsili vadi kesiti/);
		assert.ok(river.section_metadata);
		assert.match(geology.note ?? '', new RegExp(String(river.section_metadata?.span_km)));
	}
	assert.equal(entityGapRows(wetland).some((gap) => gap.canonicalId === 'struct_dam_crest'), false);
	assert.equal(entityGapRows(sea).some((gap) => gap.canonicalId === 'struct_dam_crest'), false);
});

test('issue #101: divergence banners and nodata counts surface honestly in evidence', () => {
	const egirdir = parseTwinBundle(readJson('twin/lake-4.json'));
	const label = bundleDepthDivergenceLabel(egirdir);
	assert.ok(label && /Bilimsel kaynak uyarısı/.test(label));
	assert.ok(label.includes('177,21') && label.includes('13,5') && label.includes('13,13'));
	const drawerText = (request: ReturnType<typeof buildBathymetryRequest>): string =>
		request.kind === 'rows'
			? [
					request.note ?? '',
					...request.rows.map(
						(row) =>
							`${row.title ?? ''} ${row.value_label ?? ''} ${row.provenance_note ?? ''}`
					)
				].join('\n')
			: '';
	const request = buildBathymetryRequest(egirdir);
	const text = drawerText(request);
	assert.ok(/boş su hücresi/.test(text), 'nodata cells exposed in drawer');
	assert.ok(/Model derinliği alıntılı gözlemden/.test(text));
	assert.ok(/makale 213076/.test(text));
	const salda = parseTwinBundle(readJson('twin/lake-17.json'));
	const saldaText = drawerText(buildBathymetryRequest(salda));
	assert.ok(/38 boş su hücresi/.test(saldaText));
	const manifest = JSON.parse(readFileSync(new URL('../../static/twin/manifest.json', import.meta.url), 'utf8'));
	const catalog = manifest.lakes;
	const egirdirEntry = catalog.find((lake: { water_body_id: number }) => lake.water_body_id === 4);
	const cardLabel = catalogDepthDivergenceLabel(egirdirEntry);
	assert.ok(cardLabel && /Bilimsel uyarı/.test(cardLabel) && /13,13×/.test(cardLabel));
	const vanEntry = catalog.find((lake: { water_body_id: number }) => lake.water_body_id === 1);
	assert.equal(catalogDepthDivergenceLabel(vanEntry), null);
	assert.equal(bundleDepthDivergenceLabel(parseTwinBundle(readJson('twin/lake-1.json'))), null);
});

test('issue #135 reviewer fix: viewer catalog cards derive status badge and real observation count from manifest', () => {
	const manifest = JSON.parse(readFileSync(new URL('../../static/twin/manifest.json', import.meta.url), 'utf8'));
	const byId = new Map(manifest.lakes.map((lake: { water_body_id: number }) => [lake.water_body_id, lake]));
	const van = byId.get(1) as Record<string, unknown>;
	const tuz = byId.get(2) as Record<string, unknown>;
	const ataturk = byId.get(35) as Record<string, unknown>;
	const noDated = byId.get(3046) as Record<string, unknown>;
	assert.equal(catalogEvidenceStatus(van as never), 'observation');
	assert.equal(catalogEvidenceStatus(tuz as never), 'contradiction');
	assert.equal(catalogEvidenceStatus(ataturk as never), 'model');
	assert.match(catalogEvidenceBadgeLabel(tuz as never), /^Çelişki/);
	assert.match(catalogEvidenceBadgeLabel(van as never), /^Gözlem · \d+ katman$/);
	assert.match(catalogEvidenceBadgeLabel(ataturk as never), /^Model · \d+ katman$/);
	assert.equal(catalogObservationCountLabel(van as never), '364 ölçüm');
	assert.equal(catalogObservationCountLabel(noDated as never), 'tarihli ölçüm yok');
	const statuses = new Set(manifest.lakes.map((lake: Record<string, unknown>) => catalogEvidenceStatus(lake as never)));
	assert.deepEqual([...statuses].sort(), ['contradiction', 'model', 'observation']);
});


test('entity gate notes and provenance rows are visitor-safe across all 52 bundles', () => {
	const manifest = JSON.parse(readFileSync(new URL('../../static/twin/manifest.json', import.meta.url), 'utf8')) as {
		lakes: Array<{ file: string }>;
	};
	for (const lake of manifest.lakes) {
		const bundle = parseTwinBundle(readJson(`twin/${lake.file}`));
		for (const entry of bundle.provenance) {
			const row = provenanceToEvidenceRow(entry);
			const text = `${row.title ?? ''} ${row.value_label ?? ''} ${row.provenance_note ?? ''}`;
			assert.equal(hasBannedJargon(text), false, `${lake.file} provenance leaked: ${text}`);
		}
		for (const item of bundle.entities.items) {
			const def = workshop.entities.find((entry) => entry.id === item.canonical_id);
			const note = entityGateNote(item, def);
			assert.equal(hasBannedJargon(note), false, `${lake.file} ${item.canonical_id} gate note leaked: ${note}`);
			assert.ok(!note.includes(item.canonical_id), `${lake.file} leaked canonical id`);
			assert.ok(!note.includes(item.evidence_gate.rule ?? '___'), `${lake.file} leaked raw gate rule`);
			const request = buildEntityRequest(bundle, item, def);
			if (request.kind === 'rows') {
				const requestText = `${request.title} ${request.note ?? ''} ${request.sprite?.name ?? ''} ${request.sprite?.badge ?? ''}`;
				assert.equal(hasBannedJargon(requestText), false, `${lake.file} entity request leaked: ${requestText}`);
				assert.ok(!request.title.includes(item.canonical_id), `${lake.file} entity title leaked canonical id`);
				for (const row of request.rows) {
					const text = `${row.title ?? ''} ${row.value_label ?? ''} ${row.provenance_note ?? ''}`;
					assert.equal(hasBannedJargon(text), false, `${lake.file} entity row leaked: ${text}`);
				}
			}
		}
		for (const gap of entityGapRows(bundle)) {
			assert.equal(hasBannedJargon(`${gap.reason} ${gap.status} ${gap.rule}`), false, `${lake.file} gap leaked`);
		}
	}
});


test('EN and TR elevation legend labels are localized from typed stratum keys', async () => {
	const preset = resolvePalettePreset(palettes, 'daylight_imhof');
	const en = preset.elevation_strata.slice(0, 6).map((stratum) => elevationStratumLabel(stratum, 'en'));
	const tr = preset.elevation_strata.slice(0, 6).map((stratum) => elevationStratumLabel(stratum, 'tr'));
	assert.deepEqual(en, [
		'Shoreline Belt',
		'Shore / Wetland',
		'Anatolian Steppe',
		'Montane Conifer Forest',
		'Karstic Limestone Belt',
		'Volcanic Basalt & Tuff'
	]);
	assert.deepEqual(tr, [
		'Kıyı Şeridi',
		'Kıyı / Sulak Alan',
		'Anadolu Bozkırı',
		'İğne Yapraklı Orman',
		'Karstik Kireçtaşı',
		'Volkanik Bazalt & Tüf'
	]);
	const bundle = bundles.get(1)!;
	const grids = await decodeTwinGrids(bundle);
	const layout = computeTwinLayout(bundle, grids);
	const diagramEn = buildFallbackDiagram(bundle, grids, layout, preset, workshop, { waterDeltaM: 0, locale: 'en' });
	const diagramTr = buildFallbackDiagram(bundle, grids, layout, preset, workshop, { waterDeltaM: 0, locale: 'tr' });
	assert.deepEqual(diagramEn.legend.slice(0, 6).map((entry) => entry.label), en);
	assert.deepEqual(diagramTr.legend.slice(0, 6).map((entry) => entry.label), tr);
});

test('EN geology drawer localizes section metadata, declaration and representation for coastal, delta and river twins', () => {
	for (const [id, sectionName, representation] of [
		[32, 'Mediterranean — Antalya/Finike cliff-sea shelf section', 'Representative Coastal Shelf Section'],
		[42, 'Kızılırmak Delta — Bafra lagoon and wetland mosaic', 'Delta Mosaic'],
		[67, 'Euphrates — Keban inlet river-corridor section', 'Representative River Reach'],
		[35, 'Atatürk Reservoir — full lake area', 'Full Lake Area']
	] as const) {
		const bundle = parseTwinBundle(readJson(`twin/lake-${id}.json`));
		const request = buildGeologyRequest(bundle, 'en');
		assert.equal(request.kind, 'rows');
		if (request.kind === 'rows') {
			const note = request.note ?? '';
			assert.ok(note.includes('Section representation:'), `lake ${id} label`);
			assert.ok(note.includes(representation), `lake ${id} representation`);
			assert.ok(note.includes(`Section: ${sectionName}`), `lake ${id} section name`);
			assert.ok(!note.includes('Temsili'), `lake ${id} no Turkish declaration`);
			assert.ok(!note.includes('Delta mozaiği'), `lake ${id} no Turkish delta label`);
			assert.ok(!note.includes('Tam çanak'), `lake ${id} no Turkish full-basin label`);
		}
	}
});


test('bathymetric sea cutaway fills the water layer with sea colors above the seabed', async () => {
	const bundle = parseTwinBundle(readJson('twin/lake-31.json'));
	assert.equal(bundle.archetype, 'sea');
	const grids = await decodeTwinGrids(bundle);
	const layout = computeTwinLayout(bundle, grids);
	const cutaway = buildCutawayBuffers(bundle, grids, layout, preset);
	const optics = selectWaterOptics(bundle, preset).preset;
	const surfaceLinear = rgbToLinear(colorToRgb(optics.surface));
	const glassLinear = rgbToLinear(colorToRgb(optics.cutaway_glass));
	let surfaceMatches = 0;
	let glassMatches = 0;
	let waterVertices = 0;
	const waterVertex = new Set<number>();
	for (let i = 0; i < cutaway.positions.length / 3; i += 1) {
		const y = cutaway.positions[i * 3 + 1];
		const r = cutaway.colors[i * 4];
		const g = cutaway.colors[i * 4 + 1];
		const b = cutaway.colors[i * 4 + 2];
		const near = (rgb: [number, number, number]) =>
			Math.abs(r - rgb[0]) < 1e-4 && Math.abs(g - rgb[1]) < 1e-4 && Math.abs(b - rgb[2]) < 1e-4;
		if (near(surfaceLinear)) {
			surfaceMatches += 1;
			assert.ok(Math.abs(y) < 1e-6, 'surface water cutaway vertices sit at the water surface');
		}
		if (near(glassLinear)) {
			glassMatches += 1;
			assert.ok(y <= 1e-6, 'cutaway glass vertices sit at or below the water surface');
		}
		if (near(surfaceLinear) || near(glassLinear)) {
			waterVertices += 1;
			waterVertex.add(i);
		}
	}
	let waterTriangles = 0;
	for (let i = 0; i < cutaway.indices.length; i += 3) {
		const v0 = cutaway.indices[i];
		const v1 = cutaway.indices[i + 1];
		const v2 = cutaway.indices[i + 2];
		if (!waterVertex.has(v0) || !waterVertex.has(v1) || !waterVertex.has(v2)) continue;
		const ys = [v0, v1, v2].map((v) => cutaway.positions[v * 3 + 1]);
		if (Math.max(...ys) - Math.min(...ys) > 0.01) waterTriangles += 1;
	}
	assert.ok(surfaceMatches > 20, 'water surface color present along sea boundary');
	assert.ok(glassMatches > 20, 'sea cutaway_glass color present along sea boundary');
	assert.ok(waterVertices > 40, 'water cutaway layer spans sea boundary');
	assert.ok(waterTriangles > 0, 'water cutaway layer has non-degenerate wall faces');
	// Drawdown moves the cutaway water surface with the scenario water plane.
	const loweredY = -5 * layout.verticalScale;
	const lowered = buildCutawayBuffers(bundle, grids, layout, preset, loweredY);
	let loweredSurfaceMatches = 0;
	for (let i = 0; i < lowered.positions.length / 3; i += 1) {
		const r = lowered.colors[i * 4];
		const g = lowered.colors[i * 4 + 1];
		const b = lowered.colors[i * 4 + 2];
		if (
			Math.abs(r - surfaceLinear[0]) < 1e-4 &&
			Math.abs(g - surfaceLinear[1]) < 1e-4 &&
			Math.abs(b - surfaceLinear[2]) < 1e-4 &&
			Math.abs(lowered.positions[i * 3 + 1] - loweredY) < 1e-6
		) {
			loweredSurfaceMatches += 1;
		}
	}
	assert.ok(loweredSurfaceMatches > 20, 'scenario water surface follows drawdown');
	// The old broken cutaway left the boundary water columns uncolored above the bed.
	const totalVertices = cutaway.positions.length / 3;
	assert.ok(totalVertices > waterVertices);
});
