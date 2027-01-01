/**
 * Node tests for the LakeTwinBundle v1 parser and raster decoders (real
 * artifacts under static/twin and the workspace manifests).
 */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import {
	TwinParseError,
	catalogNeighbors,
	decodeTwinGrids,
	findCatalogLake,
	hasTwinBathymetry,
	loadTwinBundle,
	loadTwinCatalog,
	parseTerrainPalettes,
	parseTwinBundle,
	parseTwinCatalog,
	parseWorkshopManifest,
	twinRepresentationLabelFor,
	twinSectionName,
	twinShorelineLabel,
	twinShorelineLabelForBundle,
	TWIN_BATHYMETRY_STATUSES,
	TWIN_CANONICAL_ENTITY_IDS,
	TWIN_CANONICAL_ENTITY_IDS_V1,
	TWIN_CANONICAL_ENTITY_IDS_V2,
	TWIN_CANONICAL_ENTITY_IDS_V3,
	TWIN_EVIDENCE_REQUIRED_ENTITY_IDS,
	TWIN_EVIDENCE_REQUIRED_ENTITY_IDS_V2,
	TWIN_EVIDENCE_REQUIRED_ENTITY_IDS_V3,
	TWIN_GUILDS
} from './twinSchema.ts';

const staticDir = new URL('../../static/', import.meta.url);
const readJson = (relative: string): unknown =>
	JSON.parse(readFileSync(new URL(relative, staticDir), 'utf8'));

const lakeIds = [1, 5, 17];

test('real LakeTwinBundle v1 artifacts parse and decode metric grids', async () => {
	const results = [];
	for (const id of lakeIds) {
		const bundle = parseTwinBundle(readJson(`twin/lake-${id}.json`));
		assert.equal(bundle.water_body_id, id);
		assert.equal(bundle.schema_version, 'lake-twin-bundle/1');
		assert.ok(bundle.provenance.length > 0);
		assert.ok(bundle.entities.items.length > 0);
		const grids = await decodeTwinGrids(bundle);
		assert.equal(grids.width, bundle.terrain.width);
		assert.equal(grids.height, bundle.terrain.height);
		assert.equal(grids.elevationsM.length, grids.width * grids.height);
		assert.equal(grids.depthsM.length, grids.width * grids.height);
		assert.ok(grids.waterElevationM > 0);
		assert.ok(grids.reliefAboveWaterM > 100);
		let water = 0;
		let maxDepth = 0;
		for (let i = 0; i < grids.depthsM.length; i += 1) {
			assert.ok(Number.isFinite(grids.elevationsM[i]));
			assert.ok(grids.depthsM[i] >= 0, 'depth must never be negative');
			if (grids.shoreMask[i] > 0) water += 1;
			if (grids.depthsM[i] > maxDepth) maxDepth = grids.depthsM[i];
		}
		assert.ok(water > 500, 'shore mask has real water cells');
		assert.ok(Math.abs(maxDepth - (bundle.bathymetry.max_depth_m ?? 0)) < 0.2);
		results.push({ id, width: grids.width, height: grids.height, water });
	}
	// Three real lakes have distinct real grid shapes.
	assert.equal(new Set(results.map((r) => `${r.width}x${r.height}`)).size, 3);
});

test('shoreline subtitle derives dynamically from bundle shoreline provenance', () => {
	assert.equal(twinShorelineLabel('osm'), 'Açık harita kıyı çizgisi');
	assert.equal(twinShorelineLabel('hydrolakes'), 'Göl sınırı veri kümesi');
	assert.equal(twinShorelineLabel('worldcover'), 'Uydu kara örtüsü');
	assert.equal(twinShorelineLabel(undefined), 'Kıyı çizgisi verisi');
	assert.equal(twinShorelineLabel('unknown'), 'Kıyı çizgisi verisi');

	const worldcoverBundle = parseTwinBundle(readJson('twin/lake-31.json'));
	assert.equal(worldcoverBundle.shoreline.source, 'worldcover');
	assert.equal(twinShorelineLabelForBundle(worldcoverBundle), 'Uydu kara örtüsü');

	const osmBundle = parseTwinBundle(readJson('twin/lake-1.json'));
	assert.equal(twinShorelineLabelForBundle(osmBundle), 'Açık harita kıyı çizgisi');
	const hydrolakesRaw = readJson('twin/lake-2.json') as Record<string, any>;
	const hydrolakesBundle = parseTwinBundle(hydrolakesRaw);
	assert.equal(hydrolakesBundle.shoreline.source, 'hydrolakes');
	assert.equal(twinShorelineLabelForBundle(hydrolakesBundle), 'Göl sınırı veri kümesi');

	const fallbackRaw = JSON.parse(JSON.stringify(hydrolakesRaw));
	delete fallbackRaw.shoreline.source;
	for (const source of fallbackRaw.provenance_sources ?? []) {
		delete source.source_kind;
	}
	assert.equal(twinShorelineLabelForBundle(parseTwinBundle(fallbackRaw)), 'Kıyı çizgisi verisi');

	const provenanceFallbackRaw = JSON.parse(JSON.stringify(hydrolakesRaw));
	delete provenanceFallbackRaw.shoreline.source;
	const preserved = parseTwinBundle(provenanceFallbackRaw);
	assert.equal(twinShorelineLabelForBundle(preserved), 'Göl sınırı veri kümesi');

	const badSource = JSON.parse(JSON.stringify(osmBundle));
	badSource.shoreline.source = 'wikipedia';
	assert.throws(() => parseTwinBundle(badSource), /unknown shoreline source/);
});

