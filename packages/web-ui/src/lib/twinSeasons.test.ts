/**
 * Pure E5 contract tests: Studio seasons_v5 profiles, atlas season token map,
 * entity visibility metadata, snowfall/snowline/ice-rim, particles, tapered
 * wing flocks and fail-fast boundaries.
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import {
	TWIN_ATLAS_SEASON_MAP,
	TWIN_SEASON_HONESTY_BADGE_EN,
	TWIN_SEASON_HONESTY_BADGE_TR,
	TWIN_SEASON_MAX_FLOCK_BIRDS,
	TWIN_SEASON_MAX_PARTICLES,
	TWIN_SEASON_MAX_RIPPLES,
	TWIN_SEASON_PROFILES,
	atlasSeasonToken,
	entityVisibleInSeason,
	resolveSeasonProfile,
	seasonAmbientPalette,
	seasonHonestyBadge,
	twinSeasonFromAtlasToken
} from './twinSeasons.ts';
import {
	TWIN_FLOCK_TRANSFORM_STRIDE,
	TWIN_ICE_RIM_Y,
	TWIN_MAX_EVAPORATION_PARTICLES,
	TWIN_MAX_LEAF_PARTICLES,
	TWIN_MAX_RAIN_STREAKS,
	TWIN_MAX_SNOW_PARTICLES,
	TWIN_WING_TRIANGLE_COUNT,
	buildFlockBirdSpecs,
	buildIceRimBuffers,
	buildIceRimMask,
	buildPrecipitationField,
	buildRippleSpecs,
	buildTaperedWingGeometryBuffers,
	computeSnowCoverMix,
	ripplePulse,
	waterCentroidWorld,
	writeFlockBirdTransforms,
	writePrecipitationPositions,
	writeSeasonTerrainColors
} from './twinWeatherSystem.ts';
import { TWIN_SEASONS } from './twinAssembler.ts';
import type { DecodedTwinGrids } from './twinSchema.ts';
import type { TwinLayout } from './twinRenderer.ts';

const atlas = JSON.parse(
	readFileSync(new URL('../../static/entity-workshop/entity-atlas-v4.json', import.meta.url), 'utf8')
) as { entities: Array<{ id: string; seasons?: string[] }> };

function syntheticGrids(): DecodedTwinGrids {
	// 7x7: 3x3 water block at cols/rows 2..4, all other cells land.
	const width = 7;
	const height = 7;
	const shoreMask = new Uint8Array(width * height);
	const depthsM = new Float32Array(width * height);
	const elevationsM = new Float32Array(width * height);
	for (let row = 0; row < height; row += 1) {
		for (let col = 0; col < width; col += 1) {
			const idx = row * width + col;
			const water = col >= 2 && col <= 4 && row >= 2 && row <= 4;
			shoreMask[idx] = water ? 1 : 0;
			depthsM[idx] = water ? 10 : 0;
			if (water && col === 3 && row === 3) depthsM[idx] = 2;
			if (water && col === 2 && row === 3) depthsM[idx] = 3;
			elevationsM[idx] = water ? 0 : (col + row) * 40;
		}
	}
	return {
		width,
		height,
		elevationsM,
		depthsM,
		shoreMask,
		worldcover: new Uint8Array(width * height),
		waterElevationM: 0,
		reliefAboveWaterM: 480,
		nodataCellsFilled: 0
	};
}

const layout = {
	width: 7,
	height: 7,
	sceneWidth: 100,
	sceneHeight: 80
} as TwinLayout;

test('Studio seasons_v5.profiles numeric contract is exact for all four seasons', () => {
	assert.deepEqual(Object.keys(TWIN_SEASON_PROFILES).sort(), [...TWIN_SEASONS].sort());
	assert.deepEqual(TWIN_ATLAS_SEASON_MAP, {
		spring: 'ilkbahar',
		summer: 'yaz',
		autumn: 'sonbahar',
		winter: 'kis'
	});
	assert.equal(TWIN_SEASON_HONESTY_BADGE_TR, 'Görsel bağlam · ölçüm değildir');
	assert.equal(TWIN_SEASON_HONESTY_BADGE_EN, 'Visual context · not measured');
	assert.equal(seasonHonestyBadge('tr'), TWIN_SEASON_HONESTY_BADGE_TR);
	assert.equal(seasonHonestyBadge('en'), TWIN_SEASON_HONESTY_BADGE_EN);
	assert.equal(TWIN_SEASON_MAX_PARTICLES, 560);
	assert.equal(TWIN_SEASON_MAX_RIPPLES, 6);
	assert.equal(TWIN_SEASON_MAX_FLOCK_BIRDS, 14);

	const spring = resolveSeasonProfile('spring');
	assert.equal(spring.lighting.sun_intensity, 2.1);
	assert.deepEqual(spring.lighting.sun_pos, [-62, 104, 48]);
	assert.equal(spring.foliage_blend.hex, '#5EA871');
	assert.equal(spring.foliage_blend.strength, 0.28);
	assert.equal(spring.particles.kind, 'rain_streaks');
	assert.equal(spring.particles.count, 420);
	assert.equal(spring.surface_ripples?.ring_count, 6);
	assert.equal(spring.birds.flock_count, 1);
	assert.equal(spring.birds.birds_per_flock, 5);

	const summer = resolveSeasonProfile('summer');
	assert.equal(summer.lighting.sun_intensity, 2.75);
	assert.equal(summer.water_specular_hex, '#E0FFFF');
	assert.equal(summer.particles.kind, 'evaporation_mist');
	assert.equal(summer.particles.count, 90);

	const autumn = resolveSeasonProfile('autumn');
	assert.equal(autumn.lighting.sun_hex, '#FFD294');
	assert.equal(autumn.foliage_blend.hex, '#CE7E30');
	assert.equal(autumn.foliage_blend.strength, 0.58);
	assert.equal(autumn.particles.kind, 'drifting_leaves');
	assert.equal(autumn.particles.count, 110);
	assert.equal(autumn.birds.mode, 'migrating_v_flock');
	assert.equal(autumn.birds.flock_count, 2);
	assert.equal(autumn.birds.birds_per_flock, 7);
	assert.equal(autumn.birds.wing_span_scene_units, 2.6);

	const winter = resolveSeasonProfile('winter');
	assert.equal(winter.lighting.sun_hex, '#EBF5FF');
	assert.equal(winter.snowline?.color, '#EDF5FA');
	assert.equal(winter.snowline?.start_above_water_m, 60);
	assert.equal(winter.snowline?.full_above_water_m, 260);
	assert.equal(winter.snowline?.max_mix, 0.92);
	assert.equal(winter.ice_rim.enabled, true);
	assert.equal(winter.ice_rim.color, '#DFF2FC');
	assert.equal(winter.ice_rim.shallow_depth_max_m, 6);
	assert.equal(winter.ice_rim.shore_width_cells, 2);
	assert.equal(winter.ice_rim.opacity, 0.78);
	assert.equal(winter.particles.kind, 'snowfall');
	assert.equal(winter.particles.count, 560);
	assert.equal(winter.birds.mode, 'wintering_waterfowl_only');
	assert.equal(winter.birds.flock_count, 0);
	for (const profile of Object.values(TWIN_SEASON_PROFILES)) {
		assert.ok(profile.reduced_motion_fallback.length > 0);
	}
});

test('unknown seasons and atlas tokens fail loudly', () => {
	assert.throws(() => resolveSeasonProfile('monsoon'), /unknown twin season/);
	assert.throws(() => atlasSeasonToken('monsoon'), /unknown twin season/);
	assert.throws(() => twinSeasonFromAtlasToken('kis_yok'), /unknown atlas season token/);
	for (const season of TWIN_SEASONS) {
		const token = atlasSeasonToken(season);
		assert.equal(twinSeasonFromAtlasToken(token), season);
	}
});

test('atlas season metadata drives pure entity visibility (flora_autumn_poplar only autumn)', () => {
	const byId = new Map(atlas.entities.map((entry) => [entry.id, entry]));
	const poplar = byId.get('flora_autumn_poplar');
	assert.ok(poplar);
	for (const season of TWIN_SEASONS) {
		assert.equal(
			entityVisibleInSeason(poplar, season),
			season === 'autumn',
			`flora_autumn_poplar visibility in ${season}`
		);
	}
	assert.equal(entityVisibleInSeason(byId.get('flora_reedbed'), 'winter'), true);
	assert.equal(entityVisibleInSeason(byId.get('fauna_waterfowl_flamingo'), 'winter'), true);
	assert.equal(entityVisibleInSeason(byId.get('fauna_wetland_pelican'), 'winter'), false);
	assert.equal(entityVisibleInSeason(byId.get('aqua_macrophyte'), 'winter'), false);
	assert.equal(entityVisibleInSeason({ seasons: undefined }, 'winter'), true);
	assert.equal(entityVisibleInSeason({ seasons: [] }, 'winter'), false);
	assert.throws(() => entityVisibleInSeason(poplar, 'monsoon'), /unknown twin season/);
	assert.equal(atlas.entities.filter((entry) => Array.isArray(entry.seasons)).length, 64);
});

test('particle fields honor exact counts, bounds, deterministic seed and fail-fast', () => {
	const spring = buildPrecipitationField(resolveSeasonProfile('spring'));
	const summer = buildPrecipitationField(resolveSeasonProfile('summer'));
	const autumn = buildPrecipitationField(resolveSeasonProfile('autumn'));
	const winter = buildPrecipitationField(resolveSeasonProfile('winter'));
	assert.equal(spring.kind, 'line_segments');
	assert.equal(spring.count, 420);
	assert.equal(spring.basePositions.length, 420 * 3);
	assert.equal(summer.kind, 'points');
	assert.equal(summer.count, 90);
	assert.equal(autumn.count, 110);
	assert.equal(winter.kind, 'points');
	assert.equal(winter.count, 560);
	assert.deepEqual(buildPrecipitationField(resolveSeasonProfile('winter')), winter);
	assert.equal(TWIN_MAX_SNOW_PARTICLES, 560);
	assert.equal(TWIN_MAX_RAIN_STREAKS, 420);
	assert.equal(TWIN_MAX_LEAF_PARTICLES, 110);
	assert.equal(TWIN_MAX_EVAPORATION_PARTICLES, 90);

	const area = { minX: -50, maxX: 50, minZ: -40, maxZ: 40, minY: -2, maxY: 30 };
	const out = new Float32Array(winter.count * 3);
	writePrecipitationPositions(winter, 0, area, out);
	for (let i = 0; i < winter.count; i += 1) {
		assert.ok(out[i * 3] >= area.minX && out[i * 3] <= area.maxX);
		assert.ok(out[i * 3 + 1] >= area.minY && out[i * 3 + 1] <= area.maxY);
		assert.ok(out[i * 3 + 2] >= area.minZ && out[i * 3 + 2] <= area.maxZ);
	}
	const moved = new Float32Array(winter.count * 3);
	writePrecipitationPositions(winter, 1.25, area, moved);
	assert.notDeepEqual(Array.from(moved.slice(0, 30)), Array.from(out.slice(0, 30)));
	const rainOut = new Float32Array(spring.count * 6);
	writePrecipitationPositions(spring, 0, area, rainOut);
	// Slanted rain streak: second endpoint differs in y and x, finite.
	assert.ok(Math.abs(rainOut[4] - rainOut[1]) > 0.5);
	assert.ok(Number.isFinite(rainOut[3]) && Number.isFinite(rainOut[5]));
	assert.throws(() => writePrecipitationPositions(spring, 0, area, rainOut.slice(0, 10)), /buffer/);
	assert.throws(
		() =>
			buildPrecipitationField({
				...resolveSeasonProfile('winter'),
				particles: { ...resolveSeasonProfile('winter').particles, count: 561 }
			}),
		/particle count/
	);
	assert.throws(
		() =>
			buildPrecipitationField({
				...resolveSeasonProfile('winter'),
				particles: { ...resolveSeasonProfile('winter').particles, kind: 'acid_rain' as never }
			}),
		/unknown weather particle kind/
	);
});

test('winter snowline mix, terrain recolor and shallow ice rim are bounded and pure', () => {
	const winter = resolveSeasonProfile('winter');
	assert.equal(computeSnowCoverMix(0, winter.snowline), 0);
	assert.equal(computeSnowCoverMix(59.9, winter.snowline), 0);
	assert.ok(Math.abs(computeSnowCoverMix(160, winter.snowline) - 0.46) < 1e-9);
	assert.equal(computeSnowCoverMix(260, winter.snowline), 0.92);
	assert.equal(computeSnowCoverMix(9999, winter.snowline), 0.92);
	assert.equal(computeSnowCoverMix(500, resolveSeasonProfile('spring').snowline), 0);
	assert.equal(computeSnowCoverMix(500, undefined), 0);
	assert.throws(() => computeSnowCoverMix(Number.NaN, winter.snowline), /finite/);

	const grids = syntheticGrids();
	const count = grids.width * grids.height;
	const base = new Float32Array(count * 4);
	for (let i = 0; i < count; i += 1) base.set([0.08, 0.18, 0.12, 1], i * 4);
	const springColors = writeSeasonTerrainColors(base, grids, resolveSeasonProfile('spring'));
	const autumnColors = writeSeasonTerrainColors(base, grids, resolveSeasonProfile('autumn'));
	const winterColors = writeSeasonTerrainColors(base, grids, resolveSeasonProfile('winter'));
	// Land cell at row 6 col 6 has 480m above water -> full snow mix in winter.
	const highLand = 6 * 7 + 6;
	assert.ok(winterColors[highLand * 4 + 1] > autumnColors[highLand * 4 + 1]);
	assert.notDeepEqual(Array.from(autumnColors.slice(0, 4)), Array.from(springColors.slice(0, 4)));
	// Water cells keep base colors in terrain buffer (ice rim is a separate mesh).
	const water = 3 * 7 + 3;
	assert.deepEqual(Array.from(winterColors.slice(water * 4, water * 4 + 4)), Array.from(base.slice(water * 4, water * 4 + 4)));
	assert.throws(() => writeSeasonTerrainColors(base, grids, winter, base), /alias/);

	const mask = buildIceRimMask(grids, 6, 2);
	let inside = 0;
	for (const v of mask) inside += v ? 1 : 0;
	// center depth2 dist2 + edge depth3 dist1; deep cells (>6m) excluded.
	assert.equal(inside, 2);
	assert.equal(mask[3 * 7 + 3], 1);
	assert.equal(mask[3 * 7 + 2], 1);
	assert.equal(mask[2 * 7 + 2], 0);
	const winterBuffers = buildIceRimBuffers(grids, layout, winter);
	assert.equal(winterBuffers.cellCount, 2);
	assert.equal(winterBuffers.positions.length, 2 * 4 * 3);
	assert.equal(winterBuffers.indices.length, 2 * 6);
	for (let i = 1; i < winterBuffers.positions.length; i += 3) {
		assert.ok(Math.abs(winterBuffers.positions[i] - TWIN_ICE_RIM_Y) < 1e-6);
	}
	assert.equal(buildIceRimBuffers(grids, layout, resolveSeasonProfile('spring')).cellCount, 0);
	assert.throws(() => buildIceRimMask(grids, -1, 2), /depthMaxM/);
	assert.throws(() => buildIceRimMask(grids, 6, 0), /shoreWidthCells/);
});

test('spring ripples and autumn V-flocks honor profile counts and 6-triangle wing geometry', () => {
	const spring = resolveSeasonProfile('spring');
	const specs = buildRippleSpecs(spring, 4);
	assert.equal(specs.length, 6);
	assert.ok(specs.every((spec) => spec.radius >= 4 && spec.opacity > 0));
	assert.equal(buildRippleSpecs(resolveSeasonProfile('summer'), 4).length, 0);
	const pulse = ripplePulse(1.2, 0.4);
	assert.ok(pulse.scale >= 0.9 && pulse.scale <= 1.1 && pulse.opacity >= 0.5 && pulse.opacity <= 1);
	assert.throws(() => buildRippleSpecs(spring, 0), /baseRadius/);

	assert.equal(buildFlockBirdSpecs(spring).length, 5);
	assert.equal(buildFlockBirdSpecs(resolveSeasonProfile('summer')).length, 4);
	const autumn = resolveSeasonProfile('autumn');
	const flockSpecs = buildFlockBirdSpecs(autumn);
	assert.equal(flockSpecs.length, 14);
	assert.equal(new Set(flockSpecs.map((spec) => spec.flockIndex)).size, 2);
	assert.equal(flockSpecs.filter((spec) => spec.offsetX === 0 && spec.offsetZ === 0).length, 2);
	assert.equal(buildFlockBirdSpecs(resolveSeasonProfile('winter')).length, 0);
	assert.throws(
		() =>
			buildFlockBirdSpecs({
				...autumn,
				birds: { ...autumn.birds, flock_count: 3, birds_per_flock: 7 }
			}),
		/exceeds/
	);

	const wing = buildTaperedWingGeometryBuffers(1);
	assert.equal(wing.triangleCount, 6);
	assert.equal(wing.vertexCount, 18);
	assert.equal(wing.positions.length, 18 * 3);
	assert.equal(TWIN_WING_TRIANGLE_COUNT, 6);
	let minX = Infinity;
	let maxX = -Infinity;
	for (let i = 0; i < wing.positions.length; i += 3) {
		minX = Math.min(minX, wing.positions[i]);
		maxX = Math.max(maxX, wing.positions[i]);
	}
	assert.ok(Math.abs(minX + 0.5) < 1e-6 && Math.abs(maxX - 0.5) < 1e-6);

	const area = { minX: -50, maxX: 50, minZ: -40, maxZ: 40, minY: -2, maxY: 30 };
	const transforms = new Float32Array(14 * TWIN_FLOCK_TRANSFORM_STRIDE);
	writeFlockBirdTransforms(autumn, area, 0, transforms);
	for (let i = 0; i < 14; i += 1) {
		const o = i * TWIN_FLOCK_TRANSFORM_STRIDE;
		assert.ok(transforms[o] >= area.minX && transforms[o] <= area.maxX);
		assert.ok(transforms[o + 1] >= area.minY && transforms[o + 1] <= area.maxY);
		assert.ok(transforms[o + 2] >= area.minZ && transforms[o + 2] <= area.maxZ);
		assert.ok(Math.abs(transforms[o + 3] - 2.6) < 0.4);
	}
	const flock0 = transforms[0];
	const flock1 = transforms[7 * TWIN_FLOCK_TRANSFORM_STRIDE];
	assert.notEqual(flock0, flock1);
	const staticAgain = new Float32Array(14 * TWIN_FLOCK_TRANSFORM_STRIDE);
	writeFlockBirdTransforms(autumn, area, 0, staticAgain);
	assert.deepEqual(Array.from(transforms), Array.from(staticAgain));
	const moved = new Float32Array(14 * TWIN_FLOCK_TRANSFORM_STRIDE);
	writeFlockBirdTransforms(autumn, area, 2, moved);
	assert.notDeepEqual(Array.from(transforms.slice(0, 6)), Array.from(moved.slice(0, 6)));
	assert.throws(
		() => writeFlockBirdTransforms(autumn, area, 0, new Float32Array(8)),
		/buffer/
	);

	const palette = seasonAmbientPalette(autumn);
	assert.equal(palette.flora, '#CE7E30');
	assert.equal(seasonAmbientPalette(resolveSeasonProfile('winter')).evap, '#F4F9FD');
	const centroid = waterCentroidWorld(syntheticGrids(), layout);
	assert.equal(centroid.cells, 9);
});
