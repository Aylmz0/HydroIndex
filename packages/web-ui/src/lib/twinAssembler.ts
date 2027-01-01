/**
 * Deterministic "Lego" Digital Twin assembler (Epic 3, issue #115).
 *
 * Pure core: every placement, season/atmosphere parameter and temporal frame is
 * derived from the strictly parsed recipe, bundle grids and season/year inputs
 * with a seeded hash PRNG. No runtime randomness, clock reads, DOM or WebGL.
 *
 * Honesty boundaries:
 * - Evidenced entities come only from `bundle.entities.items` (four-part
 *   evidence chain / evidence gate); ambient pieces are generic shared
 *   context primitives explicitly flagged `evidenced: false`.
 * - Seasonal/climate state is visual context only, never an observation.
 * - Temporal frames show real dated observation rows only; gaps stay gaps.
 */

import type { TwinLayout } from './twinRenderer.ts';
import {
	TWIN_LEGO_AMBIENT_PIECES,
	TWIN_LEGO_CLIMATE_LEVELS,
	type DecodedTwinGrids,
	type TwinArchetype,
	type TwinBundle,
	type TwinCanonicalEntityId,
	type TwinLegoClimate,
	type TwinLegoGuild,
	type TwinLegoRecipe,
	type TwinTemporal,
	type TwinTemporalPoint
} from './twinSchema.ts';
import { TWIN_LEGO_GUILDS, TWIN_LEGO_RECIPE_SCHEMA } from './twinSchema.ts';
import { formatMessage, tIn, type DictionaryKey, type Locale } from './i18n/dictionary.ts';

export const TWIN_SEASONS = ['spring', 'summer', 'autumn', 'winter'] as const;
export type TwinSeason = (typeof TWIN_SEASONS)[number];
const TWIN_SEASON_KEYS: Record<TwinSeason, DictionaryKey> = {
	spring: 'seasons.ilkbahar',
	summer: 'seasons.yaz',
	autumn: 'seasons.sonbahar',
	winter: 'seasons.kis'
};

export const TWIN_SEASON_LABELS_TR: Record<TwinSeason, string> = {
	spring: tIn('tr', 'seasons.ilkbahar'),
	summer: tIn('tr', 'seasons.yaz'),
	autumn: tIn('tr', 'seasons.sonbahar'),
	winter: tIn('tr', 'seasons.kis')
};

export function twinSeasonLabel(season: TwinSeason, locale: Locale = 'tr'): string {
	return tIn(locale, TWIN_SEASON_KEYS[season]);
}
export const TWIN_SEASON_QUERY_VALUES: Record<TwinSeason, string> = {
	spring: 'ilkbahar',
	summer: 'yaz',
	autumn: 'sonbahar',
	winter: 'kis'
};
export const TWIN_SEASON_HONESTY_NOTE = tIn('tr', 'honesty.seasonNote');
export const TWIN_AMBIENT_HONESTY_NOTE = tIn('tr', 'honesty.ambientNote');
export const TWIN_MAX_AMBIENT_TOTAL = 84;
export const TWIN_MAX_BIRDS = 12;
export const TWIN_MAX_EVIDENCED_IDS = 56;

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

export interface TwinAmbientPlacement {
	guild: TwinLegoGuild;
	piece: string;
	evidence_status: 'ambient';
	evidenced: false;
	zone: 'land' | 'shore' | 'water' | 'air';
	x: number;
	y: number;
	z: number;
	scale: number;
	rotation: number;
	phase: number;
	amplitude: number;
	speed: number;
	flap?: number;
}

export interface TwinGuildCoverage {
	guild: TwinLegoGuild;
	label_tr: string;
	evidenced_ids: TwinCanonicalEntityId[];
	evidenced_count: number;
	ambient_pieces: string[];
	ambient_count: number;
}

export interface TwinWeatherState {
	season: TwinSeason;
	season_label_tr: string;
	sky_hex: string;
	fog_hex: string;
	fog_density: number;
	haze_opacity: number;
	evaporation: number;
	snow_rim_intensity: number;
	bird_activity: number;
	climate_tint: string;
}

export interface TwinTemporalGroupFrame {
	property_key: string;
	label_tr: string;
	unit_si: string;
	total_points: number;
	returned_points: number;
	points: TwinTemporalPoint[];
	conflict_count: number;
}