test('Entity Workshop v4 (64-piece) and terrain-palettes manifests satisfy the contract', () => {
	const v4Raw = readJson('entity-workshop/entity-atlas-v4.json') as Record<string, any>;
	const cloneV4 = (): Record<string, any> => JSON.parse(JSON.stringify(v4Raw));
	// Backward-compatible v2 fixture derived from the delivered v4 entities.
	const v2Raw: Record<string, any> = cloneV4();
	v2Raw.version = '2.0';
	v2Raw.atlas = { file: 'entity-atlas-v2.webp', width: 2048, height: 2048 };
	v2Raw.entities = v4Raw.entities
		.filter((entity: { id: string }) => (TWIN_CANONICAL_ENTITY_IDS_V2 as readonly string[]).includes(entity.id))
		.map((entity: Record<string, any>) => ({
			id: entity.id,
			guild: entity.id === 'struct_dam_crest' ? 'structure' : entity.guild,
			name_tr: entity.name_tr,
			archetype_tags: entity.archetypes,
			evidence_required: (TWIN_EVIDENCE_REQUIRED_ENTITY_IDS_V2 as readonly string[]).includes(entity.id),
			sprite_rect: entity.sprite_rect,
			uv_rect: entity.uv,
			scale_m: (entity.scale_range[0] + entity.scale_range[1]) / 2,
			anchor: entity.anchor,
			blend_mode: entity.blend_mode,
			license: entity.license,
			biome_tags: entity.climate_zones,
			shore_zone: entity.depth_band
		}));
	const workshop = parseWorkshopManifest(v2Raw);
	assert.equal(workshop.entities.length, 26);
	assert.deepEqual(
		workshop.entities.map((e) => e.id).sort(),
		[...TWIN_CANONICAL_ENTITY_IDS_V2].sort()
	);
	assert.equal(workshop.atlas.file, 'entity-atlas-v2.webp');
	const structure = workshop.entities.find((e) => e.id === 'struct_dam_crest');
	assert.equal(structure?.guild, 'geology_landform');
	assert.ok(structure?.archetype_tags?.includes('reservoir'));
	for (const entity of workshop.entities) {
		assert.ok(entity.sprite_rect.w > 0);
		assert.ok(entity.uv_rect.u1 > entity.uv_rect.u0);
		assert.ok(entity.anchor.y > 0 && entity.anchor.y <= 1);
		assert.ok((entity.archetype_tags ?? []).length > 0);
		assert.equal(entity.license, 'CC0-1.0');
	}
	assert.deepEqual(
		workshop.entities
			.filter((e) => e.evidence_required)
			.map((e) => e.id)
			.sort(),
		[...TWIN_EVIDENCE_REQUIRED_ENTITY_IDS_V2].sort()
	);
	const legacyWorkshop = parseWorkshopManifest(readJson('entity-workshop/entity-workshop-v1.json'));
	assert.equal(legacyWorkshop.entities.length, TWIN_CANONICAL_ENTITY_IDS_V1.length);

	const palettes = parseTerrainPalettes(readJson('entity-workshop/terrain-palettes-v1.json'));
	assert.ok(palettes.presets[palettes.default_preset]);
	assert.equal(palettes.presets.nocturne_monolith.elevation_strata.length, 8);
	assert.equal(palettes.presets.daylight_imhof.bathymetry_strata.length, 6);

	const badWorkshop = JSON.parse(JSON.stringify(v2Raw)) as Record<string, any>;
	const posidonia = badWorkshop.entities.find((e: { id: string }) => e.id === 'aqua_seagrass_posidonia');
	posidonia.evidence_required = false;
	assert.throws(() => parseWorkshopManifest(badWorkshop), /evidence_required=true must match exactly/);
	const badTags = JSON.parse(JSON.stringify(v2Raw)) as Record<string, any>;
	const dam = badTags.entities.find((e: { id: string }) => e.id === 'struct_dam_crest');
	dam.archetype_tags = ['invented'];
	assert.throws(() => parseWorkshopManifest(badTags), /unknown archetype invented/);

	// --- v3 atlas backward compatibility (8x8 repack, 6 guilds, entity.uv, evidence_policy) ---
	{
		const v3Raw = cloneV4();
		v3Raw.version = '3.0';
		v3Raw.atlas.file = 'entity-atlas-v3.webp';
		v3Raw.entities = v3Raw.entities.filter(
			(entity: { id: string }) => (TWIN_CANONICAL_ENTITY_IDS_V3 as readonly string[]).includes(entity.id)
		);
		v3Raw.atlas.slots_populated = 56;
		v3Raw.atlas.slots_spare = 8;
		v3Raw.atlas.spare_slots = [
			[0, 7], [1, 7], [2, 7], [3, 7], [4, 7], [5, 7], [6, 7], [7, 7]
		];
		v3Raw.guild_counts = { flora_shore: 12, geology_landform: 12, aquatic_benthic: 8, fauna_underwater: 6, fauna_birds_riparian: 10, climate_atmosphere: 8, total: 56 };
		const workshop = parseWorkshopManifest(v3Raw);
		assert.equal(workshop.version, '3.0');
		assert.equal(workshop.atlas.file, 'entity-atlas-v3.webp');
		assert.equal(workshop.entities.length, 56);
		assert.deepEqual(
			workshop.entities.map((entity) => entity.id).sort(),
			[...TWIN_CANONICAL_ENTITY_IDS_V3].sort()
		);
		const gated = workshop.entities.filter((e) => e.evidence_policy === 'evidence_gated');
		assert.equal(gated.length, 17);
		assert.deepEqual(
			gated.map((e) => e.id).sort(),
			[...TWIN_EVIDENCE_REQUIRED_ENTITY_IDS_V3].sort()
		);
		assert.equal(workshop.entities.filter((e) => e.evidence_policy === 'ambient_biome').length, 39);
	}

	// --- v4 atlas (64/64, CSS sprite geometry, 6 guilds, evidence_policy) ---
	{
		const workshop = parseWorkshopManifest(v4Raw);
		assert.equal(workshop.version, '4.0');
		assert.equal(workshop.atlas.file, 'entity-atlas-v4.webp');
		assert.equal(workshop.atlas.width, 2048);
		assert.equal(workshop.atlas.height, 2048);
		assert.equal(workshop.entities.length, 64);
		assert.deepEqual(
			[...new Set(workshop.entities.map((entity) => entity.guild))].sort(),
			[...TWIN_GUILDS].sort()
		);
		assert.deepEqual(
			workshop.entities.map((entity) => entity.id).sort(),
			[...TWIN_CANONICAL_ENTITY_IDS].sort()
		);
		const counts = Object.fromEntries(
			TWIN_GUILDS.map((guild) => [guild, workshop.entities.filter((e) => e.guild === guild).length])
		);
		assert.deepEqual(counts, {
			flora_shore: 12,
			geology_landform: 16,
			aquatic_benthic: 8,
			fauna_underwater: 8,
			fauna_birds_riparian: 12,
			climate_atmosphere: 8
		});
		const gated = workshop.entities.filter((e) => e.evidence_policy === 'evidence_gated');
		assert.equal(gated.length, 21);
		assert.deepEqual(
			gated.map((e) => e.id).sort(),
			[...TWIN_EVIDENCE_REQUIRED_ENTITY_IDS].sort()
		);
		assert.equal(workshop.entities.filter((e) => e.evidence_policy === 'ambient_biome').length, 43);
		for (const entity of gated) {
			assert.equal(entity.evidence_required, true);
			assert.ok(entity.guild === 'fauna_underwater' || entity.guild === 'fauna_birds_riparian' || entity.id === 'aqua_seagrass_posidonia');
		}
		const pine = workshop.entities.find((e) => e.id === 'flora_pinus_nigra')!;
		assert.deepEqual(pine.uv_rect, { u0: 0, v0: 0, u1: 0.125, v1: 0.125 });
		assert.equal(pine.name_tr, 'Anadolu Karaçamı');
		assert.equal(pine.css_bg_size, '800% 800%');
		assert.equal(pine.css_bg_pos_pct?.value, '0.0% 0.0%');
		const flamingo = workshop.entities.find((e) => e.id === 'fauna_waterfowl_flamingo')!;
		assert.equal(flamingo.guild, 'fauna_birds_riparian');
		assert.equal(flamingo.uv_rect.v0, 0.5);
		assert.equal(flamingo.uv_rect.v1, 0.625);
		const vent = workshop.entities.find((e) => e.id === 'geo_thermal_vent')!;
		assert.equal(vent.row, 7);
		assert.equal(vent.evidence_policy, 'ambient_biome');
		assert.equal(vent.css_bg_pos_pct?.value, '57.1429% 100.0%');
		const buffalo = workshop.entities.find((e) => e.id === 'fauna_water_buffalo')!;
		assert.equal(buffalo.evidence_policy, 'evidence_gated');
		assert.equal(buffalo.guild, 'fauna_birds_riparian');
		for (const entity of workshop.entities) {
			assert.equal(entity.license, 'CC0-1.0');
			assert.ok(entity.sprite_rect.w === 256 && entity.sprite_rect.h === 256);
			assert.ok(entity.uv_rect.u1 > entity.uv_rect.u0 && entity.uv_rect.v1 > entity.uv_rect.v0);
			assert.ok((entity.archetype_tags ?? []).length > 0);
			assert.equal(entity.css_bg_size, '800% 800%');
			const expectedX = Number(((entity.col! / 7) * 100).toFixed(4));
			const expectedY = Number(((entity.row! / 7) * 100).toFixed(4));
			assert.ok(Math.abs((entity.css_bg_pos_pct?.x ?? 99) - expectedX) <= 0.01);
			assert.ok(Math.abs((entity.css_bg_pos_pct?.y ?? 99) - expectedY) <= 0.01);
		}
		const clone = cloneV4;
		const badUv = clone();
		badUv.entities[0].uv.v1 = 0.25;
		assert.throws(() => parseWorkshopManifest(badUv), /uv\.v1.*match col\/row/);
		const badCss = clone();
		badCss.entities.find((e: { id: string }) => e.id === 'geo_thermal_vent').css_bg_pos_pct.value = '0.0% 0.0%';
		assert.throws(() => parseWorkshopManifest(badCss), /css_bg_pos_pct/);
		const badCssSize = clone();
		badCssSize.entities[0].css_bg_size = '400% 400%';
		assert.throws(() => parseWorkshopManifest(badCssSize), /css_bg_size/);
		const badPolicy = clone();
		badPolicy.entities.find((e: { id: string }) => e.id === 'fauna_water_buffalo').evidence_policy = 'ambient_biome';
		assert.throws(() => parseWorkshopManifest(badPolicy), /evidence_policy/);
		const missingEntity = clone();
		missingEntity.entities.pop();
		missingEntity.atlas.slots_populated = missingEntity.entities.length;
		missingEntity.atlas.slots_spare = 1;
		missingEntity.atlas.spare_slots = [[7, 7]];
		assert.throws(() => parseWorkshopManifest(missingEntity), /v4 atlas must contain exactly 64/);
		const badGrid = clone();
		badGrid.atlas.columns = 4;
		assert.throws(() => parseWorkshopManifest(badGrid), /workshop\.atlas\.columns: expected 8/);
		// Self-consistent 16x8 / 4096x2048 layout with recomputed UV must still be rejected:
		// the v4 contract is exactly 2048x2048 / 256px / 8x8.
		const badGeometry = clone();
		const badColumns = 16;
		const badRows = 8;
		const badCell = 256;
		badGeometry.atlas.width = badColumns * badCell;
		badGeometry.atlas.height = badRows * badCell;
		badGeometry.atlas.cell_size = badCell;
		badGeometry.atlas.columns = badColumns;
		badGeometry.atlas.rows = badRows;
		badGeometry.atlas.slots_total = badColumns * badRows;
		badGeometry.atlas.slots_populated = badGeometry.entities.length;
		badGeometry.atlas.slots_spare = badGeometry.atlas.slots_total - badGeometry.entities.length;
		const badOccupied = new Set<string>();
		for (const entity of badGeometry.entities) {
			badOccupied.add(`${entity.col},${entity.row}`);
			entity.sprite_rect = {
				x: entity.col * badCell,
				y: entity.row * badCell,
				w: badCell,
				h: badCell
			};
			entity.uv = {
				u0: entity.col / badColumns,
				v0: entity.row / badRows,
				u1: (entity.col + 1) / badColumns,
				v1: (entity.row + 1) / badRows
			};
		}
		const badSpare: Array<[number, number]> = [];
		for (let row = 0; row < badRows; row += 1) {
			for (let col = 0; col < badColumns; col += 1) {
				if (!badOccupied.has(`${col},${row}`)) badSpare.push([col, row]);
			}
		}
		badGeometry.atlas.spare_slots = badSpare;
		assert.equal(badSpare.length, badGeometry.atlas.slots_spare);
		assert.throws(
			() => parseWorkshopManifest(badGeometry),
			/workshop\.atlas\.width: expected 2048/
		);
		const badBudget = clone();
		badBudget.atlas.budget_bytes = 1_900_000;
		badBudget.atlas.bytes = 1_800_000;
		assert.throws(
			() => parseWorkshopManifest(badBudget),
			/workshop\.atlas\.budget_bytes: exceeds atlas ceiling 700000/
		);
		const badBytes = clone();
		badBytes.atlas.bytes = 700_001;
		badBytes.atlas.budget_bytes = 700_000;
		assert.throws(
			() => parseWorkshopManifest(badBytes),
			/workshop\.atlas\.bytes: exceeds atlas ceiling 700000/
		);
		const badDuplicateCell = clone();
		const cellOwner = badDuplicateCell.entities[0];
		const duplicateEntity = badDuplicateCell.entities[1];
		duplicateEntity.col = cellOwner.col;
		duplicateEntity.row = cellOwner.row;
		duplicateEntity.sprite_rect = { ...cellOwner.sprite_rect };
		duplicateEntity.uv = { ...cellOwner.uv };
		assert.throws(
			() => parseWorkshopManifest(badDuplicateCell),
			/duplicate populated cell 0,0/
		);
		const badGuild = clone();
		badGuild.entities[0].guild = 'structure';
		badGuild.guild_counts.flora_shore = 11;
		assert.throws(() => parseWorkshopManifest(badGuild), /v3 entity guild/);
		const badCounts = clone();
		badCounts.guild_counts.flora_shore = 11;
		assert.throws(() => parseWorkshopManifest(badCounts), /guild_counts\.flora_shore/);
	}
});

