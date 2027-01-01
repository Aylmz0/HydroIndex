/**
 * Pure 4-season contract for the Twin diorama (Epic E5).
 *
 * Numeric weather/season parameters mirror Studio delivery
 * `design-system-v5.json -> seasons_v5.profiles` verbatim. This module is
 * DOM/WebGL-free so Node tests and the Three.js shell share one source of truth.
 *
 * Fail-fast boundary: unknown season keys or atlas tokens throw instead of
 * silently falling back to a guessed season.
 */
import { TWIN_SEASONS, type TwinSeason } from './twinAssembler.ts';
import { tIn } from './i18n/dictionary.ts';

export type TwinWeatherParticleKind =
	| 'snowfall'
	| 'rain_streaks'
	| 'evaporation_mist'
	| 'drifting_leaves';

export type TwinBirdMode = 'spring_arrival' | 'summer_glide' | 'migrating_v_flock' | 'wintering_waterfowl_only';

export interface TwinSeasonLightingProfile {
	hemi_sky: string;
	hemi_ground: string;
	hemi_intensity: number;
	sun_hex: string;
	sun_intensity: number;
	sun_pos: readonly [number, number, number];
}

export interface TwinSeasonFoliageProfile {
	hex: string;
	strength: number;
}

export interface TwinSeasonSnowlineProfile {
	enabled: boolean;
	color: string;
	start_above_water_m: number;
	full_above_water_m: number;
	max_mix: number;
}

export interface TwinSeasonIceRimProfile {
	enabled: boolean;
	opacity: number;
	color?: string;
	shallow_depth_max_m?: number;
	shore_width_cells?: number;
}

export interface TwinSeasonParticlesProfile {
	kind: TwinWeatherParticleKind;
	count: number;
	speed_y: number;
	drift_x: number;
	color: string;
	opacity: number;
}

export interface TwinSeasonRipplesProfile {
	enabled: boolean;
	ring_count: number;
}

export interface TwinSeasonBirdsProfile {
	mode: TwinBirdMode;
	flock_count: number;
	birds_per_flock: number;
	wing_span_scene_units?: number;
	silhouette_geometry?: string;
}

export interface TwinSeasonProfile {
	label_tr: string;
	label_en: string;
	cue_tr: string;
	cue_en: string;
	lighting: TwinSeasonLightingProfile;
	foliage_blend: TwinSeasonFoliageProfile;
	snowline_m?: number | null;
	snowline?: TwinSeasonSnowlineProfile;
	ice_rim: TwinSeasonIceRimProfile;
	particles: TwinSeasonParticlesProfile;
	surface_ripples?: TwinSeasonRipplesProfile;
	water_specular_hex?: string;
	birds: TwinSeasonBirdsProfile;
	reduced_motion_fallback: string;
}

export const TWIN_ATLAS_SEASON_MAP: Record<TwinSeason, string> = {
	spring: 'ilkbahar',
	summer: 'yaz',
	autumn: 'sonbahar',
	winter: 'kis'
};

export const TWIN_ATLAS_SEASON_TOKENS = ['ilkbahar', 'yaz', 'sonbahar', 'kis'] as const;
export type TwinAtlasSeasonToken = (typeof TWIN_ATLAS_SEASON_TOKENS)[number];

export const TWIN_SEASON_HONESTY_BADGE_TR = tIn('tr', 'season.honestyBadge');
export const TWIN_SEASON_HONESTY_BADGE_EN = tIn('en', 'season.honestyBadge');

export const TWIN_SEASON_MAX_PARTICLES = 560;
export const TWIN_SEASON_MAX_RIPPLES = 6;
export const TWIN_SEASON_MAX_FLOCK_BIRDS = 14;

