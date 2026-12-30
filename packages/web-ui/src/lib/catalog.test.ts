/**
 * Zero-dependency tests for the deterministic 7-slot catalog (G2-2, #55).
 *
 * Run with Node 24's native TypeScript test runner:
 *   node --test src/lib/catalog.test.ts
 */

import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import test from 'node:test';
import {
	BENTHIC_VARIANTS,
	CATALOG_SCHEMA,
	CATALOG_SCHEMA_VERSION,
	CATALOG_SLOT_ORDER,
	CatalogError,
	FAUNA_VARIANTS,
	HABITAT_MAX_ENTITIES,
	MAX_CATALOG_BYTES,
	NOMINAL_DISPLAY_MAX_DEPTH_M,
	PHOTIC_FLORA_VARIANTS,
	SCENE_ARCHETYPES,
	SHORELINE_VARIANTS,
	SKY_VARIANTS,
	SURFACE_VARIANTS,
	TINT_PALETTE,
	ZONE_ANCHORS,
	canonicalJson,
	canonicalizeEntities,
	canonicalSubsetJson,
	composeCatalog,
	decodeAfterKey,
	encodeKeyCursor,
	entityHash,
	entitySignatureSha256,
	paginateCanonicalEntities,
	placeFaunaEntities,
	seedHex,
	selectSlotVariant,
	sha256Hex,
	slotHash,
	validateCatalog,
	type CanonicalSubset,
	type Catalog,
	type CatalogEntity,
	type HabitatEntityInput,
	type HabitatResponse,
	type WaterBodyDetailResponse
// @ts-ignore -- Node 24's native TS runner resolves the explicit .ts extension.
} from './catalog.ts';

/* --------------------------------------------------------------------------
 * Verified example catalogs and server-shaped catalog instances
 * ------------------------------------------------------------------------ */

interface Gate1Example {
	id: number;
	subset: CanonicalSubset;
	seed: string;
	totalBeforeCap: number;
	layers: { L1: number; L2: number; L3: number };
	depth: {
		corroborated: boolean;
		evidence_count: number;
		axis_mode: 'scaled_corroborated' | 'flow_cross_section';
		metrical_axis: boolean;
		evidence: { paper_id: number; page_no: number; extraction_method: string };
	};
	merged: {
		key: string;
		kind: string;
		zone: string;
		visible_rows: number;
		evidence_count_sum: number;
		sparse: boolean;
		scene_effect?: string;
	}[];
	expected: {
		sky: string;
		surface: string;
		benthic: string;
		shoreline_entities: string[];
		flora_entities: string[];
		flora_empty: boolean;
		fauna_modifiers: string[];
		benthic_entities: string[];
		environment_entities: string[];
	};
}

const VAN: Gate1Example = {
	id: 1,
	subset: {
		schema_version: CATALOG_SCHEMA_VERSION,
		water_body: {
			id: 1,
			name_tr: 'Van Gölü',
			type: 'lake',
			basin: 'Van Gölü Havzası',
			lat: 38.6,
			lon: 42.9,
			area_km2: 3713.0
		},
		depth: {
			max_depth_m: 460.0,
			evidence: { paper_id: 110906, page_no: 2, extraction_method: 'pattern-v1' }
		},
		habitat: {
			scene_archetype: 'soda_lake',
			overflow_count: 39,
			visible_entity_count: 150,
			entity_signature_sha256: '7570d62253d53362e71e040886f6c5c0a3217e916932cc5e41e4eaaa802a4289'
		}
	},
	seed: '3337b1da06cbf4d52b24df17da85af1d1fcfe97d924b625b05feebdc3b839f19',
	totalBeforeCap: 189,
	layers: { L1: 94, L2: 56, L3: 0 },
	depth: {
		corroborated: true,
		evidence_count: 4,
		axis_mode: 'scaled_corroborated',
		metrical_axis: true,
		evidence: { paper_id: 110906, page_no: 2, extraction_method: 'pattern-v1' }
	},
	merged: [
		{ key: 'env:ph', kind: 'environment', zone: 'surface', visible_rows: 1, evidence_count_sum: 382, sparse: false },
		{ key: 'env:temperature', kind: 'environment', zone: 'surface', visible_rows: 1, evidence_count_sum: 180, sparse: false },
		{ key: 'env:dissolved_oxygen', kind: 'environment', zone: 'surface', visible_rows: 1, evidence_count_sum: 6, sparse: true },
		{ key: 'feature:island', kind: 'feature', zone: 'shore_air', visible_rows: 43, evidence_count_sum: 43, sparse: false },
		{ key: 'feature:microbialite', kind: 'feature', zone: 'benthic', visible_rows: 18, evidence_count_sum: 18, sparse: false },
		{ key: 'feature:reed_bed', kind: 'feature', zone: 'littoral', visible_rows: 12, evidence_count_sum: 12, sparse: false },
		{ key: 'feature:river_mouth', kind: 'feature', zone: 'littoral', visible_rows: 1, evidence_count_sum: 1, sparse: false },
		{ key: 'trait:endemic_fish', kind: 'trait', zone: 'surface', visible_rows: 27, evidence_count_sum: 27, sparse: false },
		{
			key: 'trait:microbialite_field',
			kind: 'trait',
			zone: 'surface',
			visible_rows: 26,
			evidence_count_sum: 26,
			sparse: false,
			scene_effect: 'benthic_microbialites'
		},
		{
			key: 'trait:no_winter_freeze',
			kind: 'trait',
			zone: 'surface',
			visible_rows: 1,
			evidence_count_sum: 1,
			sparse: false,
			scene_effect: 'ice_free_winter'
		},
		{
			key: 'trait:soda_lake',
			kind: 'trait',
			zone: 'surface',
			visible_rows: 19,
			evidence_count_sum: 19,
			sparse: false,
			scene_effect: 'alkaline_character'
		}
	],
	expected: {
		sky: 'soda_alkaline_glare',
		surface: 'gentle_wave_caustics',
		benthic: 'carbonate_mud_flat',
		shoreline_entities: ['feature:island', 'feature:river_mouth'],
		flora_entities: ['feature:reed_bed'],
		flora_empty: false,
		fauna_modifiers: ['trait:endemic_fish'],
		benthic_entities: ['feature:microbialite'],
		environment_entities: ['env:ph', 'env:temperature', 'env:dissolved_oxygen']
	}
};

const SULTAN: Gate1Example = {
	id: 40,
	subset: {
		schema_version: CATALOG_SCHEMA_VERSION,
		water_body: {
			id: 40,
			name_tr: 'Sultan Sazlığı',
			type: 'wetland',
			basin: 'Kızılırmak Havzası',
			lat: 38.3,
			lon: 35.3,
			area_km2: null
		},
		depth: {
			max_depth_m: 0.3,
			evidence: { paper_id: 498493, page_no: 1, extraction_method: 'pattern-v1' }
		},
		habitat: {
			scene_archetype: 'wetland',
			overflow_count: 0,
			visible_entity_count: 2,
			entity_signature_sha256: '061d2d892a51c08db1467ca02ef8d9d65ab1046a491e95d8fdbea02abdaf5c5b'
		}
	},
	seed: 'a57b4b57d4e69a3d957ddde502135daf44fef7880352180c65be005bc00952cf',
	totalBeforeCap: 2,
	layers: { L1: 2, L2: 0, L3: 0 },
	depth: {
		corroborated: false,
		evidence_count: 1,
		axis_mode: 'flow_cross_section',
		metrical_axis: false,
		evidence: { paper_id: 498493, page_no: 1, extraction_method: 'pattern-v1' }
	},
	merged: [
		{ key: 'env:ph', kind: 'environment', zone: 'surface', visible_rows: 1, evidence_count_sum: 6, sparse: true },
		{ key: 'env:temperature', kind: 'environment', zone: 'surface', visible_rows: 1, evidence_count_sum: 2, sparse: true }
	],
	expected: {
		sky: 'clear_basin_sky',
		surface: 'marsh_still_water',
		benthic: 'silt_clay_basin',
		shoreline_entities: [],
		flora_entities: [],
		flora_empty: true,
		fauna_modifiers: [],
		benthic_entities: [],
		environment_entities: ['env:ph', 'env:temperature']
	}
};