test('parser rejects invalid schema, out-of-range values and unsupported fauna', () => {
	const raw = readJson('twin/lake-1.json') as Record<string, unknown>;
	const clone = (): Record<string, any> => JSON.parse(JSON.stringify(raw));

	const badSchema = clone();
	badSchema.schema_version = 'lake-twin-bundle/2';
	assert.throws(() => parseTwinBundle(badSchema), TwinParseError);

	const badElevation = clone();
	badElevation.terrain.elevation_max_m = badElevation.terrain.elevation_min_m - 1;
	assert.throws(() => parseTwinBundle(badElevation), /elevation_min_m/);

	const badEntity = clone();
	badEntity.entities.items[0].canonical_id = 'flora_unknown';
	assert.throws(() => parseTwinBundle(badEntity), /unknown canonical id/);

	const badCoords = clone();
	badCoords.entities.items[0].x = badCoords.grid.width + 5;
	assert.throws(() => parseTwinBundle(badCoords), /coordinate out of bounds/);

	const badFauna = clone();
	const faunaIndex = badFauna.entities.items.findIndex(
		(item: { canonical_id: string }) => item.canonical_id === 'fauna_waterfowl_flamingo'
	);
	assert.ok(faunaIndex >= 0);
	badFauna.entities.items[faunaIndex].evidence_gate.passed = false;
	assert.throws(() => parseTwinBundle(badFauna), /unpassed evidence gate|evidence_backed_occurrence/);

	const badGate = clone();
	badGate.entities.items[faunaIndex].evidence_gate.status = 'suitability_gate_passed';
	assert.throws(() => parseTwinBundle(badGate), /evidence_backed_occurrence/);

	const badObservation = clone();
	badObservation.provenance.observation[0].quote_span = '';
	assert.throws(() => parseTwinBundle(badObservation), /quote_span/);

	const badDepth = clone();
	badDepth.bathymetry.max_depth_m = -5;
	assert.throws(() => parseTwinBundle(badDepth), /max_depth_m/);
});

