/**
 * Deterministic 7-slot visual catalog generator and schema validator (G2-2, issue #55).
 *
 * Implements the Gate 1 §1.2/§1.3 contract without runtime randomness or clock
 * reads. Every derived value comes from the canonical JSON seed, the API's
 * `scene_archetype`, the evidenced entity rows, and the corroborated depth
 * fields. The module is browser-safe (no Node-only imports) and uses a compact
 * pure-JS SHA-256 implementation so SvelteKit client code and Node tests share
 * exactly the same bytes.
 *
 * Mapping of draft JSON -> catalog fixtures:
 * - `draft.examples[].canonical_subset` is consumed verbatim (schema-aware
 *   canonical JSON keeps Python float formatting, e.g. `460.0`, `3713.0`).
 * - `draft.examples[].verified_counts.merged_entities` supplies the canonical
 *   entity rows (`visible_rows`, `evidence_count_sum`, `sparse`, `zone`).
 * - `draft.examples[].depth` supplies `max_depth_corroborated` /
 *   `max_depth_evidence_count`; `canonical_subset.depth` supplies the seed.
 * - G2-1 `/catalog` responses are accepted directly through `{ catalog }`.
 */

export const CATALOG_SCHEMA = 'hydroindex.catalog';
export const CATALOG_SCHEMA_VERSION = '0.1.0-draft';
export const HABITAT_MAX_ENTITIES = 150;
export const MAX_CATALOG_BYTES = 200 * 1024;
export const NOMINAL_DISPLAY_MAX_DEPTH_M = 10;
export const SPARSE_OBSERVATION_THRESHOLD = 10;
export const SCHEMATIC_NOTE_TR =
	'Şematik kesit — derinlik ve uzaklık ölçekli değildir; ölçüm noktası değildir.';

export const CATALOG_SLOT_ORDER = [
	'sky_atmosphere',
	'shoreline_landform',
	'water_surface_fx',
	'photic_flora',
	'fauna_entities',
	'benthic_substrate',
	'depth_optics'
] as const;

export type CatalogSlotId = (typeof CATALOG_SLOT_ORDER)[number];

export const SCENE_ARCHETYPES = ['lake', 'soda_lake', 'reservoir', 'wetland', 'river', 'sea'] as const;
export type SceneArchetype = (typeof SCENE_ARCHETYPES)[number];

export const DEPTH_AXIS_MODES = ['scaled_corroborated', 'nominal_absent', 'flow_cross_section'] as const;
export type DepthAxisMode = (typeof DEPTH_AXIS_MODES)[number];

export const API_DEPTH_REGIMES = ['scaled_corroborated', 'nominal_absent'] as const;
export type ApiDepthRegime = (typeof API_DEPTH_REGIMES)[number];

/** Four authored fallback palette classes; deterministic tint selection. */
export const TINT_PALETTE = ['#F2F7F7', '#F4E9D8', '#DDEFEA', '#DCE7F5'] as const;

/** Zone anchors from Gate 1 §1.3 (normalized [0,1]; positions carry no ecology). */
export interface ZoneAnchor {
	zone: string;
	vertical_layer: string;
	lane_min: number;
	lane_max: number;
	band_min: number;
	band_max: number;
}

const K0_END = 0.29;
const K1_END = 0.29 + 0.26;
const K2_END = 0.29 + 0.26 + 0.24;

export const ZONE_ANCHORS: Record<string, ZoneAnchor> = {
	shore_air: { zone: 'shore_air', vertical_layer: 'K0', lane_min: 0.08, lane_max: 0.92, band_min: 0.08, band_max: 0.22 },
	littoral: { zone: 'littoral', vertical_layer: 'K0', lane_min: 0.06, lane_max: 0.94, band_min: 0.26, band_max: 0.4 },
	surface: { zone: 'surface', vertical_layer: 'K0', lane_min: 0.1, lane_max: 0.9, band_min: 0.42, band_max: 0.52 },
	pelagic: { zone: 'pelagic', vertical_layer: 'K1–K2', lane_min: 0.1, lane_max: 0.9, band_min: K0_END, band_max: K2_END },
	benthic: { zone: 'benthic', vertical_layer: 'K3', lane_min: 0.08, lane_max: 0.92, band_min: 0.72, band_max: 0.88 },
	basin: { zone: 'basin', vertical_layer: 'K3', lane_min: 0.1, lane_max: 0.9, band_min: 0.88, band_max: 0.96 },
	unproven: { zone: 'unproven', vertical_layer: 'unproven', lane_min: 0.01, lane_max: 0.15, band_min: 0.3, band_max: 0.85 }
};

/** Curated taxon-group fallback sprites; unknown groups stay neutral. */
export const GROUP_SPRITES: Record<string, string> = {
	fish: 'taxon_fish',
	bird: 'taxon_bird',
	zooplankton: 'taxon_zooplankton',
	benthos: 'taxon_benthos',
	flora: 'taxon_flora'
};

export const GENERIC_TAXON_SPRITE = 'taxon_generic';

export const SKY_VARIANTS: Record<SceneArchetype, readonly string[]> = {
	lake: ['clear_basin_sky', 'highland_pale_sky'],
	soda_lake: ['soda_alkaline_glare', 'highland_pale_sky'],
	reservoir: ['reservoir_valley_light', 'highland_pale_sky'],
	wetland: ['humid_marsh_haze', 'clear_basin_sky'],
	river: ['riparian_light', 'highland_pale_sky'],
	sea: ['sea_maritime_haze', 'clear_basin_sky']
};

export const SURFACE_VARIANTS: Record<SceneArchetype, readonly string[]> = {
	lake: ['gentle_wave_caustics', 'shallow_ripple'],
	soda_lake: ['alkaline_calm_sheen', 'gentle_wave_caustics'],
	reservoir: ['sheltered_reservoir_ripple', 'gentle_wave_caustics'],
	wetland: ['marsh_still_water', 'shallow_ripple'],
	river: ['unidirectional_flow_ribbons'],
	sea: ['coastal_swell_caustics', 'gentle_wave_caustics']
};

export const BENTHIC_VARIANTS: Record<SceneArchetype, readonly string[]> = {
	lake: ['silt_clay_basin', 'sandy_littoral_shelf'],
	soda_lake: ['carbonate_mud_flat', 'mineral_crust_bench'],
	reservoir: ['drowned_valley_silt', 'rocky_abutment'],
	wetland: ['organic_peat_mud', 'silt_clay_basin'],
	river: ['gravel_cobble_bed', 'silt_clay_basin'],
	sea: ['sandy_shelf', 'rocky_reef_bench']
};

export const SHORELINE_VARIANTS: Record<SceneArchetype, readonly string[]> = {
	lake: ['lake'],
	soda_lake: ['soda_lake'],
	reservoir: ['reservoir'],
	wetland: ['wetland'],
	river: ['river'],
	sea: ['sea']
};

export const PHOTIC_FLORA_VARIANTS = { '*': ['evidenced_reedbed_fringe'] } as const;
export const FAUNA_VARIANTS = { '*': ['evidenced_only'] } as const;

const VALID_ENV_KEYS = new Set([
	'env:ph',
	'env:temperature',
	'env:conductivity_salinity',
	'env:dissolved_oxygen'
]);

const FLOAT_PATHS = new Set([
	'water_body.lat',
	'water_body.lon',
	'water_body.area_km2',
	'depth.max_depth_m'
]);

export class CatalogError extends Error {
	readonly code: string;

	constructor(code: string, message: string) {
		super(message);
		this.name = 'CatalogError';
		this.code = code;
	}
}

/* --------------------------------------------------------------------------
 * Canonical JSON and deterministic SHA-256
 * ------------------------------------------------------------------------ */

function formatPythonFloat(value: number): string {
	if (!Number.isFinite(value)) {
		throw new TypeError('Canonical JSON cannot encode non-finite numbers');
	}
	if (Object.is(value, -0)) return '-0.0';
	if (Number.isInteger(value)) return `${forSafeInteger(value)}.0`;
	let text = String(value);
	// Match Python's two-digit exponent formatting (e.g. 1e-07).
	text = text.replace(/e([+-])(\d)(?!\d)/, 'e$10$2');
	return text;
}

function forSafeInteger(value: number): string {
	return value.toLocaleString('en-US', { useGrouping: false, maximumFractionDigits: 0 });
}

function canonicalJsonInner(value: unknown, path: string, floatPaths: ReadonlySet<string>): string {
	if (value === null) return 'null';
	if (typeof value === 'boolean') return value ? 'true' : 'false';
	if (typeof value === 'number') {
		if (!Number.isFinite(value)) {
			throw new TypeError('Canonical JSON cannot encode non-finite numbers');
		}
		if (floatPaths.has(path)) return formatPythonFloat(value);
		return Number.isInteger(value) ? String(value) : formatPythonFloat(value);
	}
	if (typeof value === 'string') return JSON.stringify(value);
	if (Array.isArray(value)) {
		return (
			'[' +
			value.map((item, index) => canonicalJsonInner(item, `${path}[${index}]`, floatPaths)).join(',') +
			']'
		);
	}
	if (typeof value === 'object') {
		const obj = value as Record<string, unknown>;
		const keys = Object.keys(obj)
			.filter((key) => obj[key] !== undefined)
			.sort();
		return (
			'{' +
			keys
				.map((key) => {
					const childPath = path ? `${path}.${key}` : key;
					return `${JSON.stringify(key)}:${canonicalJsonInner(obj[key], childPath, floatPaths)}`;
				})
				.join(',') +
			'}'
		);
	}
	throw new TypeError(`Canonical JSON cannot encode ${typeof value}`);
}

export interface CanonicalJsonOptions {
	/**
	 * Dot/bracket paths whose numbers must serialize as Python floats even when
	 * their value is integral (JS cannot distinguish `460` from `460.0`).
	 */
	floatPaths?: ReadonlySet<string> | readonly string[];
}

/** Canonical JSON: sorted keys, compact separators, UTF-8-compatible output. */
export function canonicalJson(value: unknown, options: CanonicalJsonOptions = {}): string {
	const floatPaths = options.floatPaths ? new Set(options.floatPaths) : new Set<string>();
	return canonicalJsonInner(value, '', floatPaths);
}

const SHA256_K = new Uint32Array([
	0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
	0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
	0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
	0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
	0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
	0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
	0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
	0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
]);

const UTF8_ENCODER = new TextEncoder();
const UTF8_DECODER = new TextDecoder();

function utf8Bytes(input: string | Uint8Array): Uint8Array {
	if (typeof input === 'string') return UTF8_ENCODER.encode(input);
	return input;
}

/** Pure-JS SHA-256 digest bytes (browser and Node safe, no dependencies). */
export function sha256Bytes(input: string | Uint8Array): Uint8Array {
	const message = utf8Bytes(input);
	const bitLength = message.length * 8;
	const paddedLength = (((message.length + 8) >> 6) + 1) << 6;
	const padded = new Uint8Array(paddedLength);
	padded.set(message);
	padded[message.length] = 0x80;
	const view = new DataView(padded.buffer);
	view.setUint32(paddedLength - 8, Math.floor(bitLength / 0x100000000), false);
	view.setUint32(paddedLength - 4, bitLength >>> 0, false);

	const hash = new Uint32Array([
		0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19
	]);
	const w = new Uint32Array(64);
	for (let offset = 0; offset < paddedLength; offset += 64) {
		for (let i = 0; i < 16; i += 1) {
			w[i] = view.getUint32(offset + i * 4, false);
		}
		for (let i = 16; i < 64; i += 1) {
			const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
			const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
			w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
		}
		let [a, b, c, d, e, f, g, h] = hash;
		for (let i = 0; i < 64; i += 1) {
			const s1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
			const ch = (e & f) ^ (~e & g);
			const temp1 = (h + s1 + ch + SHA256_K[i] + w[i]) >>> 0;
			const s0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
			const maj = (a & b) ^ (a & c) ^ (b & c);
			const temp2 = (s0 + maj) >>> 0;
			h = g;
			g = f;
			f = e;
			e = (d + temp1) >>> 0;
			d = c;
			c = b;
			b = a;
			a = (temp1 + temp2) >>> 0;
		}
		hash[0] = (hash[0] + a) >>> 0;
		hash[1] = (hash[1] + b) >>> 0;
		hash[2] = (hash[2] + c) >>> 0;
		hash[3] = (hash[3] + d) >>> 0;
		hash[4] = (hash[4] + e) >>> 0;
		hash[5] = (hash[5] + f) >>> 0;
		hash[6] = (hash[6] + g) >>> 0;
		hash[7] = (hash[7] + h) >>> 0;
	}
	const out = new Uint8Array(32);
	const outView = new DataView(out.buffer);
	for (let i = 0; i < 8; i += 1) outView.setUint32(i * 4, hash[i], false);
	return out;
}

function rotr(value: number, bits: number): number {
	return (value >>> bits) | (value << (32 - bits));
}

/** Lowercase hex SHA-256 of a UTF-8 string or raw bytes. */
export function sha256Hex(input: string | Uint8Array): string {
	const bytes = sha256Bytes(input);
	let hex = '';
	for (const byte of bytes) hex += byte.toString(16).padStart(2, '0');
	return hex;
}

function bytesToHex(bytes: Uint8Array): string {
	let hex = '';
	for (const byte of bytes) hex += byte.toString(16).padStart(2, '0');
	return hex;
}

/* --------------------------------------------------------------------------
 * Public input/output types
 * ------------------------------------------------------------------------ */

