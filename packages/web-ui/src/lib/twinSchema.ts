/**
 * Typed LakeTwinBundle v1 parser, Entity Workshop manifest validators and
 * PNG grid decoders for the `/ikiz/[id]` diorama.
 *
 * Parsing happens once at the loader boundary: invalid schema, non-finite or
 * out-of-range elevation/depth values, unknown entity references and fauna
 * without evidence are rejected with actionable context instead of being
 * tolerated inside the renderer. Browser and Node tests share this module.
 */

import { shorelineLabel } from './copy.ts';
import { formatMessage, tIn, type DictionaryKey, type Locale } from './i18n/dictionary.ts';
import { inflateZlib } from './inflate.ts';

export const TWIN_SCHEMA_VERSION = 'lake-twin-bundle/1';
export const TWIN_CATALOG_SCHEMA = 'hydroindex-twin-static-v1';
export const TWIN_PROVENANCE_KINDS = [
	'observation',
	'geospatial_measured',
	'geospatial_modeled',
	'simulated'
] as const;
export type TwinProvenanceKind = (typeof TWIN_PROVENANCE_KINDS)[number];

export const TWIN_CANONICAL_ENTITY_IDS_V1 = [
	'flora_pinus_nigra',
	'flora_cedrus_libani',
	'flora_steppe_shrub',
	'flora_riparian_willow',
	'flora_reedbed',
	'flora_halophyte',
	'geo_volcanic_basalt',
	'geo_karst_limestone',
	'geo_hydromagnesite_shelf',
	'geo_microbialite_tower',
	'geo_salt_crust',
	'aqua_macrophyte',
	'aqua_littoral_cobble',
	'aqua_pelagic_shimmer',
	'fauna_pearl_mullet',
	'fauna_waterfowl_flamingo',
	'fauna_freshwater_fish'
] as const;
export type TwinLegacyEntityId = (typeof TWIN_CANONICAL_ENTITY_IDS_V1)[number];
export const TWIN_CANONICAL_ENTITY_IDS_V2 = [
	...TWIN_CANONICAL_ENTITY_IDS_V1,
	'flora_riparian_gallery',
	'flora_water_lily',
	'geo_canyon_wall',
	'geo_alluvial_bar',
	'geo_coastal_cliff',
	'aqua_seagrass_posidonia',
	'struct_dam_crest',
	'fauna_wetland_pelican',
	'fauna_marine_seabird'
] as const;
/** Entity Workshop v3 superset (56 canonical IDs). */
export const TWIN_CANONICAL_ENTITY_IDS_V3 = [
	...TWIN_CANONICAL_ENTITY_IDS_V2,
	'flora_alpine_meadow',
	'flora_mediterranean_maquis',
	'flora_sedge_tussock',
	'flora_autumn_poplar',
	'geo_mountain_ridge',
	'geo_delta_mudflat',
	'struct_wooden_pier',
	'aqua_benthic_sand_silt',
	'aqua_spring_bubbles',
	'aqua_submerged_reef',
	'aqua_algal_tint',
	'fauna_endemic_killifish',
	'fauna_crayfish',
	'fauna_marine_fish_school',
	'fauna_pelagic_jellyfish',
	'fauna_heron_stork',
	'fauna_wild_duck',
	'fauna_kingfisher',
	'fauna_coastal_tern',
	'fauna_soaring_raptor',
	'fauna_riparian_frog',
	'fauna_freshwater_turtle',
	'atmo_spring_bloom_mist',
	'atmo_summer_haze',
	'atmo_autumn_flock_glow',
	'atmo_winter_snow_ice',
	'atmo_clear_sunbeam',
	'atmo_breeze_ripples',
	'atmo_overcast_cloud',
	'atmo_mountain_mist'
] as const;
/** Row-7 additions in Entity Workshop v4 (64 canonical IDs). */
export const TWIN_CANONICAL_ENTITY_IDS_V4_ADDED = [
	'fauna_water_buffalo',
	'fauna_abant_trout',
	'fauna_black_sea_dolphin',
	'fauna_otter',
	'geo_thermal_vent',
	'geo_karst_sinkhole',
	'struct_bird_tower',
	'struct_hydro_station'
] as const;
export const TWIN_CANONICAL_ENTITY_IDS = [
	...TWIN_CANONICAL_ENTITY_IDS_V3,
	...TWIN_CANONICAL_ENTITY_IDS_V4_ADDED
] as const;
export type TwinCanonicalEntityId = (typeof TWIN_CANONICAL_ENTITY_IDS)[number];
export const TWIN_EVIDENCE_REQUIRED_ENTITY_IDS_V2 = [
	'fauna_pearl_mullet',
	'fauna_waterfowl_flamingo',
	'fauna_freshwater_fish',
	'aqua_seagrass_posidonia',
	'fauna_wetland_pelican',
	'fauna_marine_seabird'
] as const;
export const TWIN_EVIDENCE_REQUIRED_ENTITY_IDS_V3 = [
	'aqua_seagrass_posidonia',
	'fauna_pearl_mullet',
	'fauna_freshwater_fish',
	'fauna_endemic_killifish',
	'fauna_crayfish',
	'fauna_marine_fish_school',
	'fauna_pelagic_jellyfish',
	'fauna_waterfowl_flamingo',
	'fauna_wetland_pelican',
	'fauna_marine_seabird',
	'fauna_heron_stork',
	'fauna_wild_duck',
	'fauna_kingfisher',
	'fauna_coastal_tern',
	'fauna_soaring_raptor',
	'fauna_riparian_frog',
	'fauna_freshwater_turtle'
] as const;
export const TWIN_EVIDENCE_REQUIRED_ENTITY_IDS = [
	...TWIN_EVIDENCE_REQUIRED_ENTITY_IDS_V3,
	'fauna_water_buffalo',
	'fauna_abant_trout',
	'fauna_black_sea_dolphin',
	'fauna_otter'
] as const;
export type TwinEvidenceRequiredEntityId = (typeof TWIN_EVIDENCE_REQUIRED_ENTITY_IDS)[number];

/** Six canonical Entity Workshop v3 guilds. */
export const TWIN_GUILDS = [
	'flora_shore',
	'geology_landform',
	'aquatic_benthic',
	'fauna_underwater',
	'fauna_birds_riparian',
	'climate_atmosphere'
] as const;
export type TwinGuild = (typeof TWIN_GUILDS)[number];
/** Legacy v1/v2 guild tokens still emitted inside committed LakeTwinBundle JSON. */
export const TWIN_LEGACY_BUNDLE_GUILDS = [
	'flora',
	'geology_shore',
	'structure',
	'fauna_evidence_gated'
] as const;
export type TwinLegacyBundleGuild = (typeof TWIN_LEGACY_BUNDLE_GUILDS)[number];
export const TWIN_EVIDENCE_POLICIES = ['ambient_biome', 'evidence_gated'] as const;
export type TwinEvidencePolicy = (typeof TWIN_EVIDENCE_POLICIES)[number];
export const TWIN_WORKSHOP_SEASONS = ['ilkbahar', 'yaz', 'sonbahar', 'kis'] as const;
export const TWIN_CLIMATE_ZONES = [
	'karasal',
	'akdeniz',
	'karadeniz',
	'marmara',
	'yuksek_dag',
	'kurak_step'
] as const;

/**
 * Normalize a legacy bundle guild token to the six v3 guilds.
 *
 * Committed `lake-*.json` bundles remain byte-identical and keep v1/v2 guild
 * tokens; the renderer and assembler consume the canonical v3 guilds. Fauna
 * evidence-gated tokens are split by canonical species habitat.
 */
export function normalizeTwinGuild(
	guild: string,
	canonicalId?: string | null
): TwinGuild | null {
	if ((TWIN_GUILDS as readonly string[]).includes(guild)) return guild as TwinGuild;
	if (guild === 'flora') return 'flora_shore';
	if (guild === 'geology_shore' || guild === 'structure') return 'geology_landform';
	if (guild === 'fauna_evidence_gated') {
		if (
			canonicalId === 'fauna_pearl_mullet' ||
			canonicalId === 'fauna_freshwater_fish' ||
			canonicalId === 'fauna_endemic_killifish' ||
			canonicalId === 'fauna_crayfish' ||
			canonicalId === 'fauna_marine_fish_school' ||
			canonicalId === 'fauna_pelagic_jellyfish' ||
			canonicalId === 'fauna_abant_trout' ||
			canonicalId === 'fauna_black_sea_dolphin'
		) {
			return 'fauna_underwater';
		}
		return 'fauna_birds_riparian';
	}
	return null;
}

export const TWIN_LEGO_RECIPE_SCHEMA = 'hydroindex-lego-recipe/1';
export const TWIN_TEMPORAL_SCHEMA = 'hydroindex-twin-temporal/1';
export const TWIN_CATALOG_COMPAT_SCHEMAS = [
	'hydroindex-twin-static-v1',
	'hydroindex-twin-static-v3'
] as const;
export const TWIN_LEGO_GUILDS = TWIN_GUILDS;
export type TwinLegoGuild = (typeof TWIN_LEGO_GUILDS)[number];
export const TWIN_LEGO_CLIMATE_TINTS = [
	'temperate',
	'arid',
	'alpine',
	'maritime',
	'humid',
	'riparian',
	'saline'
] as const;
export type TwinLegoClimateTint = (typeof TWIN_LEGO_CLIMATE_TINTS)[number];
export const TWIN_LEGO_CLIMATE_LEVELS = ['low', 'moderate', 'high'] as const;
export type TwinLegoClimateLevel = (typeof TWIN_LEGO_CLIMATE_LEVELS)[number];
export const TWIN_LEGO_AMBIENT_PIECES: Record<TwinLegoGuild, readonly string[]> = {
	flora_shore: ['ambient_shrub', 'ambient_grass_tussock'],
	geology_landform: [
		'ambient_shore_stone',
		'ambient_terrace_scree',
		'geo_thermal_vent',
		'geo_karst_sinkhole',
		'struct_bird_tower',
		'struct_hydro_station'
	],
	aquatic_benthic: ['ambient_benthic_patch', 'ambient_littoral_pebble'],
	fauna_underwater: ['ambient_underwater_drift', 'ambient_fish_silhouette'],
	fauna_birds_riparian: ['ambient_bird_glide', 'ambient_bird_wade'],
	climate_atmosphere: [
		'ambient_sky_tint',
		'ambient_haze',
		'ambient_evaporation',
		'ambient_snow_ice_rim'
	]
};
export const TWIN_TEMPORAL_PROPERTIES = [
	'temperature',
	'ph',
	'dissolved_oxygen',
	'salinity',
	'conductivity',
	'chlorophyll_a',
	'nitrogen',
	'phosphorus',
	'turbidity',
	'flow'
] as const;
export type TwinTemporalProperty = (typeof TWIN_TEMPORAL_PROPERTIES)[number];
export const TWIN_TEMPORAL_MAX_GROUPS = 64;
export const TWIN_TEMPORAL_MAX_POINTS = 2048;
export const TWIN_TEMPORAL_MAX_TOTAL_POINTS = 4096;
export const TWIN_TEMPORAL_MAX_YEARS = 400;

export interface TwinLegoClimate {
	tint: TwinLegoClimateTint;
	haze: TwinLegoClimateLevel;
	evaporation: TwinLegoClimateLevel;
	snow_ice_rim: boolean;
}

export interface TwinLegoRecipe {
	schema: typeof TWIN_LEGO_RECIPE_SCHEMA;
	seed: string;
	archetype: TwinArchetype;
	guilds: TwinLegoGuild[];
	climate: TwinLegoClimate;
	traits: string[];
	evidenced: Record<TwinLegoGuild, TwinCanonicalEntityId[]>;
	ambient: Record<TwinLegoGuild, string[]>;
}

export interface TwinTemporalPoint {
	measurement_id: number;
	year: number;
	value_si: number;
	paper_id: number;
	page_no: number;
	quote_span: string;
	extraction_method: string;
	evidence_link: string;
	is_conflict: boolean;
	group_n_distinct_values: number;
}

export interface TwinTemporalGroup {
	property_key: TwinTemporalProperty;
	label_tr: string;
	unit_si: string;
	total_points: number;
	returned_points: number;
	year_min: number;
	year_max: number;
	points: TwinTemporalPoint[];
}

export interface TwinTemporal {
	schema: typeof TWIN_TEMPORAL_SCHEMA;
	water_body_id: number;
	source: string;
	max_year_included: number;
	observed_years: number[];
	year_min: number | null;
	year_max: number | null;
	total_dated_observations: number;
	returned_dated_observations: number;
	truncated: boolean;
	undated_observation_count: number;
	outside_year_window_observation_count?: number;
	groups: TwinTemporalGroup[];
	notes: string;
}

export const TWIN_ARCHETYPES = ['lake', 'reservoir', 'wetland', 'river', 'sea'] as const;
export type TwinArchetype = (typeof TWIN_ARCHETYPES)[number];
export const TWIN_REPRESENTATION_MODES = {
	lake: 'full_basin',
	reservoir: 'full_basin',
	wetland: 'delta_wetland_mosaic',
	river: 'river_corridor_reach',
	sea: 'marine_shelf_section'
} as const;
export type TwinRepresentationMode = (typeof TWIN_REPRESENTATION_MODES)[TwinArchetype];
export const TWIN_REPRESENTATION_LABELS_TR: Record<TwinRepresentationMode, string> = {
	full_basin: tIn('tr', 'twinRepresentations.full_basin'),
	delta_wetland_mosaic: tIn('tr', 'twinRepresentations.delta_wetland_mosaic'),
	river_corridor_reach: tIn('tr', 'twinRepresentations.river_corridor_reach'),
	marine_shelf_section: tIn('tr', 'twinRepresentations.marine_shelf_section')
};
export const TWIN_ARCHETYPE_LABELS_TR: Record<TwinArchetype, string> = {
	lake: tIn('tr', 'twinArchetypes.lake'),
	reservoir: tIn('tr', 'twinArchetypes.reservoir'),
	wetland: tIn('tr', 'twinArchetypes.wetland'),
	river: tIn('tr', 'twinArchetypes.river'),
	sea: tIn('tr', 'twinArchetypes.sea')
};
export const TWIN_ARCHETYPE_PLURALS_TR: Record<TwinArchetype, string> = {
	lake: tIn('tr', 'twinArchetypePlurals.lake'),
	reservoir: tIn('tr', 'twinArchetypePlurals.reservoir'),
	wetland: tIn('tr', 'twinArchetypePlurals.wetland'),
	river: tIn('tr', 'twinArchetypePlurals.river'),
	sea: tIn('tr', 'twinArchetypePlurals.sea')
};

export const TWIN_MAX_GRID_DIM = 128;
export const TWIN_MAX_INSTANCES = 4096;
export const TWIN_BATHYMETRY_STATUSES = [
	'globathy_matched',
	'marine_bathymetry_matched',
	'modeled_fallback',
	'no_bathymetry'
] as const;
export type TwinBathymetryStatus = (typeof TWIN_BATHYMETRY_STATUSES)[number];
export const TWIN_SHORELINE_SOURCES = ['osm', 'hydrolakes', 'worldcover'] as const;
export const TWIN_DEPTH_DIVERGENCE_THRESHOLD = 2.0;
export const TWIN_DEPTH_DIVERGENCE_DIRECTIONS = [
	'overestimate',
	'underestimate',
	'aligned'
] as const;
export type TwinDepthDivergenceDirection = (typeof TWIN_DEPTH_DIVERGENCE_DIRECTIONS)[number];

export interface TwinDepthDivergence {
	flagged: boolean;
	threshold_ratio: number;
	modeled_max_depth_m: number;
	cited_max_depth_m: number;
	ratio: number;
	direction: TwinDepthDivergenceDirection;
	cited_observation: {
		measurement_id?: number;
		paper_id: number;
		page_no: number;
		quote_span: string;
		extraction_method: string;
		confidence?: number | null;
	};
	note?: string;
}

export interface TwinCatalogDepthDivergence {
	flagged: boolean;
	modeled_max_depth_m: number;
	cited_max_depth_m: number;
	ratio: number;
	direction: TwinDepthDivergenceDirection;
}
/** Allowed provenance URL schemes: navigable http(s) plus documented local metadata URIs. */
export const TWIN_PROVENANCE_URL_SCHEMES = [
	'http:',
	'https:',
	'modeled:',
	'sqlite:',
	'hydroindex-artifact:'
] as const;
const BATHYMETRY_STATUS_SET = new Set<string>(TWIN_BATHYMETRY_STATUSES);
const PROVENANCE_URL_SCHEME_SET = new Set<string>(TWIN_PROVENANCE_URL_SCHEMES);
const NO_DATA_TOOLERANCE = 0.0001;

export interface TwinProvenanceEntry {
	id: string;
	kind: TwinProvenanceKind;
	layer: string;
	dataset: string;
	license: string;
	source_url: string;
	retrieved_at: string;
	sha256: string;
	resolution_m?: number | null;
	attribution?: string;
	source_id?: string;
	version_or_date?: string;
	center_gate_distance_m?: number;
	fallback?: boolean;
	fallback_reason?: string;
}

export interface TwinObservationProvenance {
	provenance_id: string;
	measurement_id?: number;
	record_type?: string;
	field?: string;
	paper_id?: number;
	page_no?: number;
	quote_span?: string;
	extraction_method?: string;
	value?: number;
	unit?: string;
	confidence?: number;
	water_body_id?: number;
	dataset?: string;
	layer?: string;
	license?: string;
	retrieved_at?: string;
	source_url?: string;
	source_sha256?: string;
}

export interface TwinContradiction {
	field: string;
	subject: string;
	unit: string;
	note: string;
	sources: string[];
	values: number[];
}

export interface TwinCurves {
	depth_m: number[];
	area_m2: number[];
	volume_m3: number[];
	note?: string;
}

export interface TwinBathymetrySection {
	status: TwinBathymetryStatus;
	/** Absent for `no_bathymetry`; required for other statuses. */
	data_b64?: string;
	encoding?: string;
	width?: number;
	height?: number;
	scale?: { min_m: number; step_m: number };
	nodata_q?: number;
	nodata_water_cells?: number;
	valid_water_cells?: number;
	max_depth_m?: number;
	depth_divergence?: TwinDepthDivergence | null;
	depth_evidence_status?: string | null;
	source_license?: string;
	source_attribution?: string;
	source_bbox?: number[];
	source_sha256?: string;
	coverage_id?: string;
	resolution_m?: number;
	retrieved_at?: string;
	model: string;
	dataset?: string;
	is_modeled?: boolean;
	kind: TwinProvenanceKind;
	fallback_flag?: boolean;
	fallback_reason?: string;
	provenance_ids: string[];
	curves?: TwinCurves;
	hav_curve?: {
		depth_m: number[];
		area_frac: number[];
		volume_frac: number[];
	};
	h_a_v_curve?: {
		depth_m: number[];
		area_frac: number[];
		volume_frac: number[];
	};
	max_depth_evidence?: {
		paper_id: number;
		page_no: number;
		quote_span: string;
		extraction_method: string;
		confidence?: number;
		measurement_id?: number;
		value_m: number;
		evidence_rows_for_value?: number;
	};
	depth_observations?: Array<{
		value_m: number;
		evidence_count?: number;
		evidence?: TwinObservationProvenance;
	}>;
}

export interface TwinTerrainSection {
	data_b64: string;
	encoding: string;
	width: number;
	height: number;
	scale: { min_m: number; step_m: number };
	elevation_min_m: number;
	elevation_max_m: number;
	dataset: string;
	kind: TwinProvenanceKind;
	nodata_cells?: number;
}

export interface TwinWorldCoverSection {
	data_b64: string;
	encoding?: string;
	width: number;
	height: number;
	classes?: number[];
	class_percentages?: Record<string, number>;
	labels?: Record<string, string>;
	dataset?: string;
	license?: string;
	attribution?: string;
	kind?: TwinProvenanceKind;
	provenance_ids?: string[];
}

export interface TwinShorelineSection {
	mask_b64: string;
	mask_encoding: string;
	mask_bbox?: number[];
	source?: string;
	source_id?: string;
	geometry_type?: string;
	geometry?: unknown;
	dataset?: string;
	license?: string;
	kind?: TwinProvenanceKind;
	mask_area_km2?: number;
	provenance_ids?: string[];
	attribution?: string;
	sha256?: string;
}

export interface TwinEntityGate {
	passed: boolean;
	status: string;
	rule?: string;
	evidence_ids?: string[];
	license_id?: string;
	occurrence_id?: string;
	scientific_name?: string;
	source_record_url?: string;
	match_method?: string;
	taxon_id?: string;
	requirements?: Record<string, unknown>;
}

export interface TwinEntityItem {
	canonical_id: TwinCanonicalEntityId;
	guild: TwinGuild;
	entity_type?: string;
	x: number;
	y: number;
	lon?: number;
	lat?: number;
	elevation_m: number;
	depth_m: number;
	slope_deg?: number;
	aspect?: number;
	shore_dist_m?: number;
	worldcover_class?: number;
	worldcover_label?: string;
	ecoregion?: string;
	provenance_ids: string[];
	evidence_gate: TwinEntityGate;
}