const EGIRDIR: Gate1Example = {
	id: 4,
	subset: {
		schema_version: CATALOG_SCHEMA_VERSION,
		water_body: {
			id: 4,
			name_tr: 'Eğirdir Gölü',
			type: 'lake',
			basin: 'Antalya Havzası',
			lat: 38.1,
			lon: 31.0,
			area_km2: 482.0
		},
		depth: {
			max_depth_m: 13.5,
			evidence: { paper_id: 213076, page_no: 3, extraction_method: 'pattern-v1' }
		},
		habitat: {
			scene_archetype: 'lake',
			overflow_count: 0,
			visible_entity_count: 11,
			entity_signature_sha256: '9c1a0ffff464fe37f7bc635749bc5555193a429be238e694048d7f6186da56c2'
		}
	},
	seed: '9a9e2e06b664f46a1db2a0700ace44051e25f8dd3f988c641920799abc5109c4',
	totalBeforeCap: 11,
	layers: { L1: 5, L2: 6, L3: 0 },
	depth: {
		corroborated: true,
		evidence_count: 2,
		axis_mode: 'scaled_corroborated',
		metrical_axis: true,
		evidence: { paper_id: 213076, page_no: 3, extraction_method: 'pattern-v1' }
	},
	merged: [
		{ key: 'env:temperature', kind: 'environment', zone: 'surface', visible_rows: 1, evidence_count_sum: 167, sparse: false },
		{ key: 'env:ph', kind: 'environment', zone: 'surface', visible_rows: 1, evidence_count_sum: 91, sparse: false },
		{
			key: 'env:conductivity_salinity',
			kind: 'environment',
			zone: 'surface',
			visible_rows: 1,
			evidence_count_sum: 33,
			sparse: false
		},
		{ key: 'env:dissolved_oxygen', kind: 'environment', zone: 'surface', visible_rows: 1, evidence_count_sum: 14, sparse: false },
		{ key: 'feature:island', kind: 'feature', zone: 'shore_air', visible_rows: 2, evidence_count_sum: 2, sparse: false },
		{ key: 'feature:reed_bed', kind: 'feature', zone: 'littoral', visible_rows: 4, evidence_count_sum: 4, sparse: false },
		{ key: 'trait:endemic_fish', kind: 'trait', zone: 'surface', visible_rows: 1, evidence_count_sum: 1, sparse: false }
	],
	expected: {
		sky: 'clear_basin_sky',
		surface: 'shallow_ripple',
		benthic: 'silt_clay_basin',
		shoreline_entities: ['feature:island'],
		flora_entities: ['feature:reed_bed'],
		flora_empty: false,
		fauna_modifiers: ['trait:endemic_fish'],
		benthic_entities: [],
		environment_entities: [
			'env:temperature',
			'env:ph',
			'env:conductivity_salinity',
			'env:dissolved_oxygen'
		]
	}
};

const EXAMPLES = [VAN, SULTAN, EGIRDIR];

function nodeSha256(text: string): string {
	return createHash('sha256').update(Buffer.from(text, 'utf8')).digest('hex');
}

function baseEntity(key: string, overrides: Partial<HabitatEntityInput> = {}): HabitatEntityInput {
	const [prefix] = key.split(':');
	const kind =
		prefix === 'env' ? 'environment' : prefix === 'taxon' ? 'taxon' : prefix === 'feature' ? 'feature' : 'trait';
	return {
		key,
		kind,
		zone: 'surface',
		name_tr: key,
		scientific_name: null,
		evidence_count: 1,
		sparse: false,
		scene_effect: null,
		...overrides
	};
}

function serverRow(
	example: Gate1Example,
	item: Gate1Example['merged'][number]
): HabitatEntityInput {
	return {
		key: item.key,
		kind: item.kind,
		zone: item.zone,
		name_tr: item.key,
		scientific_name: null,
		evidence_count: item.evidence_count_sum,
		evidence_count_sum: item.evidence_count_sum,
		visible_rows: item.visible_rows,
		sparse: item.sparse,
		scene_effect: item.scene_effect ?? null,
		taxon_group: null,
		evidence_link: `/api/v1/water-bodies/${example.id}/habitat/entities/${encodeURIComponent(item.key)}/evidence`
	};
}

function detailFor(example: Gate1Example, volatile = 'v1'): WaterBodyDetailResponse {
	return {
		water_body: { ...example.subset.water_body },
		max_depth_m: example.subset.depth.max_depth_m,
		max_depth_evidence: {
			...example.depth.evidence,
			measurement_id: 1,
			value_si: example.subset.depth.max_depth_m,
			unit_si: 'm',
			quote_span: 'quote',
			confidence: 0.9
		},
		max_depth_corroborated: example.depth.corroborated,
		max_depth_evidence_count: example.depth.evidence_count,
		depth_regime: example.depth.corroborated ? 'scaled_corroborated' : 'nominal_absent',
		data_snapshot_hash: 'snapshot-1',
		generated_at: `2026-01-01T00:00:00Z-${volatile}`,
		query_hash: `detail-query-${volatile}`
	};
}

function habitatFor(example: Gate1Example, volatile = 'v1'): HabitatResponse {
	return {
		water_body: { ...example.subset.water_body },
		scene_archetype: example.subset.habitat.scene_archetype,
		entities: example.merged.map((item) => serverRow(example, item)),
		layers: [
			{ layer: 'L1', entity_count: example.layers.L1, has_data: example.layers.L1 > 0 },
			{ layer: 'L2', entity_count: example.layers.L2, has_data: example.layers.L2 > 0 },
			{ layer: 'L3', entity_count: example.layers.L3, has_data: example.layers.L3 > 0 }
		],
		entity_count: example.subset.habitat.visible_entity_count,
		total_entity_count: example.totalBeforeCap,
		canonical_entity_count: example.merged.length,
		overflow_count: example.subset.habitat.overflow_count,
		generated_at: `2026-01-01T00:00:00Z-${volatile}`,
		query_hash: `habitat-query-${volatile}`
	};
}

function composeExample(example: Gate1Example, volatile = 'v1'): Catalog {
	return composeCatalog({
		detail: detailFor(example, volatile),
		habitat: habitatFor(example, volatile),
		canonical_subset: example.subset
	});
}

function serverShapedCatalog(example: Gate1Example): Record<string, unknown> {
	const archetype = example.subset.habitat.scene_archetype;
	const axisMode =
		archetype === 'river' || archetype === 'wetland'
			? 'flow_cross_section'
			: example.depth.metrical_axis
				? 'scaled_corroborated'
				: 'nominal_absent';
	const keys = new Set(example.merged.map((item) => item.key));
	const slots = {
		sky_atmosphere: {
			id: 'sky_atmosphere',
			index: 1,
			variant: selectSlotVariant(example.seed, 'sky_atmosphere', SKY_VARIANTS[archetype]),
			climate_data: 'absent',
			modifiers: keys.has('trait:no_winter_freeze') ? ['trait:no_winter_freeze'] : [],
			entities: [],
			empty: false,
			note_tr: 'note'
		},
		shoreline_landform: {
			id: 'shoreline_landform',
			index: 2,
			variant: archetype,
			entities: ['feature:island', 'feature:river_mouth'].filter((key) => keys.has(key)),
			modifiers: keys.has('trait:soda_lake') ? ['trait:soda_lake'] : [],
			empty: !keys.has('feature:island') && !keys.has('feature:river_mouth'),
			empty_state_tr: 'empty',
			note_tr: 'note'
		},
		water_surface_fx: {
			id: 'water_surface_fx',
			index: 3,
			variant: selectSlotVariant(example.seed, 'water_surface_fx', SURFACE_VARIANTS[archetype]),
			modifiers: [],
			entities: [],
			empty: false,
			note_tr: 'note'
		},
		photic_flora: {
			id: 'photic_flora',
			index: 4,
			variant: 'evidenced_reedbed_fringe',
			entities: keys.has('feature:reed_bed') ? ['feature:reed_bed'] : [],
			modifiers: [],
			empty: !keys.has('feature:reed_bed'),
			empty_state_tr: 'empty',
			note_tr: 'note'
		},
		fauna_entities: {
			id: 'fauna_entities',
			index: 5,
			variant: 'evidenced_only',
			entities: [],
			modifiers: keys.has('trait:endemic_fish') ? ['trait:endemic_fish'] : [],
			empty: true,
			empty_state_tr: 'empty',
			note_tr: 'note'
		},
		benthic_substrate: {
			id: 'benthic_substrate',
			index: 6,
			variant: selectSlotVariant(example.seed, 'benthic_substrate', BENTHIC_VARIANTS[archetype]),
			entities: keys.has('feature:microbialite') ? ['feature:microbialite'] : [],
			modifiers: keys.has('trait:microbialite_field') ? ['trait:microbialite_field'] : [],
			empty: !keys.has('feature:microbialite'),
			empty_state_tr: 'empty',
			note_tr: 'note'
		},
		depth_optics: {
			id: 'depth_optics',
			index: 7,
			default_variant: 'honest_layer_buoys',
			axis_mode: axisMode,
			metrical_axis: axisMode === 'scaled_corroborated',
			max_depth_m: example.subset.depth.max_depth_m,
			bands_m:
				axisMode === 'scaled_corroborated'
					? { K1: '0–x m', K2: 'x–y m', K3: 'y–z m' }
					: null,
			environment_entities: example.expected.environment_entities,
			modifiers: [],
			empty: false,
			note_tr: 'note'
		}
	};
	return {
		schema: CATALOG_SCHEMA,
		schema_version: CATALOG_SCHEMA_VERSION,
		seed_hex: example.seed,
		canonical_subset: example.subset,
		scene_archetype: archetype,
		depth_regime: example.depth.metrical_axis ? 'scaled_corroborated' : 'nominal_absent',
		slots,
		entities: example.merged.map((item) => serverRow(example, item)),
		total_entity_count: example.totalBeforeCap,
		canonical_entity_count: example.merged.length,
		returned_count: example.merged.length,
		truncated: false,
		overflow_count: example.subset.habitat.overflow_count,
		next_cursor: null,
		data_snapshot_hash: 'snapshot-1',
		query_hash: 'query-1',
		generated_at: '2026-01-01T00:00:00Z'
	};
}