export interface WaterBodyInput {
	id: number;
	name_tr: string;
	name_en?: string | null;
	type: string;
	basin?: string | null;
	lat?: number | null;
	lon?: number | null;
	area_km2?: number | null;
	altitude_m?: number | null;
}

export interface DepthEvidenceInput {
	measurement_id?: number | null;
	paper_id?: number | null;
	page_no?: number | null;
	value_si?: number | null;
	unit_si?: string | null;
	quote_span?: string | null;
	extraction_method?: string | null;
	confidence?: number | null;
	evidence_link?: string | null;
}

export interface WaterBodyDetailResponse {
	water_body: WaterBodyInput;
	max_depth_m?: number | null;
	max_depth_evidence?: DepthEvidenceInput | null;
	max_depth_corroborated?: boolean;
	max_depth_evidence_count?: number;
	depth_regime?: ApiDepthRegime | string;
	data_snapshot_hash?: string;
	query_hash?: string;
	generated_at?: string;
	counts?: { observations?: number };
	aggregates?: unknown[];
	[key: string]: unknown;
}

export interface HabitatEntityInput {
	key: string;
	kind: string;
	zone?: string | null;
	name_tr?: string | null;
	scientific_name?: string | null;
	evidence_count?: number | null;
	evidence_count_sum?: number | null;
	visible_rows?: number | null;
	sparse?: boolean;
	scene_effect?: string | null;
	taxon_group?: string | null;
	evidence_link?: string | null;
	is_placeholder?: boolean;
	badge?: string | null;
	badge_label?: string | null;
	source?: string | null;
	source_label?: string | null;
	[key: string]: unknown;
}

export interface CatalogLayerSummary {
	layer: string;
	zones?: { zone: string; entity_count: number; has_data?: boolean }[];
	entity_count: number;
	has_data?: boolean;
}

export interface HabitatResponse {
	water_body?: Partial<WaterBodyInput>;
	scene_archetype?: string;
	entities?: HabitatEntityInput[];
	raw_entities?: HabitatEntityInput[];
	zones?: Record<string, HabitatEntityInput[]>;
	layers?: CatalogLayerSummary[];
	schema_version?: string;
	archetype_version?: string;
	scene_threshold?: number;
	scene_ready?: boolean;
	is_empty?: boolean;
	entity_count?: number;
	total_entity_count?: number;
	canonical_entity_count?: number;
	overflow_count?: number;
	returned_count?: number;
	truncated?: boolean;
	next_cursor?: string | null;
	data_snapshot_hash?: string;
	query_hash?: string;
	generated_at?: string;
	[key: string]: unknown;
}

export interface CanonicalSubset {
	schema_version: string;
	water_body: {
		id: number;
		name_tr: string;
		type: string;
		basin: string | null;
		lat: number | null;
		lon: number | null;
		area_km2: number | null;
	};
	depth: {
		max_depth_m: number | null;
		evidence: {
			paper_id: number | null;
			page_no: number | null;
			extraction_method: string | null;
		} | null;
	};
	habitat: {
		scene_archetype: SceneArchetype;
		overflow_count: number;
		visible_entity_count: number;
		entity_signature_sha256: string;
	};
}

export interface CatalogEntity {
	key: string;
	kind: string;
	zone: string;
	name_tr: string | null;
	scientific_name: string | null;
	evidence_count: number;
	evidence_count_sum: number;
	visible_rows: number;
	sparse: boolean;
	scene_effect: string | null;
	taxon_group: string | null;
	evidence_link: string | null;
}

export interface CatalogPlacement {
	key: string;
	asset_id: string;
	asset_kind: 'curated' | 'group' | 'generic';
	is_fallback: boolean;
	group_representative: boolean;
	placard_note_tr: string | null;
	flip: 0 | 1;
	variant: number;
	scale: number;
	scale_bucket: number;
	tint: string;
	phase: number;
	sub_offset: number;
	zone: string;
	vertical_layer: string;
	anchor: { x: number; y: number };
	collision_probe: number;
}

export interface CatalogSlotBase {
	id: CatalogSlotId;
	index: number;
	variant?: string;
	entities: string[];
	modifiers: string[];
	empty: boolean;
	empty_state_tr?: string;
	note_tr: string;
}

export interface SkySlot extends CatalogSlotBase {
	id: 'sky_atmosphere';
	index: 1;
	variant: string;
	climate_data: 'absent';
	basin_tone: 'cool' | 'warm' | null;
}

export interface ShorelineSlot extends CatalogSlotBase {
	id: 'shoreline_landform';
	index: 2;
	variant: SceneArchetype;
}

export interface WaterSurfaceSlot extends CatalogSlotBase {
	id: 'water_surface_fx';
	index: 3;
	variant: string;
	phase: number;
}

export interface PhoticFloraSlot extends CatalogSlotBase {
	id: 'photic_flora';
	index: 4;
	variant: 'evidenced_reedbed_fringe';
}

export interface FaunaSlot extends CatalogSlotBase {
	id: 'fauna_entities';
	index: 5;
	variant: 'evidenced_only';
	nodes: CatalogPlacement[];
}

export interface BenthicSlot extends CatalogSlotBase {
	id: 'benthic_substrate';
	index: 6;
	variant: string;
	schematic_note_tr: string;
}

export interface DepthOpticsSlot {
	id: 'depth_optics';
	index: 7;
	default_variant: 'honest_layer_buoys';
	axis_mode: DepthAxisMode;
	metrical_axis: boolean;
	max_depth_m: number | null;
	corroborated: boolean;
	evidence_count_for_chosen: number | null;
	bands_m: { K1: string; K2: string; K3: string } | null;
	bands_percent?: { K1: string; K2: string; K3: string } | null;
	environment_entities: string[];
	modifiers: string[];
	entities: string[];
	empty: boolean;
	empty_state_tr: string;
	note_tr: string;
	evidence: DepthEvidenceInput | null;
}

export interface CatalogSlots {
	sky_atmosphere: SkySlot;
	shoreline_landform: ShorelineSlot;
	water_surface_fx: WaterSurfaceSlot;
	photic_flora: PhoticFloraSlot;
	fauna_entities: FaunaSlot;
	benthic_substrate: BenthicSlot;
	depth_optics: DepthOpticsSlot;
}

export interface Catalog {
	schema: typeof CATALOG_SCHEMA;
	schema_version: string;
	seed_hex: string;
	canonical_subset: CanonicalSubset;
	scene_archetype: SceneArchetype;
	depth_regime: DepthAxisMode;
	slots: CatalogSlots;
	entities: CatalogEntity[];
	total_entity_count: number;
	canonical_entity_count: number;
	returned_count: number;
	truncated: boolean;
	overflow_count: number;
	next_cursor: string | null;
	layers?: CatalogLayerSummary[];
	data_snapshot_hash?: string;
	query_hash?: string;
}

export interface CatalogApiResponse {
	schema?: string;
	schema_version?: string;
	seed_hex?: string;
	canonical_subset?: CanonicalSubset;
	scene_archetype?: string;
	depth_regime?: string;
	slots?: Record<string, unknown>;
	entities?: HabitatEntityInput[];
	total_entity_count?: number;
	canonical_entity_count?: number;
	returned_count?: number;
	truncated?: boolean;
	overflow_count?: number;
	next_cursor?: string | null;
	layers?: CatalogLayerSummary[];
	data_snapshot_hash?: string;
	query_hash?: string;
	generated_at?: string;
	[key: string]: unknown;
}

export interface ComposeOptions {
	asset_map?: Record<string, string>;
	limit?: number;
	after_key?: string | null;
	include_entities?: boolean;
}

export interface ComposeCatalogInput extends ComposeOptions {
	detail?: WaterBodyDetailResponse;
	habitat?: HabitatResponse;
	catalog?: CatalogApiResponse;
	/** Raw API visible window when `habitat.entities` is already canonical (G2-1). */
	visible_entities?: HabitatEntityInput[];
	/** Canonical subset supplied by G2-1 `/catalog` when raw rows are unavailable. */
	canonical_subset?: CanonicalSubset;
}

export interface CatalogValidationResult {
	valid: boolean;
	errors: string[];
}

/* --------------------------------------------------------------------------
 * Canonical subset, seed and entity signature
 * ------------------------------------------------------------------------ */