export interface TwinTemporalFrame {
	has_data: boolean;
	source: string;
	selected_year: number | null;
	observed: boolean;
	observed_years: number[];
	year_min: number | null;
	year_max: number | null;
	gaps: number[];
	gap_count: number;
	groups: TwinTemporalGroupFrame[];
	conflict_count: number;
	truncated: boolean;
	total_dated_observations: number;
	returned_dated_observations: number;
	message: string;
}

export interface TwinAssembly {
	seed: string;
	season: TwinSeason;
	recipe: TwinLegoRecipe;
	guilds: TwinGuildCoverage[];
	ambient: TwinAmbientPlacement[];
	birds: TwinAmbientPlacement[];
	weather: TwinWeatherState;
	temporal: TwinTemporalFrame;
	ambient_count: number;
	evidenced_count: number;
}

const TWIN_GUILD_KEYS: Record<TwinLegoGuild, DictionaryKey> = {
	flora_shore: 'guilds.flora_shore',
	geology_landform: 'guilds.geology_landform',
	aquatic_benthic: 'guilds.aquatic_benthic',
	fauna_underwater: 'guilds.fauna_underwater',
	fauna_birds_riparian: 'guilds.fauna_birds_riparian',
	climate_atmosphere: 'guilds.climate_atmosphere'
};

export const TWIN_LEGO_GUILD_LABELS_TR: Record<TwinLegoGuild, string> = {
	flora_shore: tIn('tr', 'guilds.flora_shore'),
	geology_landform: tIn('tr', 'guilds.geology_landform'),
	aquatic_benthic: tIn('tr', 'guilds.aquatic_benthic'),
	fauna_underwater: tIn('tr', 'guilds.fauna_underwater'),
	fauna_birds_riparian: tIn('tr', 'guilds.fauna_birds_riparian'),
	climate_atmosphere: tIn('tr', 'guilds.climate_atmosphere')
};

export function twinGuildLabel(guild: TwinLegoGuild, locale: Locale = 'tr'): string {
	return tIn(locale, TWIN_GUILD_KEYS[guild]);
}

/** Parse a `?mevsim=` query value into a known season (fail-closed null). */
export function parseTwinSeason(value: string | null | undefined): TwinSeason | null {
	if (!value) return null;
	const normalized = value.trim().toLowerCase();
	for (const season of TWIN_SEASONS) {
		if (TWIN_SEASON_QUERY_VALUES[season] === normalized || season === normalized) return season;
	}
	return null;
}

/** Serialize a season to its bookmarkable query value. */
export function twinSeasonQueryValue(season: TwinSeason): string {
	return TWIN_SEASON_QUERY_VALUES[season];
}

function hexToRgb(hex: string): [number, number, number] {
	const value = hex.replace('#', '');
	const int = Number.parseInt(value.slice(0, 6), 16);
	return [(int >> 16) & 255, (int >> 8) & 255, int & 255];
}

function rgbToHex(rgb: [number, number, number]): string {
	const clampByte = (value: number): number => Math.max(0, Math.min(255, Math.round(value)));
	return `#${clampByte(rgb[0]).toString(16).padStart(2, '0')}${clampByte(rgb[1]).toString(16).padStart(2, '0')}${clampByte(rgb[2]).toString(16).padStart(2, '0')}`;
}

function mixHex(a: string, b: string, weightB: number): string {
	const [ar, ag, ab] = hexToRgb(a);
	const [br, bg, bb] = hexToRgb(b);
	const w = Math.max(0, Math.min(1, weightB));
	return rgbToHex([ar + (br - ar) * w, ag + (bg - ag) * w, ab + (bb - ab) * w]);
}

/** Deterministic FNV-1a 32-bit hash of a string. */
export function hashString32(value: string): number {
	let hash = 0x811c9dc5;
	for (let i = 0; i < value.length; i += 1) {
		hash ^= value.charCodeAt(i);
		hash = Math.imul(hash, 0x01000193) >>> 0;
	}
	return hash >>> 0;
}

/** Deterministic PRNG stream (mulberry32) seeded from recipe seed + salt. */
export function createSeededRng(seed: string, salt: string): () => number {
	let state = (hashString32(`${seed}:${salt}`) ^ 0x9e3779b9) >>> 0;
	return () => {
		state = (state + 0x6d2b79f5) >>> 0;
		let t = state;
		t = Math.imul(t ^ (t >>> 15), t | 1);
		t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
		return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
	};
}