function draftFixture(): Record<string, unknown> {
	return {
		schema: CATALOG_SCHEMA,
		schema_version: CATALOG_SCHEMA_VERSION,
		slots: [
			{ id: 'sky_atmosphere', index: 1, variants_by_archetype: SKY_VARIANTS },
			{ id: 'shoreline_landform', index: 2, variants_by_archetype: SHORELINE_VARIANTS },
			{ id: 'water_surface_fx', index: 3, variants_by_archetype: SURFACE_VARIANTS },
			{ id: 'photic_flora', index: 4, variants_by_archetype: PHOTIC_FLORA_VARIANTS },
			{ id: 'fauna_entities', index: 5, variants_by_archetype: FAUNA_VARIANTS },
			{ id: 'benthic_substrate', index: 6, variants_by_archetype: BENTHIC_VARIANTS },
			{ id: 'depth_optics', index: 7 }
		],
		examples: EXAMPLES.map((example) => {
			const archetype = example.subset.habitat.scene_archetype;
			const keys = new Set(example.merged.map((item) => item.key));
			const floraEmpty = !keys.has('feature:reed_bed');
			return {
				water_body_id: example.id,
				canonical_subset: example.subset,
				seed_hex: example.seed,
				slot_hash_prefixes: Object.fromEntries(
					CATALOG_SLOT_ORDER.map((id) => [id, slotHash(example.seed, id).slice(0, 16)])
				),
				slots: {
					sky_atmosphere: {
						variant: selectSlotVariant(example.seed, 'sky_atmosphere', SKY_VARIANTS[archetype]),
						climate_data: 'absent'
					},
					shoreline_landform: { variant: archetype },
					water_surface_fx: {
						variant: selectSlotVariant(example.seed, 'water_surface_fx', SURFACE_VARIANTS[archetype])
					},
					photic_flora: {
						variant: 'evidenced_reedbed_fringe',
						empty: floraEmpty,
						...(floraEmpty ? { empty_state_tr: 'flora yok' } : {})
					},
					fauna_entities: {
						variant: 'evidenced_only',
						empty: true,
						empty_state_tr: 'takson yok'
					},
					benthic_substrate: {
						variant: selectSlotVariant(example.seed, 'benthic_substrate', BENTHIC_VARIANTS[archetype])
					},
					depth_optics: {
						default_variant: 'honest_layer_buoys',
						axis_mode:
							archetype === 'wetland' || archetype === 'river'
								? 'flow_cross_section'
								: example.depth.metrical_axis
									? 'scaled_corroborated'
									: 'nominal_absent',
						metrical_axis:
							archetype !== 'wetland' && archetype !== 'river' && example.depth.metrical_axis,
						bands_m:
							archetype === 'wetland' || archetype === 'river'
								? null
								: example.depth.metrical_axis
									? { K1: 'a', K2: 'b', K3: 'c' }
									: null
					}
				}
			};
		})
	};
}

/* --------------------------------------------------------------------------
 * Hash, canonical JSON and purity
 * ------------------------------------------------------------------------ */

test('pure-JS SHA-256 matches Node crypto on ASCII, empty and Turkish UTF-8 input', () => {
	const samples = [
		'',
		'abc',
		'{"a":1,"b":"ğüşıöç"}',
		'seed|slot|sky_atmosphere',
		'a'.repeat(1000)
	];
	for (const sample of samples) {
		assert.equal(sha256Hex(sample), nodeSha256(sample));
	}
	assert.equal(
		sha256Hex('a'.repeat(64)),
		'ffe054fe7ae0cb6dc65c3af9b61d5209f439851db43d0ba5997337df154668eb'
	);
});

test('canonical JSON sorts keys, keeps compact separators and UTF-8 literal characters', () => {
	const text = canonicalJson({ z: 1, a: { y: 'ğüş', b: true }, list: [3, null] });
	assert.equal(text, '{"a":{"b":true,"y":"ğüş"},"list":[3,null],"z":1}');
	assert.match(canonicalSubsetJson(VAN.subset), /"area_km2":3713\.0/);
	assert.match(canonicalSubsetJson(VAN.subset), /"max_depth_m":460\.0/);
	assert.match(canonicalSubsetJson(EGIRDIR.subset), /"area_km2":482\.0/);
});

test('catalog.ts contains no runtime randomness, clock reads or imports', () => {
	const source = readFileSync(new URL('./catalog.ts', import.meta.url), 'utf8');
	for (const forbidden of ['Math.random', 'Date.now', 'new Date', 'performance.now']) {
		assert.equal(source.includes(forbidden), false, `catalog.ts must not contain ${forbidden}`);
	}
	assert.equal(/^\s*import\s/m.test(source), false, 'catalog.ts must stay self-contained/browser-safe');
});

/* --------------------------------------------------------------------------
 * Seed, entity signature and determinism
 * ------------------------------------------------------------------------ */

test('verified Gate 1 example seeds and slot hashes match exactly', () => {
	const expectedSeeds: Record<number, string> = {
		1: '3337b1da06cbf4d52b24df17da85af1d1fcfe97d924b625b05feebdc3b839f19',
		40: 'a57b4b57d4e69a3d957ddde502135daf44fef7880352180c65be005bc00952cf',
		4: '9a9e2e06b664f46a1db2a0700ace44051e25f8dd3f988c641920799abc5109c4'
	};
	for (const example of EXAMPLES) {
		const seed = seedHex(example.subset);
		assert.equal(seed, expectedSeeds[example.id]);
		assert.equal(seed, nodeSha256(canonicalSubsetJson(example.subset)));
		assert.equal(slotHash(seed, 'depth_optics'), nodeSha256(`${seed}|slot|depth_optics`));
	}
	const vanSlotPrefixes: Record<string, string> = {
		sky_atmosphere: 'e7783c6a9a12d83e',
		shoreline_landform: 'bc254526670acf72',
		water_surface_fx: '809493ad05f0381d',
		photic_flora: '49dd2f20d68711e2',
		fauna_entities: '93f7f58ab166bf49',
		benthic_substrate: '690e70f23fbe2d5b',
		depth_optics: '6e64932581ba5922'
	};
	for (const id of CATALOG_SLOT_ORDER) {
		assert.equal(slotHash(VAN.seed, id).slice(0, 16), vanSlotPrefixes[id]);
	}
});