export interface TwinEntityGap {
	canonical_id: string;
	guild?: string;
	reason?: string;
	rule?: string;
	status?: string;
	requirements?: Record<string, unknown>;
}

export interface TwinEntitiesSection {
	count: number;
	bin_b64?: string;
	items: TwinEntityItem[];
	registry: string[];
	evidence_gaps?: TwinEntityGap[];
	contract?: Record<string, { guild?: string; placed_count?: number; status?: string; evidence_gate?: string; evidence_gap?: string | null }>;
	seed?: string;
	placement?: string;
	max_markers_per_canonical_id?: number;
	fauna_max_markers_per_canonical_id?: number;
	record_bytes?: number;
	sha256?: string;
}

export interface TwinChemistryRecord {
	paper_id: number;
	page_no: number;
	quote_span: string;
	extraction_method: string;
	measurement_id?: number;
	confidence?: number;
	value_ph?: number;
	extracted_ppt_values?: number[];
}

export interface TwinChemistrySummary {
	high_salinity?: boolean;
	ph_count?: number | null;
	ph_min?: number | null;
	ph_max?: number | null;
	ph_records?: TwinChemistryRecord[];
	salinity_quote_ppt_max?: number | null;
	salinity_records?: TwinChemistryRecord[];
}

export interface TwinSectionMetadata {
	name_tr?: string;
	reach_name_tr?: string;
	section_name_tr?: string;
	bbox: [number, number, number, number];
	span_km: number;
	declaration_tr: string;
}

export interface TwinArchetypeProfile {
	archetype: TwinArchetype;
	representation_mode: TwinRepresentationMode;
	representation_label_tr: string;
	section_metadata?: TwinSectionMetadata | null;
	dam_outlet?: { lat: number; lon: number; source?: string } | null;
	marine_bathymetry?: Record<string, unknown> | null;
	[k: string]: unknown;
}

export interface TwinBundle {
	schema_version: string;
	bundle_type?: string;
	bundle_id?: string;
	water_body_id: number;
	name: string;
	name_tr?: string;
	name_en?: string;
	archetype?: TwinArchetype;
	representation_mode?: TwinRepresentationMode;
	representation_label_tr?: string;
	section_metadata?: TwinSectionMetadata | null;
	slug?: string;
	basin?: string;
	center: { lon: number; lat: number };
	bbox: number[];
	bbox_wgs84?: number[];
	dx_m: number;
	dy_m: number;
	crs?: string;
	origin_lat?: number;
	origin_lon?: number;
	contour_interval_m: number;
	vertical_exaggeration?: number;
	grid: {
		width: number;
		height: number;
		dx_m?: number;
		dy_m?: number;
		dx_deg?: number;
		dy_deg?: number;
		bbox?: number[];
		row_order?: string;
		col_order?: string;
		crs?: string;
	};
	terrain: TwinTerrainSection;
	bathymetry: TwinBathymetrySection;
	shoreline: TwinShorelineSection;
	worldcover: TwinWorldCoverSection;
	worldcover_palette?: string[];
	provenance: TwinProvenanceEntry[];
	provenance_categories: {
		observation: TwinObservationProvenance[];
		geospatial_measured: Record<string, unknown>[];
		geospatial_modeled: Record<string, unknown>[];
		simulated: Record<string, unknown>[];
	};
	contradictions: TwinContradiction[];
	entities: TwinEntitiesSection;
	meta: {
		builder?: string;
		builder_version?: string;
		bathymetry_fallback?: { used?: boolean; reason?: string };
		chemistry_summary?: TwinChemistrySummary;
		contradictions_policy?: string;
		coordinate_reference?: string;
		layer_kinds?: TwinProvenanceKind[];
		archetype_profile?: TwinArchetypeProfile;
		lake_profile?: {
			geomorphic_setting?: string;
			ecoregion?: string;
			setting?: Record<string, unknown>;
			selection_rationale?: string;
			selection_status?: string;
		};
		sources_note?: string;
		[k: string]: unknown;
	};
	attribution?: string[];
	checksum?: { algorithm: string; value: string; covers?: string };
	[k: string]: unknown;
}

/** True when the bundle carries a decoded bathymetry grid / h-A-V curves. */
export function hasTwinBathymetry(bundle: TwinBundle): boolean {
	return (
		bundle.bathymetry.status !== 'no_bathymetry' &&
		typeof bundle.bathymetry.data_b64 === 'string' &&
		bundle.bathymetry.data_b64.length > 0
	);
}

export interface TwinWorkshopEntity {
	id: TwinCanonicalEntityId;
	guild: TwinGuild;
	name_tr: string;
	short_desc_tr?: string;
	archetype_tags?: TwinArchetype[];
	archetypes?: TwinArchetype[];
	seasons?: string[];
	climate_zones?: string[];
	depth_band?: string;
	evidence_policy?: TwinEvidencePolicy;
	origin_version?: string;
	col?: number;
	row?: number;
	biome_tags: string[];
	elevation_range_m: [number, number];
	slope_max_deg: number;
	worldcover_classes: number[];
	shore_zone: string;
	evidence_required: boolean;
	sprite_rect: { x: number; y: number; w: number; h: number };
	uv_rect: { u0: number; v0: number; u1: number; v1: number };
	anchor: { x: number; y: number };
	scale_m: number;
	scale_range?: [number, number];
	blend_mode: 'alpha_test' | 'alpha_blend';
	/** v4 CSS sprite geometry: background-size token (e.g. "800% 800%"). */
	css_bg_size?: string;
	/** v4 CSS sprite background-position percentage (col/7, row/7). */
	css_bg_pos_pct?: { x: number; y: number; value: string };
	license: string;
}

export interface TwinCatalogLake {
	water_body_id: number;
	name: string;
	file: string;
	bytes: number;
	sha256: string;
	entity_count: number;
	max_depth_m: number | null;
	nodata_water_cells?: number | null;
	depth_divergence_flagged?: boolean;
	depth_divergence?: TwinCatalogDepthDivergence | null;
	bathymetry_is_modeled: boolean;
	bathymetry_model: string | null;
	bathymetry_status: TwinBathymetryStatus;
	archetype?: TwinArchetype;
	representation_mode?: TwinRepresentationMode;
	representation_label_tr?: string;
	section_metadata?: TwinSectionMetadata | null;
	bathymetry_evidence_status?: string | null;
	marine_source_license?: string | null;
	marine_source_attribution?: string | null;
	shoreline_source?: string;
	provenance_kinds: TwinProvenanceKind[];
	provenance_layers: string[];
	lego_recipe?: TwinLegoRecipe;
	temporal_file?: string;
	temporal_bytes?: number;
	temporal_sha256?: string;
	temporal_year_min?: number | null;
	temporal_year_max?: number | null;
	temporal_year_count?: number;
	temporal_dated_observations?: number;
	[k: string]: unknown;
}

export interface TwinCatalog {
	schema: string;
	bundle_schema_version: string;
	generated_by?: string;
	lego_recipe_schema?: string;
	temporal_schema?: string;
	manifest_version?: number;
	workshop_manifest?: string;
	lakes: TwinCatalogLake[];
}

export interface TwinWorkshopManifest {
	schema: number;
	version: string;
	approved_concept?: string;
	approval?: Record<string, unknown>;
	mapping_contract?: string;
	atlas: {
		file: string;
		width: number;
		height: number;
		cell_size: number;
		columns: number;
		rows: number;
		format?: string;
		bytes?: number;
		sha256?: string;
	};
	guild_counts?: Record<string, number>;
	entities: TwinWorkshopEntity[];
}

export interface TwinPaletteColor {
	hex: string;
	rgb?: [number, number, number];
	rgb_norm?: [number, number, number];
	alpha?: number;
}

export interface TwinElevationStratum {
	id: string;
	label_tr?: string;
	elevation_m_above_water: [number, number];
	color: TwinPaletteColor;
	rim?: TwinPaletteColor;
	secondary_tuff?: TwinPaletteColor;
}

export interface TwinBathymetryStratum {
	id: string;
	depth_m_below_water: [number, number];
	color: TwinPaletteColor;
}

export interface TwinWaterPreset {
	surface: TwinPaletteColor;
	shallow: TwinPaletteColor;
	mid: TwinPaletteColor;
	deep: TwinPaletteColor;
	abyssal: TwinPaletteColor;
	meniscus: TwinPaletteColor;
	caustic: TwinPaletteColor;
	cutaway_glass: TwinPaletteColor;
	absorption_rgb: [number, number, number];
	opacity_range: [number, number];
}

export interface TwinPalettePreset {
	id: string;
	label?: string;
	role?: string;
	elevation_strata: TwinElevationStratum[];
	worldcover_class_tints: Record<string, { label?: string; color: TwinPaletteColor; note?: string }>;
	lithology_and_shore_overrides?: Record<string, Record<string, TwinPaletteColor>>;
	bathymetry_strata: TwinBathymetryStratum[];
	water_optical_presets: Record<string, TwinWaterPreset>;
	contour_inks: Record<string, TwinPaletteColor>;
	cutaway_plinth: Record<string, TwinPaletteColor>;
	ui_tokens: Record<string, TwinPaletteColor>;
	wcag_contrast_audit?: Record<string, unknown>;
}

export interface TwinTerrainPalettes {
	schema: number;
	version: string;
	default_preset: string;
	available_presets: string[];
	worldcover_labels?: Record<string, string>;
	presets: Record<string, TwinPalettePreset>;
}

export interface DecodedTwinGrids {
	width: number;
	height: number;
	/** Terrain elevation in metres above sea level (NaN-free after validation). */
	elevationsM: Float32Array;
	/** Bathymetric depth below the lake surface in metres (>= 0). */
	depthsM: Float32Array;
	/** 1 where the real OSM/HydroLAKES shoreline mask is water, else 0. */
	shoreMask: Uint8Array;
	/** ESA WorldCover class IDs (0 where no class). */
	worldcover: Uint8Array;
	/** Minimum DEM elevation over real water cells: the measured lake surface. */
	waterElevationM: number;
	/** Relief above the water surface in metres (for vertical exaggeration). */
	reliefAboveWaterM: number;
	/** Count of DEM nodata sentinel cells filled from adjacent valid cells. */
	nodataCellsFilled: number;
}

export class TwinParseError extends Error {
	constructor(message: string) {
		super(message);
		this.name = 'TwinParseError';
	}
}

function fail(path: string, message: string): never {
	throw new TwinParseError(`${path}: ${message}`);
}

/**
 * Validate a provenance source URL at the parser boundary.
 *
 * Allows http(s) and the documented local metadata schemes used by real A2
 * bundles (`modeled://`, `sqlite://`, `hydroindex-artifact://`), plus
 * same-origin relative paths. Narrows the allowed set as a literal list so
 * `javascript:`, `data:`, `file:` and unknown schemes fail closed.
 */
function requireAllowedProvenanceUrl(value: unknown, path: string): string {
	const text = requireString(value, path).trim();
	if (text.startsWith('/') && !text.startsWith('//')) return text;
	let parsed: URL;
	try {
		parsed = new URL(text);
	} catch {
		fail(path, 'invalid provenance URL');
	}
	if (!PROVENANCE_URL_SCHEME_SET.has(parsed.protocol)) {
		fail(path, `disallowed URL scheme ${parsed.protocol}`);
	}
	return text;
}

/** Return a safe navigable href (http(s) or same-origin relative), else null. */
export function safeNavigableEvidenceUrl(value: string | null | undefined): string | null {
	if (typeof value !== 'string') return null;
	const text = value.trim();
	if (!text) return null;
	if (text.startsWith('/') && !text.startsWith('//')) return text;
	try {
		const parsed = new URL(text);
		return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? text : null;
	} catch {
		return null;
	}
}

/**
 * Validate a navigable evidence URL (only http(s) or same-origin relative).
 * Used for entity occurrence links rendered as anchors.
 */
function requireNavigableEvidenceUrl(value: unknown, path: string): string {
	const text = requireString(value, path).trim();
	if (text.startsWith('/') && !text.startsWith('//')) return text;
	let parsed: URL;
	try {
		parsed = new URL(text);
	} catch {
		fail(path, 'invalid evidence URL');
	}
	if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
		fail(path, `disallowed evidence URL scheme ${parsed.protocol}`);
	}
	return text;
}