test('loadTwinBundle prefers the API and falls back to static artifacts on HTTP failure', async () => {
	const raw = readFileSync(new URL('twin/lake-17.json', staticDir), 'utf8');
	const calls: string[] = [];
	const fetchMock = (async (input: RequestInfo | URL) => {
		const url = String(input);
		calls.push(url);
		if (url.startsWith('/api/')) {
			return new Response('not found', { status: 404 });
		}
		return new Response(raw, { status: 200, headers: { 'content-type': 'application/json' } });
	}) as typeof fetch;
	const loaded = await loadTwinBundle(17, fetchMock);
	assert.equal(loaded.source, 'static');
	assert.equal(loaded.bundle.name, 'Salda Gölü');
	assert.deepEqual(calls, ['/api/v1/water-bodies/17/twin', '/twin/lake-17.json']);

	const apiFetch = (async () =>
		new Response(raw, { status: 200 })) as unknown as typeof fetch;
	const apiLoaded = await loadTwinBundle(17, apiFetch);
	assert.equal(apiLoaded.source, 'api');

	const missingFetch = (async () =>
		new Response('missing', { status: 404 })) as unknown as typeof fetch;
	await assert.rejects(() => loadTwinBundle(999, missingFetch), /404/);
});

test('valid no_bathymetry bundles parse and decode without depth data', async () => {
	const raw = readJson('twin/lake-1.json') as Record<string, any>;
	const noBathy = JSON.parse(JSON.stringify(raw));
	noBathy.bathymetry.status = 'no_bathymetry';
	delete noBathy.bathymetry.data_b64;
	delete noBathy.bathymetry.scale;
	delete noBathy.bathymetry.curves;
	delete noBathy.bathymetry.max_depth_m;
	noBathy.bathymetry.fallback_flag = false;
	if (noBathy.members) delete noBathy.members['bathy.png'];
	const parsed = parseTwinBundle(noBathy);
	assert.equal(parsed.bathymetry.status, 'no_bathymetry');
	assert.equal(hasTwinBathymetry(parsed), false);
	const grids = await decodeTwinGrids(parsed);
	assert.ok(grids.width > 0);
	assert.ok(grids.depthsM.length === grids.width * grids.height);
	assert.ok(grids.depthsM.every((depth) => depth === 0));
	assert.ok(grids.shoreMask.some((mask) => mask > 0));
	assert.ok(grids.reliefAboveWaterM > 100);

	// All documented statuses parse.
	const globathy = JSON.parse(JSON.stringify(raw));
	globathy.bathymetry.status = 'globathy_matched';
	globathy.bathymetry.fallback_flag = false;
	globathy.bathymetry.is_modeled = false;
	delete globathy.bathymetry.fallback_reason;
	assert.equal(parseTwinBundle(globathy).bathymetry.status, 'globathy_matched');
});