const CLIMATE_BASE_SKY: Record<string, string> = {
	temperate: '#2f6f78',
	arid: '#a88a5a',
	alpine: '#6d94b8',
	maritime: '#2f6c8a',
	humid: '#5c7e70',
	riparian: '#4f7f76',
	saline: '#b39d78'
};

const SEASON_ATMOSPHERE: Record<
	TwinSeason,
	{ sky: string; haze: number; evap: number; snow: number; bird: number; label_tr: string }
> = {
	spring: { sky: '#7fb7a6', haze: 0.25, evap: 0.55, snow: 0.0, bird: 1.0, label_tr: tIn('tr', 'seasons.ilkbahar') },
	summer: { sky: '#8fc9d6', haze: 0.15, evap: 1.0, snow: 0.0, bird: 0.8, label_tr: tIn('tr', 'seasons.yaz') },
	autumn: { sky: '#c39a6b', haze: 0.35, evap: 0.45, snow: 0.05, bird: 0.65, label_tr: tIn('tr', 'seasons.sonbahar') },
	winter: { sky: '#7e95aa', haze: 0.5, evap: 0.2, snow: 0.55, bird: 0.35, label_tr: tIn('tr', 'seasons.kis') }
};

/** Deterministic visual season/climate state (never an observation). */
export function seasonWeather(climate: TwinLegoClimate, season: TwinSeason): TwinWeatherState {
	const baseSky = CLIMATE_BASE_SKY[climate.tint] ?? CLIMATE_BASE_SKY.temperate;
	const seasonDef = SEASON_ATMOSPHERE[season];
	const climateHaze =
		climate.haze === 'high' ? 0.75 : climate.haze === 'moderate' ? 0.45 : 0.2;
	const climateEvap =
		climate.evaporation === 'high' ? 1.25 : climate.evaporation === 'moderate' ? 0.85 : 0.45;
	const sky = mixHex(baseSky, seasonDef.sky, 0.48);
	const fog = mixHex(sky, '#dbe7ea', 0.35);
	const snowBase = season === 'winter' ? (climate.snow_ice_rim ? 0.95 : 0.45) : seasonDef.snow;
	return {
		season,
		season_label_tr: TWIN_SEASON_LABELS_TR[season],
		sky_hex: sky,
		fog_hex: fog,
		fog_density: Math.min(1, Math.max(0, climateHaze * 0.7 + seasonDef.haze * 0.5)),
		haze_opacity: Math.min(0.65, Math.max(0, climateHaze * 0.45 + seasonDef.haze * 0.35)),
		evaporation: Math.min(1.6, Math.max(0, climateEvap * seasonDef.evap)),
		snow_rim_intensity: Math.min(1, Math.max(0, snowBase)),
		bird_activity: seasonDef.bird,
		climate_tint: climate.tint
	};
}

/** Timeline metadata computed strictly from real observed years. */
export function temporalTimeline(temporal: TwinTemporal | null): {
	observed_years: number[];
	year_min: number | null;
	year_max: number | null;
	gaps: number[];
	gap_count: number;
} {
	if (!temporal || temporal.observed_years.length === 0) {
		return { observed_years: [], year_min: null, year_max: null, gaps: [], gap_count: 0 };
	}
	const years = [...temporal.observed_years];
	const min = years[0];
	const max = years[years.length - 1];
	const set = new Set(years);
	const gaps: number[] = [];
	for (let year = min; year <= max; year += 1) {
		if (!set.has(year)) gaps.push(year);
	}
	return {
		observed_years: years,
		year_min: min,
		year_max: max,
		gaps,
		gap_count: gaps.length
	};
}

/**
 * Build the honest temporal frame for one selected year.
 *
 * Missing years are never filled; selecting a gap year returns `observed:
 * false` with an explicit gap message. Missing temporal data yields an honest
 * empty state.
 */