test('composition is deterministic and ignores volatile generated_at/query_hash', () => {
	const first = composeExample(VAN, 'one');
	const second = composeExample(VAN, 'two');
	assert.deepEqual(first, second);
	assert.equal(first.seed_hex, VAN.seed);
	assert.equal(JSON.stringify(first), JSON.stringify(second));
	assert.equal('generated_at' in first, false);
	assert.equal('query_hash' in first, false);
	assert.equal((first.slots.water_surface_fx as { phase: number }).phase, (second.slots.water_surface_fx as { phase: number }).phase);
});

test('entity signature uses the visible raw window in API order with zone fallback', () => {
	const visible: HabitatEntityInput[] = [
		baseEntity('feature:island', { zone: 'shore_air', evidence_count: 2 }),
		baseEntity('taxon:gbif:1', { zone: null, evidence_count: 1, sparse: true }),
		baseEntity('feature:island', { zone: 'shore_air', evidence_count: 2 })
	];
	const canonical = canonicalJson(
		visible.map((row) => ({
			key: row.key,
			kind: row.kind,
			zone: row.zone || 'unproven',
			name_tr: row.name_tr ?? null,
			scientific_name: row.scientific_name ?? null,
			evidence_count: Number(row.evidence_count ?? 0),
			sparse: Boolean(row.sparse ?? false),
			scene_effect: row.scene_effect ?? null
		}))
	);
	const signature = entitySignatureSha256(visible);
	assert.equal(signature, nodeSha256(canonical));
	assert.match(canonical, /"zone":"unproven"/);
	// Signature window keeps duplicate rows and order; it is not the deduped list.
	assert.notEqual(signature, entitySignatureSha256([visible[1], visible[0]]));
});

test('G2-1 /habitat zones reconstruct the raw visible window and exact seed', () => {
	const raw: HabitatEntityInput[] = [
		baseEntity('env:ph', { zone: 'surface', evidence_count: 5, sparse: true }),
		baseEntity('feature:island', { zone: 'shore_air', evidence_count: 1 }),
		baseEntity('feature:island', { zone: 'shore_air', evidence_count: 1 }),
		baseEntity('trait:soda_lake', { zone: 'surface', evidence_count: 1, scene_effect: 'alkaline_character' })
	];
	const canonicalEntities = canonicalizeEntities(raw, 99);
	const detail: WaterBodyDetailResponse = {
		water_body: {
			id: 99,
			name_tr: 'Test Gölü',
			type: 'lake',
			basin: null,
			lat: 38.0,
			lon: 30.0,
			area_km2: null
		},
		max_depth_m: null,
		max_depth_evidence: null,
		max_depth_corroborated: false,
		max_depth_evidence_count: 0,
		depth_regime: 'nominal_absent'
	};
	// G2-1 response: `entities` is canonical, `zones` still holds the raw decorated rows.
	const habitat = {
		scene_archetype: 'soda_lake',
		entities: canonicalEntities as unknown as HabitatEntityInput[],
		zones: {
			surface: [raw[0], raw[3]],
			shore_air: [raw[1], raw[2]]
		},
		entity_count: raw.length,
		total_entity_count: raw.length,
		canonical_entity_count: canonicalEntities.length,
		overflow_count: 0,
		layers: [{ layer: 'L1', entity_count: 3 }, { layer: 'L2', entity_count: 2 }]
	} satisfies HabitatResponse;
	const catalog = composeCatalog({ detail, habitat });
	const expectedSubset: CanonicalSubset = {
		schema_version: CATALOG_SCHEMA_VERSION,
		water_body: {
			id: 99,
			name_tr: 'Test Gölü',
			type: 'lake',
			basin: null,
			lat: 38.0,
			lon: 30.0,
			area_km2: null
		},
		depth: { max_depth_m: null, evidence: null },
		habitat: {
			scene_archetype: 'soda_lake',
			overflow_count: 0,
			visible_entity_count: 4,
			entity_signature_sha256: entitySignatureSha256(raw)
		}
	};
	assert.equal(catalog.seed_hex, seedHex(expectedSubset));
	assert.equal(catalog.canonical_subset.habitat.entity_signature_sha256, entitySignatureSha256(raw));
	assert.equal(catalog.entities.length, 3);
	assert.equal(validateCatalog(catalog).valid, true);

	// Canonical-only habitat without zones or canonical_subset is rejected, never silently mis-seeded.
	const { zones: _zones, ...withoutZones } = habitat;
	assert.throws(
		() => composeCatalog({ detail, habitat: withoutZones }),
		(error: unknown) => error instanceof CatalogError && error.code === 'missing_raw_entities'
	);
});

test('seed mismatches and archetype mismatches are rejected', () => {
	assert.throws(
		() => composeCatalog({ ...serverShapedCatalog(VAN), seed_hex: '0'.repeat(64) }),
		(error: unknown) => error instanceof CatalogError && error.code === 'seed_mismatch'
	);
	assert.throws(
		() => composeCatalog({ ...serverShapedCatalog(VAN), scene_archetype: 'lake' }),
		(error: unknown) => error instanceof CatalogError && error.code === 'archetype_mismatch'
	);
	assert.throws(
		() =>
			composeCatalog({
				detail: detailFor(VAN),
				habitat: { ...habitatFor(VAN), scene_archetype: 'pond' }
			}),
		(error: unknown) => error instanceof CatalogError && error.code === 'invalid_archetype'
	);
});

/* --------------------------------------------------------------------------
 * 7 slots, archetype variants and empty states
 * ------------------------------------------------------------------------ */

test('catalog emits the seven slots in canonical order with matching indices', () => {
	const catalog = composeExample(VAN);
	assert.deepEqual(Object.keys(catalog.slots), [...CATALOG_SLOT_ORDER]);
	assert.deepEqual(
		CATALOG_SLOT_ORDER.map((id) => catalog.slots[id].index),
		[1, 2, 3, 4, 5, 6, 7]
	);
	assert.deepEqual(CATALOG_SLOT_ORDER, [
		'sky_atmosphere',
		'shoreline_landform',
		'water_surface_fx',
		'photic_flora',
		'fauna_entities',
		'benthic_substrate',
		'depth_optics'
	]);
	assert.equal(catalog.schema, CATALOG_SCHEMA);
	assert.equal(catalog.schema_version, CATALOG_SCHEMA_VERSION);
});

test('all six archetypes select only authored variants and stay deterministic', () => {
	for (const archetype of SCENE_ARCHETYPES) {
		const detail: WaterBodyDetailResponse = {
			water_body: {
				id: 500,
				name_tr: `${archetype} test`,
				type: archetype === 'soda_lake' ? 'lake' : archetype,
				basin: null,
				lat: 39.0,
				lon: 35.0,
				area_km2: null
			},
			max_depth_m: null,
			max_depth_evidence: null,
			max_depth_corroborated: false,
			max_depth_evidence_count: 0,
			depth_regime: 'nominal_absent'
		};
		const habitat: HabitatResponse = {
			scene_archetype: archetype,
			entities: [],
			entity_count: 0,
			overflow_count: 0
		};
		const catalog = composeCatalog(detail, habitat);
		const { slots } = catalog;
		assert.ok(SKY_VARIANTS[archetype].includes(slots.sky_atmosphere.variant));
		assert.equal(slots.shoreline_landform.variant, archetype);
		assert.equal(SHORELINE_VARIANTS[archetype][0], archetype);
		assert.ok(SURFACE_VARIANTS[archetype].includes(slots.water_surface_fx.variant));
		if (archetype === 'river') {
			assert.deepEqual([...SURFACE_VARIANTS.river], ['unidirectional_flow_ribbons']);
		}
		assert.ok(BENTHIC_VARIANTS[archetype].includes(slots.benthic_substrate.variant));
		assert.equal(slots.photic_flora.empty, true);
		assert.equal(slots.fauna_entities.empty, true);
		assert.equal(slots.benthic_substrate.empty, true);
		assert.ok(slots.photic_flora.empty_state_tr && slots.photic_flora.empty_state_tr.length > 0);
		assert.ok(slots.fauna_entities.empty_state_tr && slots.fauna_entities.empty_state_tr.length > 0);
		assert.ok(slots.benthic_substrate.empty_state_tr && slots.benthic_substrate.empty_state_tr.length > 0);
		assert.equal(slots.sky_atmosphere.climate_data, 'absent');
		assert.equal(slots.benthic_substrate.schematic_note_tr, 'şematik zemin — jeolojik/batimetrik ölçüm değildir');
		if (archetype === 'river' || archetype === 'wetland') {
			assert.equal(slots.depth_optics.axis_mode, 'flow_cross_section');
			assert.equal(slots.depth_optics.metrical_axis, false);
			assert.equal(slots.depth_optics.bands_m, null);
			assert.ok(slots.depth_optics.bands_percent);
		} else {
			assert.equal(slots.depth_optics.axis_mode, 'nominal_absent');
			assert.equal(slots.depth_optics.metrical_axis, false);
			assert.match(slots.depth_optics.bands_m?.K1 ?? '', /kanıtlanmış derinlik yok/);
			assert.match(slots.depth_optics.bands_m?.K1 ?? '', new RegExp(`${NOMINAL_DISPLAY_MAX_DEPTH_M}`));
		}
		assert.deepEqual(composeCatalog(detail, habitat), catalog);
		assert.deepEqual(validateCatalog(catalog), { valid: true, errors: [] });
	}
});