test('parser enforces merged A2 bathymetry status, fallback and grid-cap rules', () => {
	const raw = readJson('twin/lake-1.json') as Record<string, any>;
	const clone = (): Record<string, any> => JSON.parse(JSON.stringify(raw));

	const unknownStatus = clone();
	unknownStatus.bathymetry.status = 'invented';
	assert.throws(() => parseTwinBundle(unknownStatus), /bathymetry\.status/);

	const noBathyWithData = clone();
	noBathyWithData.bathymetry.status = 'no_bathymetry';
	noBathyWithData.bathymetry.fallback_flag = false;
	assert.throws(() => parseTwinBundle(noBathyWithData), /no_bathymetry must not include/);

	const noBathyFlagged = clone();
	noBathyFlagged.bathymetry.status = 'no_bathymetry';
	noBathyFlagged.bathymetry.fallback_flag = true;
	delete noBathyFlagged.bathymetry.data_b64;
	assert.throws(() => parseTwinBundle(noBathyFlagged), /must not be flagged modeled fallback/);

	const modeledNoFlag = clone();
	modeledNoFlag.bathymetry.status = 'modeled_fallback';
	modeledNoFlag.bathymetry.fallback_flag = false;
	assert.throws(() => parseTwinBundle(modeledNoFlag), /modeled_fallback requires fallback_flag=true/);

	const globathyFlag = clone();
	globathyFlag.bathymetry.status = 'globathy_matched';
	globathyFlag.bathymetry.fallback_flag = true;
	assert.throws(() => parseTwinBundle(globathyFlag), /globathy_matched must not set fallback_flag=true/);

	const bigGrid = clone();
	bigGrid.grid.width = 200;
	bigGrid.grid.height = 200;
	assert.throws(() => parseTwinBundle(bigGrid), /exceed 128 cap/);
});

test('parser enforces depth_divergence and nodata metadata on GLOBathy bundles', () => {
	const raw = readJson('twin/lake-4.json') as Record<string, any>;
	const clone = (): Record<string, any> => JSON.parse(JSON.stringify(raw));
	const parsed = parseTwinBundle(clone());
	assert.equal(parsed.bathymetry.depth_divergence?.flagged, true);
	assert.equal(parsed.bathymetry.depth_divergence?.direction, 'overestimate');
	assert.equal(parsed.bathymetry.depth_divergence?.cited_max_depth_m, 13.5);
	assert.equal(parsed.bathymetry.depth_divergence?.threshold_ratio, 2);
	assert.ok((parsed.bathymetry.nodata_water_cells ?? -1) >= 0);
	assert.ok((parsed.bathymetry.valid_water_cells ?? 0) > 0);

	const missingDivergence = clone();
	delete missingDivergence.bathymetry.depth_divergence;
	assert.throws(() => parseTwinBundle(missingDivergence), /depth_divergence/);

	const wrongRatio = clone();
	wrongRatio.bathymetry.depth_divergence.ratio = 1.01;
	assert.throws(() => parseTwinBundle(wrongRatio), /ratio.*does not match/);

	const wrongFlag = clone();
	wrongFlag.bathymetry.depth_divergence.flagged = false;
	assert.throws(() => parseTwinBundle(wrongFlag), /flagged.*disagrees/);

	const wrongDirection = clone();
	wrongDirection.bathymetry.depth_divergence.direction = 'underestimate';
	assert.throws(() => parseTwinBundle(wrongDirection), /direction.*must be overestimate/);

	const wrongCitation = clone();
	wrongCitation.bathymetry.depth_divergence.cited_observation.paper_id = 1;
	assert.throws(() => parseTwinBundle(wrongCitation), /cited_observation.*must match/);

	const wrongCitedDepth = clone();
	wrongCitedDepth.bathymetry.depth_divergence.cited_max_depth_m = 99;
	assert.throws(() => parseTwinBundle(wrongCitedDepth), /cited_max_depth_m/);

	const missingNodata = clone();
	delete missingNodata.bathymetry.nodata_water_cells;
	assert.throws(() => parseTwinBundle(missingNodata), /nodata_water_cells/);

	const negativeNodata = clone();
	negativeNodata.bathymetry.nodata_water_cells = -1;
	assert.throws(() => parseTwinBundle(negativeNodata), /nodata_water_cells/);

	const catalog = parseTwinCatalog(readJson('twin/manifest.json'));
	const salda = findCatalogLake(catalog, 17);
	assert.equal(salda?.depth_divergence_flagged, true);
	assert.equal(salda?.depth_divergence?.direction, 'underestimate');
	assert.equal(salda?.nodata_water_cells, 38);
	const badCatalog = JSON.parse(JSON.stringify(readJson('twin/manifest.json'))) as Record<string, any>;
	const saldaEntry = badCatalog.lakes.find((lake: { water_body_id: number }) => lake.water_body_id === 17);
	saldaEntry.depth_divergence.ratio = 1.01;
	assert.throws(() => parseTwinCatalog(badCatalog), /depth_divergence\.ratio/);
});