export function temporalFrame(
	temporal: TwinTemporal | null,
	requestedYear: number | null,
	locale: Locale = 'tr'
): TwinTemporalFrame {
	const timeline = temporalTimeline(temporal);
	const emptyBase = {
		has_data: false,
		source: temporal?.source ?? '',
		selected_year: null,
		observed: false,
		observed_years: timeline.observed_years,
		year_min: timeline.year_min,
		year_max: timeline.year_max,
		gaps: timeline.gaps,
		gap_count: timeline.gap_count,
		groups: [],
		conflict_count: 0,
		truncated: temporal?.truncated ?? false,
		total_dated_observations: temporal?.total_dated_observations ?? 0,
		returned_dated_observations: temporal?.returned_dated_observations ?? 0
	};
	if (!temporal || timeline.observed_years.length === 0) {
		return {
			...emptyBase,
			message: tIn(locale, 'twinTemporal.noDated')
		};
	}
	const selected =
		requestedYear !== null && Number.isInteger(requestedYear)
			? requestedYear
			: timeline.year_max;
	if (selected === null || !timeline.observed_years.includes(selected)) {
		const nearest = timeline.observed_years.reduce(
			(best, year) => (Math.abs(year - (selected ?? 0)) < Math.abs(best - (selected ?? 0)) ? year : best),
			timeline.observed_years[0]
		);
		return {
			...emptyBase,
			has_data: true,
			selected_year: selected,
			observed: false,
			message: formatMessage('twinTemporal.gapMessage', locale, { year: selected ?? '', nearest })
		};
	}
	const groups: TwinTemporalGroupFrame[] = [];
	let conflictCount = 0;
	for (const group of temporal.groups) {
		const points = group.points.filter((point) => point.year === selected);
		if (points.length === 0) continue;
		const conflicts = points.filter((point) => point.is_conflict).length;
		conflictCount += conflicts;
		groups.push({
			property_key: group.property_key,
			label_tr: group.label_tr,
			unit_si: group.unit_si,
			total_points: group.total_points,
			returned_points: group.returned_points,
			points,
			conflict_count: conflicts
		});
	}
	const gapText =
		timeline.gap_count > 0
			? formatMessage('twinTemporal.gapSuffix', locale, { count: timeline.gap_count })
			: '';
	return {
		...emptyBase,
		has_data: true,
		selected_year: selected,
		observed: true,
		groups,
		conflict_count: conflictCount,
		message: formatMessage('twinTemporal.frameMessage', locale, {
			year: selected,
			count: groups.reduce((sum, group) => sum + group.points.length, 0),
			gap: gapText
		})
	};
}

interface CellSample {
	col: number;
	row: number;
	zone: 'land' | 'shore' | 'water' | 'air';
}

function isWater(grids: DecodedTwinGrids, col: number, row: number): boolean {
	return grids.shoreMask[row * grids.width + col] > 0;
}

function isShoreLand(grids: DecodedTwinGrids, col: number, row: number): boolean {
	if (isWater(grids, col, row)) return false;
	const { width, height } = grids;
	for (const [dc, dr] of [
		[1, 0],
		[-1, 0],
		[0, 1],
		[0, -1]
	] as const) {
		const nc = col + dc;
		const nr = row + dr;
		if (nc >= 0 && nr >= 0 && nc < width && nr < height && isWater(grids, nc, nr)) return true;
	}
	return false;
}

function isShallowWater(grids: DecodedTwinGrids, col: number, row: number): boolean {
	if (!isWater(grids, col, row)) return false;
	const { width, height } = grids;
	for (const [dc, dr] of [
		[1, 0],
		[-1, 0],
		[0, 1],
		[0, -1]
	] as const) {
		const nc = col + dc;
		const nr = row + dr;
		if (nc >= 0 && nr >= 0 && nc < width && nr < height && !isWater(grids, nc, nr)) return true;
	}
	return false;
}

function sampleCell(
	grids: DecodedTwinGrids,
	rng: () => number,
	zone: 'land' | 'shore' | 'water' | 'shallow_water' | 'littoral'
): CellSample | null {
	const { width, height } = grids;
	for (let attempt = 0; attempt < 180; attempt += 1) {
		const col = Math.floor(rng() * width);
		const row = Math.floor(rng() * height);
		const cc = Math.max(0, Math.min(width - 1, col));
		const rr = Math.max(0, Math.min(height - 1, row));
		const water = isWater(grids, cc, rr);
		if (zone === 'water' && water) return { col: cc, row: rr, zone: 'water' };
		if (zone === 'shallow_water' && isShallowWater(grids, cc, rr)) {
			return { col: cc, row: rr, zone: 'water' };
		}
		if (zone === 'littoral' && isShallowWater(grids, cc, rr)) {
			return { col: cc, row: rr, zone: 'shore' };
		}
		if (zone === 'land' && !water) return { col: cc, row: rr, zone: 'land' };
		if (zone === 'shore' && isShoreLand(grids, cc, rr)) return { col: cc, row: rr, zone: 'shore' };
	}
	return null;
}