/* --------------------------------------------------------------------------
 * Verified Gate 1 examples: Van, Sultan Sazlığı, Eğirdir
 * ------------------------------------------------------------------------ */

test('Van Gölü (1): 150/39 overflow, layers 94/56/0, 460 m corroborated, 11 deduped entities', () => {
	const catalog = composeExample(VAN);
	assert.equal(catalog.seed_hex, VAN.seed);
	assert.equal(catalog.scene_archetype, 'soda_lake');
	assert.equal(catalog.canonical_subset.habitat.visible_entity_count, 150);
	assert.equal(catalog.canonical_subset.habitat.overflow_count, 39);
	assert.equal(catalog.canonical_entity_count, 11);
	assert.equal(catalog.total_entity_count, 189);
	assert.equal(catalog.overflow_count, 39);
	assert.deepEqual(
		catalog.layers?.map((layer) => [layer.layer, layer.entity_count]),
		[
			['L1', 94],
			['L2', 56],
			['L3', 0]
		]
	);
	const { slots } = catalog;
	assert.equal(slots.sky_atmosphere.variant, 'soda_alkaline_glare');
	assert.deepEqual(slots.sky_atmosphere.modifiers, ['trait:no_winter_freeze']);
	assert.equal(slots.sky_atmosphere.climate_data, 'absent');
	assert.equal(slots.shoreline_landform.variant, 'soda_lake');
	assert.deepEqual(slots.shoreline_landform.entities, ['feature:island', 'feature:river_mouth']);
	assert.deepEqual(slots.shoreline_landform.modifiers, ['trait:soda_lake']);
	assert.equal(slots.water_surface_fx.variant, 'gentle_wave_caustics');
	assert.deepEqual(slots.photic_flora.entities, ['feature:reed_bed']);
	assert.equal(slots.photic_flora.empty, false);
	assert.deepEqual(slots.fauna_entities.entities, []);
	assert.equal(slots.fauna_entities.empty, true);
	assert.deepEqual(slots.fauna_entities.modifiers, ['trait:endemic_fish']);
	assert.equal(slots.benthic_substrate.variant, 'carbonate_mud_flat');
	assert.deepEqual(slots.benthic_substrate.entities, ['feature:microbialite']);
	assert.deepEqual(slots.benthic_substrate.modifiers, ['trait:microbialite_field']);
	assert.deepEqual(slots.depth_optics.environment_entities, [
		'env:ph',
		'env:temperature',
		'env:dissolved_oxygen'
	]);
	assert.equal(slots.depth_optics.axis_mode, 'scaled_corroborated');
	assert.equal(slots.depth_optics.metrical_axis, true);
	assert.equal(slots.depth_optics.corroborated, true);
	assert.equal(slots.depth_optics.evidence_count_for_chosen, 4);
	assert.equal(slots.depth_optics.max_depth_m, 460.0);
	assert.deepEqual(slots.depth_optics.bands_m, {
		K1: '0–115 m (0.25×460; gösterim ekseni)',
		K2: '115–299 m (0.25–0.65×460; gösterim ekseni)',
		K3: '299–460 m (0.65–1.0×460; gösterim ekseni)'
	});
	const ph = catalog.entities.find((entity) => entity.key === 'env:ph');
	assert.equal(ph?.evidence_count_sum, 382);
	const oxygen = catalog.entities.find((entity) => entity.key === 'env:dissolved_oxygen');
	assert.equal(oxygen?.sparse, true);
	assert.equal(oxygen?.evidence_count, 6);
	const island = catalog.entities.find((entity) => entity.key === 'feature:island');
	assert.equal(island?.visible_rows, 43);
	assert.equal(island?.evidence_count_sum, 43);
	assert.match(island?.evidence_link ?? '', /\/feature%3Aisland\/evidence$/);
	assert.equal(validateCatalog(catalog).valid, true);
});

test('Sultan Sazlığı (40): wetland flow cross-section, 0.3 m single-row fallback is not metric', () => {
	const catalog = composeExample(SULTAN);
	assert.equal(catalog.seed_hex, SULTAN.seed);
	assert.equal(catalog.scene_archetype, 'wetland');
	assert.equal(catalog.canonical_subset.habitat.visible_entity_count, 2);
	assert.equal(catalog.canonical_subset.habitat.overflow_count, 0);
	assert.equal(catalog.canonical_entity_count, 2);
	assert.deepEqual(
		catalog.layers?.map((layer) => [layer.layer, layer.entity_count]),
		[
			['L1', 2],
			['L2', 0],
			['L3', 0]
		]
	);
	const { slots } = catalog;
	assert.equal(slots.sky_atmosphere.variant, 'clear_basin_sky');
	assert.equal(slots.shoreline_landform.variant, 'wetland');
	assert.deepEqual(slots.shoreline_landform.entities, []);
	assert.equal(slots.water_surface_fx.variant, 'marsh_still_water');
	assert.equal(slots.photic_flora.empty, true);
	assert.deepEqual(slots.photic_flora.entities, []);
	assert.equal(slots.fauna_entities.empty, true);
	assert.deepEqual(slots.fauna_entities.modifiers, []);
	assert.equal(slots.benthic_substrate.variant, 'silt_clay_basin');
	assert.equal(slots.benthic_substrate.empty, true);
	assert.deepEqual(slots.depth_optics.environment_entities, ['env:ph', 'env:temperature']);
	assert.equal(slots.depth_optics.axis_mode, 'flow_cross_section');
	assert.equal(slots.depth_optics.metrical_axis, false);
	assert.equal(slots.depth_optics.corroborated, false);
	assert.equal(slots.depth_optics.evidence_count_for_chosen, 1);
	assert.equal(slots.depth_optics.max_depth_m, 0.3);
	assert.equal(slots.depth_optics.bands_m, null);
	assert.deepEqual(slots.depth_optics.bands_percent, {
		K1: '%0–25',
		K2: '%25–65',
		K3: '%65–100'
	});
	assert.equal(catalog.depth_regime, 'flow_cross_section');
	assert.equal(validateCatalog(catalog).valid, true);
});

test('Eğirdir Gölü (4): lake, 13.5 m corroborated, 11 raw / 7 deduped entities', () => {
	const catalog = composeExample(EGIRDIR);
	assert.equal(catalog.seed_hex, EGIRDIR.seed);
	assert.equal(catalog.scene_archetype, 'lake');
	assert.equal(catalog.canonical_subset.habitat.visible_entity_count, 11);
	assert.equal(catalog.canonical_entity_count, 7);
	assert.equal(catalog.total_entity_count, 11);
	assert.equal(catalog.overflow_count, 0);
	assert.deepEqual(
		catalog.layers?.map((layer) => [layer.layer, layer.entity_count]),
		[
			['L1', 5],
			['L2', 6],
			['L3', 0]
		]
	);
	const { slots } = catalog;
	assert.equal(slots.sky_atmosphere.variant, 'clear_basin_sky');
	assert.equal(slots.shoreline_landform.variant, 'lake');
	assert.deepEqual(slots.shoreline_landform.entities, ['feature:island']);
	assert.equal(slots.water_surface_fx.variant, 'shallow_ripple');
	assert.deepEqual(slots.photic_flora.entities, ['feature:reed_bed']);
	assert.equal(slots.photic_flora.empty, false);
	assert.equal(slots.fauna_entities.empty, true);
	assert.deepEqual(slots.fauna_entities.modifiers, ['trait:endemic_fish']);
	assert.equal(slots.benthic_substrate.variant, 'silt_clay_basin');
	assert.equal(slots.benthic_substrate.empty, true);
	assert.equal(slots.depth_optics.axis_mode, 'scaled_corroborated');
	assert.equal(slots.depth_optics.metrical_axis, true);
	assert.equal(slots.depth_optics.max_depth_m, 13.5);
	assert.equal(slots.depth_optics.evidence_count_for_chosen, 2);
	assert.deepEqual(slots.depth_optics.bands_m, {
		K1: '0–3,4 m (0.25×13,5; gösterim ekseni)',
		K2: '3,4–8,8 m (0.25–0.65×13,5; gösterim ekseni)',
		K3: '8,8–13,5 m (0.65–1.0×13,5; gösterim ekseni)'
	});
	assert.equal(validateCatalog(catalog).valid, true);
});

