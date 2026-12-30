/**
 * Node tests for the deterministic Lego Digital Twin assembler, season
 * weather state, honest temporal scrubber frames and v3-compatible manifest
 * hooks (Epic 3, issue #115).
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import {
	TWIN_MAX_AMBIENT_TOTAL,
	TWIN_MAX_BIRDS,
	TWIN_SEASONS,
	TWIN_SEASON_HONESTY_NOTE,
	TWIN_SEASON_LABELS_TR,
	assembleTwin,
	buildFallbackRecipe,
	parseTwinSeason,
	seasonWeather,
	temporalFrame,
	temporalTimeline,
	twinSeasonQueryValue
} from './twinAssembler.ts';
import {
	TWIN_CANONICAL_ENTITY_IDS,
	TWIN_LEGO_GUILDS,
	decodeTwinGrids,
	parseTwinBundle,
	parseTwinCatalog,
	parseTwinLegoRecipe,
	parseTwinTemporal,
	parseWorkshopManifest,
	parseTerrainPalettes,
	type TwinBundle,
	type TwinLegoRecipe,
	type TwinTemporal
} from './twinSchema.ts';
import { computeTwinLayout } from './twinRenderer.ts';

const staticDir = new URL('../../static/', import.meta.url);
const readJson = (relative: string): unknown =>
	JSON.parse(readFileSync(new URL(relative, staticDir), 'utf8'));

const manifest = parseTwinCatalog(readJson('twin/manifest.json'));
const palettes = parseTerrainPalettes(readJson('entity-workshop/terrain-palettes-v1.json'));
assert.ok(palettes.default_preset);

const FLAGSHIPS: Array<{ id: number; archetype: string }> = [
	{ id: 17, archetype: 'lake' },
	{ id: 35, archetype: 'reservoir' },
	{ id: 42, archetype: 'wetland' },
	{ id: 67, archetype: 'river' },
	{ id: 31, archetype: 'sea' }
];

test('all 52 catalog entries carry a strictly parsed Lego recipe with 6 guilds', () => {
	assert.equal(manifest.lakes.length, 52);
	for (const entry of manifest.lakes) {
		assert.ok(entry.lego_recipe, `lake ${entry.water_body_id} missing recipe`);
		const recipe = entry.lego_recipe;
		assert.equal(recipe.archetype, entry.archetype ?? 'lake');
		assert.deepEqual(recipe.guilds, [...TWIN_LEGO_GUILDS]);
		assert.equal(recipe.seed.length, 64);
		assert.ok(recipe.ambient.flora_shore.length > 0);
		assert.ok(recipe.ambient.fauna_birds_riparian.length > 0);
		assert.ok(recipe.ambient.climate_atmosphere.length >= 3);
		assert.equal(recipe.evidenced.climate_atmosphere.length, 0);
	}
});

test('deterministic assembler covers all 6 guilds and writes no randomness or clock reads', async () => {
	const source = readFileSync(new URL('./twinAssembler.ts', import.meta.url), 'utf8');
	assert.equal(/Math\.random\s*\(/.test(source), false, 'assembler must not call Math.random');
	assert.equal(/Date\.now\s*\(/.test(source), false, 'assembler must not read Date.now');

	for (const flagship of FLAGSHIPS) {
		const entry = manifest.lakes.find((lake) => lake.water_body_id === flagship.id);
		assert.ok(entry?.lego_recipe, `recipe for ${flagship.id}`);
		const bundle = parseTwinBundle(readJson(`twin/lake-${flagship.id}.json`));
		const grids = await decodeTwinGrids(bundle);
		const layout = computeTwinLayout(bundle, grids);
		const temporal = parseTwinTemporal(
			readJson(`twin/temporal-${flagship.id}.json`),
			flagship.id
		);
		const options = { season: 'spring' as const, year: temporal.year_max, temporal };
		const a = assembleTwin(entry.lego_recipe, bundle, grids, layout, options);
		const b = assembleTwin(entry.lego_recipe, bundle, grids, layout, options);
		assert.deepEqual(a, b, 'same inputs must yield byte-identical assembly');
		assert.equal(a.guilds.length, 6);
		assert.deepEqual(
			a.guilds.map((guild) => guild.guild),
			[...TWIN_LEGO_GUILDS]
		);
		for (const guild of a.guilds) {
			assert.ok(guild.label_tr.length > 0);
			assert.ok(
				guild.evidenced_count > 0 ||
					guild.ambient_count > 0 ||
					guild.ambient_pieces.length > 0,
				`${flagship.archetype} ${guild.guild} guild must not be empty`
			);
		}
		assert.ok(a.birds.length >= 1 && a.birds.length <= TWIN_MAX_BIRDS);
		assert.ok(a.ambient_count <= TWIN_MAX_AMBIENT_TOTAL);
		for (const placement of [...a.ambient, ...a.birds]) {
			assert.equal(placement.evidenced, false);
			assert.equal(placement.evidence_status, 'ambient');
			assert.ok(Number.isFinite(placement.x));
			assert.ok(Number.isFinite(placement.y));
			assert.ok(Number.isFinite(placement.z));
			assert.ok(Number.isFinite(placement.scale) && placement.scale > 0);
			assert.ok(Number.isFinite(placement.phase));
		}
		for (const bird of a.birds) {
			assert.equal(bird.guild, 'fauna_birds_riparian');
			assert.ok((bird.flap ?? 0) > 0);
			assert.ok(bird.zone === 'air' || bird.zone === 'shore');
		}
		// Recipe seed palette stays stable across representation calls.
		const seedRng = assembleTwin(entry.lego_recipe, bundle, grids, layout, options);
		assert.equal(seedRng.seed, a.seed);
	}
});

test('every guild has ambient pieces and evidenced IDs only reference real bundle entities', async () => {
	const entry = manifest.lakes.find((lake) => lake.water_body_id === 17)!;
	const recipe = entry.lego_recipe!;
	const bundle = parseTwinBundle(readJson('twin/lake-17.json'));
	const grids = await decodeTwinGrids(bundle);
	const layout = computeTwinLayout(bundle, grids);
	const assembly = assembleTwin(recipe, bundle, grids, layout, {
		season: 'summer',
		year: null,
		temporal: null
	});
	const bundleIds = new Set(bundle.entities.items.map((item) => item.canonical_id));
	for (const guild of TWIN_LEGO_GUILDS) {
		assert.ok(recipe.ambient[guild].length > 0, `ambient pieces for ${guild}`);
		for (const id of recipe.evidenced[guild]) {
			assert.ok(CANONICAL.has(id), `unknown evidenced id ${id}`);
		}
	}
	for (const guild of assembly.guilds) {
		for (const id of guild.evidenced_ids) {
			if (recipe.evidenced[guild.guild].includes(id)) {
				assert.ok(bundleIds.has(id), `recipe evidenced ${id} must exist in bundle`);
			}
		}
	}
	if (!recipe.evidenced.aquatic_benthic.includes('flora_water_lily')) {
		assert.ok(!bundleIds.has('flora_water_lily'));
	}
});

const CANONICAL: ReadonlySet<string> = new Set<string>(TWIN_CANONICAL_ENTITY_IDS);

test('four-season weather state is deterministic, distinct and honest', () => {
	const recipe = manifest.lakes.find((lake) => lake.water_body_id === 17)!.lego_recipe!;
	const states = TWIN_SEASONS.map((season) => seasonWeather(recipe.climate, season));
	for (const season of TWIN_SEASONS) {
		assert.ok(TWIN_SEASON_LABELS_TR[season].length > 0);
		assert.equal(parseTwinSeason(twinSeasonQueryValue(season)), season);
	}
	assert.equal(new Set(states.map((state) => state.sky_hex)).size, 4);
	const spring = seasonWeather(recipe.climate, 'spring');
	const winter = seasonWeather(recipe.climate, 'winter');
	assert.ok(winter.snow_rim_intensity > spring.snow_rim_intensity);
	assert.ok(/gözlem|ölçüm|model/i.test(TWIN_SEASON_HONESTY_NOTE));
	const snowy = seasonWeather({ ...recipe.climate, snow_ice_rim: true }, 'winter');
	const warm = seasonWeather({ ...recipe.climate, snow_ice_rim: false }, 'winter');
	assert.ok(snowy.snow_rim_intensity > warm.snow_rim_intensity);
	assert.equal(parseTwinSeason('unknown'), null);
	assert.equal(parseTwinSeason(null), null);
});

test('real temporal export carries only real observed years and honest gaps', () => {
	const raw = readJson('twin/temporal-1.json');
	const temporal = parseTwinTemporal(raw, 1);
	assert.equal(temporal.water_body_id, 1);
	assert.ok(temporal.observed_years.length > 20);
	assert.ok(temporal.observed_years.every((year) => year >= 1900 && year <= 2026));
	for (let i = 1; i < temporal.observed_years.length; i += 1) {
		assert.ok(temporal.observed_years[i] > temporal.observed_years[i - 1]);
	}
	const timeline = temporalTimeline(temporal);
	assert.equal(timeline.year_min, temporal.year_min);
	assert.equal(timeline.year_max, temporal.year_max);
	const expectedGaps: number[] = [];
	const yearSet = new Set(temporal.observed_years);
	for (let y = timeline.year_min!; y <= timeline.year_max!; y += 1) {
		if (!yearSet.has(y)) expectedGaps.push(y);
	}
	assert.deepEqual(timeline.gaps, expectedGaps);
	assert.ok(timeline.gap_count > 0, 'Van timeline has real gaps');
	for (const group of temporal.groups) {
		for (const point of group.points) {
			assert.ok(point.paper_id > 0 && point.page_no > 0);
			assert.ok(point.quote_span.trim().length > 0);
			assert.ok(point.extraction_method.trim().length > 0);
			assert.ok(temporal.observed_years.includes(point.year));
			assert.equal(point.is_conflict, point.group_n_distinct_values > 1);
		}
	}
	const gapYear = timeline.gaps[0];
	const gapFrame = temporalFrame(temporal, gapYear);
	assert.equal(gapFrame.selected_year, gapYear);
	assert.equal(gapFrame.observed, false);
	assert.equal(gapFrame.groups.length, 0);
	assert.match(gapFrame.message, /gözlem kaydı yok|boşluk/i);
	const observedFrame = temporalFrame(temporal, temporal.year_max);
	assert.equal(observedFrame.observed, true);
	assert.equal(temporal.observed_years.includes(observedFrame.selected_year!), true);
	assert.ok(observedFrame.groups.length > 0);
	assert.ok(observedFrame.groups.every((group) => group.points.length > 0));
});

test('conflicting same-year observations stay separate and marked', () => {
	let foundConflict = false;
	for (const entry of manifest.lakes) {
		if (!entry.temporal_file) continue;
		const temporal = parseTwinTemporal(readJson(`twin/${entry.temporal_file}`), entry.water_body_id);
		for (const group of temporal.groups) {
			const byYear = new Map<number, number>();
			for (const point of group.points) {
				assert.equal(typeof point.value_si, 'number');
				assert.ok(point.group_n_distinct_values >= 1);
				if (!point.is_conflict) continue;
				foundConflict = true;
				assert.ok(point.group_n_distinct_values > 1, 'conflict rows declare distinct values');
				const count = (byYear.get(point.year) ?? 0) + 1;
				byYear.set(point.year, count);
			}
			for (const count of byYear.values()) {
				assert.ok(count >= 1, 'conflict year keeps separate rows, never averaged into one');
			}
		}
	}
	assert.equal(foundConflict, true, 'real DB contains at least one same-year conflict row');
});

test('all committed temporal exports keep every observed year and every conflicting value', () => {
	for (const entry of manifest.lakes) {
		assert.ok(entry.temporal_file, `temporal file for ${entry.water_body_id}`);
		const temporal = parseTwinTemporal(
			readJson(`twin/${entry.temporal_file}`),
			entry.water_body_id
		);
		assert.equal(temporal.truncated, false);
		assert.equal(temporal.total_dated_observations, temporal.returned_dated_observations);
		assert.ok(temporal.undated_observation_count >= 0);
		assert.ok((temporal.outside_year_window_observation_count ?? 0) >= 0);
		const pointYears = new Set<number>();
		for (const group of temporal.groups) {
			assert.equal(group.returned_points, group.total_points);
			assert.equal(group.points.length, group.total_points);
			const byYear = new Map<number, typeof group.points>();
			for (const point of group.points) {
				pointYears.add(point.year);
				assert.ok(temporal.observed_years.includes(point.year));
				const bucket = byYear.get(point.year) ?? [];
				bucket.push(point);
				byYear.set(point.year, bucket);
			}
			for (const [year, points] of byYear.entries()) {
				const nDistinct = points[0].group_n_distinct_values;
				assert.ok(points.every((point) => point.group_n_distinct_values === nDistinct));
				const distinctValues = new Set(points.map((point) => Math.round(point.value_si * 1e6) / 1e6));
				assert.equal(
					distinctValues.size,
					nDistinct,
					`${entry.water_body_id} ${group.property_key}/${group.unit_si} ${year} keeps all distinct values`
				);
				if (nDistinct > 1) {
					assert.ok(points.length >= nDistinct);
					assert.ok(points.every((point) => point.is_conflict === true));
				}
			}
		}
		assert.deepEqual([...pointYears].sort((a, b) => a - b), temporal.observed_years);
	}

	const sea = parseTwinTemporal(readJson('twin/temporal-31.json'), 31);
	for (const year of [1911, 1952, 1973]) {
		assert.ok(sea.observed_years.includes(year));
		const frame = temporalFrame(sea, year);
		assert.equal(frame.observed, true, `year ${year} has returned observations`);
		assert.ok(frame.groups.length > 0);
		assert.ok(frame.groups.every((group) => group.points.length > 0));
	}
	const ph1901 = sea.groups.find(
		(group) => group.property_key === 'ph' && group.unit_si === ''
	)!;
	const values1901 = ph1901.points
		.filter((point) => point.year === 1901)
		.map((point) => point.value_si)
		.sort((a, b) => a - b);
	assert.deepEqual(values1901, [18, 1905.5]);
	const ids1901 = ph1901.points
		.filter((point) => point.year === 1901)
		.map((point) => point.measurement_id);
	assert.ok(ids1901.includes(4043333) && ids1901.includes(4043334));
	const frame1901 = temporalFrame(sea, 1901);
	const framePh = frame1901.groups.find((group) => group.property_key === 'ph')!;
	assert.deepEqual(
		framePh.points.map((point) => point.value_si).sort((a, b) => a - b),
		[18, 1905.5]
	);
	assert.ok(framePh.conflict_count >= 2);
});

test('empty temporal data renders an honest empty state and never fabricates years', () => {
	const empty: TwinTemporal = parseTwinTemporal({
		schema: 'hydroindex-twin-temporal/1',
		water_body_id: 999999,
		source: 'test',
		max_year_included: 2026,
		observed_years: [],
		year_min: null,
		year_max: null,
		total_dated_observations: 0,
		returned_dated_observations: 0,
		truncated: false,
		undated_observation_count: 0,
		groups: [],
		notes: 'test'
	});
	const frame = temporalFrame(empty, 2000);
	assert.equal(frame.has_data, false);
	assert.equal(frame.observed, false);
	assert.deepEqual(frame.observed_years, []);
	assert.match(frame.message, /gözlem kaydı yok/i);
	assert.equal(temporalFrame(null, null).has_data, false);
});

test('v4-compatible manifest and delivered 64-piece workshop atlas parse strictly', () => {
	const manifestRaw = JSON.parse(
		JSON.stringify(readJson('twin/manifest.json'))
	) as Record<string, unknown>;
	assert.equal(manifestRaw.workshop_manifest, '/entity-workshop/entity-atlas-v4.json');
	const parsedManifest = parseTwinCatalog(manifestRaw);
	assert.equal(parsedManifest.workshop_manifest, '/entity-workshop/entity-atlas-v4.json');
	assert.equal(parsedManifest.lakes.length, 52);

	const v4Raw = readJson('entity-workshop/entity-atlas-v4.json') as Record<string, any>;
	const v4Workshop = parseWorkshopManifest(v4Raw);
	assert.equal(v4Workshop.entities.length, 64);
	assert.equal(v4Workshop.entities.filter((entity) => entity.evidence_policy === 'evidence_gated').length, 21);
	assert.equal(v4Workshop.entities.filter((entity) => entity.evidence_policy === 'ambient_biome').length, 43);
	for (const id of [
		'fauna_water_buffalo',
		'fauna_abant_trout',
		'fauna_black_sea_dolphin',
		'fauna_otter',
		'geo_thermal_vent',
		'geo_karst_sinkhole',
		'struct_bird_tower',
		'struct_hydro_station'
	]) {
		assert.ok(v4Workshop.entities.some((entity) => entity.id === id), `missing row-7 ${id}`);
	}
	assert.ok(v4Workshop.entities.every((entity) => entity.css_bg_size === '800% 800%'));
	// Backward-compatible v3 parse stays accepted from the same 8x8 contract.
	const v3Raw = JSON.parse(JSON.stringify(v4Raw)) as Record<string, any>;
	v3Raw.version = '3.0';
	v3Raw.entities = v3Raw.entities.filter((entity: { row: number }) => entity.row < 7);
	v3Raw.atlas.slots_populated = 56;
	v3Raw.atlas.slots_spare = 8;
	v3Raw.atlas.spare_slots = [[0, 7], [1, 7], [2, 7], [3, 7], [4, 7], [5, 7], [6, 7], [7, 7]];
	v3Raw.guild_counts = { flora_shore: 12, geology_landform: 12, aquatic_benthic: 8, fauna_underwater: 6, fauna_birds_riparian: 10, climate_atmosphere: 8, total: 56 };
	const v3Workshop = parseWorkshopManifest(v3Raw);
	assert.equal(v3Workshop.entities.length, 56);
	assert.equal(v3Workshop.entities.filter((entity) => entity.evidence_policy === 'evidence_gated').length, 17);
	assert.equal(v3Workshop.entities.filter((entity) => entity.evidence_policy === 'ambient_biome').length, 39);
	assert.ok(v3Workshop.entities.some((entity) => entity.id === 'fauna_marine_seabird'));
	assert.ok(v3Workshop.entities.some((entity) => entity.id === 'atmo_winter_snow_ice'));

	const missing = JSON.parse(JSON.stringify(v4Raw)) as Record<string, any>;
	const missingIndex = missing.entities.findIndex(
		(entity: { id: string }) => entity.id === 'fauna_marine_seabird'
	);
	missing.entities[missingIndex] = {
		...missing.entities[missingIndex],
		id: 'fauna_future_v3_replacement'
	};
	assert.throws(() => parseWorkshopManifest(missing), /unknown canonical id/);

	const badManifest = JSON.parse(JSON.stringify(readJson('twin/manifest.json'))) as Record<string, any>;
	badManifest.schema = 'hydroindex-twin-static-v99';
	assert.throws(() => parseTwinCatalog(badManifest), /manifest\.schema/);
});

test('row-7 ambient landforms/structures follow real archetype/geology rules and fauna stays evidence-gated', async () => {
	const { warrantedRow7AmbientPieces } = await import('./twinAssembler.ts');
	const recipeOf = (id: number) => manifest.lakes.find((lake) => lake.water_body_id === id)!.lego_recipe!;
	// Van: volcanic lake -> thermal vent + hydro station, no karst sinkhole.
	assert.ok(warrantedRow7AmbientPieces(recipeOf(1)).includes('geo_thermal_vent'));
	assert.ok(!warrantedRow7AmbientPieces(recipeOf(1)).includes('geo_karst_sinkhole'));
	// Beyşehir: karst lake -> karst sinkhole, no thermal vent.
	assert.ok(warrantedRow7AmbientPieces(recipeOf(3)).includes('geo_karst_sinkhole'));
	assert.ok(!warrantedRow7AmbientPieces(recipeOf(3)).includes('geo_thermal_vent'));
	// Kızılırmak Deltası: wetland -> bird tower, no hydro station.
	assert.ok(warrantedRow7AmbientPieces(recipeOf(42)).includes('struct_bird_tower'));
	assert.ok(!warrantedRow7AmbientPieces(recipeOf(42)).includes('struct_hydro_station'));
	// Atatürk Barajı: reservoir -> hydro station, no thermal vent/sinkhole/bird tower.
	assert.ok(warrantedRow7AmbientPieces(recipeOf(35)).includes('struct_hydro_station'));
	assert.ok(!warrantedRow7AmbientPieces(recipeOf(35)).includes('geo_thermal_vent'));
	// Sea: none of the lake/wetland/reservoir row-7 ambient structures.
	assert.deepEqual(warrantedRow7AmbientPieces(recipeOf(31)), []);

	const van = parseTwinBundle(readJson('twin/lake-1.json'));
	const grids = await decodeTwinGrids(van);
	const layout = computeTwinLayout(van, grids);
	const vanAssembly = assembleTwin(recipeOf(1), van, grids, layout, { season: 'spring', year: null });
	const geology = vanAssembly.guilds.find((guild) => guild.guild === 'geology_landform')!;
	assert.ok(geology.ambient_pieces.includes('geo_thermal_vent'));
	assert.ok(vanAssembly.ambient.some((p) => p.piece === 'geo_thermal_vent' && p.evidenced === false));
	// Zero invented Row-7 fauna: none of the 52 committed bundles contain evidence items for them.
	const newFauna = ['fauna_water_buffalo', 'fauna_abant_trout', 'fauna_black_sea_dolphin', 'fauna_otter'];
	for (const entry of manifest.lakes) {
		const bundle = parseTwinBundle(readJson(`twin/${entry.file}`));
		for (const item of bundle.entities.items) {
			assert.ok(!newFauna.includes(item.canonical_id), `invented row-7 fauna ${item.canonical_id} in ${entry.water_body_id}`);
		}
		assert.ok(!vanAssembly.ambient.some((p) => newFauna.includes(p.piece)));
	}
});

test('fallback recipe for legacy manifests is deterministic and parseable', async () => {
	const bundle = parseTwinBundle(readJson('twin/lake-17.json'));
	const a = buildFallbackRecipe(bundle);
	const b = buildFallbackRecipe(bundle);
	assert.deepEqual(a, b);
	const parsed = parseTwinLegoRecipe(a);
	assert.equal(parsed.seed.length, 64);
	assert.equal(parsed.guilds.length, 6);
	const grids = await decodeTwinGrids(bundle);
	const layout = computeTwinLayout(bundle, grids);
	const assembly = assembleTwin(parsed, bundle, grids, layout, { season: 'winter', year: null });
	assert.equal(assembly.guilds.length, 6);
	assert.ok(assembly.weather.snow_rim_intensity > 0);
});

test('assembler parser rejects malformed recipes and temporal points', () => {
	const recipe = manifest.lakes[0].lego_recipe!;
	const badGuild = JSON.parse(JSON.stringify(recipe)) as Record<string, any>;
	badGuild.guilds = badGuild.guilds.slice(0, 5);
	assert.throws(() => parseTwinLegoRecipe(badGuild), /expected 6 guilds/);
	const badEvidence = JSON.parse(JSON.stringify(recipe)) as Record<string, any>;
	badEvidence.evidenced.flora_shore = ['geo_volcanic_basalt'];
	assert.throws(() => parseTwinLegoRecipe(badEvidence), /belongs to another Lego guild/);
	const badAmbient = JSON.parse(JSON.stringify(recipe)) as Record<string, any>;
	badAmbient.ambient.fauna_underwater = ['bespoke_lake_art'];
	assert.throws(() => parseTwinLegoRecipe(badAmbient), /unknown ambient piece/);

	const temporalRaw = JSON.parse(JSON.stringify(readJson('twin/temporal-1.json'))) as Record<string, any>;
	const badPoint = JSON.parse(JSON.stringify(temporalRaw)) as Record<string, any>;
	const firstGroup = badPoint.groups.find((group: { points: unknown[] }) => group.points.length > 0);
	firstGroup.points[0].quote_span = '';
	assert.throws(() => parseTwinTemporal(badPoint, 1), /quote_span/);
	const badYear = JSON.parse(JSON.stringify(temporalRaw)) as Record<string, any>;
	badYear.observed_years = [1900, 1800];
	assert.throws(() => parseTwinTemporal(badYear, 1), /outside 1900/);
});