function isRecord(value: unknown): value is Record<string, unknown> {
	return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function requireRecord(value: unknown, path: string): Record<string, unknown> {
	if (!isRecord(value)) fail(path, 'must be an object');
	return value;
}

function requireString(value: unknown, path: string): string {
	if (typeof value !== 'string' || !value.trim()) fail(path, 'must be a non-empty string');
	return value;
}

function requireFiniteNumber(value: unknown, path: string): number {
	if (typeof value !== 'number' || !Number.isFinite(value)) fail(path, 'must be a finite number');
	return value;
}

function requirePositiveNumber(value: unknown, path: string): number {
	const n = requireFiniteNumber(value, path);
	if (n <= 0) fail(path, 'must be > 0');
	return n;
}

function requirePositiveInt(value: unknown, path: string): number {
	if (typeof value !== 'number' || !Number.isInteger(value) || value <= 0) {
		fail(path, 'must be a positive integer');
	}
	return value;
}

function requireArray(value: unknown, path: string): unknown[] {
	if (!Array.isArray(value)) fail(path, 'must be an array');
	return value;
}

function requireNonNegativeInt(value: unknown, path: string): number {
	if (typeof value !== 'number' || !Number.isInteger(value) || value < 0) {
		fail(path, 'must be a non-negative integer');
	}
	return value;
}

function requireBoolean(value: unknown, path: string): boolean {
	if (typeof value !== 'boolean') fail(path, 'must be a boolean');
	return value;
}

const CANONICAL_SET = new Set<string>(TWIN_CANONICAL_ENTITY_IDS);
const LEGACY_CANONICAL_SET = new Set<string>(TWIN_CANONICAL_ENTITY_IDS_V1);
const V2_CANONICAL_SET = new Set<string>(TWIN_CANONICAL_ENTITY_IDS_V2);
const V3_CANONICAL_SET = new Set<string>(TWIN_CANONICAL_ENTITY_IDS_V3);
const EVIDENCE_REQUIRED_SET = new Set<string>(TWIN_EVIDENCE_REQUIRED_ENTITY_IDS);
const EVIDENCE_REQUIRED_V2_SET = new Set<string>(TWIN_EVIDENCE_REQUIRED_ENTITY_IDS_V2);
const GUILD_SET = new Set<string>(TWIN_GUILDS);
const PROVENANCE_KIND_SET = new Set<string>(TWIN_PROVENANCE_KINDS);
const ARCHETYPE_SET = new Set<string>(TWIN_ARCHETYPES);

const DEPTH_DIVERGENCE_DIRECTION_SET = new Set<string>(TWIN_DEPTH_DIVERGENCE_DIRECTIONS);

const TWIN_REPRESENTATION_KEYS: Record<TwinRepresentationMode, DictionaryKey> = {
	full_basin: 'twinRepresentations.full_basin',
	delta_wetland_mosaic: 'twinRepresentations.delta_wetland_mosaic',
	river_corridor_reach: 'twinRepresentations.river_corridor_reach',
	marine_shelf_section: 'twinRepresentations.marine_shelf_section'
};

const TWIN_ARCHETYPE_KEYS: Record<TwinArchetype, DictionaryKey> = {
	lake: 'twinArchetypes.lake',
	reservoir: 'twinArchetypes.reservoir',
	wetland: 'twinArchetypes.wetland',
	river: 'twinArchetypes.river',
	sea: 'twinArchetypes.sea'
};

export function twinRepresentationLabel(mode: TwinRepresentationMode, locale: Locale = 'tr'): string {
	return tIn(locale, TWIN_REPRESENTATION_KEYS[mode]);
}

export function twinArchetypeLabel(
	archetype: TwinArchetype | null | undefined,
	locale: Locale = 'tr'
): string {
	return tIn(locale, TWIN_ARCHETYPE_KEYS[archetype ?? 'lake']);
}

export function twinRepresentationLabelFor(
	mode: TwinRepresentationMode | null | undefined,
	locale: Locale = 'tr'
): string {
	return tIn(locale, TWIN_REPRESENTATION_KEYS[mode ?? 'full_basin']);
}

export function twinArchetypePluralLabel(archetype: TwinArchetype, locale: Locale = 'tr'): string {
	return tIn(locale, `twinArchetypePlurals.${archetype}` as DictionaryKey);
}

const SECTION_NAME_KEYS: Record<string, DictionaryKey> = {
	'Sakarya Nehri — Adapazarı alüvyal taşkın ovası kesiti': 'twinSections.21',
	'Gediz Nehri — Manisa ovası alüvyal kesiti': 'twinSections.23',
	'Karadeniz — Sinop/Samsun kıyı şelfi kesiti': 'twinSections.31',
	'Akdeniz — Antalya/Finike falez-deniz şelfi kesiti': 'twinSections.32',
	'Ege Denizi — İzmir/Karaburun-Foça kayalık yarımada ve şelf kesiti': 'twinSections.33',
	'Marmara Denizi — Çınarcık/İzmit şelfi-oluk kesiti': 'twinSections.34',
	'Atatürk Barajı — tam havza': 'twinSections.35',
	'Keban Barajı — tam havza': 'twinSections.36',
	'Göksu Deltası — Akgöl lagün ve sazlık mozaiği': 'twinSections.41',
	'Kızılırmak Deltası — Bafra lagün ve sulak alan mozaiği': 'twinSections.42',
	'Gediz Deltası — Ragıppaşa lagün ve tuzlu bataklık mozaiği': 'twinSections.43',
	'Fırat — Keban girişi vadi koridoru kesiti': 'twinSections.67',
	'Gölbaşı Gölü — tam havza': 'twinSections.2950',
	'Sücüllü Baraj Gölü — tam havza': 'twinSections.3434',
	'Demirköprü Baraj Gölü — tam havza': 'twinSections.3479',
	'Eymir Gölü — tam havza': 'twinSections.3689',
	'Almus Baraj Gölü — tam havza': 'twinSections.4090',
	'Bolluk Gölü — sulak alan mozaiği': 'twinSections.4244',
	'Çakıl Göleti — tam havza': 'twinSections.4820',
	'Taşoluk Baraj Gölü — tam havza': 'twinSections.4822',
	'Derince Baraj Gölü — tam havza': 'twinSections.4872',
	'Tahtalı Baraj Gölü — tam havza': 'twinSections.4998'
};

/** Declared section/reach name from section_metadata, localized (or null). */
export function twinSectionName(
	section: TwinSectionMetadata | null | undefined,
	locale: Locale = 'tr'
): string | null {
	if (!section) return null;
	const name =
		section.name_tr?.trim() ||
		section.reach_name_tr?.trim() ||
		section.section_name_tr?.trim() ||
		'';
	if (!name) return null;
	if (locale === 'tr') return name;
	const key = SECTION_NAME_KEYS[name];
	return tIn(locale, key ?? 'twin.sectionFallback');
}

function validateSectionMetadata(
	value: unknown,
	path: string,
	mode: TwinRepresentationMode
): TwinSectionMetadata {
	const section = requireRecord(value, path);
	const nameKeys = ['name_tr', 'reach_name_tr', 'section_name_tr'] as const;
	let hasName = false;
	for (const key of nameKeys) {
		const raw = section[key];
		if (raw !== undefined && raw !== null) {
			requireString(raw, `${path}.${key}`);
			hasName = true;
		}
	}
	if (!hasName) fail(path, 'requires a non-blank Turkish section name (name_tr|reach_name_tr|section_name_tr)');
	const bbox = requireArray(section.bbox, `${path}.bbox`).map((v, i) =>
		requireFiniteNumber(v, `${path}.bbox[${i}]`)
	);
	if (bbox.length !== 4 || bbox[0] >= bbox[2] || bbox[1] >= bbox[3]) {
		fail(`${path}.bbox`, 'must be four valid bounds [west,south,east,north]');
	}
	if (bbox[0] < -180 || bbox[2] > 180 || bbox[1] < -90 || bbox[3] > 90) {
		fail(`${path}.bbox`, 'out of range');
	}
	requirePositiveNumber(section.span_km, `${path}.span_km`);
	const declaration = requireString(section.declaration_tr, `${path}.declaration_tr`);
	if (mode === 'river_corridor_reach' && !declaration.includes('Temsili vadi kesiti')) {
		fail(`${path}.declaration_tr`, 'must declare Temsili vadi kesiti');
	}
	if (mode === 'marine_shelf_section' && !declaration.includes('Temsili kıyı şelfi kesiti')) {
		fail(`${path}.declaration_tr`, 'must declare Temsili kıyı şelfi kesiti');
	}
	return {
		...section,
		bbox: bbox as [number, number, number, number],
		span_km: section.span_km as number,
		declaration_tr: declaration
	} as TwinSectionMetadata;
}

interface ParsedArchetypeContract {
	archetype: TwinArchetype;
	representation_mode: TwinRepresentationMode;
	representation_label_tr: string;
	section_metadata: TwinSectionMetadata | null;
}

function validateArchetypeContract(
	source: Record<string, unknown>,
	path: string,
	options: { allowMissing?: boolean } = {}
): ParsedArchetypeContract {
	const rawArchetype = source.archetype;
	let archetype: TwinArchetype = 'lake';
	if (rawArchetype === undefined || rawArchetype === null) {
		if (!options.allowMissing) fail(`${path}.archetype`, 'is required');
	} else {
		const text = requireString(rawArchetype, `${path}.archetype`);
		if (!ARCHETYPE_SET.has(text)) {
			fail(`${path}.archetype`, `must be one of ${TWIN_ARCHETYPES.join('|')}`);
		}
		archetype = text as TwinArchetype;
	}
	const expectedMode = TWIN_REPRESENTATION_MODES[archetype];
	const rawMode = source.representation_mode;
	let mode: TwinRepresentationMode = expectedMode;
	if (rawMode === undefined || rawMode === null) {
		if (!options.allowMissing) fail(`${path}.representation_mode`, 'is required');
	} else {
		const text = requireString(rawMode, `${path}.representation_mode`);
		if (text !== expectedMode) {
			fail(`${path}.representation_mode`, `must be ${expectedMode} for archetype ${archetype}`);
		}
		mode = text as TwinRepresentationMode;
	}
	const expectedLabel = TWIN_REPRESENTATION_LABELS_TR[mode];
	const rawLabel = source.representation_label_tr;
	let label = expectedLabel;
	if (rawLabel === undefined || rawLabel === null) {
		if (!options.allowMissing) fail(`${path}.representation_label_tr`, 'is required');
	} else {
		label = requireString(rawLabel, `${path}.representation_label_tr`);
		if (label !== expectedLabel) {
			fail(`${path}.representation_label_tr`, `must match representation_mode ${mode}`);
		}
	}
	const rawSection = source.section_metadata;
	let sectionMetadata: TwinSectionMetadata | null = null;
	if (rawSection === undefined || rawSection === null) {
		if (archetype !== 'lake') fail(`${path}.section_metadata`, 'is required for non-lake archetypes');
	} else {
		sectionMetadata = validateSectionMetadata(rawSection, `${path}.section_metadata`, mode);
	}
	return {
		archetype,
		representation_mode: mode,
		representation_label_tr: label,
		section_metadata: sectionMetadata
	};
}

function validateDepthDivergence(
	value: unknown,
	path: string,
	maxDepth: number,
	maxDepthEvidence: Record<string, unknown>
): void {
	const div = requireRecord(value, path);
	requireBoolean(div.flagged, `${path}.flagged`);
	const threshold = requireFiniteNumber(div.threshold_ratio, `${path}.threshold_ratio`);
	if (threshold !== TWIN_DEPTH_DIVERGENCE_THRESHOLD) {
		fail(`${path}.threshold_ratio`, `expected ${TWIN_DEPTH_DIVERGENCE_THRESHOLD}`);
	}
	const modeled = requirePositiveNumber(div.modeled_max_depth_m, `${path}.modeled_max_depth_m`);
	if (Math.abs(modeled - maxDepth) > 0.01) {
		fail(`${path}.modeled_max_depth_m`, 'must equal bathymetry.max_depth_m');
	}
	const cited = requirePositiveNumber(div.cited_max_depth_m, `${path}.cited_max_depth_m`);
	const evidenceValue = requirePositiveNumber(maxDepthEvidence.value_m, 'bathymetry.max_depth_evidence.value_m');
	if (Math.abs(cited - evidenceValue) > 0.01) {
		fail(`${path}.cited_max_depth_m`, 'must equal bathymetry.max_depth_evidence.value_m');
	}
	const ratio = requireFiniteNumber(div.ratio, `${path}.ratio`);
	if (ratio < 1) fail(`${path}.ratio`, 'must be >= 1');
	const expectedRatio = Math.max(modeled / cited, cited / modeled);
	if (Math.abs(ratio - expectedRatio) > 0.02) {
		fail(`${path}.ratio`, 'does not match modeled/cited depths');
	}
	const expectedFlag = expectedRatio >= TWIN_DEPTH_DIVERGENCE_THRESHOLD;
	if (div.flagged !== expectedFlag) {
		fail(`${path}.flagged`, 'disagrees with threshold_ratio');
	}
	const direction = requireString(div.direction, `${path}.direction`);
	if (!DEPTH_DIVERGENCE_DIRECTION_SET.has(direction)) {
		fail(`${path}.direction`, `must be one of ${TWIN_DEPTH_DIVERGENCE_DIRECTIONS.join('|')}`);
	}
	const expectedDirection =
		Math.abs(modeled - cited) <= 0.01
			? 'aligned'
			: modeled > cited
				? 'overestimate'
				: 'underestimate';
	if (direction !== expectedDirection) {
		fail(`${path}.direction`, `must be ${expectedDirection}`);
	}
	const citedObs = requireRecord(div.cited_observation, `${path}.cited_observation`);
	const paperId = requirePositiveInt(citedObs.paper_id, `${path}.cited_observation.paper_id`);
	const pageNo = requirePositiveInt(citedObs.page_no, `${path}.cited_observation.page_no`);
	const quote = requireString(citedObs.quote_span, `${path}.cited_observation.quote_span`);
	const method = requireString(
		citedObs.extraction_method,
		`${path}.cited_observation.extraction_method`
	);
	if (
		paperId !== maxDepthEvidence.paper_id ||
		pageNo !== maxDepthEvidence.page_no ||
		quote !== maxDepthEvidence.quote_span ||
		method !== maxDepthEvidence.extraction_method
	) {
		fail(`${path}.cited_observation`, 'must match bathymetry.max_depth_evidence');
	}
}

/**
 * Validate the core LakeTwinBundle v1 contract at the loader boundary.
 *
 * Args:
 *   raw: Parsed JSON value from `/api/v1/water-bodies/{id}/twin` or static file.
 *
 * Returns:
 *   Strict typed bundle. Unknown extra fields are preserved.
 *
 * Raises:
 *   TwinParseError: With the failing field path and reason.
 */
export function parseTwinBundle(raw: unknown): TwinBundle {
	const root = requireRecord(raw, 'bundle');
	if (root.schema_version !== TWIN_SCHEMA_VERSION) {
		fail('schema_version', `expected ${TWIN_SCHEMA_VERSION}`);
	}
	if (root.bundle_type !== undefined && root.bundle_type !== 'LakeTwinBundle') {
		fail('bundle_type', 'expected LakeTwinBundle');
	}
	requirePositiveInt(root.water_body_id, 'water_body_id');
	requireString(root.name, 'name');
	const archetypeContract = validateArchetypeContract(root, 'bundle', { allowMissing: true });

	const center = requireRecord(root.center, 'center');
	const lon = requireFiniteNumber(center.lon, 'center.lon');
	const lat = requireFiniteNumber(center.lat, 'center.lat');
	if (lon < -180 || lon > 180) fail('center.lon', 'out of range');
	if (lat < -90 || lat > 90) fail('center.lat', 'out of range');

	const bbox = requireArray(root.bbox, 'bbox').map((v, i) => requireFiniteNumber(v, `bbox[${i}]`));
	if (bbox.length !== 4 || bbox[0] >= bbox[2] || bbox[1] >= bbox[3]) fail('bbox', 'must be [west,south,east,north]');

	const dx = requirePositiveNumber(root.dx_m, 'dx_m');
	const dy = requirePositiveNumber(root.dy_m, 'dy_m');
	const contour = requirePositiveNumber(root.contour_interval_m, 'contour_interval_m');
	if (root.vertical_exaggeration !== undefined) {
		requirePositiveNumber(root.vertical_exaggeration, 'vertical_exaggeration');
	}

	const grid = requireRecord(root.grid, 'grid');
	const width = requirePositiveInt(grid.width, 'grid.width');
	const height = requirePositiveInt(grid.height, 'grid.height');
	if (width > TWIN_MAX_GRID_DIM || height > TWIN_MAX_GRID_DIM) {
		fail('grid', `dimensions exceed ${TWIN_MAX_GRID_DIM} cap`);
	}

	const terrain = requireRecord(root.terrain, 'terrain');
	validateGridSection(terrain, 'terrain', width, height);
	const terrainMin = requireFiniteNumber(terrain.elevation_min_m, 'terrain.elevation_min_m');
	const terrainMax = requireFiniteNumber(terrain.elevation_max_m, 'terrain.elevation_max_m');
	if (terrainMin > terrainMax) fail('terrain', 'elevation_min_m exceeds elevation_max_m');
	if (terrain.kind !== 'geospatial_measured') fail('terrain.kind', 'must be geospatial_measured');
	if (terrain.encoding !== 'png_u16_base64') fail('terrain.encoding', 'expected png_u16_base64');

	const bathymetry = requireRecord(root.bathymetry, 'bathymetry');
	const bathymetryStatus = requireString(bathymetry.status, 'bathymetry.status');
	if (!BATHYMETRY_STATUS_SET.has(bathymetryStatus)) {
		fail('bathymetry.status', `must be one of ${TWIN_BATHYMETRY_STATUSES.join('|')}`);
	}
	requireString(bathymetry.model, 'bathymetry.model');
	if (typeof bathymetry.fallback_flag !== 'boolean') {
		fail('bathymetry.fallback_flag', 'must be bool');
	}
	let maxDepth = 0;
	if (bathymetryStatus === 'no_bathymetry') {
		if (bathymetry.data_b64) {
			fail('bathymetry.data_b64', 'no_bathymetry must not include bathy data_b64');
		}
		if (bathymetry.fallback_flag === true) {
			fail('bathymetry.fallback_flag', 'no_bathymetry must not be flagged modeled fallback');
		}
		if (bathymetry.kind !== undefined && !PROVENANCE_KIND_SET.has(String(bathymetry.kind))) {
			fail('bathymetry.kind', 'must be a provenance kind');
		}
		if (bathymetry.provenance_ids !== undefined) {
			requireArray(bathymetry.provenance_ids, 'bathymetry.provenance_ids');
		}
	} else {
		validateGridSection(bathymetry, 'bathymetry', width, height);
		maxDepth = requirePositiveNumber(bathymetry.max_depth_m, 'bathymetry.max_depth_m');
		if (maxDepth > 12000) fail('bathymetry.max_depth_m', 'out of plausible range');
		if (bathymetry.encoding !== 'png_u16_base64') fail('bathymetry.encoding', 'expected png_u16_base64');
		if (!PROVENANCE_KIND_SET.has(String(bathymetry.kind))) fail('bathymetry.kind', 'must be a provenance kind');
		requireArray(bathymetry.provenance_ids, 'bathymetry.provenance_ids');
		const curves = requireRecord(bathymetry.curves, 'bathymetry.curves');
		for (const key of ['depth_m', 'area_m2', 'volume_m3'] as const) {
			const values = requireArray(curves[key], `bathymetry.curves.${key}`).map((v, i) =>
				requireFiniteNumber(v, `bathymetry.curves.${key}[${i}]`)
			);
			if (values.length < 2) fail(`bathymetry.curves.${key}`, 'must have at least 2 points');
			if (key !== 'volume_m3' && values.some((v) => v < 0)) fail(`bathymetry.curves.${key}`, 'negative value');
		}
		if (requireArray(curves.depth_m, 'bathymetry.curves.depth_m').length !== requireArray(curves.area_m2, 'bathymetry.curves.area_m2').length) {
			fail('bathymetry.curves', 'depth_m/area_m2/volume_m3 lengths differ');
		}
		if (requireArray(curves.depth_m, 'bathymetry.curves.depth_m').length !== requireArray(curves.volume_m3, 'bathymetry.curves.volume_m3').length) {
			fail('bathymetry.curves', 'depth_m/volume_m3 lengths differ');
		}
		const noCitedDepth =
			bathymetry.depth_evidence_status === 'no_cited_max_depth_observation';
		if (
			bathymetry.depth_evidence_status !== undefined &&
			bathymetry.depth_evidence_status !== null &&
			typeof bathymetry.depth_evidence_status !== 'string'
		) {
			fail('bathymetry.depth_evidence_status', 'must be a string or null');
		}
		let maxDepthEvidence: Record<string, unknown> = {};
		if (noCitedDepth) {
			if (bathymetry.max_depth_evidence !== undefined && bathymetry.max_depth_evidence !== null) {
				fail(
					'bathymetry.max_depth_evidence',
					'no_cited_max_depth_observation must not invent max_depth_evidence'
				);
			}
			if (bathymetry.depth_divergence !== undefined && bathymetry.depth_divergence !== null) {
				fail(
					'bathymetry.depth_divergence',
					'no_cited_max_depth_observation must not invent depth_divergence'
				);
			}
		} else {
			maxDepthEvidence = requireRecord(
				bathymetry.max_depth_evidence,
				'bathymetry.max_depth_evidence'
			);
			requirePositiveInt(maxDepthEvidence.paper_id, 'bathymetry.max_depth_evidence.paper_id');
			requirePositiveInt(maxDepthEvidence.page_no, 'bathymetry.max_depth_evidence.page_no');
			requireString(maxDepthEvidence.quote_span, 'bathymetry.max_depth_evidence.quote_span');
			requireString(
				maxDepthEvidence.extraction_method,
				'bathymetry.max_depth_evidence.extraction_method'
			);
		}
		const depthObs =
			bathymetry.depth_observations === undefined && noCitedDepth
				? []
				: requireArray(bathymetry.depth_observations, 'bathymetry.depth_observations');
		if (depthObs.length === 0 && !noCitedDepth) {
			fail('bathymetry.depth_observations', 'must preserve separate values');
		}
		depthObs.forEach((rawObservation, i) => {
			const path = `bathymetry.depth_observations[${i}]`;
			const observation = requireRecord(rawObservation, path);
			requireFiniteNumber(observation.value_m, `${path}.value_m`);
			if (bathymetryStatus === 'modeled_fallback') {
				const evidence = requireRecord(observation.evidence, `${path}.evidence`);
				requirePositiveInt(evidence.paper_id, `${path}.evidence.paper_id`);
				requirePositiveInt(evidence.page_no, `${path}.evidence.page_no`);
				requireString(evidence.quote_span, `${path}.evidence.quote_span`);
				requireString(evidence.extraction_method, `${path}.evidence.extraction_method`);
			}
		});
		if (bathymetryStatus === 'globathy_matched' || bathymetryStatus === 'marine_bathymetry_matched') {
			requireNonNegativeInt(bathymetry.nodata_water_cells, 'bathymetry.nodata_water_cells');
			const validWaterCells = requirePositiveInt(
				bathymetry.valid_water_cells,
				'bathymetry.valid_water_cells'
			);
			if (validWaterCells <= Number(bathymetry.nodata_water_cells)) {
				// A GLOBathy slice can legitimately have more valid cells than nodata
				// cells; guard only the impossible all-nodata case.
				fail('bathymetry.nodata_water_cells', 'must be smaller than valid_water_cells');
			}
		}
		if (bathymetryStatus === 'globathy_matched') {
			if (!noCitedDepth) {
				validateDepthDivergence(
					bathymetry.depth_divergence,
					'bathymetry.depth_divergence',
					maxDepth,
					maxDepthEvidence
				);
			}
		}
		if (bathymetryStatus === 'marine_bathymetry_matched') {
			requireString(bathymetry.dataset, 'bathymetry.dataset');
			if (!/emodnet|etopo|gebco/i.test(String(bathymetry.dataset))) {
				fail('bathymetry.dataset', 'marine bathymetry must name EMODnet/ETOPO/GEBCO');
			}
			requireString(bathymetry.source_license, 'bathymetry.source_license');
			requireString(bathymetry.source_attribution, 'bathymetry.source_attribution');
		}
		if (bathymetryStatus === 'modeled_fallback') {
			if (bathymetry.fallback_flag !== true) {
				fail('bathymetry.fallback_flag', 'modeled_fallback requires fallback_flag=true');
			}
			requireString(bathymetry.fallback_reason, 'bathymetry.fallback_reason');
			const hav = requireRecord(bathymetry.hav_curve ?? bathymetry.h_a_v_curve, 'bathymetry.hav_curve');
			for (const key of ['depth_m', 'area_frac', 'volume_frac'] as const) {
				if (requireArray(hav[key], `bathymetry.hav_curve.${key}`).length < 2) {
					fail(`bathymetry.hav_curve.${key}`, 'must have at least 2 points');
				}
			}
		} else if (bathymetry.fallback_flag === true) {
			fail('bathymetry.fallback_flag', `${bathymetryStatus} must not set fallback_flag=true`);
		}
	}

	const shoreline = requireRecord(root.shoreline, 'shoreline');
	if (shoreline.mask_encoding !== 'png_u8_base64') fail('shoreline.mask_encoding', 'expected png_u8_base64');
	requireString(shoreline.mask_b64, 'shoreline.mask_b64');
	if (shoreline.source !== undefined) {
		const source = requireString(shoreline.source, 'shoreline.source');
		if (!(TWIN_SHORELINE_SOURCES as readonly string[]).includes(source)) {
			fail('shoreline.source', `unknown shoreline source ${source}`);
		}
	}

	const worldcover = requireRecord(root.worldcover, 'worldcover');
	validateGridSection(worldcover, 'worldcover', width, height, false, false);
	if (worldcover.encoding !== undefined && worldcover.encoding !== 'png_u8_base64') {
		fail('worldcover.encoding', 'expected png_u8_base64');
	}

	// Canonical LakeTwinBundle v1 (merged A2) nests categories in `provenance`
	// and lists layer source entries in `provenance_sources`; accept the older
	// flat `provenance` + `provenance_categories` shape as a compatibility path.
	const provenanceRaw = root.provenance;
	let categorySource: Record<string, unknown>;
	let provenanceSource: unknown[];
	if (Array.isArray(provenanceRaw)) {
		provenanceSource = provenanceRaw;
		categorySource = requireRecord(root.provenance_categories, 'provenance_categories');
	} else {
		categorySource = requireRecord(provenanceRaw, 'provenance');
		if (Array.isArray(root.provenance_sources)) {
			provenanceSource = root.provenance_sources;
		} else {
			provenanceSource = [
				...(requireArray(categorySource.geospatial_measured, 'provenance.geospatial_measured') as unknown[]),
				...(requireArray(categorySource.geospatial_modeled, 'provenance.geospatial_modeled') as unknown[]),
				...(requireArray(categorySource.simulated, 'provenance.simulated') as unknown[])
			];
		}
	}
	const provenance = provenanceSource.map((entry, i) => {
		const path = `provenance_sources[${i}]`;
		const p = requireRecord(entry, path);
		const id = p.id ?? p.provenance_id;
		requireString(id, `${path}.id`);
		const kind = requireString(p.kind, `${path}.kind`);
		if (!PROVENANCE_KIND_SET.has(kind)) fail(`${path}.kind`, `unknown provenance kind ${kind}`);
		requireString(p.layer, `${path}.layer`);
		requireString(p.dataset, `${path}.dataset`);
		requireString(p.license, `${path}.license`);
		requireAllowedProvenanceUrl(p.source_url, `${path}.source_url`);
		requireString(p.retrieved_at, `${path}.retrieved_at`);
		requireString(p.sha256, `${path}.sha256`);
		if (p.resolution_m !== null && p.resolution_m !== undefined) {
			requirePositiveNumber(p.resolution_m, `${path}.resolution_m`);
		}
		return { ...p, id };
	});
	if (provenance.length === 0) fail('provenance', 'must not be empty');

	const categories: Record<string, unknown> = {};
	for (const kind of TWIN_PROVENANCE_KINDS) {
		categories[kind] = requireArray(categorySource[kind], `provenance.${kind}`);
	}
	const observations = categories.observation as unknown[];
	observations.forEach((entry, i) => {
		const path = `provenance.observation[${i}]`;
		const o = requireRecord(entry, path);
		if (o.record_type === 'layer_summary') {
			requireString(o.dataset, `${path}.dataset`);
			requireString(o.license, `${path}.license`);
			return;
		}
		requirePositiveInt(o.paper_id, `${path}.paper_id`);
		requirePositiveInt(o.page_no, `${path}.page_no`);
		requireString(o.quote_span, `${path}.quote_span`);
		requireString(o.extraction_method, `${path}.extraction_method`);
	});

	if (bathymetryStatus === 'marine_bathymetry_matched') {
		const provenanceEntries = provenance as unknown as TwinProvenanceEntry[];
		const modeledBathy = provenanceEntries.filter(
			(entry) =>
				entry.kind === 'geospatial_modeled' &&
				entry.layer === 'bathymetry' &&
				(entry as unknown as Record<string, unknown>).fallback_flag !== true
		);
		if (modeledBathy.length === 0) {
			fail('provenance', 'marine_bathymetry_matched requires non-fallback bathymetry provenance');
		}
		const matched = modeledBathy[0] as unknown as Record<string, unknown>;
		if (!/emodnet|etopo|gebco/i.test(String(matched.dataset ?? ''))) {
			fail('provenance', 'marine bathymetry provenance must name EMODnet/ETOPO/GEBCO');
		}
		if (!/cc-by|cc0|public domain/i.test(String(matched.license ?? ''))) {
			fail('provenance', 'marine bathymetry provenance requires an open license');
		}
		if (typeof matched.match_method !== 'string' || !matched.match_method.trim()) {
			fail('provenance', 'marine bathymetry provenance requires match_method');
		}
	}

	const contradictions = requireArray(root.contradictions, 'contradictions').map((entry, i) => {
		const path = `contradictions[${i}]`;
		const c = requireRecord(entry, path);
		requireString(c.field, `${path}.field`);
		requireString(c.subject, `${path}.subject`);
		const values = requireArray(c.values, `${path}.values`).map((v, j) =>
			requireFiniteNumber(v, `${path}.values[${j}]`)
		);
		requireArray(c.sources, `${path}.sources`);
		return c;
	});

	const entities = requireRecord(root.entities, 'entities');
	if (entities.archetype !== undefined) {
		const entityArchetype = requireString(entities.archetype, 'entities.archetype');
		if (!ARCHETYPE_SET.has(entityArchetype)) {
			fail('entities.archetype', `must be one of ${TWIN_ARCHETYPES.join('|')}`);
		}
		if (entityArchetype !== archetypeContract.archetype) {
			fail('entities.archetype', `must match bundle archetype ${archetypeContract.archetype}`);
		}
	}
	const registryRaw = requireArray(entities.registry, 'entities.registry');
	const registry = registryRaw.map((value, i) =>
		requireString(value, `entities.registry[${i}]`)
	);
	const registrySet = new Set(registry);
	if (registrySet.size !== registry.length) fail('entities.registry', 'duplicate canonical id');
	for (const id of registry) {
		if (!CANONICAL_SET.has(id)) fail('entities.registry', `unknown canonical id ${id}`);
	}
	if (
		registrySet.size !== LEGACY_CANONICAL_SET.size &&
		registrySet.size !== V2_CANONICAL_SET.size &&
		registrySet.size !== V3_CANONICAL_SET.size &&
		registrySet.size !== CANONICAL_SET.size
	) {
		fail(
			'entities.registry',
			'must contain either the 17 legacy, 26 v2, 56 v3 or all 64 v4 canonical entity ids'
		);
	}
	const contractRaw = requireRecord(entities.contract, 'entities.contract');
	const contractKeys = Object.keys(contractRaw);
	if (contractKeys.length !== registrySet.size || contractKeys.some((id) => !registrySet.has(id))) {
		fail('entities.contract', 'must match entities.registry ids');
	}
	const contract: Record<string, Record<string, unknown>> = {};
	for (const [canonicalId, rawMeta] of Object.entries(contractRaw)) {
		const meta = requireRecord(rawMeta, `entities.contract.${canonicalId}`);
		const rawGuild = requireString(meta.guild, `entities.contract.${canonicalId}.guild`);
		const guild = normalizeTwinGuild(rawGuild, canonicalId);
		if (!guild) fail(`entities.contract.${canonicalId}.guild`, `unknown guild ${rawGuild}`);
		requireNonNegativeInt(meta.placed_count, `entities.contract.${canonicalId}.placed_count`);
		if (meta.status !== undefined) {
			const status = requireString(meta.status, `entities.contract.${canonicalId}.status`);
			if (!['placed', 'zero_markers', 'archetype_excluded'].includes(status)) {
				fail(`entities.contract.${canonicalId}.status`, `unknown status ${status}`);
			}
		}
		contract[canonicalId] = { ...meta, guild };
	}
	const itemsRaw = requireArray(entities.items, 'entities.items');
	if (itemsRaw.length > TWIN_MAX_INSTANCES) {
		fail('entities.items', `exceeds ${TWIN_MAX_INSTANCES} instanced cap`);
	}
	const observedIds = new Set<string>();
	let faunaCount = 0;
	const items = itemsRaw.map((rawItem, i) => {
		const path = `entities.items[${i}]`;
		const item = requireRecord(rawItem, path);
		const canonicalId = requireString(item.canonical_id, `${path}.canonical_id`);
		if (!CANONICAL_SET.has(canonicalId)) fail(`${path}.canonical_id`, `unknown canonical id ${canonicalId}`);
		if (!registrySet.has(canonicalId)) {
			fail(`${path}.canonical_id`, `not present in entities.registry (${canonicalId})`);
		}
		const rawGuild = requireString(item.guild, `${path}.guild`);
		const normalizedGuild = normalizeTwinGuild(rawGuild, canonicalId);
		if (!normalizedGuild) fail(`${path}.guild`, `unknown guild ${rawGuild}`);
		const guild = normalizedGuild;
		const contractGuild = contract[canonicalId].guild;
		if (guild !== contractGuild) {
			fail(`${path}.guild`, `does not match contract guild ${String(contractGuild)}`);
		}
		if (contract[canonicalId].status === 'archetype_excluded') {
			fail(`${path}.canonical_id`, `entity ${canonicalId} is archetype-excluded`);
		}
		const x = requireFiniteNumber(item.x, `${path}.x`);
		const y = requireFiniteNumber(item.y, `${path}.y`);
		if (x < 0 || x > width || y < 0 || y > height) fail(path, 'entity grid coordinate out of bounds');
		const elevation = requireFiniteNumber(item.elevation_m, `${path}.elevation_m`);
		if (elevation < -500 || elevation > 9000) fail(`${path}.elevation_m`, 'out of plausible range');
		const depth = requireFiniteNumber(item.depth_m, `${path}.depth_m`);
		const depthCap = bathymetryStatus === 'no_bathymetry' ? 12000 : maxDepth + 0.5;
		if (depth < 0 || depth > depthCap) fail(`${path}.depth_m`, 'out of range');
		const gate = requireRecord(item.evidence_gate, `${path}.evidence_gate`);
		if (gate.passed !== true) fail(`${path}.evidence_gate`, 'unpassed evidence gate cannot be rendered');
		if (gate.source_record_url !== undefined && gate.source_record_url !== null) {
			requireNavigableEvidenceUrl(gate.source_record_url, `${path}.evidence_gate.source_record_url`);
		}
		requireString(gate.status, `${path}.evidence_gate.status`);
		const provIds = requireArray(item.provenance_ids, `${path}.provenance_ids`);
		if (provIds.some((v) => typeof v !== 'string')) fail(`${path}.provenance_ids`, 'must be strings');
		if (EVIDENCE_REQUIRED_SET.has(canonicalId)) {
			const evidenceIds = requireArray(gate.evidence_ids, `${path}.evidence_gate.evidence_ids`);
			if (evidenceIds.length === 0 || evidenceIds.some((v) => typeof v !== 'string' || !v.trim())) {
				fail(
					`${path}.evidence_gate.evidence_ids`,
					`${canonicalId} requires non-empty evidence ids`
				);
			}
		}
		const isFaunaGuild =
			guild === 'fauna_underwater' || guild === 'fauna_birds_riparian';
		if (isFaunaGuild) {
			faunaCount += 1;
			if (gate.status !== 'evidence_backed_occurrence') {
				fail(`${path}.evidence_gate`, 'fauna markers require evidence_backed_occurrence');
			}
			const evidenceIds = requireArray(gate.evidence_ids, `${path}.evidence_gate.evidence_ids`);
			if (evidenceIds.length === 0) fail(`${path}.evidence_gate.evidence_ids`, 'fauna requires occurrence ids');
		}
		observedIds.add(canonicalId);
		return { ...(item as unknown as TwinEntityItem), guild };
	});
	if (typeof entities.count === 'number' && entities.count !== items.length) {
		fail('entities.count', `declared ${entities.count} does not match ${items.length} items`);
	}
	const maxPerId = entities.max_markers_per_canonical_id;
	if (typeof maxPerId === 'number' && maxPerId > 0 && faunaCount > 0) {
		const faunaBy = new Map<string, number>();
		for (const item of items) {
			if (item.guild !== 'fauna_underwater' && item.guild !== 'fauna_birds_riparian') continue;
			const id = item.canonical_id as string;
			faunaBy.set(id, (faunaBy.get(id) ?? 0) + 1);
		}
		for (const [id, count] of faunaBy) {
			if (count > maxPerId) fail('entities.items', `fauna ${id} count ${count} exceeds cap ${maxPerId}`);
		}
	}

	const meta = requireRecord(root.meta, 'meta');
	if (meta.archetype_profile !== undefined) {
		const profile = requireRecord(meta.archetype_profile, 'meta.archetype_profile');
		const profileArchetype = requireString(profile.archetype, 'meta.archetype_profile.archetype');
		if (profileArchetype !== archetypeContract.archetype) {
			fail('meta.archetype_profile.archetype', `must equal bundle archetype ${archetypeContract.archetype}`);
		}
		const profileMode = requireString(profile.representation_mode, 'meta.archetype_profile.representation_mode');
		if (profileMode !== archetypeContract.representation_mode) {
			fail(
				'meta.archetype_profile.representation_mode',
				`must equal bundle representation_mode ${archetypeContract.representation_mode}`
			);
		}
		const profileLabel = requireString(
			profile.representation_label_tr,
			'meta.archetype_profile.representation_label_tr'
		);
		if (profileLabel !== archetypeContract.representation_label_tr) {
			fail(
				'meta.archetype_profile.representation_label_tr',
				'must equal bundle representation_label_tr'
			);
		}
		if (profile.section_metadata !== undefined && profile.section_metadata !== null) {
			validateSectionMetadata(
				profile.section_metadata,
				'meta.archetype_profile.section_metadata',
				archetypeContract.representation_mode
			);
		}
	} else if (archetypeContract.archetype !== 'lake') {
		fail('meta.archetype_profile', 'is required for non-lake archetypes');
	}
	const chem = meta.chemistry_summary;
	if (chem !== undefined) {
		const c = requireRecord(chem, 'meta.chemistry_summary');
		if (c.ph_min !== undefined && c.ph_min !== null) requireFiniteNumber(c.ph_min, 'meta.chemistry_summary.ph_min');
		if (c.ph_max !== undefined && c.ph_max !== null) requireFiniteNumber(c.ph_max, 'meta.chemistry_summary.ph_max');
		if (c.salinity_quote_ppt_max !== undefined && c.salinity_quote_ppt_max !== null) {
			requirePositiveNumber(c.salinity_quote_ppt_max, 'meta.chemistry_summary.salinity_quote_ppt_max');
		}
		for (const key of ['ph_records', 'salinity_records'] as const) {
			if (c[key] !== undefined) {
				requireArray(c[key], `meta.chemistry_summary.${key}`).forEach((record, i) => {
					const p = `meta.chemistry_summary.${key}[${i}]`;
					const rec = requireRecord(record, p);
					requirePositiveInt(rec.paper_id, `${p}.paper_id`);
					requirePositiveInt(rec.page_no, `${p}.page_no`);
					requireString(rec.quote_span, `${p}.quote_span`);
					requireString(rec.extraction_method, `${p}.extraction_method`);
				});
			}
		}
	}

	return {
		...(root as unknown as TwinBundle),
		schema_version: TWIN_SCHEMA_VERSION,
		water_body_id: root.water_body_id as number,
		name: root.name as string,
		archetype: archetypeContract.archetype,
		representation_mode: archetypeContract.representation_mode,
		representation_label_tr: archetypeContract.representation_label_tr,
		section_metadata: archetypeContract.section_metadata,
		center: { lon, lat },
		bbox,
		dx_m: dx,
		dy_m: dy,
		contour_interval_m: contour,
		grid: grid as TwinBundle['grid'],
		terrain: terrain as unknown as TwinTerrainSection,
		bathymetry: {
			...(bathymetry as unknown as TwinBathymetrySection),
			status: bathymetryStatus as TwinBathymetryStatus,
			kind: (bathymetry.kind as TwinProvenanceKind | undefined) ?? 'geospatial_modeled',
			provenance_ids: (bathymetry.provenance_ids as string[] | undefined) ?? []
		},
		shoreline: shoreline as unknown as TwinShorelineSection,
		worldcover: worldcover as unknown as TwinWorldCoverSection,
		provenance: provenance as unknown as TwinProvenanceEntry[],
		provenance_categories: categories as unknown as TwinBundle['provenance_categories'],
		contradictions: contradictions as unknown as TwinContradiction[],
		entities: {
			...(entities as unknown as TwinEntitiesSection),
			contract: contract as TwinEntitiesSection['contract'],
			items: items as unknown as TwinEntityItem[]
		},
		meta: meta as TwinBundle['meta']
	};
}

/**
 * Validate the static twin catalog manifest (`static/twin/manifest.json`).
 *
 * Parses every entry at the boundary so `/ikiz`, the switcher and the
 * verification script share one strict catalog view. Unknown extra fields are
 * preserved for forward-compatible A2 metadata.
 *
 * Args:
 *   raw: Parsed JSON value from `/twin/manifest.json`.
 *
 * Returns:
 *   Strict typed catalog with unique positive lake ids.
 *
 * Raises:
 *   TwinParseError: With the failing entry path and reason.
 */
const LEGO_GUILD_SET = new Set<string>(TWIN_LEGO_GUILDS);
const LEGO_TINT_SET = new Set<string>(TWIN_LEGO_CLIMATE_TINTS);
const LEGO_LEVEL_SET = new Set<string>(TWIN_LEGO_CLIMATE_LEVELS);
const TEMPORAL_PROPERTY_SET = new Set<string>(TWIN_TEMPORAL_PROPERTIES);
const ENTITY_LEGO_GUILD: Record<string, TwinLegoGuild> = {
	flora_pinus_nigra: 'flora_shore',
	flora_cedrus_libani: 'flora_shore',
	flora_steppe_shrub: 'flora_shore',
	flora_riparian_willow: 'flora_shore',
	flora_reedbed: 'flora_shore',
	flora_halophyte: 'flora_shore',
	flora_riparian_gallery: 'flora_shore',
	flora_alpine_meadow: 'flora_shore',
	flora_mediterranean_maquis: 'flora_shore',
	flora_sedge_tussock: 'flora_shore',
	flora_autumn_poplar: 'flora_shore',
	geo_volcanic_basalt: 'geology_landform',
	geo_karst_limestone: 'geology_landform',
	geo_hydromagnesite_shelf: 'geology_landform',
	geo_microbialite_tower: 'geology_landform',
	geo_salt_crust: 'geology_landform',
	geo_canyon_wall: 'geology_landform',
	geo_alluvial_bar: 'geology_landform',
	geo_coastal_cliff: 'geology_landform',
	struct_dam_crest: 'geology_landform',
	geo_mountain_ridge: 'geology_landform',
	geo_delta_mudflat: 'geology_landform',
	struct_wooden_pier: 'geology_landform',
	aqua_macrophyte: 'aquatic_benthic',
	aqua_littoral_cobble: 'aquatic_benthic',
	aqua_pelagic_shimmer: 'aquatic_benthic',
	aqua_seagrass_posidonia: 'aquatic_benthic',
	aqua_benthic_sand_silt: 'aquatic_benthic',
	aqua_spring_bubbles: 'aquatic_benthic',
	aqua_submerged_reef: 'aquatic_benthic',
	aqua_algal_tint: 'aquatic_benthic',
	flora_water_lily: 'aquatic_benthic',
	fauna_pearl_mullet: 'fauna_underwater',
	fauna_freshwater_fish: 'fauna_underwater',
	fauna_endemic_killifish: 'fauna_underwater',
	fauna_crayfish: 'fauna_underwater',
	fauna_marine_fish_school: 'fauna_underwater',
	fauna_pelagic_jellyfish: 'fauna_underwater',
	fauna_waterfowl_flamingo: 'fauna_birds_riparian',
	fauna_wetland_pelican: 'fauna_birds_riparian',
	fauna_marine_seabird: 'fauna_birds_riparian',
	fauna_heron_stork: 'fauna_birds_riparian',
	fauna_wild_duck: 'fauna_birds_riparian',
	fauna_kingfisher: 'fauna_birds_riparian',
	fauna_coastal_tern: 'fauna_birds_riparian',
	fauna_soaring_raptor: 'fauna_birds_riparian',
	fauna_riparian_frog: 'fauna_birds_riparian',
	fauna_freshwater_turtle: 'fauna_birds_riparian',
	atmo_spring_bloom_mist: 'climate_atmosphere',
	atmo_summer_haze: 'climate_atmosphere',
	atmo_autumn_flock_glow: 'climate_atmosphere',
	atmo_winter_snow_ice: 'climate_atmosphere',
	atmo_clear_sunbeam: 'climate_atmosphere',
	atmo_breeze_ripples: 'climate_atmosphere',
	atmo_overcast_cloud: 'climate_atmosphere',
	atmo_mountain_mist: 'climate_atmosphere',
	fauna_water_buffalo: 'fauna_birds_riparian',
	fauna_abant_trout: 'fauna_underwater',
	fauna_black_sea_dolphin: 'fauna_underwater',
	fauna_otter: 'fauna_birds_riparian',
	geo_thermal_vent: 'geology_landform',
	geo_karst_sinkhole: 'geology_landform',
	struct_bird_tower: 'geology_landform',
	struct_hydro_station: 'geology_landform'
};
const TEMPORAL_PROPERTY_KEYS: Record<string, DictionaryKey> = {
	temperature: 'properties.temperature',
	ph: 'properties.ph',
	dissolved_oxygen: 'properties.dissolved_oxygen',
	salinity: 'properties.salinity',
	conductivity: 'properties.conductivity',
	chlorophyll_a: 'properties.chlorophyll_a',
	nitrogen: 'properties.nitrogen',
	phosphorus: 'properties.phosphorus',
	turbidity: 'properties.turbidity',
	flow: 'properties.flow'
};
const TEMPORAL_PROPERTY_LABELS_TR: Record<string, string> = Object.fromEntries(
	Object.entries(TEMPORAL_PROPERTY_KEYS).map(([token, key]) => [token, tIn('tr', key)])
);

/**
 * Strictly parse one deterministic Lego recipe at the manifest boundary.
 *
 * Args:
 *   raw: Raw `lego_recipe` JSON value.
 *   path: Diagnostic path prefix.
 *
 * Returns:
 *   Typed recipe with six guilds, bounded evidenced IDs and closed ambient pieces.
 */
export function parseTwinLegoRecipe(raw: unknown, path = 'lego_recipe'): TwinLegoRecipe {
	const root = requireRecord(raw, path);
	if (root.schema !== TWIN_LEGO_RECIPE_SCHEMA) {
		fail(`${path}.schema`, `expected ${TWIN_LEGO_RECIPE_SCHEMA}`);
	}
	const seed = requireString(root.seed, `${path}.seed`).toLowerCase();
	if (!/^[0-9a-f]{64}$/.test(seed)) fail(`${path}.seed`, 'expected 64 hex characters');
	const archetype = requireString(root.archetype, `${path}.archetype`);
	if (!ARCHETYPE_SET.has(archetype)) fail(`${path}.archetype`, `unknown archetype ${archetype}`);
	const guildsRaw = requireArray(root.guilds, `${path}.guilds`);
	if (guildsRaw.length !== TWIN_LEGO_GUILDS.length) {
		fail(`${path}.guilds`, `expected ${TWIN_LEGO_GUILDS.length} guilds`);
	}
	const guilds: TwinLegoGuild[] = [];
	for (let i = 0; i < guildsRaw.length; i += 1) {
		const guild = requireString(guildsRaw[i], `${path}.guilds[${i}]`);
		if (!LEGO_GUILD_SET.has(guild)) fail(`${path}.guilds[${i}]`, `unknown guild ${guild}`);
		if (guilds.includes(guild as TwinLegoGuild)) {
			fail(`${path}.guilds[${i}]`, `duplicate guild ${guild}`);
		}
		guilds.push(guild as TwinLegoGuild);
	}
	const climateRaw = requireRecord(root.climate, `${path}.climate`);
	const tint = requireString(climateRaw.tint, `${path}.climate.tint`);
	if (!LEGO_TINT_SET.has(tint)) fail(`${path}.climate.tint`, `unknown tint ${tint}`);
	const haze = requireString(climateRaw.haze, `${path}.climate.haze`);
	if (!LEGO_LEVEL_SET.has(haze)) fail(`${path}.climate.haze`, `unknown level ${haze}`);
	const evaporation = requireString(climateRaw.evaporation, `${path}.climate.evaporation`);
	if (!LEGO_LEVEL_SET.has(evaporation)) {
		fail(`${path}.climate.evaporation`, `unknown level ${evaporation}`);
	}
	const snow_ice_rim = requireBoolean(climateRaw.snow_ice_rim, `${path}.climate.snow_ice_rim`);
	const traitsRaw = requireArray(root.traits, `${path}.traits`);
	if (traitsRaw.length > 24) fail(`${path}.traits`, 'must contain at most 24 traits');
	const traits = traitsRaw.map((value, i) => {
		const trait = requireString(value, `${path}.traits[${i}]`);
		if (trait.length === 0 || trait.length > 40) fail(`${path}.traits[${i}]`, 'invalid trait');
		return trait;
	});
	const evidencedRaw = requireRecord(root.evidenced, `${path}.evidenced`);
	const evidenced = {} as Record<TwinLegoGuild, TwinCanonicalEntityId[]>;
	const ambientRaw = requireRecord(root.ambient, `${path}.ambient`);
	const ambient = {} as Record<TwinLegoGuild, string[]>;
	for (const guild of TWIN_LEGO_GUILDS) {
		const idsRaw = requireArray(evidencedRaw[guild], `${path}.evidenced.${guild}`);
		if (idsRaw.length > TWIN_CANONICAL_ENTITY_IDS.length) {
			fail(`${path}.evidenced.${guild}`, 'too many evidenced ids');
		}
		const seenIds = new Set<string>();
		const ids: TwinCanonicalEntityId[] = [];
		for (let i = 0; i < idsRaw.length; i += 1) {
			const id = requireString(idsRaw[i], `${path}.evidenced.${guild}[${i}]`);
			if (!CANONICAL_SET.has(id)) fail(`${path}.evidenced.${guild}[${i}]`, `unknown canonical id ${id}`);
			if (seenIds.has(id)) fail(`${path}.evidenced.${guild}[${i}]`, `duplicate canonical id ${id}`);
			seenIds.add(id);
			if (ENTITY_LEGO_GUILD[id] !== guild) {
				fail(`${path}.evidenced.${guild}[${i}]`, `id ${id} belongs to another Lego guild`);
			}
			if (guild === 'climate_atmosphere') {
				fail(`${path}.evidenced.${guild}[${i}]`, 'climate guild has no evidenced entities');
			}
			ids.push(id as TwinCanonicalEntityId);
		}
		evidenced[guild] = ids;
		const piecesRaw = requireArray(ambientRaw[guild], `${path}.ambient.${guild}`);
		const allowed = TWIN_LEGO_AMBIENT_PIECES[guild];
		if (piecesRaw.length === 0 || piecesRaw.length > allowed.length) {
			fail(`${path}.ambient.${guild}`, `expected 1..${allowed.length} ambient pieces`);
		}
		const seenPieces = new Set<string>();
		const pieces: string[] = [];
		for (let i = 0; i < piecesRaw.length; i += 1) {
			const piece = requireString(piecesRaw[i], `${path}.ambient.${guild}[${i}]`);
			if (!allowed.includes(piece)) {
				fail(`${path}.ambient.${guild}[${i}]`, `unknown ambient piece ${piece}`);
			}
			if (seenPieces.has(piece)) fail(`${path}.ambient.${guild}[${i}]`, `duplicate piece ${piece}`);
			seenPieces.add(piece);
			pieces.push(piece);
		}
		ambient[guild] = pieces;
	}
	return {
		schema: TWIN_LEGO_RECIPE_SCHEMA,
		seed,
		archetype: archetype as TwinArchetype,
		guilds,
		climate: {
			tint: tint as TwinLegoClimateTint,
			haze: haze as TwinLegoClimateLevel,
			evaporation: evaporation as TwinLegoClimateLevel,
			snow_ice_rim
		},
		traits,
		evidenced,
		ambient
	};
}

function parseTemporalYear(value: unknown, path: string, maxYear: number): number {
	const year = requirePositiveInt(value, path);
	if (year < 1900 || year > maxYear) fail(path, `year ${year} outside 1900..${maxYear}`);
	return year;
}

/**
 * Strictly parse one real-observation temporal payload (`hydroindex-twin-temporal/1`).
 *
 * Args:
 *   raw: Raw static temporal JSON or adapted API payload.
 *   expectedBodyId: Water body id the payload must belong to.
 *   path: Diagnostic path prefix.
 *
 * Returns:
 *   Typed temporal dataset with real years and four-part evidence per point.
 */
export function parseTwinTemporal(
	raw: unknown,
	expectedBodyId?: number,
	path = 'temporal'
): TwinTemporal {
	const root = requireRecord(raw, path);
	if (root.schema !== TWIN_TEMPORAL_SCHEMA) {
		fail(`${path}.schema`, `expected ${TWIN_TEMPORAL_SCHEMA}`);
	}
	const water_body_id = requirePositiveInt(root.water_body_id, `${path}.water_body_id`);
	if (expectedBodyId !== undefined && water_body_id !== expectedBodyId) {
		fail(`${path}.water_body_id`, `expected ${expectedBodyId}`);
	}
	const source = requireString(root.source, `${path}.source`);
	const max_year_included = requirePositiveInt(root.max_year_included, `${path}.max_year_included`);
	if (max_year_included < 1900 || max_year_included > 2199) {
		fail(`${path}.max_year_included`, 'outside 1900..2199');
	}
	const yearsRaw = requireArray(root.observed_years, `${path}.observed_years`);
	if (yearsRaw.length > TWIN_TEMPORAL_MAX_YEARS) {
		fail(`${path}.observed_years`, 'too many years');
	}
	const observed_years: number[] = [];
	for (let i = 0; i < yearsRaw.length; i += 1) {
		const year = parseTemporalYear(yearsRaw[i], `${path}.observed_years[${i}]`, max_year_included);
		if (i > 0 && year <= observed_years[i - 1]) {
			fail(`${path}.observed_years[${i}]`, 'must be strictly increasing');
		}
		observed_years.push(year);
	}
	const yearSet = new Set(observed_years);
	let year_min: number | null = null;
	let year_max: number | null = null;
	if (root.year_min === null) {
		year_min = null;
	} else {
		year_min = parseTemporalYear(root.year_min, `${path}.year_min`, max_year_included);
	}
	if (root.year_max === null) {
		year_max = null;
	} else {
		year_max = parseTemporalYear(root.year_max, `${path}.year_max`, max_year_included);
	}
	if (observed_years.length === 0) {
		if (year_min !== null || year_max !== null) fail(`${path}.year_min`, 'must be null when no years');
	} else if (year_min !== observed_years[0] || year_max !== observed_years[observed_years.length - 1]) {
		fail(`${path}.year_min`, 'must match observed_years bounds');
	}
	const total_dated_observations = requireNonNegativeInt(
		root.total_dated_observations,
		`${path}.total_dated_observations`
	);
	const returned_dated_observations = requireNonNegativeInt(
		root.returned_dated_observations,
		`${path}.returned_dated_observations`
	);
	if (returned_dated_observations > total_dated_observations) {
		fail(`${path}.returned_dated_observations`, 'exceeds total_dated_observations');
	}
	if (total_dated_observations > TWIN_TEMPORAL_MAX_TOTAL_POINTS) {
		fail(`${path}.total_dated_observations`, 'total point cap exceeded');
	}
	const truncated = requireBoolean(root.truncated, `${path}.truncated`);
	if (truncated !== (returned_dated_observations < total_dated_observations)) {
		fail(`${path}.truncated`, 'must reflect returned < total');
	}
	const undated_observation_count = requireNonNegativeInt(
		root.undated_observation_count,
		`${path}.undated_observation_count`
	);
	let outside_year_window_observation_count: number | undefined;
	if (root.outside_year_window_observation_count !== undefined) {
		outside_year_window_observation_count = requireNonNegativeInt(
			root.outside_year_window_observation_count,
			`${path}.outside_year_window_observation_count`
		);
	}
	const groupsRaw = requireArray(root.groups, `${path}.groups`);
	if (groupsRaw.length > TWIN_TEMPORAL_MAX_GROUPS) {
		fail(`${path}.groups`, 'too many property groups');
	}
	const seenGroups = new Set<string>();
	let returnedSum = 0;
	let totalSum = 0;
	const groups: TwinTemporalGroup[] = groupsRaw.map((rawGroup, gi): TwinTemporalGroup => {
		const gp = `${path}.groups[${gi}]`;
		const group = requireRecord(rawGroup, gp);
		const property_key = requireString(group.property_key, `${gp}.property_key`);
		if (!TEMPORAL_PROPERTY_SET.has(property_key)) {
			fail(`${gp}.property_key`, `unknown property ${property_key}`);
		}
		if (typeof group.unit_si !== 'string') fail(`${gp}.unit_si`, 'must be a string');
		const unit_si = group.unit_si;
		const groupKey = `${property_key}|${unit_si}`;
		if (seenGroups.has(groupKey)) fail(`${gp}.property_key`, duplicateGroupMessage(property_key, unit_si));
		seenGroups.add(groupKey);
		const label_tr = requireString(group.label_tr, `${gp}.label_tr`);
		const total_points = requireNonNegativeInt(group.total_points, `${gp}.total_points`);
		const returned_points = requireNonNegativeInt(group.returned_points, `${gp}.returned_points`);
		if (total_points === 0) fail(`${gp}.total_points`, 'must be positive for a listed group');
		if (returned_points > total_points) fail(`${gp}.returned_points`, 'exceeds total_points');
		const group_year_min = parseTemporalYear(group.year_min, `${gp}.year_min`, max_year_included);
		const group_year_max = parseTemporalYear(group.year_max, `${gp}.year_max`, max_year_included);
		if (group_year_min > group_year_max) fail(`${gp}.year_min`, 'exceeds year_max');
		const pointsRaw = requireArray(group.points, `${gp}.points`);
		if (pointsRaw.length !== returned_points) {
			fail(`${gp}.points`, 'length must equal returned_points');
		}
		if (pointsRaw.length > TWIN_TEMPORAL_MAX_POINTS) fail(`${gp}.points`, 'point cap exceeded');
		let previousYear = 0;
		const points = pointsRaw.map((rawPoint, pi): TwinTemporalPoint => {
			const pp = `${gp}.points[${pi}]`;
			const point = requireRecord(rawPoint, pp);
			const measurement_id = requirePositiveInt(point.measurement_id, `${pp}.measurement_id`);
			const year = parseTemporalYear(point.year, `${pp}.year`, max_year_included);
			if (year < previousYear) fail(`${pp}.year`, 'points must be ordered by year');
			previousYear = year;
			if (!yearSet.has(year)) fail(`${pp}.year`, 'year missing from observed_years');
			const paper_id = requirePositiveInt(point.paper_id, `${pp}.paper_id`);
			const page_no = requirePositiveInt(point.page_no, `${pp}.page_no`);
			const value_si = requireFiniteNumber(point.value_si, `${pp}.value_si`);
			const quote_span = requireString(point.quote_span, `${pp}.quote_span`);
			const extraction_method = requireString(point.extraction_method, `${pp}.extraction_method`);
			const evidence_link = requireString(point.evidence_link, `${pp}.evidence_link`);
			if (!/^\/makaleler\/\d+#olcum-\d+$/.test(evidence_link)) {
				fail(`${pp}.evidence_link`, 'expected local /makaleler evidence link');
			}
			const is_conflict = requireBoolean(point.is_conflict, `${pp}.is_conflict`);
			const group_n_distinct_values = requirePositiveInt(
				point.group_n_distinct_values,
				`${pp}.group_n_distinct_values`
			);
			if (is_conflict !== (group_n_distinct_values > 1)) {
				fail(`${pp}.is_conflict`, 'must match group_n_distinct_values > 1');
			}
			return {
				measurement_id,
				year,
				value_si,
				paper_id,
				page_no,
				quote_span,
				extraction_method,
				evidence_link,
				is_conflict,
				group_n_distinct_values
			};
		});
		if (points.length > 0) {
			if (points[0].year < group_year_min || points[points.length - 1].year > group_year_max) {
				fail(`${gp}.year_min`, 'point years outside declared group bounds');
			}
		}
		returnedSum += returned_points;
		totalSum += total_points;
		return {
			property_key: property_key as TwinTemporalProperty,
			label_tr,
			unit_si,
			total_points,
			returned_points,
			year_min: group_year_min,
			year_max: group_year_max,
			points
		};
	});
	if (returnedSum !== returned_dated_observations) {
		fail(`${path}.returned_dated_observations`, 'must equal sum of group returned_points');
	}
	if (totalSum !== total_dated_observations) {
		fail(`${path}.total_dated_observations`, 'must equal sum of group total_points');
	}
	const notes = requireString(root.notes, `${path}.notes`);
	return {
		schema: TWIN_TEMPORAL_SCHEMA,
		water_body_id,
		source,
		max_year_included,
		observed_years,
		year_min,
		year_max,
		total_dated_observations,
		returned_dated_observations,
		truncated,
		undated_observation_count,
		...(outside_year_window_observation_count !== undefined
			? { outside_year_window_observation_count }
			: {}),
		groups,
		notes
	};
}

function duplicateGroupMessage(propertyKey: string, unit: string): string {
	return `duplicate group ${propertyKey}|${unit}`;
}

/*
 * Parser/adaptor for the read-only FastAPI `/temporal` response. It enforces
 * the same four-part evidence chain, real-year rules and conflict semantics
 * before producing the shared `TwinTemporal` shape; static fallback uses the
 * identical parser above.
 */
export function parseTwinTemporalApiResponse(
	raw: unknown,
	expectedBodyId: number,
	path = 'temporal-api'
): TwinTemporal {
	const root = requireRecord(raw, path);
	const bodyId = requirePositiveInt(root.water_body_id, `${path}.water_body_id`);
	if (bodyId !== expectedBodyId) fail(`${path}.water_body_id`, `expected ${expectedBodyId}`);
	const total_count = requireNonNegativeInt(root.total_count, `${path}.total_count`);
	const undated_count = requireNonNegativeInt(root.undated_count, `${path}.undated_count`);
	const returned_count = requireNonNegativeInt(root.returned_count, `${path}.returned_count`);
	const truncated = requireBoolean(root.truncated, `${path}.truncated`);
	const groupsRaw = requireArray(root.groups, `${path}.groups`);
	if (groupsRaw.length > TWIN_TEMPORAL_MAX_GROUPS) fail(`${path}.groups`, 'too many property groups');
	const yearSet = new Set<number>();
	const groups: TwinTemporalGroup[] = [];
	let returnedSum = 0;
	let totalSum = 0;
	for (let gi = 0; gi < groupsRaw.length; gi += 1) {
		const gp = `${path}.groups[${gi}]`;
		const group = requireRecord(groupsRaw[gi], gp);
		const property_key = requireString(group.property_key, `${gp}.property_key`);
		if (!TEMPORAL_PROPERTY_SET.has(property_key)) {
			fail(`${gp}.property_key`, `unknown property ${property_key}`);
		}
		if (typeof group.unit_si !== 'string') fail(`${gp}.unit_si`, 'must be a string');
		const unit_si = group.unit_si;
		const pointsRaw = requireArray(group.points, `${gp}.points`);
		const rawTotal = group.total_points ?? group.point_count ?? pointsRaw.length;
		const groupTotal = requireNonNegativeInt(rawTotal, `${gp}.total_points`);
		const points: TwinTemporalPoint[] = [];
		for (let pi = 0; pi < pointsRaw.length; pi += 1) {
			const pp = `${gp}.points[${pi}]`;
			const p = requireRecord(pointsRaw[pi], pp);
			const measurement_id = requirePositiveInt(p.id, `${pp}.id`);
			const year = requirePositiveInt(p.year, `${pp}.year`);
			if (year < 1900 || year > 2200) fail(`${pp}.year`, 'outside observation year range');
			const paper_id = requirePositiveInt(p.paper_id, `${pp}.paper_id`);
			const page_no = requirePositiveInt(p.page_no, `${pp}.page_no`);
			const value_si = requireFiniteNumber(p.value_si, `${pp}.value_si`);
			const quote_span = requireString(p.quote_span, `${pp}.quote_span`);
			const extraction_method = requireString(p.extraction_method, `${pp}.extraction_method`);
			const link = p.evidence_link;
			const evidence_link =
				typeof link === 'string' && /^(?:\/makaleler\/\d+#olcum-\d+|https?:\/\/)/.test(link)
					? link
					: `/makaleler/${paper_id}#olcum-${measurement_id}`;
			const is_conflict = requireBoolean(p.is_conflict, `${pp}.is_conflict`);
			const group_n_distinct_values = requirePositiveInt(
				p.group_n_distinct_values ?? 1,
				`${pp}.group_n_distinct_values`
			);
			if (is_conflict !== (group_n_distinct_values > 1)) {
				fail(`${pp}.is_conflict`, 'must match group_n_distinct_values > 1');
			}
			yearSet.add(year);
			points.push({
				measurement_id,
				year,
				value_si,
				paper_id,
				page_no,
				quote_span,
				extraction_method,
				evidence_link,
				is_conflict,
				group_n_distinct_values
			});
		}
		points.sort((a, b) => a.year - b.year || a.measurement_id - b.measurement_id);
		if (points.length > TWIN_TEMPORAL_MAX_POINTS) {
			fail(`${gp}.points`, 'point cap exceeded');
		}
		if (points.length === 0) continue;
		const years = points.map((point) => point.year);
		const groupTotalClamped = Math.max(groupTotal, points.length);
		returnedSum += points.length;
		totalSum += groupTotalClamped;
		groups.push({
			property_key: property_key as TwinTemporalProperty,
			label_tr: TEMPORAL_PROPERTY_LABELS_TR[property_key] ?? property_key,
			unit_si,
			total_points: groupTotalClamped,
			returned_points: points.length,
			year_min: Math.min(...years),
			year_max: Math.max(...years),
			points
		});
	}
	const observed_years = [...yearSet].sort((a, b) => a - b);
	if (observed_years.length > TWIN_TEMPORAL_MAX_YEARS) fail(`${path}.observed_years`, 'too many years');
	const effectiveTruncated = returned_count < total_count || returnedSum < totalSum || truncated;
	const payload = {
		schema: TWIN_TEMPORAL_SCHEMA,
		water_body_id: bodyId,
		source: 'HydroIndex API /api/v1/water-bodies/{id}/temporal (read-only)',
		max_year_included: 2026,
		observed_years,
		year_min: observed_years.length ? observed_years[0] : null,
		year_max: observed_years.length ? observed_years[observed_years.length - 1] : null,
		total_dated_observations: Math.max(total_count, totalSum, returnedSum),
		returned_dated_observations: returnedSum,
		truncated: effectiveTruncated,
		undated_observation_count: undated_count,
		groups,
		notes: typeof root.notes === 'string' && root.notes.trim()
			? formatMessage('twinTemporal.parserNotesWithBase', 'tr', { notes: root.notes })
			: tIn('tr', 'twinTemporal.parserNotes')
	};
	// Validate the adapted shape with the same strict parser.
	return parseTwinTemporal(payload, expectedBodyId, `${path}:adapted`);
}

export function parseTwinCatalog(raw: unknown): TwinCatalog {
	const root = requireRecord(raw, 'manifest');
	const schema = requireString(root.schema, 'manifest.schema');
	if (!(TWIN_CATALOG_COMPAT_SCHEMAS as readonly string[]).includes(schema)) {
		fail('manifest.schema', `expected ${TWIN_CATALOG_SCHEMA} (or v3-compatible schema)`);
	}
	if (root.bundle_schema_version !== TWIN_SCHEMA_VERSION) {
		fail('manifest.bundle_schema_version', `expected ${TWIN_SCHEMA_VERSION}`);
	}
	let manifestVersion: number | undefined;
	if (root.manifest_version !== undefined) {
		manifestVersion = requirePositiveInt(root.manifest_version, 'manifest.manifest_version');
		if (manifestVersion < 1 || manifestVersion > 3) {
			fail('manifest.manifest_version', 'supported manifest versions are 1..3');
		}
	}
	let workshopManifest: string | undefined;
	if (root.workshop_manifest !== undefined) {
		workshopManifest = requireString(root.workshop_manifest, 'manifest.workshop_manifest');
		if (!/^\/entity-workshop\/[a-z0-9._-]+\.json$/i.test(workshopManifest) || workshopManifest.includes('..')) {
			fail('manifest.workshop_manifest', 'expected /entity-workshop/<file>.json');
		}
	}
	for (const key of ['lego_recipe_schema', 'temporal_schema'] as const) {
		if (root[key] !== undefined) requireString(root[key], `manifest.${key}`);
	}
	const lakesRaw = requireArray(root.lakes, 'manifest.lakes');
	if (lakesRaw.length === 0) fail('manifest.lakes', 'must not be empty');
	const seen = new Set<number>();
	const lakes = lakesRaw.map((rawLake, i): TwinCatalogLake => {
		const path = `manifest.lakes[${i}]`;
		const entry = requireRecord(rawLake, path);
		const archetypeContract = validateArchetypeContract(entry, path, { allowMissing: true });
		if (
			entry.bathymetry_evidence_status !== undefined &&
			entry.bathymetry_evidence_status !== null &&
			typeof entry.bathymetry_evidence_status !== 'string'
		) {
			fail(`${path}.bathymetry_evidence_status`, 'must be a string or null');
		}
		const id = requirePositiveInt(entry.water_body_id, `${path}.water_body_id`);
		if (seen.has(id)) fail(`${path}.water_body_id`, `duplicate lake id ${id}`);
		seen.add(id);
		const name = requireString(entry.name, `${path}.name`);
		const file = requireString(entry.file, `${path}.file`);
		if (file !== `lake-${id}.json`) fail(`${path}.file`, `expected lake-${id}.json`);
		const bytes = requirePositiveInt(entry.bytes, `${path}.bytes`);
		const sha256 = requireString(entry.sha256, `${path}.sha256`).toLowerCase();
		if (!/^[0-9a-f]{64}$/.test(sha256)) fail(`${path}.sha256`, 'expected 64 hex characters');
		const entityCount = requireNonNegativeInt(entry.entity_count, `${path}.entity_count`);
		let maxDepth: number | null = null;
		if (entry.max_depth_m !== undefined && entry.max_depth_m !== null) {
			const depth = requireFiniteNumber(entry.max_depth_m, `${path}.max_depth_m`);
			if (depth < 0) fail(`${path}.max_depth_m`, 'must be >= 0');
			maxDepth = depth;
		}
		let model: string | null = null;
		if (entry.bathymetry_model !== undefined && entry.bathymetry_model !== null) {
			model = requireString(entry.bathymetry_model, `${path}.bathymetry_model`);
		}
		let status: TwinBathymetryStatus;
		if (entry.bathymetry_status !== undefined) {
			const rawStatus = requireString(entry.bathymetry_status, `${path}.bathymetry_status`);
			if (!BATHYMETRY_STATUS_SET.has(rawStatus)) {
				fail(`${path}.bathymetry_status`, `unknown status ${rawStatus}`);
			}
			status = rawStatus as TwinBathymetryStatus;
		} else if (maxDepth === null) {
			status = 'no_bathymetry';
		} else if (entry.bathymetry_is_modeled === undefined) {
			status = model?.includes('modeled') ? 'modeled_fallback' : 'globathy_matched';
		} else {
			status = requireBoolean(entry.bathymetry_is_modeled, `${path}.bathymetry_is_modeled`)
				? 'modeled_fallback'
				: 'globathy_matched';
		}
		if (status === 'marine_bathymetry_matched') {
			requireString(entry.marine_source_license, `${path}.marine_source_license`);
			requireString(entry.marine_source_attribution, `${path}.marine_source_attribution`);
		}
		const isModeled =
			entry.bathymetry_is_modeled === undefined
				? status === 'modeled_fallback'
				: requireBoolean(entry.bathymetry_is_modeled, `${path}.bathymetry_is_modeled`);
		const kindsRaw = requireArray(entry.provenance_kinds, `${path}.provenance_kinds`);
		const provenanceKinds = kindsRaw.map((value, k) => {
			const kind = requireString(value, `${path}.provenance_kinds[${k}]`);
			if (!PROVENANCE_KIND_SET.has(kind)) fail(`${path}.provenance_kinds[${k}]`, `unknown kind ${kind}`);
			return kind as TwinProvenanceKind;
		});
		let nodataWaterCells: number | null = null;
		if (entry.nodata_water_cells !== undefined && entry.nodata_water_cells !== null) {
			nodataWaterCells = requireNonNegativeInt(
				entry.nodata_water_cells,
				`${path}.nodata_water_cells`
			);
		}
		let depthDivergence: TwinCatalogDepthDivergence | null = null;
		if (entry.depth_divergence !== undefined && entry.depth_divergence !== null) {
			const rawDiv = requireRecord(entry.depth_divergence, `${path}.depth_divergence`);
			const divModeled = requirePositiveNumber(
				rawDiv.modeled_max_depth_m,
				`${path}.depth_divergence.modeled_max_depth_m`
			);
			const divCited = requirePositiveNumber(
				rawDiv.cited_max_depth_m,
				`${path}.depth_divergence.cited_max_depth_m`
			);
			const divRatio = requireFiniteNumber(rawDiv.ratio, `${path}.depth_divergence.ratio`);
			const expected = Math.max(divModeled / divCited, divCited / divModeled);
			if (divRatio < 1 || Math.abs(divRatio - expected) > 0.02) {
				fail(`${path}.depth_divergence.ratio`, 'does not match modeled/cited depths');
			}
			const divFlag = requireBoolean(rawDiv.flagged, `${path}.depth_divergence.flagged`);
			if (divFlag !== expected >= TWIN_DEPTH_DIVERGENCE_THRESHOLD) {
				fail(`${path}.depth_divergence.flagged`, 'disagrees with threshold_ratio');
			}
			const divDir = requireString(rawDiv.direction, `${path}.depth_divergence.direction`);
			if (!DEPTH_DIVERGENCE_DIRECTION_SET.has(divDir)) {
				fail(`${path}.depth_divergence.direction`, 'unknown direction');
			}
			depthDivergence = {
				flagged: divFlag,
				modeled_max_depth_m: divModeled,
				cited_max_depth_m: divCited,
				ratio: divRatio,
				direction: divDir as TwinDepthDivergenceDirection
			};
		}
		let divergenceFlagged: boolean | undefined;
		if (entry.depth_divergence_flagged !== undefined) {
			divergenceFlagged = requireBoolean(
				entry.depth_divergence_flagged,
				`${path}.depth_divergence_flagged`
			);
			if (depthDivergence && divergenceFlagged !== depthDivergence.flagged) {
				fail(`${path}.depth_divergence_flagged`, 'must match depth_divergence.flagged');
			}
		}
		const layersRaw = requireArray(entry.provenance_layers, `${path}.provenance_layers`);
		const provenanceLayers = layersRaw.map((value, l) =>
			requireString(value, `${path}.provenance_layers[${l}]`)
		);
		let legoRecipe: TwinLegoRecipe | undefined;
		if (entry.lego_recipe !== undefined && entry.lego_recipe !== null) {
			legoRecipe = parseTwinLegoRecipe(entry.lego_recipe, `${path}.lego_recipe`);
			if (legoRecipe.archetype !== archetypeContract.archetype) {
				fail(`${path}.lego_recipe.archetype`, 'must match manifest archetype');
			}
		}
		let temporalFile: string | undefined;
		let temporalBytes: number | undefined;
		let temporalSha256: string | undefined;
		let temporalYearMin: number | null | undefined;
		let temporalYearMax: number | null | undefined;
		let temporalYearCount: number | undefined;
		let temporalDated: number | undefined;
		if (entry.temporal_file !== undefined && entry.temporal_file !== null) {
			temporalFile = requireString(entry.temporal_file, `${path}.temporal_file`);
			if (temporalFile !== `temporal-${id}.json`) {
				fail(`${path}.temporal_file`, `expected temporal-${id}.json`);
			}
			temporalBytes = requirePositiveInt(entry.temporal_bytes, `${path}.temporal_bytes`);
			temporalSha256 = requireString(entry.temporal_sha256, `${path}.temporal_sha256`).toLowerCase();
			if (!/^[0-9a-f]{64}$/.test(temporalSha256)) {
				fail(`${path}.temporal_sha256`, 'expected 64 hex characters');
			}
		}
		if (entry.temporal_year_min !== undefined) {
			temporalYearMin =
				entry.temporal_year_min === null
					? null
					: parseTemporalYear(entry.temporal_year_min, `${path}.temporal_year_min`, 2199);
		}
		if (entry.temporal_year_max !== undefined) {
			temporalYearMax =
				entry.temporal_year_max === null
					? null
					: parseTemporalYear(entry.temporal_year_max, `${path}.temporal_year_max`, 2199);
		}
		if (temporalYearMin != null && temporalYearMax != null && temporalYearMin > temporalYearMax) {
			fail(`${path}.temporal_year_min`, 'exceeds temporal_year_max');
		}
		if (entry.temporal_year_count !== undefined) {
			temporalYearCount = requireNonNegativeInt(
				entry.temporal_year_count,
				`${path}.temporal_year_count`
			);
			if (temporalYearCount > TWIN_TEMPORAL_MAX_YEARS) {
				fail(`${path}.temporal_year_count`, 'exceeds timeline year cap');
			}
		}
		if (entry.temporal_dated_observations !== undefined) {
			temporalDated = requireNonNegativeInt(
				entry.temporal_dated_observations,
				`${path}.temporal_dated_observations`
			);
		}
		return {
			...(entry as Record<string, unknown>),
			water_body_id: id,
			name,
			file,
			bytes,
			sha256,
			archetype: archetypeContract.archetype,
			representation_mode: archetypeContract.representation_mode,
			representation_label_tr: archetypeContract.representation_label_tr,
			section_metadata: archetypeContract.section_metadata,
			entity_count: entityCount,
			max_depth_m: maxDepth,
			nodata_water_cells: nodataWaterCells,
			depth_divergence_flagged: divergenceFlagged,
			depth_divergence: depthDivergence,
			bathymetry_is_modeled: isModeled,
			bathymetry_model: model,
			bathymetry_status: status,
			provenance_kinds: provenanceKinds,
			provenance_layers: provenanceLayers,
			...(legoRecipe ? { lego_recipe: legoRecipe } : {}),
			...(temporalFile
				? {
						temporal_file: temporalFile,
						temporal_bytes: temporalBytes,
						temporal_sha256: temporalSha256
					}
				: {}),
			...(temporalYearMin !== undefined ? { temporal_year_min: temporalYearMin } : {}),
			...(temporalYearMax !== undefined ? { temporal_year_max: temporalYearMax } : {}),
			...(temporalYearCount !== undefined ? { temporal_year_count: temporalYearCount } : {}),
			...(temporalDated !== undefined ? { temporal_dated_observations: temporalDated } : {})
		} as TwinCatalogLake;
	});
	return {
		...(root as unknown as TwinCatalog),
		schema,
		bundle_schema_version: TWIN_SCHEMA_VERSION,
		...(manifestVersion !== undefined ? { manifest_version: manifestVersion } : {}),
		...(workshopManifest !== undefined ? { workshop_manifest: workshopManifest } : {}),
		lakes
	};
}

/**
 * Turkish shoreline subtitle label for a known bundle shoreline source.
 *
 * Args:
 *   source: `"osm"` or `"hydrolakes"` from bundle metadata.
 *
 * Returns:
 *   `OSM kıyısı`, `HydroLAKES kıyısı` or the combined fallback label.
 */
export function twinShorelineLabel(
	source: string | null | undefined,
	locale: Locale = 'tr'
): string {
	return shorelineLabel(source, locale);
}

/**
 * Derive the `/ikiz/[id]` shoreline subtitle from loaded bundle provenance.
 *
 * Prefers `shoreline.source`; falls back to the shoreline provenance entry's
 * `source_kind`, then to the combined `OSM/HydroLAKES kıyısı` label.
 */
export function twinShorelineLabelForBundle(bundle: TwinBundle, locale: Locale = 'tr'): string {
	const direct = bundle.shoreline.source;
	if (typeof direct === 'string' && direct.trim()) return twinShorelineLabel(direct, locale);
	const provenance = bundle.provenance.find(
		(entry) => entry.id === 'prov:osm' || entry.layer === 'shoreline'
	) as { source_kind?: unknown } | undefined;
	const kind = provenance?.source_kind;
	return twinShorelineLabel(typeof kind === 'string' ? kind : null, locale);
}

/** Locate one lake in catalog order; returns null when the id is not listed. */
export function findCatalogLake(catalog: TwinCatalog, bodyId: number): TwinCatalogLake | null {
	return catalog.lakes.find((lake) => lake.water_body_id === bodyId) ?? null;
}

/**
 * Neighbours of one lake in manifest order (linear, no wrap-around).
 *
 * Returns index -1 and null neighbours when `bodyId` is not in the catalog,
 * which lets the switcher stay honest on 404 ids.
 */
export function catalogNeighbors(
	catalog: TwinCatalog,
	bodyId: number
): { index: number; prev: TwinCatalogLake | null; next: TwinCatalogLake | null } {
	const index = catalog.lakes.findIndex((lake) => lake.water_body_id === bodyId);
	if (index < 0) return { index, prev: null, next: null };
	return {
		index,
		prev: index > 0 ? catalog.lakes[index - 1] : null,
		next: index < catalog.lakes.length - 1 ? catalog.lakes[index + 1] : null
	};
}

function validateGridSection(
	section: Record<string, unknown>,
	path: string,
	width: number,
	height: number,
	requireData = true,
	requireScale = true
): void {
	const w = requirePositiveInt(section.width, `${path}.width`);
	const h = requirePositiveInt(section.height, `${path}.height`);
	if (w !== width || h !== height) fail(path, `grid ${w}x${h} does not match grid ${width}x${height}`);
	if (requireScale || section.scale !== undefined) {
		const scale = requireRecord(section.scale, `${path}.scale`);
		requireFiniteNumber(scale.min_m, `${path}.scale.min_m`);
		requirePositiveNumber(scale.step_m, `${path}.scale.step_m`);
	}
	if (requireData) requireString(section.data_b64, `${path}.data_b64`);
	else if (section.data_b64 !== undefined) requireString(section.data_b64, `${path}.data_b64`);
}

function requireSubsetOf(
	value: unknown,
	path: string,
	allowed: readonly string[],
	label: string,
	options: { allowEmpty?: boolean } = {}
): string[] {
	const raw = requireArray(value, path);
	if (raw.length > 64) fail(path, 'too many entries');
	if (!options.allowEmpty && raw.length === 0) fail(path, 'must not be empty');
	const allowedSet = new Set<string>(allowed);
	const out: string[] = [];
	const seen = new Set<string>();
	for (let i = 0; i < raw.length; i += 1) {
		const token = requireString(raw[i], `${path}[${i}]`);
		if (!allowedSet.has(token)) fail(`${path}[${i}]`, `unknown ${label} ${token}`);
		if (seen.has(token)) fail(`${path}[${i}]`, `duplicate ${label} ${token}`);
		seen.add(token);
		out.push(token);
	}
	return out;
}

const TWIN_WORKSHOP_V3_ATLAS = {
	width: 2048,
	height: 2048,
	cellSize: 256,
	columns: 8,
	rows: 8,
	budgetBytes: 700_000
} as const;

function parseWorkshopAtlasV3(
	atlas: Record<string, unknown>,
	entitiesRaw: unknown[]
): {
	width: number;
	height: number;
	cellSize: number;
	columns: number;
	rows: number;
} {
	const file = requireString(atlas.file, 'workshop.atlas.file');
	if (!/^[a-z0-9._-]+\.webp$/i.test(file)) fail('workshop.atlas.file', 'expected local .webp asset');
	const width = requirePositiveInt(atlas.width, 'workshop.atlas.width');
	const height = requirePositiveInt(atlas.height, 'workshop.atlas.height');
	const cellSize = requirePositiveInt(atlas.cell_size, 'workshop.atlas.cell_size');
	const columns = requirePositiveInt(atlas.columns, 'workshop.atlas.columns');
	const rows = requirePositiveInt(atlas.rows, 'workshop.atlas.rows');
	// v3/v4 delivery contract is exactly the 8x8 / 2048x2048 / 256px grid;
	// a self-consistent other layout is not a valid v3/v4 atlas.
	if (width !== TWIN_WORKSHOP_V3_ATLAS.width) {
		fail('workshop.atlas.width', `expected ${TWIN_WORKSHOP_V3_ATLAS.width}`);
	}
	if (height !== TWIN_WORKSHOP_V3_ATLAS.height) {
		fail('workshop.atlas.height', `expected ${TWIN_WORKSHOP_V3_ATLAS.height}`);
	}
	if (cellSize !== TWIN_WORKSHOP_V3_ATLAS.cellSize) {
		fail('workshop.atlas.cell_size', `expected ${TWIN_WORKSHOP_V3_ATLAS.cellSize}`);
	}
	if (columns !== TWIN_WORKSHOP_V3_ATLAS.columns) {
		fail('workshop.atlas.columns', `expected ${TWIN_WORKSHOP_V3_ATLAS.columns}`);
	}
	if (rows !== TWIN_WORKSHOP_V3_ATLAS.rows) {
		fail('workshop.atlas.rows', `expected ${TWIN_WORKSHOP_V3_ATLAS.rows}`);
	}
	if (columns * cellSize !== width) fail('workshop.atlas.columns', 'columns * cell_size must equal width');
	if (rows * cellSize !== height) fail('workshop.atlas.rows', 'rows * cell_size must equal height');
	const slotsTotal = requirePositiveInt(atlas.slots_total, 'workshop.atlas.slots_total');
	const slotsPopulated = requireNonNegativeInt(
		atlas.slots_populated,
		'workshop.atlas.slots_populated'
	);
	const slotsSpare = requireNonNegativeInt(atlas.slots_spare, 'workshop.atlas.slots_spare');
	if (slotsTotal !== columns * rows) fail('workshop.atlas.slots_total', 'must equal columns * rows');
	if (slotsPopulated !== entitiesRaw.length) {
		fail('workshop.atlas.slots_populated', `must equal entity count ${entitiesRaw.length}`);
	}
	if (slotsSpare !== slotsTotal - slotsPopulated) {
		fail('workshop.atlas.slots_spare', 'must equal slots_total - slots_populated');
	}
	const spareRaw = requireArray(atlas.spare_slots, 'workshop.atlas.spare_slots');
	if (spareRaw.length !== slotsSpare) fail('workshop.atlas.spare_slots', 'length must equal slots_spare');
	const occupied = new Set<string>();
	for (let i = 0; i < entitiesRaw.length; i += 1) {
		const e = entitiesRaw[i];
		if (!isRecord(e)) fail(`workshop.entities[${i}]`, 'must be an object');
		const col = requireNonNegativeInt(e.col, `workshop.entities[${i}].col`);
		const row = requireNonNegativeInt(e.row, `workshop.entities[${i}].row`);
		if (col >= columns || row >= rows) fail(`workshop.entities[${i}].col`, 'outside atlas grid');
		const key = `${col},${row}`;
		if (occupied.has(key)) fail(`workshop.entities[${i}].col`, `duplicate populated cell ${key}`);
		occupied.add(key);
	}
	if (occupied.size !== slotsPopulated) {
		fail('workshop.atlas.slots_populated', 'populated cells must be unique');
	}
	const spareSeen = new Set<string>();
	for (let i = 0; i < spareRaw.length; i += 1) {
		const cell = requireArray(spareRaw[i], `workshop.atlas.spare_slots[${i}]`);
		if (cell.length !== 2) fail(`workshop.atlas.spare_slots[${i}]`, 'expected [col,row]');
		const col = requireNonNegativeInt(cell[0], `workshop.atlas.spare_slots[${i}][0]`);
		const row = requireNonNegativeInt(cell[1], `workshop.atlas.spare_slots[${i}][1]`);
		if (col >= columns || row >= rows) fail(`workshop.atlas.spare_slots[${i}]`, 'outside grid');
		const key = `${col},${row}`;
		if (spareSeen.has(key)) fail(`workshop.atlas.spare_slots[${i}]`, 'duplicate spare cell');
		if (occupied.has(key)) fail(`workshop.atlas.spare_slots[${i}]`, 'overlaps populated cell');
		spareSeen.add(key);
	}
	const covered = new Set<string>([...occupied, ...spareSeen]);
	if (covered.size !== slotsTotal || covered.size !== columns * rows) {
		fail(
			'workshop.atlas.spare_slots',
			`populated and spare cells must cover all ${columns * rows} unique cells`
		);
	}
	if (atlas.format !== undefined && atlas.format !== 'image/webp') {
		fail('workshop.atlas.format', 'expected image/webp');
	}
	const bytes = requirePositiveInt(atlas.bytes, 'workshop.atlas.bytes');
	const budget = requirePositiveInt(atlas.budget_bytes, 'workshop.atlas.budget_bytes');
	if (budget > TWIN_WORKSHOP_V3_ATLAS.budgetBytes) {
		fail(
			'workshop.atlas.budget_bytes',
			`exceeds atlas ceiling ${TWIN_WORKSHOP_V3_ATLAS.budgetBytes}`
		);
	}
	if (bytes > TWIN_WORKSHOP_V3_ATLAS.budgetBytes) {
		fail('workshop.atlas.bytes', `exceeds atlas ceiling ${TWIN_WORKSHOP_V3_ATLAS.budgetBytes}`);
	}
	if (bytes > budget) fail('workshop.atlas.bytes', `exceeds budget ${budget}`);
	const sha = requireString(atlas.sha256, 'workshop.atlas.sha256').toLowerCase();
	if (!/^[0-9a-f]{64}$/.test(sha)) fail('workshop.atlas.sha256', 'expected 64 hex characters');
	return { width, height, cellSize, columns, rows };
}

/**
 * Validate the Entity Workshop contract (v1 17-legacy, v2 26-entity or
 * v3 56-entity superset).
 *
 * v3 reads UV rectangles from `entity.uv` (8x8 repacked atlas) instead of
 * hardcoding v2 row counts and maps every entity onto the six canonical v3
 * guilds with an explicit `evidence_policy`.
 *
 * Args:
 *   raw: Parsed JSON value from the workshop manifest.
 *
 * Returns:
 *   Strict workshop manifest with canonical IDs, v3 guilds, UV rects and
 *   evidence policy metadata present.
 *
 * Raises:
 *   TwinParseError: If any entity, guild, atlas rect or canonical ID breaks the contract.
 */
export function parseWorkshopManifest(raw: unknown): TwinWorkshopManifest {
	const root = requireRecord(raw, 'workshop');
	if (root.schema !== 1) fail('workshop.schema', 'expected 1');
	const version = requireString(root.version, 'workshop.version');
	const atlas = requireRecord(root.atlas, 'workshop.atlas');
	const atlasWidth = requirePositiveInt(atlas.width, 'workshop.atlas.width');
	const atlasHeight = requirePositiveInt(atlas.height, 'workshop.atlas.height');
	const atlasFile = requireString(atlas.file, 'workshop.atlas.file');
	if (!/^[a-z0-9._-]+\.(?:webp|json)$/i.test(atlasFile)) {
		fail('workshop.atlas.file', 'expected local asset filename');
	}
	const entitiesRaw = requireArray(root.entities, 'workshop.entities');
	if (entitiesRaw.length > 256) fail('workshop.entities', 'exceeds 256 entity ceiling');
	const versionMajor = Number.parseInt(version.split('.')[0] ?? '0', 10);
	const isV4 = Number.isFinite(versionMajor) && versionMajor >= 4;
	const isV3 = Number.isFinite(versionMajor) && versionMajor >= 3;
	const isV2 =
		!isV3 &&
		(versionMajor === 2 ||
			root.archetypes !== undefined ||
			entitiesRaw.length === TWIN_CANONICAL_ENTITY_IDS_V2.length);
	const requiredIds = isV4
		? TWIN_CANONICAL_ENTITY_IDS
		: isV3
			? TWIN_CANONICAL_ENTITY_IDS_V3
			: isV2
				? TWIN_CANONICAL_ENTITY_IDS_V2
				: TWIN_CANONICAL_ENTITY_IDS_V1;
	const expectedEvidenceIds = isV4
		? TWIN_EVIDENCE_REQUIRED_ENTITY_IDS
		: isV3
			? TWIN_EVIDENCE_REQUIRED_ENTITY_IDS_V3
			: TWIN_EVIDENCE_REQUIRED_ENTITY_IDS_V2;
	if (isV3) {
		requireSubsetOf(root.archetypes, 'workshop.archetypes', TWIN_ARCHETYPES, 'archetype');
		const archetypes = root.archetypes as string[];
		if (
			archetypes.length !== TWIN_ARCHETYPES.length ||
			TWIN_ARCHETYPES.some((tag) => !archetypes.includes(tag))
		) {
			fail('workshop.archetypes', `must list ${TWIN_ARCHETYPES.join('|')}`);
		}
		const seasons = requireSubsetOf(
			root.seasons,
			'workshop.seasons',
			TWIN_WORKSHOP_SEASONS,
			'season'
		);
		if (seasons.length !== TWIN_WORKSHOP_SEASONS.length) {
			fail('workshop.seasons', `must list ${TWIN_WORKSHOP_SEASONS.join('|')}`);
		}
		const zones = requireSubsetOf(
			root.climate_zones,
			'workshop.climate_zones',
			TWIN_CLIMATE_ZONES,
			'climate zone'
		);
		if (zones.length !== TWIN_CLIMATE_ZONES.length) {
			fail('workshop.climate_zones', `must list ${TWIN_CLIMATE_ZONES.join('|')}`);
		}
		if (entitiesRaw.length !== requiredIds.length) {
			fail(
				'workshop.entities',
				`v${versionMajor} atlas must contain exactly ${requiredIds.length} canonical IDs`
			);
		}
	} else if (isV2) {
		const archetypesRaw = requireArray(root.archetypes, 'workshop.archetypes');
		const archetypeTags = archetypesRaw.map((value, i) =>
			requireString(value, `workshop.archetypes[${i}]`)
		);
		if (
			archetypeTags.length !== TWIN_ARCHETYPES.length ||
			TWIN_ARCHETYPES.some((tag) => !archetypeTags.includes(tag))
		) {
			fail('workshop.archetypes', `must list ${TWIN_ARCHETYPES.join('|')}`);
		}
		if (entitiesRaw.length !== TWIN_CANONICAL_ENTITY_IDS_V2.length) {
			fail(
				'workshop.entities',
				`expected ${TWIN_CANONICAL_ENTITY_IDS_V2.length} canonical IDs`
			);
		}
	} else if (entitiesRaw.length !== TWIN_CANONICAL_ENTITY_IDS_V1.length) {
		fail('workshop.entities', `expected ${TWIN_CANONICAL_ENTITY_IDS_V1.length} canonical IDs`);
	}
	const grid = isV3
		? parseWorkshopAtlasV3(atlas, entitiesRaw)
		: {
				width: atlasWidth,
				height: atlasHeight,
				cellSize: 0,
				columns: 0,
				rows: 0
			};
	if (isV3) {
		const counts = requireRecord(root.guild_counts, 'workshop.guild_counts');
		const expectedKeys = [...TWIN_GUILDS, 'total'].sort();
		if (JSON.stringify(Object.keys(counts).sort()) !== JSON.stringify(expectedKeys)) {
			fail('workshop.guild_counts', `expected keys ${expectedKeys.join(',')}`);
		}
		const computed: Record<string, number> = {};
		for (const guild of TWIN_GUILDS) computed[guild] = 0;
		for (const rawEntity of entitiesRaw) {
			if (!isRecord(rawEntity)) continue;
			const guild = rawEntity.guild;
			if (typeof guild === 'string' && guild in computed) computed[guild] += 1;
		}
		const total = requireNonNegativeInt(counts.total, 'workshop.guild_counts.total');
		if (total !== entitiesRaw.length) {
			fail('workshop.guild_counts.total', `must equal entity count ${entitiesRaw.length}`);
		}
		for (const guild of TWIN_GUILDS) {
			const declared = requireNonNegativeInt(counts[guild], `workshop.guild_counts.${guild}`);
			if (declared !== computed[guild]) {
				fail(
					`workshop.guild_counts.${guild}`,
					`declared ${declared} does not match entity count ${computed[guild]}`
				);
			}
		}
	}
	const seen = new Set<string>();
	const seenAll = new Set<string>();
	const evidenceRequiredIds: string[] = [];
	const entities: TwinWorkshopEntity[] = [];
	for (let i = 0; i < entitiesRaw.length; i += 1) {
		const path = `workshop.entities[${i}]`;
		const e = requireRecord(entitiesRaw[i], path);
		const id = requireString(e.id, `${path}.id`);
		if (seenAll.has(id)) fail(`${path}.id`, `duplicate canonical id ${id}`);
		seenAll.add(id);
		if (!CANONICAL_SET.has(id)) fail(`${path}.id`, `unknown canonical id ${id}`);
		if (seen.has(id)) fail(`${path}.id`, `duplicate canonical id ${id}`);
		seen.add(id);
		const rawGuild = requireString(e.guild, `${path}.guild`);
		const normalizedGuild = normalizeTwinGuild(rawGuild, id);
		if (!normalizedGuild) fail(`${path}.guild`, `unknown guild ${rawGuild}`);
		const guild = normalizedGuild;
		if (isV3 && !GUILD_SET.has(rawGuild)) {
			fail(`${path}.guild`, `v3 entity guild must be one of ${TWIN_GUILDS.join('|')}`);
		}
		if (isV2 && id === 'struct_dam_crest' && rawGuild !== 'structure') {
			fail(`${path}.guild`, 'struct_dam_crest must belong to structure guild');
		}
		const nameTr = requireString(e.name_tr, `${path}.name_tr`);
		let evidenceRequired: boolean;
		let shortDesc: string | undefined;
		let evidencePolicy: TwinEvidencePolicy | undefined;
		let archetypeTags: TwinArchetype[] | undefined;
		let seasons: string[] | undefined;
		let climateZones: string[] | undefined;
		let depthBand: string | undefined;
		let scaleMin: number;
		let scaleMax: number;
		let uv: Record<string, unknown>;
		let rect: { x: number; y: number; w: number; h: number };
		let col: number | undefined;
		let row: number | undefined;
		if (isV3) {
			shortDesc = requireString(e.short_desc_tr, `${path}.short_desc_tr`);
			if (shortDesc.length > 400) fail(`${path}.short_desc_tr`, 'exceeds 400 characters');
			archetypeTags = requireSubsetOf(
				e.archetypes,
				`${path}.archetypes`,
				TWIN_ARCHETYPES,
				'archetype'
			) as TwinArchetype[];
			seasons = requireSubsetOf(e.seasons, `${path}.seasons`, TWIN_WORKSHOP_SEASONS, 'season');
			climateZones = requireSubsetOf(
				e.climate_zones,
				`${path}.climate_zones`,
				TWIN_CLIMATE_ZONES,
				'climate zone'
			);
			depthBand = requireString(e.depth_band, `${path}.depth_band`);
			const policy = requireString(e.evidence_policy, `${path}.evidence_policy`);
			if (!(TWIN_EVIDENCE_POLICIES as readonly string[]).includes(policy)) {
				fail(`${path}.evidence_policy`, `must be one of ${TWIN_EVIDENCE_POLICIES.join('|')}`);
			}
			evidencePolicy = policy as TwinEvidencePolicy;
			const expectGated =
				id === 'aqua_seagrass_posidonia' ||
				guild === 'fauna_underwater' ||
				guild === 'fauna_birds_riparian';
			if (expectGated !== (evidencePolicy === 'evidence_gated')) {
				fail(
					`${path}.evidence_policy`,
					`${id} must be ${expectGated ? 'evidence_gated' : 'ambient_biome'}`
				);
			}
			evidenceRequired = evidencePolicy === 'evidence_gated';
			col = requireNonNegativeInt(e.col, `${path}.col`);
			row = requireNonNegativeInt(e.row, `${path}.row`);
			if (col >= grid.columns || row >= grid.rows) fail(`${path}.row`, 'outside atlas grid');
			const rectRaw = requireRecord(e.sprite_rect, `${path}.sprite_rect`);
			const rx = requireFiniteNumber(rectRaw.x, `${path}.sprite_rect.x`);
			const ry = requireFiniteNumber(rectRaw.y, `${path}.sprite_rect.y`);
			const rw = requirePositiveNumber(rectRaw.w, `${path}.sprite_rect.w`);
			const rh = requirePositiveNumber(rectRaw.h, `${path}.sprite_rect.h`);
			if (
				rx !== col * grid.cellSize ||
				ry !== row * grid.cellSize ||
				rw !== grid.cellSize ||
				rh !== grid.cellSize
			) {
				fail(`${path}.sprite_rect`, 'must match col/row cell geometry');
			}
			rect = { x: rx, y: ry, w: rw, h: rh };
			const rawUv = requireRecord(e.uv, `${path}.uv`);
			const expectedUv = {
				u0: col / grid.columns,
				v0: row / grid.rows,
				u1: (col + 1) / grid.columns,
				v1: (row + 1) / grid.rows
			};
			for (const key of ['u0', 'v0', 'u1', 'v1'] as const) {
				const value = requireFiniteNumber(rawUv[key], `${path}.uv.${key}`);
				if (value < 0 || value > 1) fail(`${path}.uv.${key}`, 'must be within 0..1');
				if (Math.abs(value - expectedUv[key]) > 1e-6) {
					fail(`${path}.uv.${key}`, 'must match col/row cell UV');
				}
			}
			uv = rawUv;
			const scaleRange = requireArray(e.scale_range, `${path}.scale_range`);
			if (scaleRange.length !== 2) fail(`${path}.scale_range`, 'expected [min,max]');
			scaleMin = requirePositiveNumber(scaleRange[0], `${path}.scale_range[0]`);
			scaleMax = requirePositiveNumber(scaleRange[1], `${path}.scale_range[1]`);
			if (scaleMin > scaleMax) fail(`${path}.scale_range`, 'min exceeds max');
			if (isV4) {
				const cssSize = requireString(e.css_bg_size, `${path}.css_bg_size`);
				if (cssSize !== '800% 800%') {
					fail(`${path}.css_bg_size`, 'expected 800% 800% for the 8x8 atlas');
				}
				const cssPos = requireRecord(e.css_bg_pos_pct, `${path}.css_bg_pos_pct`);
				const expectedX = (col / (grid.columns - 1)) * 100;
				const expectedY = (row / (grid.rows - 1)) * 100;
				const x = requireFiniteNumber(cssPos.x, `${path}.css_bg_pos_pct.x`);
				const y = requireFiniteNumber(cssPos.y, `${path}.css_bg_pos_pct.y`);
				const value = requireString(cssPos.value, `${path}.css_bg_pos_pct.value`);
				const match = value.match(/^(\d+(?:\.\d+)?)% (\d+(?:\.\d+)?)%$/);
				if (!match) fail(`${path}.css_bg_pos_pct.value`, 'expected "<x>% <y>%"');
				const valueX = Number(match[1]);
				const valueY = Number(match[2]);
				if (
					Math.abs(x - expectedX) > 0.001 ||
					Math.abs(y - expectedY) > 0.001 ||
					Math.abs(valueX - expectedX) > 0.01 ||
					Math.abs(valueY - expectedY) > 0.01
				) {
					fail(`${path}.css_bg_pos_pct`, 'must match col/(columns-1), row/(rows-1) CSS percentage');
				}
				(e as Record<string, unknown>).css_bg_size = cssSize;
				(e as Record<string, unknown>).css_bg_pos_pct = { x, y, value };
			}
		} else {
			const tagsRaw = isV2 ? requireArray(e.archetype_tags, `${path}.archetype_tags`) : null;
			if (tagsRaw) {
				if (tagsRaw.length === 0) fail(`${path}.archetype_tags`, 'must not be empty');
				archetypeTags = tagsRaw.map((value, t) => {
					const tag = requireString(value, `${path}.archetype_tags[${t}]`);
					if (!ARCHETYPE_SET.has(tag)) fail(`${path}.archetype_tags`, `unknown archetype ${tag}`);
					return tag as TwinArchetype;
				});
			}
			evidenceRequired = isV2
				? requireBoolean(e.evidence_required, `${path}.evidence_required`)
				: typeof e.evidence_required === 'boolean'
					? e.evidence_required
					: false;
			const rectRaw = requireRecord(e.sprite_rect, `${path}.sprite_rect`);
			const rx = requireFiniteNumber(rectRaw.x, `${path}.sprite_rect.x`);
			const ry = requireFiniteNumber(rectRaw.y, `${path}.sprite_rect.y`);
			const rw = requirePositiveNumber(rectRaw.w, `${path}.sprite_rect.w`);
			const rh = requirePositiveNumber(rectRaw.h, `${path}.sprite_rect.h`);
			if (rx < 0 || ry < 0 || rx + rw > atlasWidth || ry + rh > atlasHeight) {
				fail(`${path}.sprite_rect`, 'outside atlas bounds');
			}
			rect = { x: rx, y: ry, w: rw, h: rh };
			uv = requireRecord(e.uv_rect, `${path}.uv_rect`);
			for (const key of ['u0', 'v0', 'u1', 'v1'] as const) {
				const value = requireFiniteNumber(uv[key], `${path}.uv_rect.${key}`);
				if (value < 0 || value > 1) fail(`${path}.uv_rect.${key}`, 'must be within 0..1');
			}
			if ((uv.u0 as number) >= (uv.u1 as number) || (uv.v0 as number) >= (uv.v1 as number)) {
				fail(`${path}.uv_rect`, 'empty UV rect');
			}
			scaleMin = requirePositiveNumber(e.scale_m, `${path}.scale_m`);
			scaleMax = scaleMin;
		}
		if (isV2) {
			if (evidenceRequired) evidenceRequiredIds.push(id);
		}
		if (isV3 && evidenceRequired) evidenceRequiredIds.push(id);
		const anchor = requireRecord(e.anchor, `${path}.anchor`);
		const ax = requireFiniteNumber(anchor.x, `${path}.anchor.x`);
		const ay = requireFiniteNumber(anchor.y, `${path}.anchor.y`);
		if (ax < 0 || ax > 1 || ay < 0 || ay > 1) fail(`${path}.anchor`, 'must be within 0..1');
		const blend = requireString(e.blend_mode, `${path}.blend_mode`);
		if (blend !== 'alpha_test' && blend !== 'alpha_blend') fail(`${path}.blend_mode`, 'unsupported mode');
		requireString(e.license, `${path}.license`);
		const originVersion =
			e.origin_version !== undefined
				? requireString(e.origin_version, `${path}.origin_version`)
				: undefined;
		entities.push({
			...(e as unknown as TwinWorkshopEntity),
			id: id as TwinCanonicalEntityId,
			guild: guild as TwinGuild,
			name_tr: nameTr,
			...(shortDesc ? { short_desc_tr: shortDesc } : {}),
			...(originVersion ? { origin_version: originVersion } : {}),
			...(isV3
				? {
						archetypes: archetypeTags,
						archetype_tags: archetypeTags,
						seasons,
						climate_zones: climateZones,
						depth_band: depthBand,
						evidence_policy: evidencePolicy,
						biome_tags: climateZones ?? [],
						shore_zone: depthBand ?? '',
						scale_range: [scaleMin, scaleMax] as [number, number]
					}
				: {
						evidence_policy: (evidenceRequired ? 'evidence_gated' : 'ambient_biome') as TwinEvidencePolicy,
						biome_tags: Array.isArray(e.biome_tags) ? (e.biome_tags as string[]) : [],
						shore_zone: typeof e.shore_zone === 'string' ? e.shore_zone : '',
						...(isV2 ? { archetype_tags: archetypeTags } : {})
					}),
			elevation_range_m:
				Array.isArray(e.elevation_range_m) && e.elevation_range_m.length === 2
					? ([e.elevation_range_m[0], e.elevation_range_m[1]] as [number, number])
					: ([0, 0] as [number, number]),
			slope_max_deg: typeof e.slope_max_deg === 'number' ? e.slope_max_deg : 90,
			worldcover_classes: Array.isArray(e.worldcover_classes)
				? (e.worldcover_classes as number[])
				: [],
			evidence_required: evidenceRequired,
			col,
			row,
			sprite_rect: rect,
			uv_rect: {
				u0: uv.u0 as number,
				v0: uv.v0 as number,
				u1: uv.u1 as number,
				v1: uv.v1 as number
			},
			anchor: { x: ax, y: ay },
			scale_m: (scaleMin + scaleMax) / 2,
			blend_mode: blend as TwinWorkshopEntity['blend_mode']
		});
	}
	for (const id of requiredIds) {
		if (!seen.has(id)) fail('workshop.entities', `missing canonical id ${id}`);
	}
	if (isV2 || isV3) {
		const expectedEvidence = [...expectedEvidenceIds].sort();
		const actualEvidence = [...evidenceRequiredIds].sort();
		if (JSON.stringify(actualEvidence) !== JSON.stringify(expectedEvidence)) {
			fail(
				'workshop.entities',
				`evidence_required=true must match exactly: ${expectedEvidence.join(',')}`
			);
		}
	}
	return {
		...(root as unknown as TwinWorkshopManifest),
		schema: 1,
		version,
		atlas: atlas as unknown as TwinWorkshopManifest['atlas'],
		entities
	};
}

/**
 * Validate the `terrain-palettes-v1.json` contract.
 *
 * Args:
 *   raw: Parsed JSON value from the palette manifest.
 *
 * Returns:
 *   Strict palettes with the default preset present.
 *
 * Raises:
 *   TwinParseError: If a required preset/strata/color entry is missing.
 */
export function parseTerrainPalettes(raw: unknown): TwinTerrainPalettes {
	const root = requireRecord(raw, 'palettes');
	if (root.schema !== 1) fail('palettes.schema', 'expected 1');
	const defaultPreset = requireString(root.default_preset, 'palettes.default_preset');
	const presetsRaw = requireRecord(root.presets, 'palettes.presets');
	const presets: Record<string, TwinPalettePreset> = {};
	for (const [name, value] of Object.entries(presetsRaw)) {
		const path = `palettes.presets.${name}`;
		const preset = requireRecord(value, path);
		const elevationRaw = requireArray(preset.elevation_strata, `${path}.elevation_strata`);
		const elevation = elevationRaw.map((entry, i) => {
			const p = `${path}.elevation_strata[${i}]`;
			const s = requireRecord(entry, p);
			requireString(s.id, `${p}.id`);
			const range = requireArray(s.elevation_m_above_water, `${p}.elevation_m_above_water`);
			if (range.length !== 2) fail(`${p}.elevation_m_above_water`, 'expected [min,max]');
			requireFiniteNumber(range[0], `${p}.elevation_m_above_water[0]`);
			requireFiniteNumber(range[1], `${p}.elevation_m_above_water[1]`);
			validateColor(s.color, `${p}.color`);
			if (s.rim !== undefined) validateColor(s.rim, `${p}.rim`);
			return s as unknown as TwinElevationStratum;
		});
		if (elevation.length === 0) fail(`${path}.elevation_strata`, 'must not be empty');
		const bathyRaw = requireArray(preset.bathymetry_strata, `${path}.bathymetry_strata`);
		const bathy = bathyRaw.map((entry, i) => {
			const p = `${path}.bathymetry_strata[${i}]`;
			const s = requireRecord(entry, p);
			requireString(s.id, `${p}.id`);
			const range = requireArray(s.depth_m_below_water, `${p}.depth_m_below_water`);
			if (range.length !== 2) fail(`${p}.depth_m_below_water`, 'expected [min,max]');
			requireFiniteNumber(range[0], `${p}.depth_m_below_water[0]`);
			requireFiniteNumber(range[1], `${p}.depth_m_below_water[1]`);
			validateColor(s.color, `${p}.color`);
			return s as unknown as TwinBathymetryStratum;
		});
		if (bathy.length === 0) fail(`${path}.bathymetry_strata`, 'must not be empty');
		const water = requireRecord(preset.water_optical_presets, `${path}.water_optical_presets`);
		for (const [wName, wValue] of Object.entries(water)) {
			const p = `${path}.water_optical_presets.${wName}`;
			const wp = requireRecord(wValue, p);
			for (const key of ['surface', 'shallow', 'mid', 'deep', 'abyssal', 'meniscus', 'caustic', 'cutaway_glass']) {
				validateColor(wp[key], `${p}.${key}`);
			}
			const opacity = requireArray(wp.opacity_range, `${p}.opacity_range`);
			if (opacity.length !== 2) fail(`${p}.opacity_range`, 'expected [min,max]');
			const low = requireFiniteNumber(opacity[0], `${p}.opacity_range[0]`);
			const high = requireFiniteNumber(opacity[1], `${p}.opacity_range[1]`);
			if (low < 0 || high > 1 || low > high) fail(`${p}.opacity_range`, 'must be within 0..1');
		}
		const wcTints = requireRecord(preset.worldcover_class_tints, `${path}.worldcover_class_tints`);
		for (const [cls, tint] of Object.entries(wcTints)) {
			const tintRec = requireRecord(tint, `${path}.worldcover_class_tints.${cls}`);
			validateColor(tintRec.color, `${path}.worldcover_class_tints.${cls}.color`);
		}
		const inks = requireRecord(preset.contour_inks, `${path}.contour_inks`);
		for (const key of ['izohips_rim', 'izobat_step', 'waterline_meniscus']) {
			validateColor(inks[key], `${path}.contour_inks.${key}`);
		}
		const plinth = requireRecord(preset.cutaway_plinth, `${path}.cutaway_plinth`);
		for (const [key, color] of Object.entries(plinth)) validateColor(color, `${path}.cutaway_plinth.${key}`);
		const ui = requireRecord(preset.ui_tokens, `${path}.ui_tokens`);
		for (const key of ['bg', 'surface', 'text']) {
			validateColor(ui[key], `${path}.ui_tokens.${key}`);
		}
		presets[name] = {
			...(preset as unknown as TwinPalettePreset),
			id: requireString(preset.id, `${path}.id`),
			elevation_strata: elevation,
			bathymetry_strata: bathy,
			water_optical_presets: water as unknown as Record<string, TwinWaterPreset>,
			worldcover_class_tints: wcTints as unknown as TwinPalettePreset['worldcover_class_tints'],
			contour_inks: inks as unknown as Record<string, TwinPaletteColor>,
			cutaway_plinth: plinth as unknown as Record<string, TwinPaletteColor>,
			ui_tokens: ui as unknown as Record<string, TwinPaletteColor>
		};
	}
	if (!presets[defaultPreset]) fail('palettes.default_preset', `missing preset ${defaultPreset}`);
	return {
		...(root as unknown as TwinTerrainPalettes),
		schema: 1,
		version: requireString(root.version, 'palettes.version'),
		default_preset: defaultPreset,
		available_presets: requireArray(root.available_presets, 'palettes.available_presets').map((v, i) =>
			requireString(v, `palettes.available_presets[${i}]`)
		),
		presets
	};
}

function validateColor(value: unknown, path: string): void {
	const c = requireRecord(value, path);
	const hex = requireString(c.hex, `${path}.hex`);
	if (!/^#[0-9a-fA-F]{6}$/.test(hex)) fail(`${path}.hex`, 'expected #rrggbb');
}

function yieldDecodeSlice(): Promise<void> {
	return new Promise((resolve) => setTimeout(resolve, 0));
}

function decodeBase64(value: string, path: string): Uint8Array {
	let binary: string;
	try {
		binary = atob(value);
	} catch {
		fail(path, 'invalid base64');
	}
	const bytes = new Uint8Array(binary.length);
	for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
	return bytes;
}

interface PngGrid {
	width: number;
	height: number;
	bitDepth: number;
	values: Uint16Array;
}

/**
 * Decode a grayscale PNG (8-bit or 16-bit, color type 0) into numeric samples.
 *
 * Supports all five PNG scanline filters through the pure synchronous
 * `inflateZlib` helper; no external image library is required.
 */
async function decodeGrayscalePng(
	base64: string,
	path: string,
	expectedWidth: number,
	expectedHeight: number,
	expectedBitDepth: 8 | 16
): Promise<PngGrid> {
	const bytes = decodeBase64(base64, path);
	const signature = [137, 80, 78, 71, 13, 10, 26, 10];
	for (let i = 0; i < signature.length; i += 1) {
		if (bytes[i] !== signature[i]) fail(path, 'not a PNG payload');
	}
	const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
	let offset = 8;
	let width = 0;
	let height = 0;
	let bitDepth = 0;
	let colorType = -1;
	const idats: Uint8Array[] = [];
	while (offset + 8 <= bytes.length) {
		const length = view.getUint32(offset, false);
		const type = String.fromCharCode(
			bytes[offset + 4],
			bytes[offset + 5],
			bytes[offset + 6],
			bytes[offset + 7]
		);
		const dataStart = offset + 8;
		const dataEnd = dataStart + length;
		if (dataEnd + 4 > bytes.length) fail(path, 'truncated PNG chunk');
		if (type === 'IHDR') {
			if (length < 13) fail(path, 'short IHDR');
			width = view.getUint32(dataStart, false);
			height = view.getUint32(dataStart + 4, false);
			bitDepth = bytes[dataStart + 8];
			colorType = bytes[dataStart + 9];
			if (bytes[dataStart + 12] !== 0) fail(path, 'interlaced PNG is not supported');
		} else if (type === 'IDAT') {
			idats.push(bytes.subarray(dataStart, dataEnd));
		} else if (type === 'IEND') {
			break;
		}
		offset = dataEnd + 4;
	}
	if (width !== expectedWidth || height !== expectedHeight) {
		fail(path, `PNG dimensions ${width}x${height} do not match grid ${expectedWidth}x${expectedHeight}`);
	}
	if (colorType !== 0) fail(path, `unsupported PNG color type ${colorType}`);
	if (bitDepth !== expectedBitDepth) fail(path, `expected ${expectedBitDepth}-bit PNG, got ${bitDepth}`);
	if (idats.length === 0) fail(path, 'missing IDAT chunk');
	const totalLength = idats.reduce((sum, part) => sum + part.length, 0);
	const compressed = new Uint8Array(totalLength);
	let cursor = 0;
	for (const part of idats) {
		compressed.set(part, cursor);
		cursor += part.length;
	}
	const bytesPerPixel = bitDepth === 16 ? 2 : 1;
	const stride = width * bytesPerPixel;
	const expectedLength = (stride + 1) * height;
	let inflated: Uint8Array;
	try {
		inflated = inflateZlib(compressed, expectedLength);
	} catch (error) {
		fail(path, error instanceof Error ? error.message : 'invalid zlib payload');
	}
	if (inflated.length < expectedLength) fail(path, 'decompressed PNG data is too short');
	const out = new Uint8Array(stride * height);
	const row = new Uint8Array(stride);
	let previous = new Uint8Array(stride);
	let source = 0;
	for (let y = 0; y < height; y += 1) {
		if (y > 0 && y % 16 === 0) await yieldDecodeSlice();
		const filter = inflated[source];
		source += 1;
		row.set(inflated.subarray(source, source + stride));
		source += stride;
		for (let x = 0; x < stride; x += 1) {
			const a = x >= bytesPerPixel ? row[x - bytesPerPixel] : 0;
			const b = previous[x];
			const c = x >= bytesPerPixel ? previous[x - bytesPerPixel] : 0;
			let predictor = 0;
			if (filter === 1) predictor = a;
			else if (filter === 2) predictor = b;
			else if (filter === 3) predictor = Math.floor((a + b) / 2);
			else if (filter === 4) {
				const p = a + b - c;
				const pa = Math.abs(p - a);
				const pb = Math.abs(p - b);
				const pc = Math.abs(p - c);
				predictor = pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
			} else if (filter !== 0) {
				fail(path, `unsupported PNG filter ${filter}`);
			}
			row[x] = (row[x] + predictor) & 0xff;
		}
		out.set(row, y * stride);
		previous = row.slice();
	}
	const values = new Uint16Array(width * height);
	if (bitDepth === 8) {
		for (let i = 0; i < values.length; i += 1) values[i] = out[i];
	} else {
		for (let i = 0; i < values.length; i += 1) {
			values[i] = (out[i * 2] << 8) | out[i * 2 + 1];
		}
	}
	return { width, height, bitDepth, values };
}

/**
 * Decode and validate every raster grid of a parsed bundle.
 *
 * Args:
 *   bundle: Validated LakeTwinBundle.
 *
 * Returns:
 *   Metric grids with a measured flat water surface elevation and relief.
 *
 * Raises:
 *   TwinParseError: On PNG mismatch, non-finite values, out-of-range
 *     elevation/depth or missing shoreline water cells.
 */
export async function decodeTwinGrids(bundle: TwinBundle): Promise<DecodedTwinGrids> {
	const width = bundle.terrain.width;
	const height = bundle.terrain.height;
	const count = width * height;
	const bathyPresent = hasTwinBathymetry(bundle);
	if (
		bundle.terrain.height !== height ||
		(bathyPresent &&
			(bundle.bathymetry.width !== width || bundle.bathymetry.height !== height))
	) {
		fail('bundle', 'terrain/bathymetry grid mismatch');
	}
	const [terrainPng, bathyPng, shorePng, coverPng] = await Promise.all([
		decodeGrayscalePng(bundle.terrain.data_b64, 'terrain.data_b64', width, height, 16),
		bathyPresent
			? decodeGrayscalePng(
					bundle.bathymetry.data_b64 as string,
					'bathymetry.data_b64',
					width,
					height,
					16
				)
			: Promise.resolve(null),
		decodeGrayscalePng(bundle.shoreline.mask_b64, 'shoreline.mask_b64', width, height, 8),
		bundle.worldcover.data_b64
			? decodeGrayscalePng(bundle.worldcover.data_b64, 'worldcover.data_b64', width, height, 8)
			: Promise.resolve({ width, height, bitDepth: 8, values: new Uint16Array(count) })
	]);
	const elevationsM = new Float32Array(count);
	const depthsM = new Float32Array(count);
	const shoreMask = new Uint8Array(count);
	const worldcover = new Uint8Array(count);
	const tMin = bundle.terrain.scale.min_m;
	const tStep = bundle.terrain.scale.step_m;
	const bMin = bathyPresent ? (bundle.bathymetry.scale?.min_m ?? 0) : 0;
	const bStep = bathyPresent ? (bundle.bathymetry.scale?.step_m ?? 1) : 1;
	const maxBathyDepth = bathyPresent ? (bundle.bathymetry.max_depth_m ?? 0) : 0;
	const terrainNodata = (bundle.terrain as unknown as { nodata_q?: number }).nodata_q;
	const tNodata = Number.isInteger(terrainNodata) ? (terrainNodata as number) : 65535;
	const bNodata = Number.isInteger((bundle.bathymetry as unknown as { nodata_q?: number }).nodata_q)
		? (bundle.bathymetry as unknown as { nodata_q?: number }).nodata_q
		: 65535;
	const elevLow = bundle.terrain.elevation_min_m - tStep * 2.5;
	const elevHigh = bundle.terrain.elevation_max_m + tStep * 2.5;
	const nodataIndices: number[] = [];
	let waterElevationM = Infinity;
	let reliefAboveWaterM = 0;
	let waterCells = 0;
	for (let i = 0; i < count; i += 1) {
		if (i > 0 && i % 2048 === 0) await yieldDecodeSlice();
		const tq = terrainPng.values[i];
		if (tq === tNodata) {
			elevationsM[i] = Number.NaN;
			nodataIndices.push(i);
		} else {
			const elevation = tMin + tq * tStep;
			if (!Number.isFinite(elevation)) fail('terrain.data_b64', `non-finite elevation at cell ${i}`);
			if (elevation < elevLow || elevation > elevHigh) {
				fail('terrain.data_b64', `elevation ${elevation} at cell ${i} outside declared bounds`);
			}
			elevationsM[i] = elevation;
		}
		const bq = bathyPng ? bathyPng.values[i] : 0;
		let depth = 0;
		if (bathyPng && bq !== bNodata) {
			depth = bMin + bq * bStep;
			if (!Number.isFinite(depth) || depth < -NO_DATA_TOOLERANCE) {
				fail('bathymetry.data_b64', `invalid depth ${depth} at cell ${i}`);
			}
			if (depth > maxBathyDepth + Math.max(bStep * 2.5, 0.05)) {
				fail('bathymetry.data_b64', `depth ${depth} at cell ${i} exceeds max_depth_m`);
			}
			if (depth < 0) depth = 0;
		}
		depthsM[i] = depth;
		const mask = shorePng.values[i] > 0 ? 1 : 0;
		shoreMask[i] = mask;
		if (mask) waterCells += 1;
		worldcover[i] = coverPng.values[i];
	}
	// Fill PNG nodata sentinel cells deterministically from adjacent real DEM
	// cells (the A2 artifact can carry an isolated 65535 sentinel); never treat
	// the sentinel as a numeric elevation.
	for (const index of nodataIndices) {
		const col = index % width;
		const row = Math.floor(index / width);
		let sum = 0;
		let used = 0;
		for (let radius = 1; radius <= 4 && used === 0; radius += 1) {
			for (let dr = -radius; dr <= radius; dr += 1) {
				for (let dc = -radius; dc <= radius; dc += 1) {
					if (Math.abs(dr) !== radius && Math.abs(dc) !== radius) continue;
					const rr = row + dr;
					const cc = col + dc;
					if (rr < 0 || cc < 0 || rr >= height || cc >= width) continue;
					const neighbour = elevationsM[rr * width + cc];
					if (Number.isFinite(neighbour)) {
						sum += neighbour;
						used += 1;
					}
				}
			}
		}
		if (used === 0) fail('terrain.data_b64', `nodata cell ${index} has no valid neighbour`);
		elevationsM[index] = sum / used;
	}
	if (waterCells === 0) fail('shoreline.mask_b64', 'shoreline mask has no water cells');
	for (let i = 0; i < count; i += 1) {
		const elevation = elevationsM[i];
		if (!Number.isFinite(elevation)) fail('terrain.data_b64', `non-finite elevation at cell ${i}`);
		if (shoreMask[i] > 0 && elevation < waterElevationM) waterElevationM = elevation;
	}
	for (let i = 0; i < count; i += 1) {
		const above = elevationsM[i] - waterElevationM;
		if (shoreMask[i] === 0 && above > reliefAboveWaterM) reliefAboveWaterM = above;
	}
	if (!Number.isFinite(reliefAboveWaterM) || reliefAboveWaterM <= 0) {
		fail('terrain.data_b64', 'terrain has no relief above the water surface');
	}
	return {
		width,
		height,
		elevationsM,
		depthsM,
		shoreMask,
		worldcover,
		waterElevationM,
		reliefAboveWaterM,
		nodataCellsFilled: nodataIndices.length
	};
}

export interface LoadedTwinBundle {
	bundle: TwinBundle;
	source: 'api' | 'static';
}

const TWIN_MAX_JSON_BYTES = 8 * 1024 * 1024;

async function fetchJsonChecked(url: string, fetchImpl: typeof fetch): Promise<unknown> {
	const response = await fetchImpl(url, { headers: { accept: 'application/json' } });
	if (!response.ok) {
		const error = new Error(`${url} → HTTP ${response.status}`) as Error & { status?: number };
		error.status = response.status;
		throw error;
	}
	const body = await response.text();
	if (body.length > TWIN_MAX_JSON_BYTES) {
		fail(url, `response exceeds ${TWIN_MAX_JSON_BYTES} byte ceiling`);
	}
	try {
		return JSON.parse(body);
	} catch {
		fail(url, 'invalid JSON');
	}
}

/**
 * Load a LakeTwinBundle from the read-only API with static-artifact fallback.
 *
 * Tries `/api/v1/water-bodies/{id}/twin` first; only a transport/404/5xx
 * failure falls back to `/twin/lake-{id}.json`. Invalid bundle JSON always
 * throws (never silently substitutes empty data).
 */
function parseRequestedTwinBundle(raw: unknown, bodyId: number): TwinBundle {
	const bundle = parseTwinBundle(raw);
	if (bundle.water_body_id !== bodyId) {
		fail(
			'water_body_id',
			`bundle water_body_id ${bundle.water_body_id} does not match requested body ${bodyId}`
		);
	}
	return bundle;
}

export async function loadTwinBundle(
	bodyId: number,
	fetchImpl: typeof fetch = fetch
): Promise<LoadedTwinBundle> {
	if (!Number.isInteger(bodyId) || bodyId <= 0) fail('bodyId', 'must be a positive integer');
	try {
		const raw = await fetchJsonChecked(`/api/v1/water-bodies/${bodyId}/twin`, fetchImpl);
		return { bundle: parseRequestedTwinBundle(raw, bodyId), source: 'api' };
	} catch (error) {
		if (error instanceof TwinParseError) throw error;
		const raw = await fetchJsonChecked(`/twin/lake-${bodyId}.json`, fetchImpl);
		return { bundle: parseRequestedTwinBundle(raw, bodyId), source: 'static' };
	}
}

/** Load and strictly parse the static twin catalog manifest. */
export async function loadTwinCatalog(
	fetchImpl: typeof fetch = fetch
): Promise<TwinCatalog> {
	const raw = await fetchJsonChecked('/twin/manifest.json', fetchImpl);
	return parseTwinCatalog(raw);
}

/** Load and validate the Entity Workshop manifests from static assets.
 *
 * Defaults to the 64-piece Atlas v4 catalog; callers may pass an explicit
 * manifest URL for legacy v1/v2/v3 fixtures (parsing stays backward-compatible).
 */
export const TWIN_WORKSHOP_V4_URL = '/entity-workshop/entity-atlas-v4.json';
export const TWIN_WORKSHOP_V3_URL = '/entity-workshop/entity-atlas-v3.json';
export const TWIN_WORKSHOP_LEGACY_URL = '/entity-workshop/entity-atlas-v2.json';

export async function loadWorkshopAssets(
	fetchImpl: typeof fetch = fetch,
	workshopManifestUrl = TWIN_WORKSHOP_V4_URL
): Promise<{ workshop: TwinWorkshopManifest; palettes: TwinTerrainPalettes }> {
	const manifestUrl = /^\/entity-workshop\/[a-z0-9._-]+\.json$/i.test(workshopManifestUrl)
		? workshopManifestUrl
		: TWIN_WORKSHOP_V4_URL;
	const [workshopRaw, paletteRaw] = await Promise.all([
		fetchJsonChecked(manifestUrl, fetchImpl),
		fetchJsonChecked('/entity-workshop/terrain-palettes-v1.json', fetchImpl)
	]);
	return {
		workshop: parseWorkshopManifest(workshopRaw),
		palettes: parseTerrainPalettes(paletteRaw)
	};
}

export interface LoadedTwinTemporal {
	temporal: TwinTemporal;
	source: 'api' | 'static';
}

/**
 * Load real historical observations for the multi-year scrubber.
 *
 * Uses the deterministic SQLite-derived `temporal-{id}.json` static export
 * first (complete observed-year list) and falls back to the read-only FastAPI
 * temporal endpoint. Both are strictly parsed; malformed payloads never become
 * fabricated years.
 */
export async function loadTwinTemporal(
	bodyId: number,
	fetchImpl: typeof fetch = fetch
): Promise<LoadedTwinTemporal> {
	if (!Number.isInteger(bodyId) || bodyId <= 0) fail('bodyId', 'must be a positive integer');
	try {
		const raw = await fetchJsonChecked(`/twin/temporal-${bodyId}.json`, fetchImpl);
		return { temporal: parseTwinTemporal(raw, bodyId), source: 'static' };
	} catch (error) {
		if (error instanceof TwinParseError) throw error;
		const raw = await fetchJsonChecked(
			`/api/v1/water-bodies/${bodyId}/temporal?limit=1000`,
			fetchImpl
		);
		return { temporal: parseTwinTemporalApiResponse(raw, bodyId), source: 'api' };
	}
}