test('single-row 0.3 m fallback on a lake stays nominal_absent, not metric', () => {
	const detail: WaterBodyDetailResponse = {
		water_body: {
			id: 700,
			name_tr: 'Tek Satır Gölü',
			type: 'lake',
			basin: null,
			lat: 38.0,
			lon: 30.0,
			area_km2: null
		},
		max_depth_m: 0.3,
		max_depth_evidence: { paper_id: 1, page_no: 1, extraction_method: 'pattern-v1' },
		max_depth_corroborated: false,
		max_depth_evidence_count: 1,
		depth_regime: 'nominal_absent'
	};
	const habitat: HabitatResponse = {
		scene_archetype: 'lake',
		entities: [],
		entity_count: 0,
		overflow_count: 0
	};
	const catalog = composeCatalog(detail, habitat);
	assert.equal(catalog.slots.depth_optics.axis_mode, 'nominal_absent');
	assert.equal(catalog.slots.depth_optics.corroborated, false);
	assert.equal(catalog.slots.depth_optics.metrical_axis, false);
	assert.equal(catalog.slots.depth_optics.max_depth_m, 0.3);
	assert.match(catalog.slots.depth_optics.bands_m?.K1 ?? '', /^0–2,5 m /);
	assert.match(catalog.slots.depth_optics.bands_m?.K1 ?? '', /kanıtlanmış derinlik yok/);
	assert.equal(catalog.slots.depth_optics.bands_m?.K3.includes('10 m'), true);
	assert.equal(validateCatalog(catalog).valid, true);
	// A canonical_subset alone must not invent corroboration and become metric.
	const subsetOnly = composeCatalog(VAN.subset);
	assert.equal(subsetOnly.slots.depth_optics.axis_mode, 'nominal_absent');
	assert.equal(subsetOnly.slots.depth_optics.metrical_axis, false);
});

/* --------------------------------------------------------------------------
 * Entity dedupe, anchors and fallback placement
 * ------------------------------------------------------------------------ */

test('duplicate entity keys merge into one node with summed evidence and all-sparse rule', () => {
	const rows: HabitatEntityInput[] = [
		baseEntity('env:dissolved_oxygen', { zone: 'surface', evidence_count: 6, sparse: true }),
		baseEntity('env:ph', { zone: 'surface', evidence_count: 20, sparse: false }),
		baseEntity('env:ph', { zone: 'surface', evidence_count: 5, sparse: true }),
		baseEntity('feature:island', { zone: 'shore_air', evidence_count: 1, sparse: false }),
		baseEntity('feature:island', { zone: 'littoral', evidence_count: 1, sparse: false, scene_effect: 'late_effect' }),
		{
			...baseEntity('trait:soda_lake', { zone: 'surface', evidence_count: 4, sparse: true }),
			scene_effect: null
		},
		{
			...baseEntity('trait:soda_lake', { zone: 'surface', evidence_count: 3, sparse: true }),
			scene_effect: 'alkaline_character'
		}
	];
	const canonical = canonicalizeEntities(rows, 1);
	assert.deepEqual(
		canonical.map((entity) => entity.key),
		['env:ph', 'trait:soda_lake', 'env:dissolved_oxygen', 'feature:island']
	);
	const ph = canonical.find((entity) => entity.key === 'env:ph')!;
	assert.equal(ph.visible_rows, 2);
	assert.equal(ph.evidence_count_sum, 25);
	assert.equal(ph.evidence_count, 25);
	assert.equal(ph.sparse, false, 'sparse is true only if every contributing row is sparse');
	const oxygen = canonical.find((entity) => entity.key === 'env:dissolved_oxygen')!;
	assert.equal(oxygen.sparse, true);
	const island = canonical.find((entity) => entity.key === 'feature:island')!;
	assert.equal(island.zone, 'shore_air', 'first seen zone wins');
	assert.equal(island.scene_effect, 'late_effect');
	assert.equal(island.evidence_link, '/api/v1/water-bodies/1/habitat/entities/feature%3Aisland/evidence');
	const trait = canonical.find((entity) => entity.key === 'trait:soda_lake')!;
	assert.equal(trait.visible_rows, 2);
	assert.equal(trait.evidence_count_sum, 7);
	assert.equal(trait.sparse, true);
	assert.equal(trait.scene_effect, 'alkaline_character');
	// Zero-evidence nodes never receive an evidence link.
	const [zero] = canonicalizeEntities([baseEntity('feature:island', { evidence_count: 0 })], 1);
	assert.equal(zero.evidence_count, 0);
	assert.equal(zero.evidence_link, null);
});

test('fallback placement matches Gate 1 entity hash bytes and anchor bands', () => {
	const entity: CatalogEntity = {
		key: 'taxon:gbif:2481171',
		kind: 'taxon',
		zone: 'littoral',
		name_tr: 'Test kuşu',
		scientific_name: 'Larus armenicus',
		evidence_count: 3,
		evidence_count_sum: 3,
		visible_rows: 1,
		sparse: false,
		scene_effect: null,
		taxon_group: null,
		evidence_link: '/api/v1/water-bodies/1/habitat/entities/taxon%3Agbif%3A2481171/evidence'
	};
	const hash = entityHash(VAN.seed, entity.key, 0);
	assert.equal(hash.hex, nodeSha256(`${VAN.seed}|entity|${entity.key}|0`));
	const bytes = Buffer.from(hash.hex, 'hex');
	const [placement] = placeFaunaEntities(VAN.seed, [entity]);
	assert.equal(placement.flip, bytes[0] & 1);
	assert.equal(placement.variant, bytes[1] % 4);
	assert.equal(placement.scale_bucket, Math.floor((placement.scale - 0.92) / 0.04));
	assert.ok(Math.abs(placement.scale - (0.92 + (bytes[2] / 255) * 0.16)) < 1e-12);
	assert.equal(placement.tint, TINT_PALETTE[bytes[3] % 4]);
	assert.ok(Math.abs(placement.phase - (bytes[4] / 255) * 2 * Math.PI) < 1e-12);
	assert.ok(Math.abs(placement.sub_offset - ((bytes[5] / 255 - 0.5) * 0.08)) < 1e-12);
	assert.equal(placement.asset_id, 'taxon_generic');
	assert.equal(placement.asset_kind, 'generic');
	assert.equal(placement.is_fallback, true);
	assert.equal(placement.group_representative, true);
	assert.equal(placement.placard_note_tr, 'grup temsili — tür çizimi değildir');
	const anchor = ZONE_ANCHORS.littoral;
	assert.equal(placement.zone, 'littoral');
	assert.equal(placement.vertical_layer, 'K0');
	assert.ok(placement.anchor.x >= 0 && placement.anchor.x <= 1);
	assert.ok(placement.anchor.y >= anchor.band_min && placement.anchor.y <= anchor.band_max);
	assert.equal(validateCatalog(composeExample(VAN)).valid, true);

	const grouped = placeFaunaEntities(VAN.seed, [{ ...entity, taxon_group: 'fish' }]);
	assert.equal(grouped[0].asset_id, 'taxon_fish');
	assert.equal(grouped[0].asset_kind, 'group');
	assert.equal(grouped[0].is_fallback, true);
	const curated = placeFaunaEntities(VAN.seed, [entity], { [entity.key]: 'larus_armenicus' });
	assert.equal(curated[0].asset_id, 'larus_armenicus');
	assert.equal(curated[0].asset_kind, 'curated');
	assert.equal(curated[0].is_fallback, false);
	assert.equal(curated[0].placard_note_tr, null);
});