function cellWorldY(
	bundle: TwinBundle,
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	sample: CellSample, altitude = 0
): number {
	const index = sample.row * grids.width + sample.col;
	if (sample.zone === 'water') {
		const depth = bundle.bathymetry.status === 'no_bathymetry' ? 0 : grids.depthsM[index];
		return -Math.max(0, depth) * layout.verticalScale + altitude;
	}
	const above = Math.max(0, grids.elevationsM[index] - grids.waterElevationM);
	return above * layout.verticalScale + altitude;
}

function pieceZone(piece: string): 'land' | 'shore' | 'water' | 'air' {
	if (piece === 'ambient_shrub' || piece === 'ambient_shore_stone' || piece === 'ambient_terrace_scree') {
		return 'land';
	}
	if (
		piece === 'ambient_grass_tussock' ||
		piece === 'ambient_littoral_pebble' ||
		piece === 'ambient_bird_wade' ||
		piece === 'struct_bird_tower' ||
		piece === 'struct_hydro_station'
	) {
		return 'shore';
	}
	if (
		piece === 'ambient_benthic_patch' ||
		piece === 'ambient_underwater_drift' ||
		piece === 'ambient_fish_silhouette' ||
		piece === 'ambient_evaporation' ||
		piece === 'geo_thermal_vent'
	) {
		return 'water';
	}
	if (piece === 'geo_karst_sinkhole') return 'land';
	return 'air';
}

/**
 * Row-7 ambient landform/structure rules (Atlas v4).
 *
 * Only real archetype/geology/biome traits warrant a piece:
 * - thermal vent: volcanic lake basins
 * - karst sinkhole: karst lakes
 * - bird tower: wetlands and lake basins with wetland/delta traits
 * - hydro station: reservoirs, rivers and lakes (not sea/wetland)
 * Evidence-gated Row-7 fauna are NEVER added here; they only enter through
 * `bundle.entities.items` with `evidence_backed_occurrence`.
 */
export function warrantedRow7AmbientPieces(recipe: TwinLegoRecipe): string[] {
	const traits = new Set(recipe.traits.map((trait) => trait.toLowerCase()));
	const archetype = recipe.archetype;
	const pieces: string[] = [];
	if (archetype === 'lake' && traits.has('volcanic')) pieces.push('geo_thermal_vent');
	if (archetype === 'lake' && traits.has('karst')) pieces.push('geo_karst_sinkhole');
	if (archetype === 'wetland' || (archetype === 'lake' && (traits.has('wetland') || traits.has('delta')))) {
		pieces.push('struct_bird_tower');
	}
	if (archetype === 'reservoir' || archetype === 'river' || archetype === 'lake') {
		pieces.push('struct_hydro_station');
	}
	return pieces;
}

const AMBIENT_COUNT_BY_PIECE: Record<string, number> = {
	ambient_shrub: 6,
	ambient_grass_tussock: 7,
	ambient_shore_stone: 5,
	ambient_terrace_scree: 4,
	ambient_benthic_patch: 6,
	ambient_littoral_pebble: 5,
	ambient_underwater_drift: 7,
	ambient_fish_silhouette: 4,
	ambient_bird_glide: 7,
	ambient_bird_wade: 3,
	ambient_evaporation: 5,
	ambient_sky_tint: 0,
	ambient_haze: 0,
	ambient_snow_ice_rim: 0,
	geo_thermal_vent: 2,
	geo_karst_sinkhole: 2,
	struct_bird_tower: 1,
	struct_hydro_station: 1
};

/**
 * Assemble one deterministic diorama plan.
 *
 * Args:
 *   recipe: Parsed recipe boundary (`hydroindex-lego-recipe/1`).
 *   bundle: Parsed LakeTwinBundle.
 *   grids: Decoded metric grids.
 *   layout: Metric layout.
 *   options: Season, selected observation year and real temporal payload.
 *
 * Returns:
 *   Bounded guild coverage, ambient placements, bird placements, weather state
 *   and honest temporal frame. Same inputs always yield byte-identical output.
 */