test('parser rejects unsafe provenance URL schemes and allows documented metadata URIs', () => {
	const raw = readJson('twin/lake-1.json') as Record<string, any>;
	const clone = (): Record<string, any> => JSON.parse(JSON.stringify(raw));
	for (const scheme of ['javascript:alert(1)', 'data:text/html,<script>alert(1)</script>', 'file:///etc/passwd']) {
		const bad = clone();
		bad.provenance_sources[0].source_url = scheme;
		assert.throws(() => parseTwinBundle(bad), /disallowed URL scheme/, scheme);
	}
	const relative = clone();
	relative.provenance_sources[0].source_url = '/api/v1/water-bodies/1';
	assert.equal(parseTwinBundle(relative).provenance[0].source_url, '/api/v1/water-bodies/1');
	const modeledUri = clone();
	const bathymetrySource = modeledUri.provenance_sources.find(
		(entry: { id: string }) => entry.id === 'prov:bathymetry'
	);
	bathymetrySource.source_url =
		'modeled://modeled_parabolic_from_cited_max_depth/water_body/1';
	assert.equal(
		parseTwinBundle(modeledUri).provenance.find((entry) => entry.id === 'prov:bathymetry')?.source_url,
		'modeled://modeled_parabolic_from_cited_max_depth/water_body/1'
	);
	// Real bundles contain sqlite:// and hydroindex-artifact:// metadata URIs.
	const real = parseTwinBundle(clone());
	assert.ok(real.provenance.some((entry) => entry.source_url.startsWith('sqlite://')));
	assert.ok(real.provenance.some((entry) => entry.source_url.startsWith('hydroindex-artifact://')));

	const badOccurrence = clone();
	const fauna = badOccurrence.entities.items.find(
		(item: { canonical_id: string }) => item.canonical_id === 'fauna_waterfowl_flamingo'
	);
	fauna.evidence_gate.source_record_url = 'javascript:alert(1)';
	assert.throws(() => parseTwinBundle(badOccurrence), /disallowed evidence URL scheme/);
});

test('real static twin manifest parses strictly and matches bundle bytes/hashes', () => {
	const manifest = parseTwinCatalog(readJson('twin/manifest.json'));
	assert.equal(manifest.schema, 'hydroindex-twin-static-v1');
	assert.equal(manifest.bundle_schema_version, 'lake-twin-bundle/1');
	assert.deepEqual(
		manifest.lakes.map((lake) => lake.water_body_id),
		[
			1, 2, 3, 4, 5, 6, 8, 9, 10, 15, 16, 17, 18, 21, 23, 31, 32, 33, 34, 35, 36, 41, 42,
			43, 67, 2925, 2936, 2950, 2953, 2961, 3007, 3046, 3081, 3201, 3228, 3241, 3434,
			3479, 3544, 3689, 3825, 4020, 4090, 4244, 4246, 4284, 4820, 4822, 4872, 4952,
			4998, 5007
		]
	);
	const archetypeCounts: Record<string, number> = {};
	for (const lake of manifest.lakes) {
		const raw = readFileSync(new URL(`twin/${lake.file}`, staticDir));
		assert.equal(raw.length, lake.bytes);
		assert.equal(createHash('sha256').update(raw).digest('hex'), lake.sha256);
		assert.ok((TWIN_BATHYMETRY_STATUSES as readonly string[]).includes(lake.bathymetry_status));
		assert.ok(['osm', 'hydrolakes', 'worldcover'].includes(lake.shoreline_source ?? ''));
		assert.ok(lake.provenance_kinds.includes('observation'));
		assert.ok(lake.provenance_layers.length >= 6);
		const archetype = lake.archetype ?? 'lake';
		archetypeCounts[archetype] = (archetypeCounts[archetype] ?? 0) + 1;
		if (archetype === 'lake') {
			assert.equal(lake.bathymetry_status, 'globathy_matched');
			assert.equal(lake.representation_mode, 'full_basin');
			assert.equal(lake.representation_label_tr, 'Tam çanak');
			assert.equal(lake.section_metadata ?? null, null);
		} else {
			assert.ok(lake.section_metadata);
			assert.ok(lake.representation_label_tr && lake.representation_label_tr.length > 0);
		}
		if (lake.bathymetry_status === 'marine_bathymetry_matched') {
			assert.ok(lake.marine_source_license);
			assert.ok(lake.marine_source_attribution);
			assert.equal(lake.archetype, 'sea');
		}
		if (lake.bathymetry_status === 'no_bathymetry') {
			assert.equal(lake.max_depth_m, null);
		}
		assert.equal(findCatalogLake(manifest, lake.water_body_id), lake);
	}
	assert.deepEqual(archetypeCounts, { lake: 30, reservoir: 11, wetland: 4, river: 3, sea: 4 });
	assert.equal(findCatalogLake(manifest, 999), null);
	assert.equal(findCatalogLake(manifest, 4525), null);
});