test('collision probe yields unique fallback tuples without copy-paste sprites', () => {
	const seed = '0'.repeat(64);
	const fauna: CatalogEntity[] = Array.from({ length: 12 }, (_, index) => ({
		key: `taxon:${index}`,
		kind: 'taxon',
		zone: 'pelagic',
		name_tr: null,
		scientific_name: null,
		evidence_count: 1,
		evidence_count_sum: 1,
		visible_rows: 1,
		sparse: false,
		scene_effect: null,
		taxon_group: null,
		evidence_link: null
	}));
	const placements = placeFaunaEntities(seed, fauna);
	const tuples = placements.map(
		(node) => `${node.asset_id}|${node.flip}|${node.variant}|${node.scale_bucket}`
	);
	assert.equal(new Set(tuples).size, placements.length);
	assert.ok(placements.some((node) => node.collision_probe > 0));
	assert.deepEqual(placeFaunaEntities(seed, fauna), placements);
	const pelagic = ZONE_ANCHORS.pelagic;
	for (const node of placements) {
		assert.equal(node.vertical_layer, 'K1–K2');
		assert.ok(node.anchor.y >= pelagic.band_min && node.anchor.y <= pelagic.band_max);
	}
	// Unknown zones fall back to the unproven edge strip, never silently into K0–K3.
	const [unknown] = placeFaunaEntities(seed, [{ ...fauna[0], zone: 'mystery' }]);
	assert.equal(unknown.zone, 'unproven');
	assert.equal(unknown.vertical_layer, 'unproven');
	assert.ok(unknown.anchor.x <= ZONE_ANCHORS.unproven.lane_max);
});

/* --------------------------------------------------------------------------
 * 150 cap, overflow and key cursor pagination
 * ------------------------------------------------------------------------ */

test('150 visible cap, overflow_count and key cursor paginate deterministically', () => {
	const raw: HabitatEntityInput[] = Array.from({ length: 165 }, (_, index) =>
		baseEntity(`feature:item_${String(index).padStart(3, '0')}`, {
			zone: 'littoral',
			evidence_count: 1000 - index
		})
	);
	const detail: WaterBodyDetailResponse = {
		water_body: {
			id: 88,
			name_tr: 'Büyük Göl',
			type: 'lake',
			basin: null,
			lat: 38.0,
			lon: 30.0,
			area_km2: null
		},
		max_depth_m: null,
		max_depth_evidence: null,
		max_depth_corroborated: false,
		max_depth_evidence_count: 0,
		depth_regime: 'nominal_absent'
	};
	const habitat: HabitatResponse = {
		scene_archetype: 'lake',
		entities: raw,
		entity_count: HABITAT_MAX_ENTITIES,
		total_entity_count: raw.length,
		canonical_entity_count: raw.length,
		overflow_count: raw.length - HABITAT_MAX_ENTITIES
	};
	const page1 = composeCatalog(detail, habitat);
	assert.equal(page1.canonical_subset.habitat.visible_entity_count, 150);
	assert.equal(page1.canonical_subset.habitat.overflow_count, 15);
	assert.equal(page1.canonical_entity_count, 165);
	assert.equal(page1.total_entity_count, 165);
	assert.equal(page1.returned_count, 150);
	assert.equal(page1.truncated, true);
	assert.ok(page1.next_cursor);
	assert.equal(page1.entities.length, 150);
	assert.equal(page1.entities[0].key, 'feature:item_000');
	assert.equal(page1.entities[149].key, 'feature:item_149');
	assert.equal(validateCatalog(page1).valid, true);

	const page2 = composeCatalog({
		detail,
		habitat,
		after_key: page1.next_cursor
	});
	assert.equal(page2.returned_count, 15);
	assert.equal(page2.truncated, false);
	assert.equal(page2.next_cursor, null);
	assert.equal(page2.entities[0].key, 'feature:item_150');
	assert.equal(page2.entities[14].key, 'feature:item_164');
	assert.equal(page2.seed_hex, page1.seed_hex);
	assert.equal(validateCatalog(page2).valid, true);

	const noEntities = composeCatalog({ detail, habitat, include_entities: false });
	assert.deepEqual(noEntities.entities, []);
	assert.equal(noEntities.returned_count, 0);
	assert.equal(noEntities.truncated, false);
	assert.equal(noEntities.next_cursor, null);
	assert.equal(noEntities.seed_hex, page1.seed_hex);

	assert.throws(
		() => composeCatalog({ detail, habitat, limit: 0 }),
		(error: unknown) => error instanceof CatalogError && error.code === 'invalid_limit'
	);
	assert.throws(
		() => composeCatalog({ detail, habitat, limit: 151 }),
		(error: unknown) => error instanceof CatalogError && error.code === 'invalid_limit'
	);
	assert.throws(
		() => composeCatalog({ detail, habitat, after_key: 'not-a-cursor' }),
		(error: unknown) => error instanceof CatalogError && error.code === 'invalid_cursor'
	);
	assert.throws(
		() => composeCatalog({ detail, habitat, after_key: 'feature:missing' }),
		(error: unknown) => error instanceof CatalogError && error.code === 'unknown_cursor'
	);
});

test('key cursor encoding matches G2-1 v=1 base64url and accepts plain keys', () => {
	const key = 'feature:island';
	const expected = Buffer.from(JSON.stringify({ key, v: 1 }), 'utf8').toString('base64url');
	assert.equal(encodeKeyCursor(key), expected);
	assert.equal(decodeAfterKey(expected), key);
	assert.equal(decodeAfterKey(key), key);
	assert.equal(decodeAfterKey(null), null);
	assert.equal(decodeAfterKey(undefined), null);
	for (const bad of ['', 'a', 'not-a-cursor', 'feature:', 'badkey', '%%%']) {
		assert.throws(
			() => decodeAfterKey(bad),
			(error: unknown) => error instanceof CatalogError && error.code === 'invalid_cursor'
		);
	}
	const entities: CatalogEntity[] = ['feature:a', 'feature:b', 'feature:c'].map((entityKey) => ({
		key: entityKey,
		kind: 'feature',
		zone: 'littoral',
		name_tr: entityKey,
		scientific_name: null,
		evidence_count: 1,
		evidence_count_sum: 1,
		visible_rows: 1,
		sparse: false,
		scene_effect: null,
		taxon_group: null,
		evidence_link: `/api/v1/water-bodies/1/habitat/entities/${encodeURIComponent(entityKey)}/evidence`
	}));
	const first = paginateCanonicalEntities(entities, null, 2);
	assert.deepEqual(first.entities.map((item) => item.key), ['feature:a', 'feature:b']);
	assert.equal(first.truncated, true);
	assert.equal(first.next_cursor, encodeKeyCursor('feature:b'));
	const second = paginateCanonicalEntities(entities, first.next_cursor, 2);
	assert.deepEqual(second.entities.map((item) => item.key), ['feature:c']);
	assert.equal(second.truncated, false);
	assert.equal(second.next_cursor, null);
});

test('G2-1 /catalog server response keeps server pagination and counts', () => {
	const response = serverShapedCatalog(VAN);
	const firstTwo = {
		...response,
		entities: (response.entities as HabitatEntityInput[]).slice(0, 2),
		returned_count: 2,
		truncated: true,
		next_cursor: encodeKeyCursor((response.entities as HabitatEntityInput[])[1].key)
	};
	assert.deepEqual(validateCatalog(firstTwo), { valid: true, errors: [] });
	const catalog = composeCatalog(firstTwo);
	assert.equal(catalog.seed_hex, VAN.seed);
	assert.equal(catalog.entities.length, 2);
	assert.equal(catalog.returned_count, 2);
	assert.equal(catalog.truncated, true);
	assert.equal(catalog.next_cursor, firstTwo.next_cursor);
	assert.equal(catalog.canonical_entity_count, VAN.merged.length);
	assert.equal(catalog.total_entity_count, VAN.totalBeforeCap);
	assert.equal(catalog.overflow_count, 39);
	assert.deepEqual(Object.keys(catalog.slots), [...CATALOG_SLOT_ORDER]);
	assert.equal(validateCatalog(catalog).valid, true);
});

/* --------------------------------------------------------------------------
 * Validator
 * ------------------------------------------------------------------------ */