export function assembleTwin(
	recipe: TwinLegoRecipe,
	bundle: TwinBundle,
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	options: { season: TwinSeason; year?: number | null; temporal?: TwinTemporal | null; locale?: Locale }
): TwinAssembly {
	const season = options.season;
	const weather = seasonWeather(recipe.climate, season);
	const ambient: TwinAmbientPlacement[] = [];
	const birds: TwinAmbientPlacement[] = [];
	const placementRng = createSeededRng(recipe.seed, `ambient:${season}`);
	const evidencedByGuild = new Map<TwinLegoGuild, Set<TwinCanonicalEntityId>>();
	const evidencedCounts = new Map<TwinLegoGuild, number>();
	for (const guild of TWIN_LEGO_GUILDS) {
		evidencedByGuild.set(guild, new Set());
		evidencedCounts.set(guild, 0);
	}
	for (const item of bundle.entities.items) {
		const guild = ENTITY_LEGO_GUILD[item.canonical_id];
		if (!guild) continue;
		const gate = item.evidence_gate as { passed?: boolean } | undefined;
		if (gate && gate.passed !== true) continue;
		evidencedByGuild.get(guild)?.add(item.canonical_id);
		evidencedCounts.set(guild, (evidencedCounts.get(guild) ?? 0) + 1);
	}
	const guildCoverage: TwinGuildCoverage[] = [];
	let ambientCount = 0;
	const row7Ambient = warrantedRow7AmbientPieces(recipe);
	for (const guild of TWIN_LEGO_GUILDS) {
		const declaredPieces = recipe.ambient[guild] ?? [];
		const pieces =
			guild === 'geology_landform'
				? [
						...declaredPieces,
						...row7Ambient.filter((piece) => !declaredPieces.includes(piece))
					]
				: declaredPieces;
		const declaredEvidenced = recipe.evidenced[guild] ?? [];
		const evidencedIds = [...new Set([...evidencedByGuild.get(guild) ?? [], ...declaredEvidenced])].sort(
			(a, b) => a.localeCompare(b)
		) as TwinCanonicalEntityId[];
		const inBundle = evidencedCounts.get(guild) ?? 0;
		if (guild === 'climate_atmosphere') {
			guildCoverage.push({
				guild,
				label_tr: twinGuildLabel(guild, options.locale ?? 'tr'),
				evidenced_ids: [],
				evidenced_count: 0,
				ambient_pieces: pieces,
				ambient_count: pieces.length
			});
			ambientCount += pieces.length;
			continue;
		}
		let guildAmbient = 0;
		for (const piece of pieces) {
			const declaredCount = AMBIENT_COUNT_BY_PIECE[piece];
			if (declaredCount == null) continue;
			if (declaredCount === 0) {
				// Weather features (sky tint / haze / snow rim) are represented by `weather`.
				continue;
			}
			const zone = pieceZone(piece);
			const activityScale =
				guild === 'fauna_birds_riparian'
					? Math.max(0.35, weather.bird_activity)
					: piece === 'ambient_evaporation'
						? Math.max(0.25, weather.evaporation)
						: 1;
			const count = Math.max(
				1,
				Math.min(declaredCount, Math.round(declaredCount * Math.min(1.25, activityScale)))
			);
			const capRemaining = Math.max(0, TWIN_MAX_AMBIENT_TOTAL - ambient.length - birds.length);
			const target = Math.min(count, capRemaining);
			for (let index = 0; index < target; index += 1) {
				const sampleZone =
					zone === 'water'
						? piece === 'ambient_littoral_pebble' || piece === 'ambient_benthic_patch'
							? 'shallow_water'
							: 'water'
						: zone === 'shore'
							? 'shore'
							: zone === 'land'
								? 'land'
								: 'air';
				const sample =
					sampleZone === 'air'
						? { col: Math.floor(placementRng() * grids.width), row: Math.floor(placementRng() * grids.height), zone: 'air' as const }
						: (sampleCell(grids, placementRng, sampleZone) ??
							sampleCell(grids, placementRng, zone === 'water' ? 'water' : 'land') ??
							{ col: Math.floor(grids.width / 2), row: Math.floor(grids.height / 2), zone: 'land' as const });
				const col = Math.max(0, Math.min(grids.width - 1, sample.col));
				const row = Math.max(0, Math.min(grids.height - 1, sample.row));
				const x = ((col + 0.5) / layout.width - 0.5) * layout.sceneWidth;
				const z = ((row + 0.5) / layout.height - 0.5) * layout.sceneHeight;
				const isBird = guild === 'fauna_birds_riparian';
				const baseAltitude = isBird
					? piece === 'ambient_bird_wade'
						? 1.1 + placementRng() * 1.2
						: 12 + placementRng() * 20
					: 0;
				const y = cellWorldY(bundle, grids, layout, sample, baseAltitude);
				const placement: TwinAmbientPlacement = {
					guild,
					piece,
					evidence_status: 'ambient',
					evidenced: false,
					zone: sample.zone,
					x,
					y,
					z,
					scale: 0.55 + placementRng() * 0.9,
					rotation: placementRng() * Math.PI * 2,
					phase: placementRng() * Math.PI * 2,
					amplitude: isBird ? 1.4 + placementRng() * 2.8 : piece.includes('underwater') || piece.includes('fish') ? 0.25 + placementRng() * 0.6 : 0.05,
					speed: isBird ? 0.28 + placementRng() * 0.35 : 0.18 + placementRng() * 0.24
				};
				if (isBird) {
					if (piece === 'ambient_bird_glide') {
						placement.flap = 0.55 + placementRng() * 0.5;
						birds.push(placement);
						if (birds.length >= TWIN_MAX_BIRDS) continue;
					} else {
						placement.flap = 0.25;
						birds.push(placement);
					}
				} else {
					ambient.push(placement);
				}
				guildAmbient += 1;
			}
		}
		// Guarantee visible ambient context for every non-climate guild even on
		// very small grids: one deterministic placement using the first piece.
		if (guildAmbient === 0 && pieces.length > 0) {
			const piece = pieces.find((entry) => (AMBIENT_COUNT_BY_PIECE[entry] ?? 0) > 0);
			if (piece) {
				const zone = pieceZone(piece);
				const sample =
					sampleCell(grids, placementRng, zone === 'water' ? 'water' : zone === 'shore' ? 'shore' : 'land') ?? {
						col: Math.floor(grids.width / 2),
						row: Math.floor(grids.height / 2),
						zone: 'land' as const
					};
				const isBird = guild === 'fauna_birds_riparian';
				const x = ((sample.col + 0.5) / layout.width - 0.5) * layout.sceneWidth;
				const z = ((sample.row + 0.5) / layout.height - 0.5) * layout.sceneHeight;
				const y = cellWorldY(
					bundle,
					grids,
					layout,
					sample,
					isBird ? 13 : 0
				);
				const placement: TwinAmbientPlacement = {
					guild,
					piece,
					evidence_status: 'ambient',
					evidenced: false,
					zone: isBird ? 'air' : sample.zone,
					x,
					y,
					z,
					scale: 0.8,
					rotation: placementRng() * Math.PI * 2,
					phase: placementRng() * Math.PI * 2,
					amplitude: isBird ? 2 : 0.2,
					speed: 0.25,
					...(isBird ? { flap: 0.5 } : {})
				};
				if (isBird) birds.push(placement);
				else ambient.push(placement);
				guildAmbient += 1;
			}
		}
		guildCoverage.push({
			guild,
			label_tr: twinGuildLabel(guild, options.locale ?? 'tr'),
			evidenced_ids: evidencedIds,
			evidenced_count: inBundle,
			ambient_pieces: pieces,
			ambient_count: guildAmbient
		});
	}
	const totalAmbient = ambient.length + birds.length;
	const temporal = temporalFrame(options.temporal ?? null, options.year ?? null, options.locale ?? 'tr');
	return {
		seed: recipe.seed,
		season,
		recipe,
		guilds: guildCoverage,
		ambient,
		birds,
		weather,
		temporal,
		ambient_count: totalAmbient,
		evidenced_count: bundle.entities.items.length
	};
}