function isObject(value: unknown): value is Record<string, unknown> {
	return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function nullableNumber(value: unknown): number | null {
	if (value === null || value === undefined) return null;
	if (typeof value !== 'number' || !Number.isFinite(value)) {
		throw new CatalogError('invalid_number', `Expected finite number or null, got ${String(value)}`);
	}
	return value;
}

function requiredString(value: unknown, field: string): string {
	if (typeof value !== 'string') {
		throw new CatalogError('invalid_string', `Expected string for ${field}`);
	}
	return value;
}

function isSceneArchetype(value: unknown): value is SceneArchetype {
	return typeof value === 'string' && (SCENE_ARCHETYPES as readonly string[]).includes(value);
}

function canonicalEntityWindow(visible: readonly HabitatEntityInput[]): Record<string, unknown>[] {
	return visible.slice(0, HABITAT_MAX_ENTITIES).map((entity) => ({
		key: entity.key,
		kind: entity.kind,
		zone: entity.zone || 'unproven',
		name_tr: entity.name_tr ?? null,
		scientific_name: entity.scientific_name ?? null,
		evidence_count: Number(entity.evidence_count ?? 0),
		sparse: Boolean(entity.sparse ?? false),
		scene_effect: entity.scene_effect ?? null
	}));
}

/** SHA-256 of the raw visible entity window with the Gate 1 §1.2 field set. */
export function entitySignatureSha256(visible: readonly HabitatEntityInput[]): string {
	return sha256Hex(canonicalJson(canonicalEntityWindow(visible)));
}

/** Canonical JSON bytes of a canonical subset (schema-aware float paths). */
export function canonicalSubsetJson(subset: CanonicalSubset): string {
	return canonicalJson(
		{
			schema_version: subset.schema_version,
			water_body: {
				id: subset.water_body.id,
				name_tr: subset.water_body.name_tr,
				type: subset.water_body.type,
				basin: subset.water_body.basin,
				lat: subset.water_body.lat,
				lon: subset.water_body.lon,
				area_km2: subset.water_body.area_km2
			},
			depth: {
				max_depth_m: subset.depth.max_depth_m,
				evidence: subset.depth.evidence
					? {
							paper_id: subset.depth.evidence.paper_id,
							page_no: subset.depth.evidence.page_no,
							extraction_method: subset.depth.evidence.extraction_method
						}
					: null
			},
			habitat: {
				scene_archetype: subset.habitat.scene_archetype,
				overflow_count: subset.habitat.overflow_count,
				visible_entity_count: subset.habitat.visible_entity_count,
				entity_signature_sha256: subset.habitat.entity_signature_sha256
			}
		},
		{ floatPaths: FLOAT_PATHS }
	);
}

function normalizeCanonicalSubset(raw: unknown): CanonicalSubset {
	if (!isObject(raw)) throw new CatalogError('invalid_canonical_subset', 'canonical_subset must be an object');
	const waterBody = raw.water_body;
	const depth = raw.depth;
	const habitat = raw.habitat;
	if (!isObject(waterBody) || !isObject(depth) || !isObject(habitat)) {
		throw new CatalogError('invalid_canonical_subset', 'canonical_subset sections are missing');
	}
	if (raw.schema_version !== CATALOG_SCHEMA_VERSION) {
		throw new CatalogError(
			'invalid_schema_version',
			`Unsupported schema_version: ${String(raw.schema_version)}`
		);
	}
	if (!isSceneArchetype(habitat.scene_archetype)) {
		throw new CatalogError('invalid_archetype', `Unknown scene_archetype: ${String(habitat.scene_archetype)}`);
	}
	const evidenceRaw = depth.evidence;
	const evidence =
		evidenceRaw === null || evidenceRaw === undefined
			? null
			: isObject(evidenceRaw)
				? {
						paper_id: nullableNumber(evidenceRaw.paper_id) as number | null,
						page_no: nullableNumber(evidenceRaw.page_no) as number | null,
						extraction_method:
							evidenceRaw.extraction_method === null || evidenceRaw.extraction_method === undefined
								? null
								: String(evidenceRaw.extraction_method)
					}
				: null;
	if (depth.evidence !== null && depth.evidence !== undefined && evidence === null) {
		throw new CatalogError('invalid_canonical_subset', 'depth.evidence must be an object or null');
	}
	return {
		schema_version: CATALOG_SCHEMA_VERSION,
		water_body: {
			id: Number(waterBody.id),
			name_tr: requiredString(waterBody.name_tr, 'water_body.name_tr'),
			type: requiredString(waterBody.type, 'water_body.type'),
			basin: waterBody.basin === undefined || waterBody.basin === null ? null : String(waterBody.basin),
			lat: nullableNumber(waterBody.lat),
			lon: nullableNumber(waterBody.lon),
			area_km2: nullableNumber(waterBody.area_km2)
		},
		depth: {
			max_depth_m: nullableNumber(depth.max_depth_m),
			evidence
		},
		habitat: {
			scene_archetype: habitat.scene_archetype,
			overflow_count: Number(habitat.overflow_count ?? 0),
			visible_entity_count: Number(habitat.visible_entity_count ?? 0),
			entity_signature_sha256: requiredString(
				habitat.entity_signature_sha256,
				'habitat.entity_signature_sha256'
			)
		}
	};
}

function looksLikeCanonicalSubset(value: unknown): boolean {
	return (
		isObject(value) &&
		typeof value.schema_version === 'string' &&
		isObject(value.water_body) &&
		isObject(value.depth) &&
		isObject(value.habitat)
	);
}

function isCanonicalEntityRow(entity: HabitatEntityInput): boolean {
	return entity.visible_rows !== undefined || entity.evidence_count_sum !== undefined;
}

/**
 * Recover the raw visible window from a G2-1 `/habitat` response.
 *
 * The legacy API returned the raw 150-row window in `entities`; G2-1 returns
 * the key-deduplicated canonical page there and keeps the raw decorated rows
 * grouped by zone in `zones`. The raw window is ordered by
 * `(-evidence_count, key)`, so flattening `zones` and re-applying that stable
 * order restores the exact sequence used for the entity signature. Ties with
 * equal evidence_count rely on JS stable sort and the API's zone order; this
 * matched the G2-1 seed for all verified reference bodies (Van, Sultan, Eğirdir).
 */
function rawVisibleWindow(
	habitat: HabitatResponse,
	explicitVisible?: HabitatEntityInput[]
): HabitatEntityInput[] {
	if (explicitVisible) return explicitVisible;
	if (habitat.raw_entities) return habitat.raw_entities;
	const entities = habitat.entities ?? [];
	if (entities.some(isCanonicalEntityRow)) {
		const zoneRows = habitat.zones;
		if (zoneRows) {
			const flattened: HabitatEntityInput[] = [];
			for (const rows of Object.values(zoneRows)) {
				if (Array.isArray(rows)) flattened.push(...rows);
			}
			if (flattened.length > 0) {
				flattened.sort((a, b) => {
					const ea = Number(a.evidence_count ?? 0);
					const eb = Number(b.evidence_count ?? 0);
					if (ea !== eb) return eb - ea;
					const ka = String(a.key ?? '');
					const kb = String(b.key ?? '');
					return ka < kb ? -1 : ka > kb ? 1 : 0;
				});
				return flattened;
			}
		}
		if (entities.length > 0) {
			throw new CatalogError(
				'missing_raw_entities',
				'Canonical-only habitat entities have no raw visible window; pass canonical_subset or zones'
			);
		}
	}
	return entities;
}

function buildCanonicalSubsetFromApi(
	detail: WaterBodyDetailResponse,
	habitat: HabitatResponse,
	explicitVisible?: HabitatEntityInput[]
): CanonicalSubset {
	const body = detail.water_body;
	if (!isObject(body)) throw new CatalogError('missing_water_body', 'detail.water_body is required');
	if (!isSceneArchetype(habitat.scene_archetype)) {
		throw new CatalogError(
			'invalid_archetype',
			`habitat.scene_archetype must be an explicit API archetype, got ${String(habitat.scene_archetype)}`
		);
	}
	const visibleRaw = rawVisibleWindow(habitat, explicitVisible).slice(0, HABITAT_MAX_ENTITIES);
	const signature = entitySignatureSha256(visibleRaw);
	const evidence = detail.max_depth_evidence;
	const depthEvidence = evidence
		? {
				paper_id: nullableNumber(evidence.paper_id),
				page_no: nullableNumber(evidence.page_no),
				extraction_method: evidence.extraction_method ?? null
			}
		: null;
	const visibleCount =
		typeof habitat.entity_count === 'number' ? habitat.entity_count : visibleRaw.length;
	const totalCount =
		typeof habitat.total_entity_count === 'number' ? habitat.total_entity_count : visibleCount;
	const overflow =
		typeof habitat.overflow_count === 'number'
			? habitat.overflow_count
			: Math.max(0, totalCount - visibleCount);
	return {
		schema_version: CATALOG_SCHEMA_VERSION,
		water_body: {
			id: Number(body.id),
			name_tr: requiredString(body.name_tr, 'water_body.name_tr'),
			type: requiredString(body.type, 'water_body.type'),
			basin: body.basin ?? null,
			lat: nullableNumber(body.lat),
			lon: nullableNumber(body.lon),
			area_km2: nullableNumber(body.area_km2)
		},
		depth: {
			max_depth_m: nullableNumber(detail.max_depth_m ?? null),
			evidence: depthEvidence
		},
		habitat: {
			scene_archetype: habitat.scene_archetype,
			overflow_count: overflow,
			visible_entity_count: visibleCount,
			entity_signature_sha256: signature
		}
	};
}

function extractCompose(wrapped: ComposeCatalogInput): ComposeCatalogInput {
	return wrapped;
}

interface ResolvedSource {
	canonicalSubset: CanonicalSubset;
	detail: WaterBodyDetailResponse | null;
	habitat: HabitatResponse | null;
	entitiesInput: HabitatEntityInput[];
	visibleInput: HabitatEntityInput[];
	layers: CatalogLayerSummary[] | undefined;
	assetMap: Record<string, string> | undefined;
	limit: number | undefined;
	afterKey: string | null | undefined;
	includeEntities: boolean | undefined;
	catalog: CatalogApiResponse | null;
	providedDataSnapshotHash: string | undefined;
	providedQueryHash: string | undefined;
	providedTotalEntityCount: number | undefined;
	providedCanonicalEntityCount: number | undefined;
	providedOverflowCount: number | undefined;
	providedTruncated: boolean | undefined;
	providedNextCursor: string | null | undefined;
	providedReturnedCount: number | undefined;
}

function resolveSource(source: ComposeCatalogInput | CatalogApiResponse | CanonicalSubset): ResolvedSource {
	assertNotCanonicalSubsetSource: {
		if (looksLikeCanonicalSubset(source)) {
			const subset = normalizeCanonicalSubset(source);
			return {
				canonicalSubset: subset,
				detail: null,
				habitat: null,
				entitiesInput: [],
				visibleInput: [],
				layers: undefined,
				assetMap: undefined,
				limit: undefined,
				afterKey: undefined,
				includeEntities: undefined,
				catalog: null,
				providedDataSnapshotHash: undefined,
				providedQueryHash: undefined,
				providedTotalEntityCount: undefined,
				providedCanonicalEntityCount: undefined,
				providedOverflowCount: undefined,
				providedTruncated: undefined,
				providedNextCursor: undefined,
				providedReturnedCount: undefined
			};
		}
		break assertNotCanonicalSubsetSource;
	}
	if (!isObject(source)) throw new CatalogError('invalid_input', 'Catalog input must be an object');
	const input = source as ComposeCatalogInput & CatalogApiResponse;
	const catalog =
		input.catalog ??
		(input.detail === undefined && input.habitat === undefined && 'schema' in input
			? (input as CatalogApiResponse)
			: null);
	const assetMap = input.asset_map;
	const limit = input.limit;
	const afterKey = input.after_key;
	const includeEntities = input.include_entities;
	if (catalog !== null) {
		const rawSubset = catalog.canonical_subset ?? input.canonical_subset;
		if (!rawSubset) {
			throw new CatalogError('missing_canonical_subset', 'Catalog response must include canonical_subset');
		}
		const subset = normalizeCanonicalSubset(rawSubset);
		const catalogDet = input.detail;
		const catalogHab = input.habitat;
		return {
			canonicalSubset: subset,
			detail: catalogDet ?? null,
			habitat: catalogHab ?? null,
			entitiesInput:
				catalog.entities ??
				catalogHab?.entities ??
				[],
			visibleInput:
				input.visible_entities ??
				catalogHab?.raw_entities ??
				catalogHab?.entities ??
				catalog.entities ??
				[],
			layers: catalog.layers ?? catalogHab?.layers,
			assetMap,
			limit,
			afterKey,
			includeEntities,
			catalog,
			providedDataSnapshotHash: catalog.data_snapshot_hash,
			providedQueryHash: catalog.query_hash,
			providedTotalEntityCount: catalog.total_entity_count ?? catalogHab?.total_entity_count,
			providedCanonicalEntityCount:
				catalog.canonical_entity_count ?? catalogHab?.canonical_entity_count,
			providedOverflowCount: catalog.overflow_count ?? subset.habitat.overflow_count,
			providedTruncated: catalog.truncated,
			providedNextCursor: catalog.next_cursor,
			providedReturnedCount: catalog.returned_count
		};
	}
	const detail = input.detail;
	const habitat = input.habitat;
	if (!detail || !habitat) {
		if (input.canonical_subset) {
			const subset = normalizeCanonicalSubset(input.canonical_subset);
			return {
				canonicalSubset: subset,
				detail: null,
				habitat: null,
				entitiesInput: input.visible_entities ?? habitat?.entities ?? [],
				visibleInput: input.visible_entities ?? [],
				layers: habitat?.layers,
				assetMap,
				limit,
				afterKey,
				includeEntities,
				catalog: null,
				providedDataSnapshotHash: undefined,
				providedQueryHash: undefined,
				providedTotalEntityCount: undefined,
				providedCanonicalEntityCount: undefined,
				providedOverflowCount: undefined,
				providedTruncated: undefined,
				providedNextCursor: undefined,
				providedReturnedCount: undefined
			};
		}
		throw new CatalogError('missing_input', 'Provide { detail, habitat } or { catalog }');
	}
	let subset: CanonicalSubset;
	if (input.canonical_subset) {
		subset = normalizeCanonicalSubset(input.canonical_subset);
		const expectedArchetype = habitat.scene_archetype;
		if (isSceneArchetype(expectedArchetype) && expectedArchetype !== subset.habitat.scene_archetype) {
			throw new CatalogError(
				'archetype_mismatch',
				'habitat.scene_archetype does not match canonical_subset.habitat.scene_archetype'
			);
		}
	} else {
		subset = buildCanonicalSubsetFromApi(detail, habitat, input.visible_entities);
	}
	const rawVisible = habitat.entities
		? (input.visible_entities ?? habitat.raw_entities ?? habitat.entities)
		: rawVisibleWindow(habitat, input.visible_entities);
	return {
		canonicalSubset: subset,
		detail,
		habitat,
		entitiesInput: habitat.entities ?? rawVisible,
		visibleInput: rawVisible,
		layers: input.layers ?? habitat.layers,
		assetMap,
		limit,
		afterKey,
		includeEntities,
		catalog: null,
		providedDataSnapshotHash: detail.data_snapshot_hash ?? habitat.data_snapshot_hash,
		providedQueryHash: undefined,
		providedTotalEntityCount:
			typeof habitat.total_entity_count === 'number'
				? habitat.total_entity_count
				: undefined,
		providedCanonicalEntityCount:
			typeof habitat.canonical_entity_count === 'number' ? habitat.canonical_entity_count : undefined,
		providedOverflowCount: subset.habitat.overflow_count,
		providedTruncated: undefined,
		providedNextCursor: undefined,
		providedReturnedCount: undefined
	};
}

/** Build the Gate 1 §1.2 canonical subset object from API/catalog inputs. */
export function canonicalSubset(
	source: ComposeCatalogInput | CatalogApiResponse | CanonicalSubset
): CanonicalSubset {
	return resolveSource(source).canonicalSubset;
}

/** Canonical SHA-256 seed hex of a canonical subset or catalog input. */
export function seedHex(source: ComposeCatalogInput | CatalogApiResponse | CanonicalSubset): string {
	const subset = canonicalSubset(source);
	return sha256Hex(canonicalSubsetJson(subset));
}

/* --------------------------------------------------------------------------
 * Slot hashes, entity hashes, anchors and fallback placements
 * ------------------------------------------------------------------------ */

export function slotHash(seed: string, slotId: CatalogSlotId): string {
	return sha256Hex(`${seed}|slot|${slotId}`);
}

export function selectSlotVariant(seed: string, slotId: CatalogSlotId, candidates: readonly string[]): string {
	if (candidates.length === 0) throw new CatalogError('empty_variants', `No variants for slot ${slotId}`);
	const digest = slotHash(seed, slotId);
	const index = parseInt(digest.slice(0, 8), 16) % candidates.length;
	return candidates[index];
}

export interface EntityHash {
	hex: string;
	bytes: Uint8Array;
}

/** `sha256(seed_hex + "|entity|" + key + "|" + ordinal)` bytes. */
export function entityHash(seed: string, key: string, ordinalInSlot: number): EntityHash {
	const hex = sha256Hex(`${seed}|entity|${key}|${ordinalInSlot}`);
	return { hex, bytes: sha256Bytes(`${seed}|entity|${key}|${ordinalInSlot}`) };
}

function clamp01(value: number): number {
	return Math.min(1, Math.max(0, value));
}

interface PlacementState {
	used: Set<string>;
	zoneCounts: Map<string, number>;
	zoneOrdinals: Map<string, number>;
}

function placementState(faunaCount: number): PlacementState {
	void faunaCount;
	return { used: new Set(), zoneCounts: new Map(), zoneOrdinals: new Map() };
}

/**
 * Deterministic fauna placement rule (Gate 1 §1.3).
 *
 * Formula:
 * - `h = sha256(seed_hex + "|entity|" + key + "|" + ordinal_in_slot)` bytes h[0..5]
 * - `flip = h[0] & 1`; `variant0 = h[1] % 4`;
 *   `scale = 0.92 + (h[2]/255)*0.16`; `scale_bucket = floor((scale-0.92)/0.04)`;
 *   `tint = TINT_PALETTE[h[3] % 4]`; `phase = (h[4]/255)*2*pi`;
 *   `sub_offset = ((h[5]/255)-0.5)*0.08`; `hash_jitter = (h[5]/255)*2 - 1`.
 * - Collision probe: if `(asset_id, flip, variant, scale_bucket)` already
 *   appeared in this slot, `variant = (variant0 + probe) % 4` for
 *   `probe=1,2,...`; after exhausting four variants the flip toggles too, so
 *   identical fallback sprites never repeat verbatim.
 * - Anchor lane: `x = clamp(lane_min + ((ordinal+0.5)/max(1,count_in_zone))
 *   * (lane_max-lane_min) + sub_offset, 0, 1)`;
 *   `y = clamp(band_center + hash_jitter * band_height * 0.3, 0, 1)`.
 */
export function placeFaunaEntities(
	seed: string,
	fauna: readonly CatalogEntity[],
	assetMap?: Record<string, string>
): CatalogPlacement[] {
	const state = placementState(fauna.length);
	const zoneTotals = new Map<string, number>();
	const normalizedZones = fauna.map((entity) => anchorZone(entity.zone));
	for (let i = 0; i < fauna.length; i += 1) {
		const zone = normalizedZones[i];
		zoneTotals.set(zone, (zoneTotals.get(zone) ?? 0) + 1);
	}
	const placements: CatalogPlacement[] = [];
	for (let ordinal = 0; ordinal < fauna.length; ordinal += 1) {
		const entity = fauna[ordinal];
		const zone = normalizedZones[ordinal];
		const anchor = ZONE_ANCHORS[zone] ?? ZONE_ANCHORS.unproven;
		const hash = entityHash(seed, entity.key, ordinal);
		const h = hash.bytes;
		const flipBase = (h[0] & 1) as 0 | 1;
		const variantBase = h[1] % 4;
		const scale = 0.92 + (Number(h[2]) / 255) * 0.16;
		const scaleBucket = Math.floor((scale - 0.92) / 0.04);
		const tint = TINT_PALETTE[h[3] % TINT_PALETTE.length];
		const phase = (Number(h[4]) / 255) * 2 * Math.PI;
		const subOffset = (Number(h[5]) / 255 - 0.5) * 0.08;
		const hashJitter = (Number(h[5]) / 255) * 2 - 1;

		const specificAsset = assetMap?.[entity.key];
		const groupSprite = entity.taxon_group ? GROUP_SPRITES[entity.taxon_group] : undefined;
		const assetId = specificAsset ?? groupSprite ?? GENERIC_TAXON_SPRITE;
		const assetKind: 'curated' | 'group' | 'generic' = specificAsset
			? 'curated'
			: groupSprite
				? 'group'
				: 'generic';
		const isFallback = specificAsset === undefined;
		const groupRepresentative = isFallback;

		let flip: 0 | 1 = flipBase;
		let variant = variantBase;
		let probe = 0;
		let collisionKey = `${assetId}|${flip}|${variant}|${scaleBucket}`;
		while (state.used.has(collisionKey)) {
			probe += 1;
			if (probe >= 8) {
				throw new CatalogError(
					'placement_exhausted',
					`Fallback sprite variants exhausted for ${assetId} at scale bucket ${scaleBucket}`
				);
			}
			variant = (variantBase + probe) % 4;
			flip = ((flipBase + Math.floor(probe / 4)) & 1) as 0 | 1;
			collisionKey = `${assetId}|${flip}|${variant}|${scaleBucket}`;
		}
		state.used.add(collisionKey);

		const ordinalInZone = state.zoneOrdinals.get(zone) ?? 0;
		state.zoneOrdinals.set(zone, ordinalInZone + 1);
		const countInZone = Math.max(1, zoneTotals.get(zone) ?? 1);
		const x = clamp01(
			anchor.lane_min +
				((ordinalInZone + 0.5) / countInZone) * (anchor.lane_max - anchor.lane_min) +
				subOffset
		);
		const bandCenter = (anchor.band_min + anchor.band_max) / 2;
		const bandHeight = anchor.band_max - anchor.band_min;
		const y = clamp01(bandCenter + hashJitter * bandHeight * 0.3);

		placements.push({
			key: entity.key,
			asset_id: assetId,
			asset_kind: assetKind,
			is_fallback: isFallback,
			group_representative: groupRepresentative,
			placard_note_tr: groupRepresentative ? 'grup temsili — tür çizimi değildir' : null,
			flip,
			variant,
			scale,
			scale_bucket: scaleBucket,
			tint,
			phase,
			sub_offset: subOffset,
			zone,
			vertical_layer: anchor.vertical_layer,
			anchor: { x, y },
			collision_probe: probe
		});
	}
	return placements;
}

function anchorZone(zone: string | null | undefined): string {
	const normalized = zone || 'unproven';
	return normalized in ZONE_ANCHORS ? normalized : 'unproven';
}

/* --------------------------------------------------------------------------
 * Entity dedupe and evidence links
 * ------------------------------------------------------------------------ */

function encodePathSegment(value: string): string {
	// Match Python urllib.parse.quote(value, safe='') closely for entity keys.
	return encodeURIComponent(value).replace(/[!'()*]/g, (char) => `%${char.charCodeAt(0).toString(16).toUpperCase()}`);
}

function entityEvidencePath(bodyId: number, key: string): string {
	return `/api/v1/water-bodies/${bodyId}/habitat/entities/${encodePathSegment(key)}/evidence`;
}

/**
 * Deduplicate API rows by `key` into one clickable node per entity.
 *
 * Preserves the first row's zone/metadata, sums evidence counts and visible
 * rows, keeps sparse true only when every contributing row is sparse, and
 * sorts by `(-evidence_count, key)`. Canonical server rows (already carrying
 * `visible_rows` / `evidence_count_sum`) are not double-counted.
 */
export function canonicalizeEntities(
	entities: readonly HabitatEntityInput[],
	bodyId?: number | null
): CatalogEntity[] {
	const grouped = new Map<string, CatalogEntity & { _all_sparse: boolean }>();
	const order: string[] = [];
	for (const raw of entities) {
		if (!raw || typeof raw.key !== 'string' || raw.key.length === 0) continue;
		const key = raw.key;
		const rowVisible = Number.isFinite(raw.visible_rows ?? NaN) ? Math.max(1, Number(raw.visible_rows)) : 1;
		const rowEvidence = Number(
			raw.evidence_count_sum ?? raw.evidence_count ?? 0
		);
		const safeEvidence = Number.isFinite(rowEvidence) && rowEvidence > 0 ? rowEvidence : 0;
		const rowSparse = raw.sparse === true;
		const existing = grouped.get(key);
		if (!existing) {
			const evidenceLink =
				typeof raw.evidence_link === 'string' && raw.evidence_link.length > 0
					? raw.evidence_link
					: safeEvidence > 0 && typeof bodyId === 'number'
						? entityEvidencePath(bodyId, key)
						: null;
			grouped.set(key, {
				key,
				kind: String(raw.kind ?? ''),
				zone: raw.zone || 'unproven',
				name_tr: raw.name_tr ?? null,
				scientific_name: raw.scientific_name ?? null,
				evidence_count: safeEvidence,
				evidence_count_sum: safeEvidence,
				visible_rows: rowVisible,
				sparse: rowSparse,
				scene_effect: raw.scene_effect ?? null,
				taxon_group: raw.taxon_group ?? null,
				evidence_link: evidenceLink,
				_all_sparse: rowSparse
			});
			order.push(key);
			continue;
		}
		existing.visible_rows += rowVisible;
		existing.evidence_count_sum += safeEvidence;
		existing.evidence_count = existing.evidence_count_sum;
		existing._all_sparse = existing._all_sparse && rowSparse;
		existing.sparse = existing._all_sparse;
		if (existing.scene_effect === null && raw.scene_effect != null) {
			existing.scene_effect = raw.scene_effect;
		}
		if (existing.taxon_group === null && raw.taxon_group != null) {
			existing.taxon_group = raw.taxon_group;
		}
		if (existing.evidence_link === null && existing.evidence_count_sum > 0) {
			if (typeof raw.evidence_link === 'string' && raw.evidence_link.length > 0) {
				existing.evidence_link = raw.evidence_link;
			} else if (typeof bodyId === 'number') {
				existing.evidence_link = entityEvidencePath(bodyId, key);
			}
		}
		if (existing.evidence_count_sum <= 0) existing.evidence_link = null;
	}
	const result = order.map((key) => {
		const item = grouped.get(key)!;
		const { _all_sparse, ...rest } = item;
		void _all_sparse;
		return rest;
	});
	result.sort((a, b) => {
		if (b.evidence_count !== a.evidence_count) return b.evidence_count - a.evidence_count;
		return a.key < b.key ? -1 : a.key > b.key ? 1 : 0;
	});
	return result;
}

/* --------------------------------------------------------------------------
 * Key cursor pagination (v=1 base64url, matches G2-1)
 * ------------------------------------------------------------------------ */

const BASE64URL_ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';
const CURSOR_VERSION = 1;

function bytesToBase64Url(bytes: Uint8Array): string {
	let out = '';
	for (let i = 0; i < bytes.length; i += 3) {
		const b0 = bytes[i];
		const b1 = i + 1 < bytes.length ? bytes[i + 1] : 0;
		const b2 = i + 2 < bytes.length ? bytes[i + 2] : 0;
		out += BASE64URL_ALPHABET[b0 >> 2];
		out += BASE64URL_ALPHABET[((b0 & 3) << 4) | (b1 >> 4)];
		if (i + 1 < bytes.length) out += BASE64URL_ALPHABET[((b1 & 15) << 2) | (b2 >> 6)];
		if (i + 2 < bytes.length) out += BASE64URL_ALPHABET[b2 & 63];
	}
	return out;
}

function base64UrlToBytes(value: string): Uint8Array {
	const cleaned = value.replace(/=+$/, '');
	if (cleaned.length % 4 === 1) throw new CatalogError('invalid_cursor', 'Invalid base64url cursor');
	const output: number[] = [];
	for (let i = 0; i < cleaned.length; i += 4) {
		const chunk = cleaned.slice(i, i + 4);
		const vals: number[] = [];
		for (const char of chunk) {
			const idx = BASE64URL_ALPHABET.indexOf(char);
			if (idx < 0) throw new CatalogError('invalid_cursor', 'Invalid base64url cursor');
			vals.push(idx);
		}
		const b0 = (vals[0] << 2) | (vals[1] >> 4);
		output.push(b0 & 255);
		if (vals.length >= 3) {
			const b1 = ((vals[1] & 15) << 4) | (vals[2] >> 2);
			output.push(b1 & 255);
		}
		if (vals.length >= 4) {
			const b2 = ((vals[2] & 3) << 6) | vals[3];
			output.push(b2 & 255);
		}
	}
	return new Uint8Array(output);
}

function isValidEntityKey(value: unknown): value is string {
	if (typeof value !== 'string' || value.length === 0 || value.length > 300) return false;
	if (value !== value.trim()) return false;
	for (const char of value) {
		if (char.charCodeAt(0) < 32) return false;
	}
	const separator = value.indexOf(':');
	if (separator <= 0) return false;
	const prefix = value.slice(0, separator);
	const suffix = value.slice(separator + 1);
	return ['env', 'taxon', 'feature', 'trait'].includes(prefix) && suffix.length > 0;
}

export function encodeKeyCursor(key: string): string {
	if (!isValidEntityKey(key)) throw new CatalogError('invalid_key', `Invalid entity key: ${key}`);
	const payload = canonicalJson({ v: CURSOR_VERSION, key });
	return bytesToBase64Url(UTF8_ENCODER.encode(payload));
}

export function decodeAfterKey(afterKey: string | null | undefined): string | null {
	if (afterKey === null || afterKey === undefined) return null;
	if (typeof afterKey !== 'string' || afterKey.length === 0 || afterKey.length > 512) {
		throw new CatalogError('invalid_cursor', 'Geçersiz after_key');
	}
	if (afterKey.includes(':')) {
		if (isValidEntityKey(afterKey)) return afterKey;
		throw new CatalogError('invalid_cursor', 'Geçersiz after_key');
	}
	let payload: unknown;
	try {
		payload = JSON.parse(UTF8_DECODER.decode(base64UrlToBytes(afterKey)));
	} catch (error) {
		if (error instanceof CatalogError) throw error;
		throw new CatalogError('invalid_cursor', 'Geçersiz after_key');
	}
	if (!isObject(payload) || payload.v !== CURSOR_VERSION || !isValidEntityKey(payload.key)) {
		throw new CatalogError('invalid_cursor', 'Geçersiz after_key');
	}
	return payload.key;
}

export interface PagedEntities {
	entities: CatalogEntity[];
	returned_count: number;
	truncated: boolean;
	next_cursor: string | null;
}

export function paginateCanonicalEntities(
	entities: readonly CatalogEntity[],
	afterKey?: string | null,
	limit: number = HABITAT_MAX_ENTITIES,
	includeEntities: boolean = true
): PagedEntities {
	if (!Number.isInteger(limit) || limit < 1 || limit > HABITAT_MAX_ENTITIES) {
		throw new CatalogError('invalid_limit', `limit must be an integer in [1, ${HABITAT_MAX_ENTITIES}]`);
	}
	if (!includeEntities) {
		return { entities: [], returned_count: 0, truncated: false, next_cursor: null };
	}
	const cursorKey = decodeAfterKey(afterKey);
	let start = 0;
	if (cursorKey !== null) {
		const index = entities.findIndex((item) => item.key === cursorKey);
		if (index < 0) throw new CatalogError('unknown_cursor', 'Bilinmeyen imleç');
		start = index + 1;
	}
	const page = entities.slice(start, start + limit);
	const remaining = start + page.length < entities.length;
	const nextCursor = remaining && page.length > 0 ? encodeKeyCursor(page[page.length - 1].key) : null;
	return { entities: page, returned_count: page.length, truncated: remaining, next_cursor: nextCursor };
}

/* --------------------------------------------------------------------------
 * Depth formatting and slot construction
 * ------------------------------------------------------------------------ */

function fmtNumTr(value: number): string {
	let text = value.toFixed(1);
	if (text.endsWith('.0')) text = text.slice(0, -2);
	return text.replace('.', ',');
}

function nominalBands(): { K1: string; K2: string; K3: string } {
	const label = '(gösterim ekseni — kanıtlanmış derinlik yok; nominal 10 m)';
	const k1 = NOMINAL_DISPLAY_MAX_DEPTH_M * 0.25;
	const k2 = NOMINAL_DISPLAY_MAX_DEPTH_M * 0.65;
	return {
		K1: `0–${fmtNumTr(k1)} m ${label}`,
		K2: `${fmtNumTr(k1)}–${fmtNumTr(k2)} m ${label}`,
		K3: `${fmtNumTr(k2)}–${fmtNumTr(NOMINAL_DISPLAY_MAX_DEPTH_M)} m ${label}`
	};
}

function flowBandsPercent(): { K1: string; K2: string; K3: string } {
	return { K1: '%0–25', K2: '%25–65', K3: '%65–100' };
}

function scaledBands(maxDepth: number): { K1: string; K2: string; K3: string } {
	const dText = fmtNumTr(maxDepth);
	const k1 = fmtNumTr(maxDepth * 0.25);
	const k2 = fmtNumTr(maxDepth * 0.65);
	return {
		K1: `0–${k1} m (0.25×${dText}; gösterim ekseni)`,
		K2: `${k1}–${k2} m (0.25–0.65×${dText}; gösterim ekseni)`,
		K3: `${k2}–${dText} m (0.65–1.0×${dText}; gösterim ekseni)`
	};
}

function sanitizeDepthEvidence(raw: DepthEvidenceInput | null | undefined): DepthEvidenceInput | null {
	if (!raw) return null;
	const out: DepthEvidenceInput = {
		paper_id: raw.paper_id ?? null,
		page_no: raw.page_no ?? null,
		extraction_method: raw.extraction_method ?? null
	};
	if (raw.measurement_id !== undefined) out.measurement_id = raw.measurement_id;
	if (raw.value_si !== undefined) out.value_si = raw.value_si;
	if (raw.unit_si !== undefined) out.unit_si = raw.unit_si;
	if (raw.quote_span !== undefined) out.quote_span = raw.quote_span;
	if (raw.confidence !== undefined) out.confidence = raw.confidence;
	if (raw.evidence_link !== undefined) out.evidence_link = raw.evidence_link;
	return out;
}

function cloneLayers(layers: CatalogLayerSummary[] | undefined): CatalogLayerSummary[] | undefined {
	if (!Array.isArray(layers)) return undefined;
	return layers.map((layer) => {
		const copy: CatalogLayerSummary = {
			layer: String(layer.layer),
			entity_count: Number(layer.entity_count ?? 0)
		};
		if (typeof layer.has_data === 'boolean') copy.has_data = layer.has_data;
		if (Array.isArray(layer.zones)) {
			copy.zones = layer.zones.map((zone) => {
				const zoneCopy: { zone: string; entity_count: number; has_data?: boolean } = {
					zone: String(zone.zone),
					entity_count: Number(zone.entity_count ?? 0)
				};
				if (typeof zone.has_data === 'boolean') zoneCopy.has_data = zone.has_data;
				return zoneCopy;
			});
		}
		return copy;
	});
}

function buildSlots(
	archetype: SceneArchetype,
	seed: string,
	canonicalEntities: readonly CatalogEntity[],
	depth: {
		max_depth_m: number | null;
		corroborated: boolean;
		evidence_count_for_chosen: number | null;
		evidence: DepthEvidenceInput | null;
	},
	subset: CanonicalSubset,
	assetMap?: Record<string, string>
): CatalogSlots {
	const keys = new Set(canonicalEntities.map((item) => item.key));
	const envEntities = canonicalEntities
		.filter((item) => VALID_ENV_KEYS.has(item.key))
		.map((item) => item.key);

	const floraEntities: string[] = [];
	if (keys.has('feature:reed_bed')) floraEntities.push('feature:reed_bed');
	for (const item of canonicalEntities) {
		if (item.kind === 'taxon' && item.taxon_group === 'flora' && !floraEntities.includes(item.key)) {
			floraEntities.push(item.key);
		}
	}
	const faunaEntities = canonicalEntities.filter((item) => item.kind === 'taxon');
	const faunaKeys = faunaEntities.map((item) => item.key);
	const shorelineEntities = ['feature:island', 'feature:river_mouth'].filter((key) => keys.has(key));
	const benthicEntities = keys.has('feature:microbialite') ? ['feature:microbialite'] : [];

	const skyVariant = selectSlotVariant(seed, 'sky_atmosphere', SKY_VARIANTS[archetype]);
	const surfaceVariant = selectSlotVariant(seed, 'water_surface_fx', SURFACE_VARIANTS[archetype]);
	const benthicVariant = selectSlotVariant(seed, 'benthic_substrate', BENTHIC_VARIANTS[archetype]);
	const surfaceDigest = slotHash(seed, 'water_surface_fx');
	const surfacePhase = (parseInt(surfaceDigest.slice(0, 2), 16) / 255) * 2 * Math.PI;
	const basinTone: 'cool' | 'warm' | null =
		subset.water_body.basin !== null && subset.water_body.basin !== ''
			? parseInt(sha256Hex(`${seed}|basin|sky_atmosphere`).slice(0, 8), 16) % 2 === 0
				? 'cool'
				: 'warm'
			: null;

	let maxDepth = depth.max_depth_m;
	if (maxDepth !== null && !(typeof maxDepth === 'number' && Number.isFinite(maxDepth))) maxDepth = null;
	let axisMode: DepthAxisMode;
	if (archetype === 'river' || archetype === 'wetland') {
		axisMode = 'flow_cross_section';
	} else if (depth.corroborated && maxDepth !== null && maxDepth > 0) {
		axisMode = 'scaled_corroborated';
	} else {
		axisMode = 'nominal_absent';
	}
	const metricalAxis = axisMode === 'scaled_corroborated';
	let bandsM: { K1: string; K2: string; K3: string } | null = null;
	let bandsPercent: { K1: string; K2: string; K3: string } | null = null;
	if (axisMode === 'scaled_corroborated' && maxDepth !== null && maxDepth > 0) {
		bandsM = scaledBands(maxDepth);
	} else if (axisMode === 'nominal_absent') {
		bandsM = nominalBands();
	} else {
		bandsPercent = flowBandsPercent();
	}

	const depthEmptyState =
		axisMode === 'flow_cross_section'
			? 'Akış kesiti — K1/K2/K3 yüzdesel banttır; metre etiketi taşımaz, sahte batimetri çizilmez.'
			: axisMode === 'nominal_absent'
				? 'Kanıtlanmış derinlik yok — 10 m nominal gösterim ekseni; metre değeri iddiası taşımaz.'
				: 'Ölçek yalnız corroborated max_depth_m değerinden; “Fotik” katman adıdır, ölçülmüş fotik derinlik değildir.';
	const depthNote =
		axisMode === 'flow_cross_section'
			? 'Akış kesiti; kanıtlı en derin ölçüm varsa yalnız rozet olarak gösterilir, kesit geometrisine çevrilmez.'
			: axisMode === 'nominal_absent'
				? 'Corroborated derinlik yok; 10 m gösterim ekseni “kanıtlanmış derinlik yok” etiketiyle nominaldir.'
				: 'Ölçek yalnız corroborated max_depth_m değerinden; “Fotik” katman adıdır, ölçülmüş fotik derinlik değildir.';

	const slots: CatalogSlots = {
		sky_atmosphere: {
			id: 'sky_atmosphere',
			index: 1,
			variant: skyVariant,
			climate_data: 'absent',
			modifiers: keys.has('trait:no_winter_freeze') ? ['trait:no_winter_freeze'] : [],
			entities: [],
			empty: false,
			empty_state_tr:
				'İklim verisi yok — görsel atmosfer yalnız arketip ve havza adından türetilmiştir; ölçüm iddiası değildir.',
			note_tr:
				'İklim tablosu yok; kış buzsuzluğu yalnız kanıtlı trait:no_winter_freeze ile bağlanır.',
			basin_tone: basinTone
		},
		shoreline_landform: {
			id: 'shoreline_landform',
			index: 2,
			variant: archetype,
			entities: shorelineEntities,
			modifiers: keys.has('trait:soda_lake') ? ['trait:soda_lake'] : [],
			empty: shorelineEntities.length === 0,
			empty_state_tr:
				'Kanıtlı kıyı öğesi yok — yerbiçimi arketipin şematik kesitidir; ölçülmüş kıyı morfolojisi değildir.',
			note_tr:
				'Ada ve akarsu ağzı yalnız kanıtlı feature satırlarıdır; kıyı morfolojisi şematiktir.'
		},
		water_surface_fx: {
			id: 'water_surface_fx',
			index: 3,
			variant: surfaceVariant,
			modifiers: [],
			entities: [],
			empty: false,
			empty_state_tr: 'Yüzey efekti dekoratiftir; tür, kirlilik veya akış ölçümü iddia etmez.',
			note_tr: 'Dekoratif yüzey efekti; ölçüm/olay iddiası yok.',
			phase: surfacePhase
		},
		photic_flora: {
			id: 'photic_flora',
			index: 4,
			variant: 'evidenced_reedbed_fringe',
			entities: floraEntities,
			modifiers: [],
			empty: floraEntities.length === 0,
			empty_state_tr:
				'Bu su kütlesi için kanıtlı flora öğesi kayıtta yok — uydurma saz/bentik bitki çizilmez.',
			note_tr: 'Yalnız kanıtlı feature:reed_bed veya doğrulanmış taxon_group=flora varlıkları.'
		},
		fauna_entities: {
			id: 'fauna_entities',
			index: 5,
			variant: 'evidenced_only',
			entities: faunaKeys,
			modifiers: keys.has('trait:endemic_fish') ? ['trait:endemic_fish'] : [],
			empty: faunaKeys.length === 0,
			empty_state_tr:
				'Bu snapshot’ta kanıtlı takson varlığı yok — uydurma tür çizilmez; kanıtlı çevre öğeleri ve ölçüm şamandıraları görünür kalır.',
			note_tr:
				'Yalnız kind=taxon scene-eligible varlıklar; trait:endemic_fish olgu placard’ıdır.',
			nodes: placeFaunaEntities(seed, faunaEntities, assetMap)
		},
		benthic_substrate: {
			id: 'benthic_substrate',
			index: 6,
			variant: benthicVariant,
			entities: benthicEntities,
			modifiers: keys.has('trait:microbialite_field') ? ['trait:microbialite_field'] : [],
			empty: benthicEntities.length === 0,
			empty_state_tr:
				'Bu su kütlesi için kanıtlı bentik öğe yok — zemin yalnız şematik arketip varyantıdır.',
			note_tr: 'Mikrobiyalit ve alanı yalnız kanıtlıysa bağlanır; zemin şematiktir.',
			schematic_note_tr: 'şematik zemin — jeolojik/batimetrik ölçüm değildir'
		},
		depth_optics: {
			id: 'depth_optics',
			index: 7,
			default_variant: 'honest_layer_buoys',
			axis_mode: axisMode,
			metrical_axis: metricalAxis,
			max_depth_m: maxDepth,
			corroborated: depth.corroborated,
			evidence_count_for_chosen: depth.evidence_count_for_chosen,
			bands_m: bandsM,
			...(bandsPercent ? { bands_percent: bandsPercent } : {}),
			environment_entities: envEntities,
			modifiers: [],
			entities: [],
			empty: false,
			empty_state_tr: depthEmptyState,
			note_tr: depthNote,
			evidence: depth.evidence
		}
	};
	return slots;
}

/* --------------------------------------------------------------------------
 * Compose / build
 * ------------------------------------------------------------------------ */

export function catalogByteLength(catalog: unknown): number {
	return UTF8_ENCODER.encode(JSON.stringify(catalog)).length;
}

function assembleCatalog(
	resolved: ResolvedSource,
	subset: CanonicalSubset,
	seed: string,
	canonical: CatalogEntity[],
	paged: PagedEntities,
	depth: {
		max_depth_m: number | null;
		corroborated: boolean;
		evidence_count_for_chosen: number | null;
		evidence: DepthEvidenceInput | null;
	}
): Catalog {
	const archetype = subset.habitat.scene_archetype;
	const slots = buildSlots(archetype, seed, canonical, depth, subset, resolved.assetMap);
	const layers = cloneLayers(resolved.layers);
	const catalog: Catalog = {
		schema: CATALOG_SCHEMA,
		schema_version: CATALOG_SCHEMA_VERSION,
		seed_hex: seed,
		canonical_subset: subset,
		scene_archetype: archetype,
		depth_regime: slots.depth_optics.axis_mode,
		slots,
		entities: paged.entities,
		total_entity_count:
			resolved.providedTotalEntityCount ??
			subset.habitat.visible_entity_count + subset.habitat.overflow_count,
		canonical_entity_count: resolved.providedCanonicalEntityCount ?? canonical.length,
		returned_count: paged.returned_count,
		truncated: paged.truncated,
		overflow_count: resolved.providedOverflowCount ?? subset.habitat.overflow_count,
		next_cursor: paged.next_cursor
	};
	if (layers) catalog.layers = layers;
	if (resolved.providedDataSnapshotHash) catalog.data_snapshot_hash = resolved.providedDataSnapshotHash;
	if (resolved.providedQueryHash) catalog.query_hash = resolved.providedQueryHash;
	enforceCatalogSize(catalog);
	return catalog;
}

function enforceCatalogSize(catalog: Catalog): void {
	if (catalogByteLength(catalog) <= MAX_CATALOG_BYTES) return;
	while (catalog.entities.length > 0 && catalogByteLength(catalog) > MAX_CATALOG_BYTES) {
		const drop = Math.max(1, Math.floor(catalog.entities.length / 8));
		const kept = catalog.entities.slice(0, Math.max(0, catalog.entities.length - drop));
		if (kept.length === 0) {
			catalog.entities = [];
			catalog.truncated = catalog.canonical_entity_count > 0;
			catalog.next_cursor = null;
		} else {
			catalog.entities = kept;
			catalog.truncated = true;
			catalog.next_cursor = encodeKeyCursor(kept[kept.length - 1].key);
		}
		catalog.returned_count = catalog.entities.length;
	}
	if (catalogByteLength(catalog) > MAX_CATALOG_BYTES) {
		throw new CatalogError('catalog_too_large', `Catalog exceeds ${MAX_CATALOG_BYTES} bytes`);
	}
}

function resolveDepth(
	resolved: ResolvedSource,
	subset: CanonicalSubset
): {
	max_depth_m: number | null;
	corroborated: boolean;
	evidence_count_for_chosen: number | null;
	evidence: DepthEvidenceInput | null;
} {
	const detail = resolved.detail;
	const catalog = resolved.catalog;
	const canonicalDepth = subset.depth;
	if (detail) {
		let corroborated = false;
		if (typeof detail.max_depth_corroborated === 'boolean') {
			corroborated = detail.max_depth_corroborated;
		} else if (detail.depth_regime === 'scaled_corroborated') {
			corroborated = true;
		}
		const maxDepth =
			detail.max_depth_m !== undefined ? nullableNumber(detail.max_depth_m) : canonicalDepth.max_depth_m;
		const evidenceCount =
			typeof detail.max_depth_evidence_count === 'number' && Number.isFinite(detail.max_depth_evidence_count)
				? detail.max_depth_evidence_count
				: null;
		return {
			max_depth_m: maxDepth,
			corroborated,
			evidence_count_for_chosen: evidenceCount,
			evidence: sanitizeDepthEvidence(detail.max_depth_evidence)
		};
	}
	const slotMeta = isObject(catalog?.slots?.depth_optics)
		? (catalog.slots.depth_optics as Record<string, unknown>)
		: null;
	const catalogCorroborated =
		typeof slotMeta?.corroborated === 'boolean'
			? slotMeta.corroborated
			: catalog?.depth_regime === 'scaled_corroborated' ||
				(slotMeta?.metrical_axis === true && slotMeta?.axis_mode === 'scaled_corroborated');
	const evidenceCount =
		typeof slotMeta?.evidence_count_for_chosen === 'number' &&
		Number.isFinite(slotMeta.evidence_count_for_chosen)
			? slotMeta.evidence_count_for_chosen
			: null;
	const evidenceFromSlot = slotMeta && isObject(slotMeta.evidence) ? (slotMeta.evidence as DepthEvidenceInput) : null;
	return {
		max_depth_m: canonicalDepth.max_depth_m,
		corroborated: catalogCorroborated,
		evidence_count_for_chosen: evidenceCount,
		evidence: sanitizeDepthEvidence(
			evidenceFromSlot ?? (canonicalDepth.evidence ? { ...canonicalDepth.evidence } : null)
		)
	};
}

function resolveCompose(
	input: ComposeCatalogInput | CatalogApiResponse | CanonicalSubset,
	habitatMaybe?: HabitatResponse,
	optionsMaybe?: ComposeOptions
): Catalog {
	let wrapped: ComposeCatalogInput | CatalogApiResponse | CanonicalSubset;
	if (habitatMaybe !== undefined) {
		wrapped = {
			detail: input as WaterBodyDetailResponse,
			habitat: habitatMaybe,
			...(optionsMaybe ?? {})
		};
	} else if (isObject(input) && (input as ComposeCatalogInput).detail !== undefined && isObject((input as ComposeCatalogInput).detail)) {
		wrapped = extractCompose(input as ComposeCatalogInput);
	} else {
		wrapped = input as ComposeCatalogInput | CatalogApiResponse | CanonicalSubset;
	}
	const resolved = resolveSource(wrapped);
	const subset = resolved.canonicalSubset;
	const seed = sha256Hex(canonicalSubsetJson(subset));
	const sourceCatalog = resolved.catalog;
	if (sourceCatalog?.seed_hex && sourceCatalog.seed_hex !== seed) {
		throw new CatalogError('seed_mismatch', 'Server seed_hex does not match recomputed canonical_subset seed');
	}
	if (resolved.habitat?.scene_archetype && resolved.habitat.scene_archetype !== subset.habitat.scene_archetype) {
		throw new CatalogError(
			'archetype_mismatch',
			'habitat.scene_archetype does not match canonical_subset.habitat.scene_archetype'
		);
	}
	if (sourceCatalog?.scene_archetype && sourceCatalog.scene_archetype !== subset.habitat.scene_archetype) {
		throw new CatalogError(
			'archetype_mismatch',
			'catalog.scene_archetype does not match canonical_subset.habitat.scene_archetype'
		);
	}
	const bodyId = subset.water_body.id;
	const canonical = canonicalizeEntities(resolved.entitiesInput, bodyId);
	const depth = resolveDepth(resolved, subset);

	const hasExplicitPaging =
		resolved.limit !== undefined ||
		resolved.afterKey !== undefined ||
		resolved.includeEntities !== undefined;
	let paged: PagedEntities;
	if (sourceCatalog && !hasExplicitPaging) {
		// Preserve server pagination when normalizing a G2-1 /catalog response.
		const entities = canonical;
		const truncated = Boolean(sourceCatalog.truncated);
		const nextCursor = sourceCatalog.next_cursor ?? null;
		paged = {
			entities,
			returned_count: entities.length,
			truncated,
			next_cursor: nextCursor
		};
	} else {
		paged = paginateCanonicalEntities(
			canonical,
			resolved.afterKey ?? null,
			resolved.limit ?? HABITAT_MAX_ENTITIES,
			resolved.includeEntities ?? true
		);
	}
	return assembleCatalog(resolved, subset, seed, canonical, paged, depth);
}

/** Compose the deterministic seven-slot catalog from API or catalog response data. */
export function composeCatalog(input: ComposeCatalogInput | CatalogApiResponse | CanonicalSubset): Catalog;
export function composeCatalog(
	detail: WaterBodyDetailResponse,
	habitat: HabitatResponse,
	options?: ComposeOptions
): Catalog;
export function composeCatalog(
	input: ComposeCatalogInput | CatalogApiResponse | CanonicalSubset | WaterBodyDetailResponse,
	habitatMaybe?: HabitatResponse,
	optionsMaybe?: ComposeOptions
): Catalog {
	return resolveCompose(input, habitatMaybe, optionsMaybe);
}

export const buildCatalog: typeof composeCatalog = composeCatalog;

/* --------------------------------------------------------------------------
 * Validation
 * ------------------------------------------------------------------------ */

function isHex64(value: unknown): value is string {
	return typeof value === 'string' && /^[0-9a-f]{64}$/.test(value);
}

function validateCanonicalSubsetShape(raw: unknown, path: string, errors: string[]): CanonicalSubset | null {
	if (!isObject(raw)) {
		errors.push(`${path}: canonical_subset must be an object`);
		return null;
	}
	const allowedRoot = ['schema_version', 'water_body', 'depth', 'habitat'];
	checkExactKeys(raw, allowedRoot, path, errors);
	if (raw.schema_version !== CATALOG_SCHEMA_VERSION) {
		errors.push(`${path}.schema_version: expected ${CATALOG_SCHEMA_VERSION}`);
	}
	const wb = raw.water_body;
	if (!isObject(wb)) {
		errors.push(`${path}.water_body: must be an object`);
	} else {
		checkExactKeys(
			wb,
			['id', 'name_tr', 'type', 'basin', 'lat', 'lon', 'area_km2'],
			`${path}.water_body`,
			errors
		);
		if (typeof wb.id !== 'number' || !Number.isInteger(wb.id)) errors.push(`${path}.water_body.id: integer required`);
		if (typeof wb.name_tr !== 'string') errors.push(`${path}.water_body.name_tr: string required`);
		if (typeof wb.type !== 'string') errors.push(`${path}.water_body.type: string required`);
		if (wb.basin !== null && typeof wb.basin !== 'string') errors.push(`${path}.water_body.basin: string|null required`);
		for (const field of ['lat', 'lon', 'area_km2'] as const) {
			if (wb[field] !== null && typeof wb[field] !== 'number') {
				errors.push(`${path}.water_body.${field}: number|null required`);
			}
		}
	}
	const depth = raw.depth;
	if (!isObject(depth)) {
		errors.push(`${path}.depth: must be an object`);
	} else {
		checkExactKeys(depth, ['max_depth_m', 'evidence'], `${path}.depth`, errors);
		if (depth.max_depth_m !== null && typeof depth.max_depth_m !== 'number') {
			errors.push(`${path}.depth.max_depth_m: number|null required`);
		}
		if (depth.evidence !== null) {
			if (!isObject(depth.evidence)) {
				errors.push(`${path}.depth.evidence: object|null required`);
			} else {
				checkExactKeys(
					depth.evidence,
					['paper_id', 'page_no', 'extraction_method'],
					`${path}.depth.evidence`,
					errors
				);
			}
		}
	}
	const habitat = raw.habitat;
	if (!isObject(habitat)) {
		errors.push(`${path}.habitat: must be an object`);
	} else {
		checkExactKeys(
			habitat,
			['scene_archetype', 'overflow_count', 'visible_entity_count', 'entity_signature_sha256'],
			`${path}.habitat`,
			errors
		);
		if (!isSceneArchetype(habitat.scene_archetype)) {
			errors.push(`${path}.habitat.scene_archetype: unknown archetype`);
		}
		for (const field of ['overflow_count', 'visible_entity_count'] as const) {
			if (typeof habitat[field] !== 'number' || !Number.isInteger(habitat[field])) {
				errors.push(`${path}.habitat.${field}: integer required`);
			}
		}
		if (!isHex64(habitat.entity_signature_sha256)) {
			errors.push(`${path}.habitat.entity_signature_sha256: sha256 hex required`);
		}
	}
	if (errors.length > 0) return null;
	try {
		return normalizeCanonicalSubset(raw);
	} catch (error) {
		errors.push(`${path}: ${error instanceof Error ? error.message : String(error)}`);
		return null;
	}
}

function checkExactKeys(obj: Record<string, unknown>, allowed: readonly string[], path: string, errors: string[]): void {
	const keys = Object.keys(obj);
	for (const key of keys) {
		if (!allowed.includes(key)) errors.push(`${path}: unexpected key ${key}`);
	}
	for (const key of allowed) {
		if (!(key in obj)) errors.push(`${path}: missing key ${key}`);
	}
}

function validateSlotFields(
	slotId: CatalogSlotId,
	slot: unknown,
	archetype: SceneArchetype,
	path: string,
	errors: string[]
): void {
	if (!isObject(slot)) {
		errors.push(`${path}: slot must be an object`);
		return;
	}
	const allowed = [
		'id',
		'index',
		'variant',
		'default_variant',
		'entities',
		'modifiers',
		'empty',
		'empty_state_tr',
		'note_tr',
		'climate_data',
		'basin_tone',
		'phase',
		'axis_mode',
		'metrical_axis',
		'max_depth_m',
		'corroborated',
		'evidence_count_for_chosen',
		'bands_m',
		'bands_percent',
		'environment_entities',
		'evidence',
		'nodes',
		'schematic_note_tr'
	];
	for (const key of Object.keys(slot)) {
		if (!allowed.includes(key)) errors.push(`${path}: unexpected slot field ${key}`);
	}
	if (slot.id !== undefined && slot.id !== slotId) errors.push(`${path}.id: expected ${slotId}`);
	if (typeof slot.index !== 'number' || !Number.isInteger(slot.index)) {
		errors.push(`${path}.index: integer required`);
	}
	const requireStringArray = (field: string): string[] | null => {
		const value = slot[field];
		if (!Array.isArray(value) || value.some((item) => typeof item !== 'string')) {
			errors.push(`${path}.${field}: string array required`);
			return null;
		}
		return value as string[];
	};
	const requireModifiers = (): void => {
		requireStringArray('modifiers');
	};
	const requireToggle = (): void => {
		if (typeof slot.empty !== 'boolean') errors.push(`${path}.empty: boolean required`);
	};

	switch (slotId) {
		case 'sky_atmosphere': {
			if (typeof slot.variant !== 'string' || !SKY_VARIANTS[archetype].includes(slot.variant)) {
				errors.push(`${path}.variant: must be a ${archetype} sky variant`);
			}
			if (slot.climate_data !== 'absent') errors.push(`${path}.climate_data: must be "absent"`);
			requireStringArray('entities');
			requireModifiers();
			requireToggle();
			if (slot.basin_tone !== undefined && slot.basin_tone !== null && slot.basin_tone !== 'cool' && slot.basin_tone !== 'warm') {
				errors.push(`${path}.basin_tone: cool|warm|null required`);
			}
			break;
		}
		case 'shoreline_landform': {
			if (slot.variant !== archetype) errors.push(`${path}.variant: must equal scene_archetype ${archetype}`);
			const entities = requireStringArray('entities');
			requireModifiers();
			requireToggle();
			if (entities && typeof slot.empty === 'boolean' && slot.empty !== (entities.length === 0)) {
				errors.push(`${path}.empty: must equal entities.length === 0`);
			}
			if (slot.empty === true && (typeof slot.empty_state_tr !== 'string' || !slot.empty_state_tr)) {
				errors.push(`${path}.empty_state_tr: honest note required when empty`);
			}
			break;
		}
		case 'water_surface_fx': {
			if (typeof slot.variant !== 'string' || !SURFACE_VARIANTS[archetype].includes(slot.variant)) {
				errors.push(`${path}.variant: must be a ${archetype} surface variant`);
			}
			requireStringArray('entities');
			requireModifiers();
			requireToggle();
			if (Array.isArray(slot.entities) && slot.entities.length > 0) {
				errors.push(`${path}.entities: decorative slot must not claim entities`);
			}
			if (slot.phase !== undefined && (typeof slot.phase !== 'number' || !Number.isFinite(slot.phase))) {
				errors.push(`${path}.phase: finite number required`);
			}
			break;
		}
		case 'photic_flora': {
			if (slot.variant !== 'evidenced_reedbed_fringe') {
				errors.push(`${path}.variant: must be evidenced_reedbed_fringe`);
			}
			const entities = requireStringArray('entities');
			requireModifiers();
			requireToggle();
			if (entities && typeof slot.empty === 'boolean' && slot.empty !== (entities.length === 0)) {
				errors.push(`${path}.empty: must equal entities.length === 0`);
			}
			if (slot.empty === true && (typeof slot.empty_state_tr !== 'string' || !slot.empty_state_tr)) {
				errors.push(`${path}.empty_state_tr: honest note required when empty`);
			}
			break;
		}
		case 'fauna_entities': {
			if (slot.variant !== 'evidenced_only') errors.push(`${path}.variant: must be evidenced_only`);
			const entities = requireStringArray('entities');
			requireModifiers();
			requireToggle();
			if (entities && typeof slot.empty === 'boolean' && slot.empty !== (entities.length === 0)) {
				errors.push(`${path}.empty: must equal entities.length === 0`);
			}
			if (slot.empty === true && (typeof slot.empty_state_tr !== 'string' || !slot.empty_state_tr)) {
				errors.push(`${path}.empty_state_tr: honest note required when empty`);
			}
			if (slot.nodes !== undefined) {
				if (!Array.isArray(slot.nodes)) {
					errors.push(`${path}.nodes: array required`);
				} else {
					const seen = new Set<string>();
					for (const [index, rawNode] of slot.nodes.entries()) {
						const nodePath = `${path}.nodes[${index}]`;
						if (!isObject(rawNode)) {
							errors.push(`${nodePath}: object required`);
							continue;
						}
						if (typeof rawNode.key !== 'string') errors.push(`${nodePath}.key: string required`);
						if (typeof rawNode.asset_id !== 'string') errors.push(`${nodePath}.asset_id: string required`);
						if (rawNode.flip !== 0 && rawNode.flip !== 1) errors.push(`${nodePath}.flip: 0|1 required`);
						if (typeof rawNode.variant !== 'number' || !Number.isInteger(rawNode.variant) || rawNode.variant < 0 || rawNode.variant > 3) {
							errors.push(`${nodePath}.variant: integer 0..3 required`);
						}
						if (typeof rawNode.scale !== 'number' || !Number.isFinite(rawNode.scale)) {
							errors.push(`${nodePath}.scale: finite number required`);
						}
						if (typeof rawNode.scale_bucket !== 'number' || !Number.isInteger(rawNode.scale_bucket)) {
							errors.push(`${nodePath}.scale_bucket: integer required`);
						}
						if (typeof rawNode.tint !== 'string' || !(TINT_PALETTE as readonly string[]).includes(rawNode.tint)) {
							errors.push(`${nodePath}.tint: palette value required`);
						}
						if (typeof rawNode.phase !== 'number' || !Number.isFinite(rawNode.phase)) {
							errors.push(`${nodePath}.phase: finite number required`);
						}
						if (typeof rawNode.sub_offset !== 'number' || !Number.isFinite(rawNode.sub_offset)) {
							errors.push(`${nodePath}.sub_offset: finite number required`);
						}
						if (!isObject(rawNode.anchor)) {
							errors.push(`${nodePath}.anchor: object required`);
						} else {
							for (const coord of ['x', 'y'] as const) {
								const value = rawNode.anchor[coord];
								if (typeof value !== 'number' || !Number.isFinite(value) || value < 0 || value > 1) {
									errors.push(`${nodePath}.anchor.${coord}: normalized [0,1] required`);
								}
							}
						}
						const collisionKey = `${String(rawNode.asset_id)}|${String(rawNode.flip)}|${String(rawNode.variant)}|${String(rawNode.scale_bucket)}`;
						if (seen.has(collisionKey)) {
							errors.push(`${nodePath}: duplicate fallback sprite tuple ${collisionKey}`);
						}
						seen.add(collisionKey);
					}
				}
			}
			break;
		}
		case 'benthic_substrate': {
			if (typeof slot.variant !== 'string' || !BENTHIC_VARIANTS[archetype].includes(slot.variant)) {
				errors.push(`${path}.variant: must be a ${archetype} benthic variant`);
			}
			const entities = requireStringArray('entities');
			requireModifiers();
			requireToggle();
			if (entities && typeof slot.empty === 'boolean' && slot.empty !== (entities.length === 0)) {
				errors.push(`${path}.empty: must equal entities.length === 0`);
			}
			if (slot.empty === true && (typeof slot.empty_state_tr !== 'string' || !slot.empty_state_tr)) {
				errors.push(`${path}.empty_state_tr: honest note required when empty`);
			}
			break;
		}
		case 'depth_optics': {
			if (slot.default_variant !== 'honest_layer_buoys') {
				errors.push(`${path}.default_variant: must be honest_layer_buoys`);
			}
			if (!(DEPTH_AXIS_MODES as readonly string[]).includes(String(slot.axis_mode))) {
				errors.push(`${path}.axis_mode: unknown depth axis mode`);
			}
			if (typeof slot.metrical_axis !== 'boolean') {
				errors.push(`${path}.metrical_axis: boolean required`);
			} else if (slot.metrical_axis !== (slot.axis_mode === 'scaled_corroborated')) {
				errors.push(`${path}.metrical_axis: only scaled_corroborated may be metric`);
			}
			if (slot.max_depth_m !== null && typeof slot.max_depth_m !== 'number') {
				errors.push(`${path}.max_depth_m: number|null required`);
			}
			requireStringArray('environment_entities');
			requireModifiers();
			requireToggle();
			if (slot.axis_mode === 'flow_cross_section') {
				if (slot.bands_m !== null) errors.push(`${path}.bands_m: must be null for flow_cross_section`);
			}
			if (slot.axis_mode === 'scaled_corroborated') {
				if (typeof slot.max_depth_m !== 'number' || slot.max_depth_m <= 0) {
					errors.push(`${path}.max_depth_m: positive number required for scaled_corroborated`);
				}
				if (!isObject(slot.bands_m) || typeof slot.bands_m.K1 !== 'string' || typeof slot.bands_m.K2 !== 'string' || typeof slot.bands_m.K3 !== 'string') {
					errors.push(`${path}.bands_m: K1/K2/K3 strings required for scaled_corroborated`);
				}
			}
			if (slot.axis_mode === 'nominal_absent') {
				if (slot.bands_m !== null) {
					if (!isObject(slot.bands_m) || typeof slot.bands_m.K1 !== 'string' || typeof slot.bands_m.K2 !== 'string' || typeof slot.bands_m.K3 !== 'string') {
						errors.push(`${path}.bands_m: null or K1/K2/K3 strings required`);
					} else if (!slot.bands_m.K1.includes('nominal') && !slot.bands_m.K1.includes('kanıtlanmış derinlik yok')) {
						errors.push(`${path}.bands_m: nominal axis must be labelled as display-only`);
					}
				}
				if (slot.bands_percent !== undefined && slot.bands_percent !== null) {
					errors.push(`${path}.bands_percent: only flow_cross_section uses percent bands`);
				}
			}
			if (slot.axis_mode === 'flow_cross_section') {
				if (slot.bands_percent !== undefined && slot.bands_percent !== null && !isObject(slot.bands_percent)) {
					errors.push(`${path}.bands_percent: object required`);
				}
			}
			break;
		}
	}
}

function validateCatalogInstance(obj: Record<string, unknown>, errors: string[]): void {
	const allowedTop = [
		'schema',
		'schema_version',
		'seed_hex',
		'canonical_subset',
		'scene_archetype',
		'depth_regime',
		'slots',
		'entities',
		'total_entity_count',
		'canonical_entity_count',
		'returned_count',
		'truncated',
		'overflow_count',
		'next_cursor',
		'layers',
		'data_snapshot_hash',
		'query_hash',
		'generated_at'
	];
	for (const key of Object.keys(obj)) {
		if (!allowedTop.includes(key)) errors.push(`catalog: unexpected key ${key}`);
	}
	if (obj.schema !== CATALOG_SCHEMA) errors.push(`catalog.schema: expected ${CATALOG_SCHEMA}`);
	if (obj.schema_version !== CATALOG_SCHEMA_VERSION) {
		errors.push(`catalog.schema_version: expected ${CATALOG_SCHEMA_VERSION}`);
	}
	const subset = validateCanonicalSubsetShape(obj.canonical_subset, 'catalog.canonical_subset', errors);
	let computedSeed: string | null = null;
	if (subset) {
		try {
			computedSeed = sha256Hex(canonicalSubsetJson(subset));
		} catch (error) {
			errors.push(`catalog.canonical_subset: ${error instanceof Error ? error.message : String(error)}`);
		}
	}
	if (!isHex64(obj.seed_hex)) {
		errors.push('catalog.seed_hex: 64-char lowercase sha256 hex required');
	} else if (computedSeed !== null && obj.seed_hex !== computedSeed) {
		errors.push('catalog.seed_hex: does not match canonical_subset seed');
	}
	const archetype = subset?.habitat.scene_archetype ?? (isSceneArchetype(obj.scene_archetype) ? obj.scene_archetype : null);
	if (!isSceneArchetype(obj.scene_archetype)) {
		errors.push('catalog.scene_archetype: unknown archetype');
	} else if (subset && obj.scene_archetype !== subset.habitat.scene_archetype) {
		errors.push('catalog.scene_archetype: does not match canonical_subset');
	}
	if (!(DEPTH_AXIS_MODES as readonly string[]).includes(String(obj.depth_regime))) {
		errors.push('catalog.depth_regime: unknown depth regime');
	}
	if (!isObject(obj.slots)) {
		errors.push('catalog.slots: object required');
	} else {
		const keys = Object.keys(obj.slots);
		const expected: CatalogSlotId[] = [...CATALOG_SLOT_ORDER];
		for (const key of keys) {
			if (!(expected as readonly string[]).includes(key)) {
				errors.push(`catalog.slots: unexpected slot ${key}`);
			}
		}
		for (const id of expected) {
			if (!(id in obj.slots)) errors.push(`catalog.slots: missing slot ${id}`);
		}
		const orderMatches =
			keys.length === expected.length && keys.every((key, index) => key === expected[index]);
		if (!orderMatches) errors.push('catalog.slots: slot order must match the seven-slot order');
		if (archetype) {
			for (const id of expected) {
				if (id in obj.slots) {
					const slot = obj.slots[id];
					validateSlotFields(id, slot, archetype, `catalog.slots.${id}`, errors);
					if (isObject(slot) && slot.id !== undefined && slot.id !== id) {
						errors.push(`catalog.slots.${id}.id: mismatched id ${String(slot.id)}`);
					}
				}
			}
		}
	}
	if (!Array.isArray(obj.entities)) {
		errors.push('catalog.entities: array required');
	} else {
		const seenKeys = new Set<string>();
		for (const [index, rawEntity] of obj.entities.entries()) {
			const entityPath = `catalog.entities[${index}]`;
			if (!isObject(rawEntity)) {
				errors.push(`${entityPath}: object required`);
				continue;
			}
			if (typeof rawEntity.key !== 'string' || rawEntity.key.length === 0) {
				errors.push(`${entityPath}.key: string required`);
			} else if (seenKeys.has(rawEntity.key)) {
				errors.push(`${entityPath}.key: duplicate entity key ${rawEntity.key}`);
			} else {
				seenKeys.add(rawEntity.key);
			}
			if (typeof rawEntity.kind !== 'string' || rawEntity.kind.length === 0) {
				errors.push(`${entityPath}.kind: string required`);
			}
			if (typeof rawEntity.zone !== 'string' || rawEntity.zone.length === 0) {
				errors.push(`${entityPath}.zone: string required`);
			}
			if (typeof rawEntity.evidence_count !== 'number' || rawEntity.evidence_count < 0) {
				errors.push(`${entityPath}.evidence_count: non-negative number required`);
			}
			if (rawEntity.name_tr !== null && rawEntity.name_tr !== undefined && typeof rawEntity.name_tr !== 'string') {
				errors.push(`${entityPath}.name_tr: string|null required`);
			}
			if (rawEntity.scientific_name !== null && rawEntity.scientific_name !== undefined && typeof rawEntity.scientific_name !== 'string') {
				errors.push(`${entityPath}.scientific_name: string|null required`);
			}
			if (rawEntity.sparse !== undefined && typeof rawEntity.sparse !== 'boolean') {
				errors.push(`${entityPath}.sparse: boolean required`);
			}
			if (rawEntity.evidence_link !== undefined && rawEntity.evidence_link !== null) {
				if (typeof rawEntity.evidence_link !== 'string') {
					errors.push(`${entityPath}.evidence_link: string|null required`);
				} else if (typeof rawEntity.evidence_count === 'number' && rawEntity.evidence_count <= 0) {
					errors.push(`${entityPath}.evidence_link: only evidenced entities may carry a link`);
				}
			}
			if (rawEntity.evidence_count_sum !== undefined && typeof rawEntity.evidence_count_sum !== 'number') {
				errors.push(`${entityPath}.evidence_count_sum: number required`);
			}
			if (rawEntity.visible_rows !== undefined && typeof rawEntity.visible_rows !== 'number') {
				errors.push(`${entityPath}.visible_rows: number required`);
			}
		}
		if (typeof obj.returned_count === 'number' && obj.returned_count !== obj.entities.length) {
			errors.push('catalog.returned_count: must equal entities.length');
		}
	}
	if (typeof obj.canonical_entity_count !== 'number' || !Number.isInteger(obj.canonical_entity_count) || obj.canonical_entity_count < 0) {
		errors.push('catalog.canonical_entity_count: non-negative integer required');
	} else if (Array.isArray(obj.entities) && obj.canonical_entity_count < obj.entities.length) {
		errors.push('catalog.canonical_entity_count: cannot be less than returned entities');
	}
	if (typeof obj.returned_count !== 'number' || !Number.isInteger(obj.returned_count) || obj.returned_count < 0) {
		errors.push('catalog.returned_count: non-negative integer required');
	}
	if (typeof obj.truncated !== 'boolean') errors.push('catalog.truncated: boolean required');
	if (typeof obj.overflow_count !== 'number' || !Number.isInteger(obj.overflow_count) || obj.overflow_count < 0) {
		errors.push('catalog.overflow_count: non-negative integer required');
	}
	if (obj.next_cursor !== null && typeof obj.next_cursor !== 'string') {
		errors.push('catalog.next_cursor: string|null required');
	}
	if (obj.total_entity_count !== undefined) {
		if (typeof obj.total_entity_count !== 'number' || !Number.isInteger(obj.total_entity_count) || obj.total_entity_count < 0) {
			errors.push('catalog.total_entity_count: non-negative integer required');
		}
	}
	if (obj.layers !== undefined) {
		if (!Array.isArray(obj.layers)) {
			errors.push('catalog.layers: array required');
		} else {
			for (const [index, layer] of obj.layers.entries()) {
				if (!isObject(layer) || typeof layer.layer !== 'string' || typeof layer.entity_count !== 'number') {
					errors.push(`catalog.layers[${index}]: layer/entity_count required`);
				}
			}
		}
	}
	if (obj.data_snapshot_hash !== undefined && typeof obj.data_snapshot_hash !== 'string') {
		errors.push('catalog.data_snapshot_hash: string required');
	}
	if (obj.query_hash !== undefined && typeof obj.query_hash !== 'string') {
		errors.push('catalog.query_hash: string required');
	}
	if (obj.generated_at !== undefined && typeof obj.generated_at !== 'string') {
		errors.push('catalog.generated_at: string required');
	}
}

function validateDraftDocument(obj: Record<string, unknown>, errors: string[]): void {
	if (!Array.isArray(obj.slots)) {
		errors.push('draft.slots: array required');
	} else {
		if (obj.slots.length !== CATALOG_SLOT_ORDER.length) {
			errors.push(`draft.slots: expected ${CATALOG_SLOT_ORDER.length} slots`);
		}
		for (let index = 0; index < obj.slots.length; index += 1) {
			const raw = obj.slots[index];
			const path = `draft.slots[${index}]`;
			if (!isObject(raw)) {
				errors.push(`${path}: object required`);
				continue;
			}
			const expectedId = CATALOG_SLOT_ORDER[index];
			if (raw.id !== expectedId) errors.push(`${path}.id: expected ${expectedId}`);
			if (raw.index !== index + 1) errors.push(`${path}.index: expected ${index + 1}`);
			if (index < 6) {
				if (!isObject(raw.variants_by_archetype)) {
					errors.push(`${path}.variants_by_archetype: object required`);
				} else {
					const variants = raw.variants_by_archetype;
					if (expectedId === 'sky_atmosphere') {
						compareVariantMap(variants, SKY_VARIANTS, path, errors);
					} else if (expectedId === 'shoreline_landform') {
						compareVariantMap(variants, SHORELINE_VARIANTS, path, errors);
					} else if (expectedId === 'water_surface_fx') {
						compareVariantMap(variants, SURFACE_VARIANTS, path, errors);
					} else if (expectedId === 'photic_flora') {
						compareVariantMap(variants, PHOTIC_FLORA_VARIANTS, path, errors);
					} else if (expectedId === 'fauna_entities') {
						compareVariantMap(variants, FAUNA_VARIANTS, path, errors);
					} else if (expectedId === 'benthic_substrate') {
						compareVariantMap(variants, BENTHIC_VARIANTS, path, errors);
					}
				}
			}
		}
	}
	if (obj.examples !== undefined) {
		if (!Array.isArray(obj.examples)) {
			errors.push('draft.examples: array required');
		} else {
			for (const [index, rawExample] of obj.examples.entries()) {
				validateDraftExample(rawExample, `draft.examples[${index}]`, errors);
			}
		}
	}
}

function compareVariantMap(
	actual: Record<string, unknown>,
	expected: Record<string, readonly string[]>,
	path: string,
	errors: string[]
): void {
	const expectedKeys = Object.keys(expected);
	const actualKeys = Object.keys(actual);
	for (const key of actualKeys) {
		if (!expectedKeys.includes(key)) errors.push(`${path}.variants_by_archetype: unexpected archetype ${key}`);
	}
	for (const key of expectedKeys) {
		if (!(key in actual)) {
			errors.push(`${path}.variants_by_archetype: missing archetype ${key}`);
			continue;
		}
		const actualList = actual[key];
		const expectedList = expected[key];
		if (
			!Array.isArray(actualList) ||
			actualList.length !== expectedList.length ||
			actualList.some((item, i) => item !== expectedList[i])
		) {
			errors.push(`${path}.variants_by_archetype.${key}: candidate list mismatch`);
		}
	}
}

function validateDraftExample(rawExample: unknown, path: string, errors: string[]): void {
	if (!isObject(rawExample)) {
		errors.push(`${path}: object required`);
		return;
	}
	const subset = validateCanonicalSubsetShape(rawExample.canonical_subset, `${path}.canonical_subset`, errors);
	if (!isHex64(rawExample.seed_hex)) {
		errors.push(`${path}.seed_hex: 64-char lowercase sha256 hex required`);
	} else if (subset) {
		const recomputed = sha256Hex(canonicalSubsetJson(subset));
		if (recomputed !== rawExample.seed_hex) {
			errors.push(`${path}.seed_hex: does not match canonical_subset seed`);
		}
	}
	const seed = isHex64(rawExample.seed_hex) ? rawExample.seed_hex : null;
	if (!isObject(rawExample.slots)) {
		errors.push(`${path}.slots: object required`);
	} else {
		const keys = Object.keys(rawExample.slots);
		const expected: CatalogSlotId[] = [...CATALOG_SLOT_ORDER];
		for (const key of keys) {
			if (!(expected as readonly string[]).includes(key)) {
				errors.push(`${path}.slots: unexpected slot ${key}`);
			}
		}
		for (const id of expected) {
			if (!(id in rawExample.slots)) errors.push(`${path}.slots: missing slot ${id}`);
		}
		const orderMatches = keys.length === expected.length && keys.every((key, index) => key === expected[index]);
		if (!orderMatches) errors.push(`${path}.slots: slot order must match the seven-slot order`);
		const archetype = subset?.habitat.scene_archetype ?? null;
		if (archetype) {
			for (const id of expected) {
				const slot = rawExample.slots[id];
				if (!isObject(slot)) {
					errors.push(`${path}.slots.${id}: object required`);
					continue;
				}
				if (id !== 'depth_optics') {
					if (typeof slot.variant !== 'string') {
						errors.push(`${path}.slots.${id}.variant: string required`);
					} else if (seed) {
						const expectedVariant =
							id === 'sky_atmosphere'
								? selectSlotVariant(seed, id, SKY_VARIANTS[archetype])
								: id === 'water_surface_fx'
									? selectSlotVariant(seed, id, SURFACE_VARIANTS[archetype])
									: id === 'benthic_substrate'
										? selectSlotVariant(seed, id, BENTHIC_VARIANTS[archetype])
										: id === 'shoreline_landform'
											? archetype
											: id === 'photic_flora'
												? 'evidenced_reedbed_fringe'
												: 'evidenced_only';
						if (slot.variant !== expectedVariant) {
							errors.push(`${path}.slots.${id}.variant: expected ${expectedVariant}`);
						}
					}
					if (id === 'sky_atmosphere') {
						if (slot.climate_data !== 'absent') errors.push(`${path}.slots.${id}.climate_data: absent required`);
					}
					if (id === 'photic_flora' || id === 'fauna_entities') {
						if (typeof slot.empty !== 'boolean') errors.push(`${path}.slots.${id}.empty: boolean required`);
						if (slot.empty === true && (typeof slot.empty_state_tr !== 'string' || !slot.empty_state_tr)) {
							errors.push(`${path}.slots.${id}.empty_state_tr: honest note required when empty`);
						}
					}
				} else {
					if (slot.default_variant !== 'honest_layer_buoys') {
						errors.push(`${path}.slots.depth_optics.default_variant: expected honest_layer_buoys`);
					}
					if (!(DEPTH_AXIS_MODES as readonly string[]).includes(String(slot.axis_mode))) {
						errors.push(`${path}.slots.depth_optics.axis_mode: unknown depth axis mode`);
					}
					if (typeof slot.metrical_axis !== 'boolean') {
						errors.push(`${path}.slots.depth_optics.metrical_axis: boolean required`);
					} else if (slot.metrical_axis !== (slot.axis_mode === 'scaled_corroborated')) {
						errors.push(`${path}.slots.depth_optics.metrical_axis: only scaled_corroborated may be metric`);
					}
					if (slot.axis_mode === 'flow_cross_section' && slot.bands_m !== null) {
						errors.push(`${path}.slots.depth_optics.bands_m: must be null for flow_cross_section`);
					}
					if (slot.axis_mode === 'scaled_corroborated' && !isObject(slot.bands_m)) {
						errors.push(`${path}.slots.depth_optics.bands_m: object required for scaled_corroborated`);
					}
				}
			}
		}
	}
	if (rawExample.slot_hash_prefixes !== undefined) {
		if (!isObject(rawExample.slot_hash_prefixes)) {
			errors.push(`${path}.slot_hash_prefixes: object required`);
		} else if (seed) {
			for (const id of CATALOG_SLOT_ORDER) {
				const actual = rawExample.slot_hash_prefixes[id];
				const expected = slotHash(seed, id).slice(0, 16);
				if (actual !== expected) {
					errors.push(`${path}.slot_hash_prefixes.${id}: expected ${expected}`);
				}
			}
		}
	}
	if (rawExample.water_body_id !== undefined && subset && rawExample.water_body_id !== subset.water_body.id) {
		errors.push(`${path}.water_body_id: does not match canonical_subset.water_body.id`);
	}
}

/** Validate either the Gate 1 draft document or a composed/G2-1 catalog response. */
export function validateCatalog(value: unknown): CatalogValidationResult {
	const errors: string[] = [];
	if (!isObject(value)) {
		return { valid: false, errors: ['catalog: object required'] };
	}
	if (value.schema !== CATALOG_SCHEMA) {
		errors.push(`catalog.schema: expected ${CATALOG_SCHEMA}`);
	}
	if (value.schema_version !== CATALOG_SCHEMA_VERSION) {
		errors.push(`catalog.schema_version: expected ${CATALOG_SCHEMA_VERSION}`);
	}
	if (Array.isArray(value.slots)) {
		validateDraftDocument(value, errors);
	} else {
		validateCatalogInstance(value, errors);
	}
	try {
		const bytes = new TextEncoder().encode(JSON.stringify(value)).length;
		if (bytes > MAX_CATALOG_BYTES) {
			errors.push(`catalog: byte size ${bytes} exceeds ${MAX_CATALOG_BYTES}`);
		}
	} catch (error) {
		errors.push(`catalog: not JSON-serializable (${error instanceof Error ? error.message : String(error)})`);
	}
	return { valid: errors.length === 0, errors };
}

export function assertValidCatalog(value: unknown): asserts value is Catalog {
	const result = validateCatalog(value);
	if (!result.valid) {
		throw new CatalogError('invalid_catalog', result.errors.join('; '));
	}
}