test('v2 multi-archetype bundles parse with section metadata and strict evidence gates', () => {
	const representative = [35, 36, 4090, 41, 42, 43, 21, 23, 67, 31, 32, 33, 34];
	for (const id of representative) {
		const bundle = parseTwinBundle(readJson(`twin/lake-${id}.json`));
		assert.equal(bundle.water_body_id, id);
		assert.notEqual(bundle.archetype, 'lake');
		assert.equal(bundle.entities.registry.length, TWIN_CANONICAL_ENTITY_IDS_V2.length);
		assert.ok(bundle.section_metadata);
		assert.ok(bundle.meta.archetype_profile);
		assert.equal(bundle.meta.archetype_profile?.archetype, bundle.archetype);
		assert.equal(bundle.meta.archetype_profile?.representation_mode, bundle.representation_mode);
		assert.ok(bundle.representation_label_tr);
	}

	const reservoir = parseTwinBundle(readJson('twin/lake-36.json'));
	assert.equal(reservoir.archetype, 'reservoir');
	assert.equal(reservoir.representation_mode, 'full_basin');
	assert.equal(reservoir.representation_label_tr, 'Tam çanak');
	assert.equal(reservoir.bathymetry.status, 'globathy_matched');
	assert.equal(reservoir.bathymetry.depth_evidence_status, 'no_cited_max_depth_observation');
	assert.equal(reservoir.bathymetry.max_depth_evidence, undefined);
	assert.equal(hasTwinBathymetry(reservoir), true);

	const wetland = parseTwinBundle(readJson('twin/lake-42.json'));
	assert.equal(wetland.archetype, 'wetland');
	assert.equal(wetland.representation_mode, 'delta_wetland_mosaic');
	assert.equal(wetland.representation_label_tr, 'Delta mozaiği');
	assert.equal(wetland.bathymetry.status, 'no_bathymetry');
	assert.equal(hasTwinBathymetry(wetland), false);

	const river = parseTwinBundle(readJson('twin/lake-67.json'));
	assert.equal(river.archetype, 'river');
	assert.equal(river.representation_mode, 'river_corridor_reach');
	assert.equal(river.representation_label_tr, 'Temsili vadi kesiti');
	assert.equal(river.shoreline.source, 'worldcover');
	assert.ok(river.section_metadata?.declaration_tr?.includes('Temsili vadi kesiti'));

	const sea = parseTwinBundle(readJson('twin/lake-31.json'));
	assert.equal(sea.archetype, 'sea');
	assert.equal(sea.representation_mode, 'marine_shelf_section');
	assert.equal(sea.representation_label_tr, 'Temsili kıyı şelfi kesiti');
	assert.equal(sea.bathymetry.status, 'marine_bathymetry_matched');
	assert.equal(sea.bathymetry.source_license, 'CC-BY-4.0');
	assert.equal(sea.bathymetry.depth_evidence_status, 'no_cited_max_depth_observation');
	assert.ok(sea.section_metadata?.declaration_tr?.includes('Temsili kıyı şelfi kesiti'));

	const rawSea = readJson('twin/lake-31.json') as Record<string, any>;
	const clone = (): Record<string, any> => JSON.parse(JSON.stringify(rawSea));
	const badArchetype = clone();
	badArchetype.archetype = 'estuary';
	assert.throws(() => parseTwinBundle(badArchetype), /bundle\.archetype: must be one of/);
	const badMode = clone();
	badMode.representation_mode = 'full_basin';
	assert.throws(() => parseTwinBundle(badMode), /representation_mode: must be marine_shelf_section/);
	const badLabel = clone();
	badLabel.representation_label_tr = 'Göl kesiti';
	assert.throws(() => parseTwinBundle(badLabel), /representation_label_tr/);
	const missingSection = clone();
	delete missingSection.section_metadata;
	assert.throws(() => parseTwinBundle(missingSection), /section_metadata.*required for non-lake/);
	const badDeclaration = clone();
	badDeclaration.section_metadata.declaration_tr = 'Temsili vadi kesiti';
	assert.throws(() => parseTwinBundle(badDeclaration), /Temsili kıyı şelfi kesiti/);
	const badMarineLicense = clone();
	delete badMarineLicense.bathymetry.source_license;
	assert.throws(() => parseTwinBundle(badMarineLicense), /source_license/);
	const badMarineAttribution = clone();
	delete badMarineAttribution.bathymetry.source_attribution;
	assert.throws(() => parseTwinBundle(badMarineAttribution), /source_attribution/);
	const badProfile = clone();
	badProfile.meta.archetype_profile.archetype = 'wetland';
	assert.throws(() => parseTwinBundle(badProfile), /archetype_profile\.archetype/);
	const badEntityArchetype = clone();
	badEntityArchetype.entities.archetype = 'lake';
	assert.throws(() => parseTwinBundle(badEntityArchetype), /entities\.archetype/);
	const badRegistry = clone();
	badRegistry.entities.registry = badRegistry.entities.registry.slice(0, 17);
	assert.throws(() => parseTwinBundle(badRegistry), /must match entities\.registry ids/);
	const shortRegistry = clone();
	shortRegistry.entities.registry = shortRegistry.entities.registry.slice(0, 10);
	shortRegistry.entities.contract = Object.fromEntries(
		Object.entries(shortRegistry.entities.contract).slice(0, 10)
	);
	assert.throws(() => parseTwinBundle(shortRegistry), /must contain either the 17 legacy, 26 v2, 56 v3 or all 64 v4/);
	const excludedItem = clone();
	excludedItem.entities.items[0] = {
		...excludedItem.entities.items[0],
		canonical_id: 'struct_dam_crest',
		guild: 'structure'
	};
	excludedItem.entities.contract.struct_dam_crest.status = 'archetype_excluded';
	assert.throws(() => parseTwinBundle(excludedItem), /archetype-excluded/);
	const posidoniaSource = JSON.parse(
		JSON.stringify(readJson('twin/lake-32.json'))
	) as Record<string, any>;
	const posIndex = posidoniaSource.entities.items.findIndex(
		(item: { canonical_id: string }) => item.canonical_id === 'aqua_seagrass_posidonia'
	);
	assert.ok(posIndex >= 0);
	posidoniaSource.entities.items[posIndex].evidence_gate.evidence_ids = [];
	assert.throws(() => parseTwinBundle(posidoniaSource), /requires non-empty evidence ids/);
	const reservoirCloneSource = readJson('twin/lake-36.json') as Record<string, any>;
	const inventedEvidence = JSON.parse(JSON.stringify(reservoirCloneSource));
	inventedEvidence.bathymetry.max_depth_evidence = {
		paper_id: 1,
		page_no: 1,
		quote_span: 'invented',
		extraction_method: 'manual',
		value_m: 150
	};
	assert.throws(() => parseTwinBundle(inventedEvidence), /no_cited_max_depth_observation/);
});