/** Exact numeric contract from Studio `design-system-v5.json -> seasons_v5`. */
export const TWIN_SEASON_PROFILES: Record<TwinSeason, TwinSeasonProfile> = {
	spring: {
		label_tr: tIn('tr', 'seasons.ilkbahar'),
		label_en: tIn('en', 'seasons.ilkbahar'),
		cue_tr: tIn('tr', 'season.cue.spring'),
		cue_en: tIn('en', 'season.cue.spring'),
		lighting: {
			hemi_sky: '#E2F7F6',
			hemi_ground: '#1E3A3C',
			hemi_intensity: 1.05,
			sun_hex: '#F4FCFA',
			sun_intensity: 2.1,
			sun_pos: [-62, 104, 48]
		},
		foliage_blend: { hex: '#5EA871', strength: 0.28 },
		snowline_m: null,
		ice_rim: { enabled: false, opacity: 0.0 },
		particles: {
			kind: 'rain_streaks',
			count: 420,
			speed_y: -18.0,
			drift_x: -5.2,
			color: '#CFEFF5',
			opacity: 0.42
		},
		surface_ripples: { enabled: true, ring_count: 6 },
		birds: { mode: 'spring_arrival', flock_count: 1, birds_per_flock: 5 },
		reduced_motion_fallback: 'Static slanted mist tint and faint concentric ripple rings.'
	},
	summer: {
		label_tr: tIn('tr', 'seasons.yaz'),
		label_en: tIn('en', 'seasons.yaz'),
		cue_tr: tIn('tr', 'season.cue.summer'),
		cue_en: tIn('en', 'season.cue.summer'),
		lighting: {
			hemi_sky: '#F2FCFD',
			hemi_ground: '#1B4248',
			hemi_intensity: 1.15,
			sun_hex: '#FFF5DB',
			sun_intensity: 2.75,
			sun_pos: [-46, 128, 38]
		},
		foliage_blend: { hex: '#3B8D4E', strength: 0.22 },
		snowline_m: null,
		ice_rim: { enabled: false, opacity: 0.0 },
		particles: {
			kind: 'evaporation_mist',
			count: 90,
			speed_y: 1.6,
			drift_x: 0.4,
			color: '#E2FAFC',
			opacity: 0.34
		},
		water_specular_hex: '#E0FFFF',
		birds: { mode: 'summer_glide', flock_count: 1, birds_per_flock: 4 },
		reduced_motion_fallback: 'Static turquoise specular highlight and faint surface haze.'
	},
	autumn: {
		label_tr: tIn('tr', 'seasons.sonbahar'),
		label_en: tIn('en', 'seasons.sonbahar'),
		cue_tr: tIn('tr', 'season.cue.autumn'),
		cue_en: tIn('en', 'season.cue.autumn'),
		lighting: {
			hemi_sky: '#F9E2BD',
			hemi_ground: '#3A2C1D',
			hemi_intensity: 0.95,
			sun_hex: '#FFD294',
			sun_intensity: 2.35,
			sun_pos: [-82, 72, 62]
		},
		foliage_blend: { hex: '#CE7E30', strength: 0.58 },
		snowline_m: null,
		ice_rim: { enabled: false, opacity: 0.0 },
		particles: {
			kind: 'drifting_leaves',
			count: 110,
			speed_y: -1.8,
			drift_x: 2.6,
			color: '#E59638',
			opacity: 0.72
		},
		birds: {
			mode: 'migrating_v_flock',
			flock_count: 2,
			birds_per_flock: 7,
			silhouette_geometry: 'Tapered 6-triangle wing mesh (never 1px LineSegments sticks)',
			wing_span_scene_units: 2.6
		},
		reduced_motion_fallback: 'Static ochre/amber foliage shift with suspended V-flock silhouettes.'
	},
	winter: {
		label_tr: tIn('tr', 'seasons.kis'),
		label_en: tIn('en', 'seasons.kis'),
		cue_tr: tIn('tr', 'season.cue.winter'),
		cue_en: tIn('en', 'season.cue.winter'),
		lighting: {
			hemi_sky: '#DCECF8',
			hemi_ground: '#142638',
			hemi_intensity: 0.92,
			sun_hex: '#EBF5FF',
			sun_intensity: 2.0,
			sun_pos: [-70, 86, 68]
		},
		foliage_blend: { hex: '#C8DDE9', strength: 0.62 },
		snowline: {
			enabled: true,
			color: '#EDF5FA',
			start_above_water_m: 60,
			full_above_water_m: 260,
			max_mix: 0.92
		},
		ice_rim: {
			enabled: true,
			color: '#DFF2FC',
			shallow_depth_max_m: 6,
			shore_width_cells: 2,
			opacity: 0.78
		},
		particles: {
			kind: 'snowfall',
			count: 560,
			speed_y: -4.6,
			drift_x: 1.1,
			color: '#F4F9FD',
			opacity: 0.88
		},
		birds: { mode: 'wintering_waterfowl_only', flock_count: 0, birds_per_flock: 0 },
		reduced_motion_fallback: 'Static white snowline ridges, frozen shallow-shore ice rim, and sparse static snowflakes.'
	}
};