/**
 * Build a minimal deterministic recipe for legacy v1 manifests that predate
 * `lego_recipe` (keeps old catalogues loadable while all new exports carry the
 * backend recipe). Uses only bundle metadata; never invents evidence.
 */
export function buildFallbackRecipe(bundle: TwinBundle): TwinLegoRecipe {
	const archetype = (bundle.archetype ?? 'lake') as TwinArchetype;
	const meta = bundle.meta as Record<string, unknown>;
	const profile = (meta.lake_profile ?? {}) as Record<string, unknown>;
	const setting = (profile.setting ?? {}) as Record<string, boolean>;
	const geo = `${String(profile.geomorphic_setting ?? '')} ${String(profile.ecoregion ?? '')}`.toLowerCase();
	const traits = Object.keys(setting).filter((key) => setting[key] === true).sort();
	const chem = (meta.chemistry_summary ?? {}) as Record<string, unknown>;
	const highSalinity = chem.high_salinity === true;
	const elevationMax = bundle.terrain.elevation_max_m;
	const worldcoverLabels: string[] = Array.isArray(bundle.worldcover.labels)
		? bundle.worldcover.labels
		: [];
	const tint =
		archetype === 'sea'
			? 'maritime'
			: highSalinity || traits.includes('saline') || traits.includes('soda')
				? traits.includes('saline') || traits.includes('soda')
					? 'saline'
					: 'arid'
				: elevationMax >= 2000 || /montane|alpine|high_altitude/.test(geo)
					? 'alpine'
					: archetype === 'wetland'
						? 'humid'
						: archetype === 'river'
							? 'riparian'
							: 'temperate';
	const haze =
		archetype === 'sea' || archetype === 'wetland'
			? 'high'
			: archetype === 'river'
				? 'moderate'
				: tint === 'alpine' || tint === 'arid' || tint === 'saline'
					? 'low'
					: 'moderate';
	const evaporation =
		highSalinity || tint === 'saline' || tint === 'arid'
			? 'high'
			: tint === 'alpine' || tint === 'maritime'
				? 'low'
				: 'moderate';
	const snow_ice_rim =
		elevationMax >= 2400 ||
		worldcoverLabels.includes('snow_ice') ||
		['alpine', 'high_altitude', 'glacial'].some((token) => traits.includes(token));
	const climate: TwinLegoClimate = {
		tint: tint as TwinLegoClimate['tint'],
		haze: (TWIN_LEGO_CLIMATE_LEVELS.includes(haze as never) ? haze : 'moderate') as TwinLegoClimate['haze'],
		evaporation: (TWIN_LEGO_CLIMATE_LEVELS.includes(evaporation as never)
			? evaporation
			: 'moderate') as TwinLegoClimate['evaporation'],
		snow_ice_rim
	};
	const evidenced = {} as Record<TwinLegoGuild, TwinCanonicalEntityId[]>;
	for (const guild of TWIN_LEGO_GUILDS) evidenced[guild] = [];
	const seen = new Set<string>();
	for (const item of bundle.entities.items) {
		const guild = ENTITY_LEGO_GUILD[item.canonical_id];
		if (!guild) continue;
		const gate = item.evidence_gate as { passed?: boolean } | undefined;
		if (gate && gate.passed !== true) continue;
		const key = `${guild}:${item.canonical_id}`;
		if (seen.has(key)) continue;
		seen.add(key);
		evidenced[guild].push(item.canonical_id);
	}
	for (const guild of TWIN_LEGO_GUILDS) evidenced[guild].sort();
	const ambient = {} as Record<TwinLegoGuild, string[]>;
	for (const guild of TWIN_LEGO_GUILDS) {
		ambient[guild] = [...TWIN_LEGO_AMBIENT_PIECES[guild]].filter(
			(piece) => guild !== 'climate_atmosphere' || piece !== 'ambient_snow_ice_rim' || snow_ice_rim
		);
	}
	const seedMaterial = `${bundle.water_body_id}|${archetype}|${traits.join(',')}|${tint}|${bundle.entities.items.length}`;
	const seed =
		hashString32(seedMaterial).toString(16).padStart(8, '0').repeat(8).slice(0, 64);
	return {
		schema: TWIN_LEGO_RECIPE_SCHEMA,
		seed,
		archetype,
		guilds: [...TWIN_LEGO_GUILDS],
		climate,
		traits: traits.slice(0, 24),
		evidenced,
		ambient
	};
}