test('validator accepts Gate 1 draft document and composed/server catalog instances', () => {
	assert.deepEqual(validateCatalog(draftFixture()), { valid: true, errors: [] });
	for (const example of EXAMPLES) {
		const composed = composeExample(example);
		assert.deepEqual(validateCatalog(composed), { valid: true, errors: [] });
		const server = serverShapedCatalog(example);
		assert.deepEqual(validateCatalog(server), { valid: true, errors: [] });
		const fromServer = composeCatalog(server);
		assert.equal(fromServer.seed_hex, example.seed);
		assert.equal(validateCatalog(fromServer).valid, true);
	}
});

test('validator rejects malformed, missing, extra and mismatched catalog data', () => {
	const valid = composeExample(VAN) as unknown as Record<string, unknown>;
	const clone = (): Record<string, unknown> => JSON.parse(JSON.stringify(valid));

	const cases: [string, (obj: Record<string, unknown>) => void, RegExp][] = [
		['missing schema', (obj) => delete obj.schema, /catalog\.schema/],
		['wrong schema version', (obj) => (obj.schema_version = '9.9.9'), /schema_version/],
		['missing seed', (obj) => delete obj.seed_hex, /seed_hex/],
		['wrong seed', (obj) => (obj.seed_hex = '0'.repeat(64)), /does not match canonical_subset seed/],
		['extra top-level key', (obj) => (obj.extra = true), /unexpected key extra/],
		['missing slot', (obj) => delete (obj.slots as Record<string, unknown>).fauna_entities, /missing slot fauna_entities/],
		[
			'extra slot',
			(obj) => ((obj.slots as Record<string, unknown>).bonus_slot = {}),
			/unexpected slot bonus_slot/
		],
		[
			'wrong slot order',
			(obj) => {
				const slots = obj.slots as Record<string, unknown>;
				const reordered: Record<string, unknown> = {};
				for (const id of [...CATALOG_SLOT_ORDER].reverse()) reordered[id] = slots[id];
				obj.slots = reordered;
			},
			/slot order/
		],
		[
			'extra slot field',
			(obj) => {
				const slots = obj.slots as Record<string, Record<string, unknown>>;
				slots.sky_atmosphere.unexpected = 1;
			},
			/unexpected slot field unexpected/
		],
		[
			'wrong archetype variant',
			(obj) => {
				const slots = obj.slots as Record<string, Record<string, unknown>>;
				slots.shoreline_landform.variant = 'lake';
			},
			/shoreline_landform\.variant/
		],
		[
			'decorative slot claims entities',
			(obj) => {
				const slots = obj.slots as Record<string, Record<string, unknown>>;
				slots.water_surface_fx.entities = ['feature:island'];
			},
			/decorative slot must not claim entities/
		],
		[
			'empty state without honest text',
			(obj) => {
				const slots = obj.slots as Record<string, Record<string, unknown>>;
				slots.fauna_entities.empty = true;
				delete slots.fauna_entities.empty_state_tr;
			},
			/empty_state_tr/
		],
		[
			'non-scaled axis cannot be metric',
			(obj) => {
				const slots = obj.slots as Record<string, Record<string, unknown>>;
				slots.depth_optics.axis_mode = 'nominal_absent';
				slots.depth_optics.metrical_axis = true;
			},
			/only scaled_corroborated may be metric/
		],
		[
			'flow cross-section cannot carry metric bands',
			(obj) => {
				const slots = obj.slots as Record<string, Record<string, unknown>>;
				slots.depth_optics.axis_mode = 'flow_cross_section';
				slots.depth_optics.metrical_axis = false;
				slots.depth_optics.bands_m = { K1: '0–1 m', K2: '1–2 m', K3: '2–3 m' };
			},
			/bands_m: must be null for flow_cross_section/
		],
		[
			'scaled axis needs positive depth',
			(obj) => {
				const slots = obj.slots as Record<string, Record<string, unknown>>;
				slots.depth_optics.max_depth_m = 0;
			},
			/positive number required/
		],
		[
			'duplicate entity key',
			(obj) => {
				const entities = obj.entities as Record<string, unknown>[];
				entities.push({ ...entities[0] });
			},
			/duplicate entity key/
		],
		[
			'evidence link on zero-evidence entity',
			(obj) => {
				const entities = obj.entities as Record<string, unknown>[];
				entities[0].evidence_count = 0;
				entities[0].evidence_link = '/api/v1/water-bodies/1/habitat/entities/x/evidence';
			},
			/only evidenced entities may carry a link/
		],
		[
			'invalid node anchor',
			(obj) => {
				const slots = obj.slots as Record<string, Record<string, unknown>>;
				slots.fauna_entities.nodes = [
					{
						key: 'taxon:x',
						asset_id: 'taxon_generic',
						flip: 0,
						variant: 0,
						scale: 0.95,
						scale_bucket: 0,
						tint: TINT_PALETTE[0],
						phase: 0,
						sub_offset: 0,
						anchor: { x: 1.5, y: 0.5 }
					}
				];
			},
			/anchor\.x: normalized \[0,1\] required/
		],
		[
			'duplicate fallback sprite tuple',
			(obj) => {
				const slots = obj.slots as Record<string, Record<string, unknown>>;
				slots.fauna_entities.nodes = [
					{
						key: 'taxon:a',
						asset_id: 'taxon_generic',
						flip: 0,
						variant: 1,
						scale: 0.95,
						scale_bucket: 0,
						tint: TINT_PALETTE[0],
						phase: 0,
						sub_offset: 0,
						anchor: { x: 0.5, y: 0.5 }
					},
					{
						key: 'taxon:b',
						asset_id: 'taxon_generic',
						flip: 0,
						variant: 1,
						scale: 0.95,
						scale_bucket: 0,
						tint: TINT_PALETTE[1],
						phase: 1,
						sub_offset: 0.01,
						anchor: { x: 0.6, y: 0.5 }
					}
				];
			},
			/duplicate fallback sprite tuple/
		],
		[
			'returned_count mismatch',
			(obj) => (obj.returned_count = 999),
			/returned_count: must equal entities\.length/
		],
		[
			'oversized catalog',
			(obj) => (obj.layers = [{ layer: 'L1', entity_count: 1, padding: 'x'.repeat(MAX_CATALOG_BYTES) }]),
			/byte size .* exceeds/
		]
	];
	for (const [name, mutate, pattern] of cases) {
		const candidate = clone();
		mutate(candidate);
		const result = validateCatalog(candidate);
		assert.equal(result.valid, false, `${name} should be rejected`);
		assert.ok(
			result.errors.some((error) => pattern.test(error)),
			`${name} expected ${pattern}, got ${JSON.stringify(result.errors)}`
		);
	}
	assert.equal(validateCatalog(null).valid, false);
	assert.equal(validateCatalog([]).valid, false);
	assert.equal(validateCatalog('catalog').valid, false);
});

test('draft validator rejects malformed draft slots and variant mismatches', () => {
	const badDraft = draftFixture();
	(badDraft.slots as Record<string, unknown>[])[0].variants_by_archetype = {
		...(SKY_VARIANTS as unknown as Record<string, unknown>),
		lake: ['not_an_authored_variant']
	};
	let result = validateCatalog(badDraft);
	assert.equal(result.valid, false);
	assert.ok(result.errors.some((error) => /candidate list mismatch/.test(error)));

	const missingSlot = draftFixture();
	(missingSlot.slots as unknown[]).pop();
	result = validateCatalog(missingSlot);
	assert.equal(result.valid, false);
	assert.ok(result.errors.some((error) => /expected 7 slots/.test(error)));

	const badSeed = draftFixture();
	(badSeed.examples as Record<string, unknown>[])[0].seed_hex = 'f'.repeat(64);
	result = validateCatalog(badSeed);
	assert.equal(result.valid, false);
	assert.ok(result.errors.some((error) => /does not match canonical_subset seed/.test(error)));

	const badVariant = draftFixture();
	((badVariant.examples as Record<string, Record<string, Record<string, unknown>>>[])[0].slots.sky_atmosphere).variant =
		'clear_basin_sky';
	result = validateCatalog(badVariant);
	assert.equal(result.valid, false);
	assert.ok(result.errors.some((error) => /sky_atmosphere\.variant: expected/.test(error)));
});