function isTwinSeason(value: string): value is TwinSeason {
	return (TWIN_SEASONS as readonly string[]).includes(value);
}

/** Resolve a season profile or fail loudly on unknown input. */
export function resolveSeasonProfile(season: string): TwinSeasonProfile {
	if (!isTwinSeason(season)) {
		throw new RangeError(`unknown twin season profile: ${String(season)}`);
	}
	return TWIN_SEASON_PROFILES[season];
}

/** Map a canonical season key to its entity-atlas-v4 token. */
export function atlasSeasonToken(season: string): TwinAtlasSeasonToken {
	if (!isTwinSeason(season)) {
		throw new RangeError(`unknown twin season: ${String(season)}`);
	}
	return TWIN_ATLAS_SEASON_MAP[season] as TwinAtlasSeasonToken;
}

/** Reverse atlas token lookup (fail-closed for unknown metadata tokens). */
export function twinSeasonFromAtlasToken(token: string): TwinSeason {
	const found = (Object.entries(TWIN_ATLAS_SEASON_MAP) as Array<[TwinSeason, string]>).find(
		([, value]) => value === token
	);
	if (!found) throw new RangeError(`unknown atlas season token: ${String(token)}`);
	return found[0];
}

/**
 * Entity visibility follows `entity-atlas-v4.json -> entities[].seasons`.
 * Missing/legacy metadata stays visible; an explicit empty list hides.
 */
export function entityVisibleInSeason(
	entity: { seasons?: readonly string[] | null } | null | undefined,
	season: string
): boolean {
	const token = atlasSeasonToken(season);
	if (!entity || entity.seasons == null) return true;
	if (!Array.isArray(entity.seasons)) return true;
	return entity.seasons.includes(token);
}

export interface TwinSeasonAmbientPalette {
	flora: string;
	flora2: string;
	stone: string;
	stone2: string;
	benthic: string;
	bird: string;
	evap: string;
}

function parseHex(hex: string): [number, number, number] {
	const clean = hex.trim().replace('#', '');
	if (!/^[0-9a-fA-F]{6}$/.test(clean)) throw new Error(`invalid hex colour: ${hex}`);
	return [
		parseInt(clean.slice(0, 2), 16),
		parseInt(clean.slice(2, 4), 16),
		parseInt(clean.slice(4, 6), 16)
	];
}

function mixHex(a: string, b: string, weightB: number): string {
	const [ar, ag, ab] = parseHex(a);
	const [br, bg, bb] = parseHex(b);
	const w = Math.max(0, Math.min(1, weightB));
	const channel = (x: number, y: number): string =>
		Math.round(x + (y - x) * w)
			.toString(16)
			.padStart(2, '0');
	return `#${channel(ar, br)}${channel(ag, bg)}${channel(ab, bb)}`.toUpperCase();
}

/** Derive the ambient prop palette from profile tokens (no hard-coded per-season table). */
export function seasonAmbientPalette(profile: TwinSeasonProfile): TwinSeasonAmbientPalette {
	const foliage = profile.foliage_blend.hex;
	return {
		flora: foliage,
		flora2: mixHex(foliage, '#F4F7E8', 0.28),
		stone: mixHex('#7D8C90', profile.lighting.hemi_sky, 0.35),
		stone2: mixHex('#5F6D72', profile.lighting.hemi_ground, 0.35),
		benthic: mixHex('#2F8D88', profile.lighting.hemi_sky, 0.3),
		bird: profile.birds.mode === 'wintering_waterfowl_only' ? '#E8F0F3' : '#FFF3D4',
		evap:
			profile.particles.kind === 'evaporation_mist'
				? profile.particles.color
				: profile.particles.color
	};
}

/** Localized honesty badge (TR default, EN when requested). */
export function seasonHonestyBadge(locale: 'tr' | 'en'): string {
	return tIn(locale, 'season.honestyBadge');
}