test('catalog parser rejects malformed, duplicate and missing entries with path context', () => {
	const raw = readJson('twin/manifest.json') as Record<string, any>;
	const clone = (): Record<string, any> => JSON.parse(JSON.stringify(raw));

	const badSchema = clone();
	badSchema.schema = 'other';
	assert.throws(() => parseTwinCatalog(badSchema), /manifest\.schema/);

	const badBundleVersion = clone();
	badBundleVersion.bundle_schema_version = 'lake-twin-bundle/2';
	assert.throws(() => parseTwinCatalog(badBundleVersion), /bundle_schema_version/);

	const empty = clone();
	empty.lakes = [];
	assert.throws(() => parseTwinCatalog(empty), /must not be empty/);

	const duplicate = clone();
	duplicate.lakes.push({ ...duplicate.lakes[0] });
	assert.throws(() => parseTwinCatalog(duplicate), /duplicate lake id/);

	const badFile = clone();
	badFile.lakes[0].file = 'lake-999.json';
	assert.throws(() => parseTwinCatalog(badFile), /expected lake-1\.json/);

	const badHash = clone();
	badHash.lakes[0].sha256 = 'not-a-hash';
	assert.throws(() => parseTwinCatalog(badHash), /64 hex/);

	const badKind = clone();
	badKind.lakes[0].provenance_kinds = ['imagination'];
	assert.throws(() => parseTwinCatalog(badKind), /unknown kind/);

	const badDepth = clone();
	badDepth.lakes[0].max_depth_m = -1;
	assert.throws(() => parseTwinCatalog(badDepth), /max_depth_m/);

	const missingName = clone();
	delete missingName.lakes[0].name;
	assert.throws(() => parseTwinCatalog(missingName), /manifest\.lakes\[0\]\.name/);
});

test('catalog neighbours are linear manifest order and honest on unknown ids', () => {
	const manifest = parseTwinCatalog(readJson('twin/manifest.json'));
	const first = catalogNeighbors(manifest, 1);
	assert.equal(first.index, 0);
	assert.equal(first.prev, null);
	assert.equal(first.next?.water_body_id, 2);
	const second = catalogNeighbors(manifest, 2);
	assert.equal(second.prev?.water_body_id, 1);
	assert.equal(second.next?.water_body_id, 3);
	const lastId = manifest.lakes[manifest.lakes.length - 1].water_body_id;
	const last = catalogNeighbors(manifest, lastId);
	assert.equal(last.index, manifest.lakes.length - 1);
	assert.equal(last.next, null);
	assert.equal(last.prev?.water_body_id, manifest.lakes[manifest.lakes.length - 2].water_body_id);
	assert.deepEqual(catalogNeighbors(manifest, 999), { index: -1, prev: null, next: null });
});

test('loadTwinCatalog fetches the static manifest and surfaces parse failures', async () => {
	const raw = readFileSync(new URL('twin/manifest.json', staticDir), 'utf8');
	const calls: string[] = [];
	const okFetch = (async (input: RequestInfo | URL) => {
		calls.push(String(input));
		return new Response(raw, { status: 200 });
	}) as unknown as typeof fetch;
	const catalog = await loadTwinCatalog(okFetch);
	assert.deepEqual(calls, ['/twin/manifest.json']);
	assert.equal(catalog.lakes.length, 52);

	const malformed = (async () =>
		new Response(JSON.stringify({ schema: 'wrong' }), { status: 200 })) as unknown as typeof fetch;
	await assert.rejects(() => loadTwinCatalog(malformed), TwinParseError);
});

test('loadTwinBundle rejects a bundle whose water_body_id differs from the requested id', async () => {
	const raw = readFileSync(new URL('twin/lake-17.json', staticDir), 'utf8');
	const mismatchedStatic = (async () =>
		new Response(raw, { status: 200 })) as unknown as typeof fetch;
	await assert.rejects(() => loadTwinBundle(5, mismatchedStatic), /does not match requested body 5/);

	const mismatchedApi = (async (input: RequestInfo | URL) => {
		if (String(input).startsWith('/api/')) return new Response(raw, { status: 200 });
		return new Response('missing', { status: 404 });
	}) as unknown as typeof fetch;
	await assert.rejects(() => loadTwinBundle(5, mismatchedApi), /does not match requested body 5/);
});


test('all section metadata names resolve to typed English labels and representation labels localize', () => {
	const manifest = parseTwinCatalog(readJson('twin/manifest.json'));
	let sectioned = 0;
	for (const lake of manifest.lakes) {
		const bundle = parseTwinBundle(readJson(`twin/${lake.file}`));
		if (!bundle.section_metadata) continue;
		sectioned += 1;
		const trName = twinSectionName(bundle.section_metadata, 'tr');
		const enName = twinSectionName(bundle.section_metadata, 'en');
		assert.ok(trName);
		assert.equal(trName, bundle.section_metadata.name_tr);
		assert.ok(enName);
		assert.notEqual(enName, trName);
		assert.notEqual(enName, 'Representative section', `lake ${lake.id} has an explicit EN section translation`);
		assert.equal(twinSectionName(bundle.section_metadata, 'tr'), trName);
	}
	assert.equal(sectioned, 22);
	assert.equal(
		twinSectionName(parseTwinBundle(readJson('twin/lake-32.json')).section_metadata, 'en'),
		'Mediterranean — Antalya/Finike cliff-sea shelf section'
	);
	assert.equal(
		twinSectionName(parseTwinBundle(readJson('twin/lake-42.json')).section_metadata, 'en'),
		'Kızılırmak Delta — Bafra lagoon and wetland mosaic'
	);
	const sea = parseTwinBundle(readJson('twin/lake-32.json'));
	assert.equal(twinRepresentationLabelFor(sea.representation_mode, 'en'), 'Representative Coastal Shelf Section');
	assert.equal(twinRepresentationLabelFor(sea.representation_mode, 'tr'), 'Temsili kıyı şelfi kesiti');
	const delta = parseTwinBundle(readJson('twin/lake-42.json'));
	assert.equal(twinRepresentationLabelFor(delta.representation_mode, 'en'), 'Delta Mosaic');
	const river = parseTwinBundle(readJson('twin/lake-67.json'));
	assert.equal(twinRepresentationLabelFor(river.representation_mode, 'en'), 'Representative River Reach');
	const reservoir = parseTwinBundle(readJson('twin/lake-35.json'));
	assert.equal(twinRepresentationLabelFor(reservoir.representation_mode, 'en'), 'Full Lake Area');
});
