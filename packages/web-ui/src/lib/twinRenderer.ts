/**
 * Pure geometry, terracing, placement, color, scenario and fallback math for
 * the `/ikiz/[id]` orthographic-oblique terraced-contour diorama.
 *
 * Every function here is deterministic and DOM/WebGL-free so Node tests can
 * lock the metric mapping and the Svelte shell only owns GPU/DOM lifecycle.
 * Palette strata and colours come from `terrain-palettes-v1.json`;
 * elevations, depths, masks and entity coordinates come from the real
 * LakeTwinBundle v1 grid.
 */

import { hasTwinBathymetry } from './twinSchema.ts';
import { formatInteger } from './i18n/format.ts';
import { formatMessage, tIn, type DictionaryKey, type Locale } from './i18n/dictionary.ts';
import type {
	DecodedTwinGrids,
	TwinBundle,
	TwinCanonicalEntityId,
	TwinEntityItem,
	TwinPaletteColor,
	TwinPalettePreset,
	TwinTerrainPalettes,
	TwinWorkshopEntity,
	TwinWorkshopManifest
} from './twinSchema.ts';

export const TWIN_WORLD_SPAN = 100;
export const TWIN_CAMERA_PITCH_DEG = 40;
export const TWIN_CAMERA_YAW_DEG = 35;
export const TWIN_CAMERA_DISTANCE = 320;
export const TWIN_MIN_PITCH_DEG = 35;
export const TWIN_MAX_PITCH_DEG = 45;
export const TWIN_MIN_YAW_DEG = 15;
export const TWIN_MAX_YAW_DEG = 55;
export const TWIN_MIN_ZOOM = 0.62;
export const TWIN_MAX_ZOOM = 3.8;
export const TWIN_MAX_DPR = 2;
export const TWIN_CLEAR_COLOR = 0x000000;
export const TWIN_CLEAR_ALPHA = 0;
export const TWIN_FOG_MIN_NEAR_OFFSET = 110;
export const TWIN_FOG_MAX_NEAR_OFFSET = 150;
export const TWIN_FOG_MIN_FAR_OFFSET = 360;
export const TWIN_FOG_MAX_FAR_OFFSET = 520;
export const TWIN_TERRACE_BLEND = 0.22;
export const TWIN_ENTITY_SYMBOL_FRACTION = 0.045;
export const TWIN_FLAT_ENTITY_LIFT = 0.08;
export const TWIN_FLAT_ENTITY_IDS = [
	'geo_hydromagnesite_shelf',
	'geo_salt_crust',
	'aqua_pelagic_shimmer'
] as const;
export type TwinEntityOrientation = 'billboard' | 'flat';
const TWIN_FLAT_ENTITY_ID_SET = new Set<string>(TWIN_FLAT_ENTITY_IDS);

/** Workshop archetype_tags/archetypes gate; legacy manifests without tags allow all. */
export function entityApplicableToArchetype(
	workshopEntity: TwinWorkshopEntity,
	archetype: string | undefined
): boolean {
	const tags = workshopEntity.archetype_tags ?? workshopEntity.archetypes;
	if (!Array.isArray(tags) || tags.length === 0) return true;
	return (tags as string[]).includes(archetype ?? 'lake');
}

/** True when the Workshop v3 evidence_policy (or legacy flag) requires a citation. */
export function entityRequiresEvidence(workshopEntity: TwinWorkshopEntity): boolean {
	return workshopEntity.evidence_policy === 'evidence_gated' || workshopEntity.evidence_required === true;
}
export const TWIN_CONTOUR_LAND_ALPHA = 0.78;
export const TWIN_CONTOUR_WATER_ALPHA = 0.88;
export const TWIN_MAX_CONTOUR_LEVELS = 64;
export const TWIN_MAX_CONTOUR_SEGMENTS = 60000;
const TERRAIN_STRATUM_KEYS: Record<string, DictionaryKey> = {
	littoral_shore: 'terrainStrata.littoral_shore',
	riparian_wetland: 'terrainStrata.riparian_wetland',
	anatolian_steppe: 'terrainStrata.anatolian_steppe',
	conifer_montane: 'terrainStrata.conifer_montane',
	karst_limestone_belt: 'terrainStrata.karst_limestone_belt',
	volcanic_basalt_tuff: 'terrainStrata.volcanic_basalt_tuff',
	alpine_ridge: 'terrainStrata.alpine_ridge',
	summit_snow: 'terrainStrata.summit_snow'
};

/** Locale-aware elevation/legend label for a terrain stratum id. */
export function elevationStratumLabel(
	stratum: { id: string; label_tr?: string | null },
	locale: Locale = 'tr'
): string {
	const key = TERRAIN_STRATUM_KEYS[stratum.id];
	if (key) return tIn(locale, key);
	return locale === 'tr' ? (stratum.label_tr ?? stratum.id) : stratum.id;
}

export const TWIN_HONESTY_NOTE = tIn('tr', 'honesty.sceneNote');

export function twinHonestyNote(locale: Locale = 'tr'): string {
	return tIn(locale, 'honesty.sceneNote');
}

export type Rgb = [number, number, number];

export interface TwinLayout {
	width: number;
	height: number;
	widthM: number;
	heightM: number;
	spanM: number;
	metersToScene: number;
	verticalExaggeration: number;
	verticalScale: number;
	sceneWidth: number;
	sceneHeight: number;
	cellWidthScene: number;
	cellHeightScene: number;
	baseY: number;
	reliefAboveWaterM: number;
	maxDepthM: number;
}

export interface TwinBufferSet {
	positions: Float32Array;
	colors: Float32Array;
	indices: Uint32Array;
}

export interface TwinSceneBuffers {
	terrain: TwinBufferSet;
	contours: { positions: Float32Array; colors: Float32Array };
	cutaway: TwinBufferSet;
	water: { positions: Float32Array; indices: Uint32Array };
	slice: TwinBufferSet | null;
	waterMeshY: number;
}

export interface TwinWaterOptics {
	presetKey: string;
	presetLabel: string;
	preset: TwinPalettePreset['water_optical_presets'][string];
	opacity: number;
	clarityLabel: string;
	chemistryNote: string;
	highSalinity: boolean;
	phMin: number | null;
	phMax: number | null;
	salinityMaxPpt: number | null;
	phCount: number | null;
}

export interface TwinScenarioMetrics {
	deltaM: number;
	baselineAreaKm2: number;
	baselineVolumeKm3: number;
	areaKm2: number;
	volumeKm3: number;
	areaLossKm2: number;
	volumeLossKm3: number;
	volumeFractionLost: number;
	atMaxDrawdown: boolean;
}

export interface TwinEntityPlacement {
	itemIndex: number;
	item: TwinEntityItem;
	workshop: TwinWorkshopEntity;
	position: [number, number, number];
	height: number;
	anchorWorld: [number, number, number];
	orientation: TwinEntityOrientation;
}

export interface TwinEntityBuffers {
	groups: Array<{
		canonicalId: TwinCanonicalEntityId;
		guild: string;
		blendMode: 'alpha_test' | 'alpha_blend';
		workshop: TwinWorkshopEntity;
		placements: TwinEntityPlacement[];
		matrices: Float32Array;
		itemIndices: number[];
	}>;
	total: number;
}

export interface TwinFallbackCell {
	points: Array<[number, number]>;
	color: string;
	depth: number;
	kind: 'terrain' | 'water';
	contour: number;
}

export interface TwinFallbackEntity {
	canonicalId: string;
	guild: string;
	x: number;
	y: number;
	color: string;
	label: string;
}

export interface TwinFallbackDiagram {
	cells: TwinFallbackCell[];
	entities: TwinFallbackEntity[];
	legend: Array<{ label: string; color: string }>;
	width: number;
	height: number;
}

export function clamp(value: number, min: number, max: number): number {
	return Math.min(max, Math.max(min, value));
}

export interface TwinFogRange {
	near: number;
	far: number;
	density: number;
}

/**
 * Pure camera-relative fog range for the orthographic diorama.
 *
 * The lake bowl, terraced cutaway and pan/zoom bounds all live within the
 * camera frustum in front of the near plane; fog must start strictly beyond
 * that volume so it can never wash the scene into a milky slab. Density is
 * clamped to [0, 1] (non-finite input fails safe to 0); near/far keep the
 * issue #132 lower bounds `near >= cameraDistance + 90` and
 * `far >= cameraDistance + 340`.
 */
export function twinFogRange(cameraDistance: number, fogDensity: number): TwinFogRange {
	if (!Number.isFinite(cameraDistance) || cameraDistance <= 0) {
		throw new Error('twin fog: camera distance must be finite and > 0');
	}
	const density = Number.isFinite(fogDensity) ? clamp(fogDensity, 0, 1) : 0;
	const near =
		cameraDistance +
		TWIN_FOG_MIN_NEAR_OFFSET +
		density * (TWIN_FOG_MAX_NEAR_OFFSET - TWIN_FOG_MIN_NEAR_OFFSET);
	const far =
		cameraDistance +
		TWIN_FOG_MIN_FAR_OFFSET +
		density * (TWIN_FOG_MAX_FAR_OFFSET - TWIN_FOG_MIN_FAR_OFFSET);
	return { near, far, density };
}

export function roundTo(value: number, step: number): number {
	return Math.round(value / step) * step;
}

export function parseHexColor(hex: string): Rgb {
	const clean = hex.trim().replace('#', '');
	if (!/^[0-9a-fA-F]{3}$|^[0-9a-fA-F]{6}$/.test(clean)) {
		throw new Error(`invalid hex colour: ${hex}`);
	}
	const expanded =
		clean.length === 3
			? clean
					.split('')
					.map((c) => c + c)
					.join('')
			: clean;
	return [
		parseInt(expanded.slice(0, 2), 16),
		parseInt(expanded.slice(2, 4), 16),
		parseInt(expanded.slice(4, 6), 16)
	];
}

export function colorToRgb(color: TwinPaletteColor): Rgb {
	if (Array.isArray(color.rgb) && color.rgb.length >= 3) {
		return [clamp(color.rgb[0], 0, 255), clamp(color.rgb[1], 0, 255), clamp(color.rgb[2], 0, 255)];
	}
	return parseHexColor(color.hex);
}

export function mixRgb(a: Rgb, b: Rgb, weightB: number): Rgb {
	const w = clamp(weightB, 0, 1);
	return [a[0] * (1 - w) + b[0] * w, a[1] * (1 - w) + b[1] * w, a[2] * (1 - w) + b[2] * w];
}

export function rgbToLinear(rgb: Rgb): Rgb {
	return [
		Math.pow(clamp(rgb[0] / 255, 0, 1), 2.2),
		Math.pow(clamp(rgb[1] / 255, 0, 1), 2.2),
		Math.pow(clamp(rgb[2] / 255, 0, 1), 2.2)
	];
}

export function rgbToHex(rgb: Rgb): string {
	const channel = (v: number): string =>
		Math.round(clamp(v, 0, 255))
			.toString(16)
			.padStart(2, '0');
	return `#${channel(rgb[0])}${channel(rgb[1])}${channel(rgb[2])}`;
}

export function defaultPresetName(palettes: TwinTerrainPalettes): string {
	return palettes.presets[palettes.default_preset] ? palettes.default_preset : 'nocturne_monolith';
}

export function resolvePalettePreset(palettes: TwinTerrainPalettes, name: string): TwinPalettePreset {
	return palettes.presets[name] ?? palettes.presets[palettes.default_preset] ?? palettes.presets.nocturne_monolith;
}

/**
 * Compute the metric local layout shared by the GPU mesh and fallback view.
 *
 * Horizontal span is normalized to 100 scene units; vertical exaggeration is
 * adaptive to the real DEM relief and always declared on screen.
 */
export function computeTwinLayout(bundle: TwinBundle, grids: DecodedTwinGrids): TwinLayout {
	const widthM = grids.width * bundle.dx_m;
	const heightM = grids.height * bundle.dy_m;
	if (!(widthM > 0) || !(heightM > 0)) {
		throw new Error('twin layout: non-positive grid span');
	}
	const spanM = Math.max(widthM, heightM);
	const metersToScene = TWIN_WORLD_SPAN / spanM;
	const rawExag = (TWIN_WORLD_SPAN * 0.16) / Math.max(1e-6, grids.reliefAboveWaterM * metersToScene);
	const verticalExaggeration = roundTo(clamp(rawExag, 2.5, 9), 0.1);
	const verticalScale = verticalExaggeration * metersToScene;
	const sceneWidth = widthM * metersToScene;
	const sceneHeight = heightM * metersToScene;
	const maxDepthM = hasTwinBathymetry(bundle) ? (bundle.bathymetry.max_depth_m ?? 0) : 0;
	const baseY = -Math.max(maxDepthM * verticalScale, 1) - TWIN_WORLD_SPAN * 0.08;
	return {
		width: grids.width,
		height: grids.height,
		widthM,
		heightM,
		spanM,
		metersToScene,
		verticalExaggeration,
		verticalScale,
		sceneWidth,
		sceneHeight,
		cellWidthScene: sceneWidth / grids.width,
		cellHeightScene: sceneHeight / grids.height,
		baseY,
		reliefAboveWaterM: grids.reliefAboveWaterM,
		maxDepthM
	};
}

/** World x for a continuous grid column coordinate (0..width). */
export function worldX(layout: TwinLayout, gridX: number): number {
	return (gridX / layout.width - 0.5) * layout.sceneWidth;
}

/** World z for a continuous grid row coordinate (0..height, north to south). */
export function worldZ(layout: TwinLayout, gridY: number): number {
	return (gridY / layout.height - 0.5) * layout.sceneHeight;
}

export function vertexX(layout: TwinLayout, col: number): number {
	return worldX(layout, col + 0.5);
}

export function vertexZ(layout: TwinLayout, row: number): number {
	return worldZ(layout, row + 0.5);
}

/**
 * Smooth terraced height in metres: each contour interval keeps a broad
 * plateau and a continuous eased transition near the next step boundary, so
 * the terrain mesh has no vertical stair spikes while staying <= above-water
 * elevation. `blend` controls the transition width (22 % by default).
 */
export function terraceHeightM(
	aboveWaterM: number,
	intervalM: number,
	blend: number = TWIN_TERRACE_BLEND
): number {
	if (!(intervalM > 0)) throw new Error('terrace interval must be > 0');
	if (!Number.isFinite(aboveWaterM)) throw new Error('terrace elevation must be finite');
	if (aboveWaterM <= 0) return 0;
	const floor = Math.floor(aboveWaterM / intervalM);
	const fraction = aboveWaterM / intervalM - floor;
	const transition = clamp(blend, 0.05, 0.9);
	const plateau = 1 - transition;
	if (fraction <= plateau) return floor * intervalM;
	const local = (fraction - plateau) / transition;
	const eased = local * Math.sqrt(local);
	return (floor + eased) * intervalM;
}

/** Declared clean metric bathymetry contour interval for a lake. */
export function bathymetryIntervalM(maxDepthM: number): number {
	if (!Number.isFinite(maxDepthM) || maxDepthM < 0) {
		throw new Error('bathymetry interval: max depth must be finite and >= 0');
	}
	if (maxDepthM >= 200) return 50;
	if (maxDepthM >= 80) return 20;
	return 10;
}

export interface MarchingSquaresMapping {
	x: (col: number) => number;
	z: (row: number) => number;
	y: (col: number, row: number) => number;
	skipCell?: (col: number, row: number) => boolean;
}

/**
 * Pure deterministic Marching Squares with linear edge interpolation.
 *
 * Args:
 *   field: Row-major scalar grid (width * height finite numbers).
 *   width, height: Positive grid dimensions (both >= 2).
 *   level: Contour level (finite).
 *   mapping: World-space vertex accessors plus optional per-cell domain skip.
 *
 * Returns:
 *   Flat segment array `[ax, ay, az, bx, by, bz, ...]` in deterministic cell order.
 *
 * Raises:
 *   Error: On invalid grid/level, non-finite samples or segment-cap overflow.
 */
export function marchingSquaresSegments(
	field: ArrayLike<number>,
	width: number,
	height: number,
	level: number,
	mapping: MarchingSquaresMapping
): number[] {
	if (!Number.isInteger(width) || !Number.isInteger(height) || width < 2 || height < 2) {
		throw new Error('marching squares: grid must be at least 2x2 integers');
	}
	if (field.length !== width * height) {
		throw new Error('marching squares: field length must equal width*height');
	}
	if (!Number.isFinite(level)) throw new Error('marching squares: level must be finite');
	const out: number[] = [];
	for (let row = 0; row < height - 1; row += 1) {
		for (let col = 0; col < width - 1; col += 1) {
			if (mapping.skipCell?.(col, row)) continue;
			const i0 = row * width + col;
			const i1 = i0 + 1;
			const i2 = i0 + width + 1;
			const i3 = i0 + width;
			const f0 = field[i0];
			const f1 = field[i1];
			const f2 = field[i2];
			const f3 = field[i3];
			if (
				!Number.isFinite(f0) ||
				!Number.isFinite(f1) ||
				!Number.isFinite(f2) ||
				!Number.isFinite(f3)
			) {
				throw new Error(`marching squares: non-finite sample at cell (${col},${row})`);
			}
			const code =
				(f0 >= level ? 1 : 0) |
				(f1 >= level ? 2 : 0) |
				(f2 >= level ? 4 : 0) |
				(f3 >= level ? 8 : 0);
			if (code === 0 || code === 15) continue;
			const centerHigh = (f0 + f1 + f2 + f3) * 0.25 >= level;
			let pairs: number[];
			switch (code) {
				case 1:
					pairs = [3, 0];
					break;
				case 2:
					pairs = [0, 1];
					break;
				case 3:
					pairs = [3, 1];
					break;
				case 4:
					pairs = [1, 2];
					break;
				case 5:
					pairs = centerHigh ? [0, 1, 2, 3] : [3, 0, 1, 2];
					break;
				case 6:
					pairs = [0, 2];
					break;
				case 7:
					pairs = [2, 3];
					break;
				case 8:
					pairs = [2, 3];
					break;
				case 9:
					pairs = [0, 2];
					break;
				case 10:
					pairs = centerHigh ? [3, 0, 1, 2] : [0, 1, 2, 3];
					break;
				case 11:
					pairs = [1, 2];
					break;
				case 12:
					pairs = [1, 3];
					break;
				case 13:
					pairs = [0, 1];
					break;
				case 14:
					pairs = [3, 0];
					break;
				default:
					continue;
			}
			const corners: Array<[number, number, number, number]> = [
				[col, row, col + 1, row],
				[col + 1, row, col + 1, row + 1],
				[col + 1, row + 1, col, row + 1],
				[col, row + 1, col, row]
			];
			const points: Array<[number, number, number] | undefined> = [];
			const crossing = (edge: number): [number, number, number] => {
				const cached = points[edge];
				if (cached) return cached;
				const [cA, rA, cB, rB] = corners[edge];
				const ia = rA * width + cA;
				const ib = rB * width + cB;
				const fa = field[ia];
				const fb = field[ib];
				const denom = fb - fa;
				const t = denom === 0 ? 0.5 : (level - fa) / denom;
				const x = mapping.x(cA) + (mapping.x(cB) - mapping.x(cA)) * t;
				const z = mapping.z(rA) + (mapping.z(rB) - mapping.z(rA)) * t;
				const y = mapping.y(cA, rA) + (mapping.y(cB, rB) - mapping.y(cA, rA)) * t;
				if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) {
					throw new Error(`marching squares: non-finite intersection at cell (${col},${row})`);
				}
				const point: [number, number, number] = [x, y, z];
				points[edge] = point;
				return point;
			};
			for (let p = 0; p < pairs.length; p += 2) {
				if (out.length / 6 >= TWIN_MAX_CONTOUR_SEGMENTS) {
					throw new Error('marching squares: segment cap exceeded');
				}
				const a = crossing(pairs[p]);
				const b = crossing(pairs[p + 1]);
				out.push(a[0], a[1], a[2], b[0], b[1], b[2]);
			}
		}
	}
	return out;
}

export function terraceStepIndex(aboveWaterM: number, intervalM: number): number {
	if (!(intervalM > 0)) throw new Error('terrace interval must be > 0');
	return Math.max(0, Math.floor(aboveWaterM / intervalM));
}

export function elevationStratumIndex(aboveWaterM: number, preset: TwinPalettePreset): number {
	const strata = preset.elevation_strata;
	for (let i = 0; i < strata.length; i += 1) {
		const [lo, hi] = strata[i].elevation_m_above_water;
		if (aboveWaterM >= lo && aboveWaterM < hi) return i;
	}
	return aboveWaterM < strata[0].elevation_m_above_water[0] ? 0 : strata.length - 1;
}

export function bathymetryStratumIndex(depthM: number, preset: TwinPalettePreset): number {
	const strata = preset.bathymetry_strata;
	for (let i = 0; i < strata.length; i += 1) {
		const [lo, hi] = strata[i].depth_m_below_water;
		if (depthM >= lo && depthM < hi) return i;
	}
	return depthM < strata[0].depth_m_below_water[0] ? 0 : strata.length - 1;
}

export function terrainCellRgb(
	aboveWaterM: number,
	worldcoverClass: number,
	preset: TwinPalettePreset
): Rgb {
	const stratum = preset.elevation_strata[elevationStratumIndex(aboveWaterM, preset)];
	const base = colorToRgb(stratum.color);
	const tint = preset.worldcover_class_tints[String(worldcoverClass)];
	if (!tint) return base;
	// WorldCover shifts biome tone while the elevation stratum keeps the
	// metric terrace band readable (no baked noise).
	return mixRgb(base, colorToRgb(tint.color), 0.32);
}

export function bathymetryCellRgb(depthM: number, preset: TwinPalettePreset): Rgb {
	const stratum = preset.bathymetry_strata[bathymetryStratumIndex(depthM, preset)];
	return colorToRgb(stratum.color);
}

/** Select water optics from real HydroIndex chemistry/setting fields only. */
export function selectWaterOptics(bundle: TwinBundle, preset: TwinPalettePreset, locale: Locale = 'tr'): TwinWaterOptics {
	const chem = bundle.meta.chemistry_summary ?? {};
	const profile = bundle.meta.lake_profile ?? {};
	const setting = `${profile.geomorphic_setting ?? ''} ${profile.ecoregion ?? ''}`.toLowerCase();
	const archetype = bundle.archetype ?? 'lake';
	const highSalinity = chem.high_salinity === true;
	const phMax = typeof chem.ph_max === 'number' ? chem.ph_max : null;
	const phMin = typeof chem.ph_min === 'number' ? chem.ph_min : null;
	const salinityMax = typeof chem.salinity_quote_ppt_max === 'number' ? chem.salinity_quote_ppt_max : null;
	const phCount = typeof chem.ph_count === 'number' ? chem.ph_count : null;
	let presetKey = 'mesotrophic_freshwater';
	if (archetype === 'sea') presetKey = 'mesotrophic_freshwater';
	else if (highSalinity && (phMax ?? 0) >= 9.5 && /soda|volcan/.test(setting)) presetKey = 'soda_lake';
	else if (highSalinity) presetKey = 'saline_pan';
	else if (/karst|oligotroph/.test(setting)) presetKey = 'oligotrophic_karst';
	else if (archetype === 'wetland' || /wetland/.test(setting)) presetKey = 'wetland';
	const optics =
		preset.water_optical_presets[presetKey] ??
		preset.water_optical_presets.mesotrophic_freshwater ??
		Object.values(preset.water_optical_presets)[0];
	if (!optics) throw new Error('palette preset has no water optics');
	const [lowOpacity, highOpacity] = optics.opacity_range;
	// Clarity proxy uses only available bundle bounds: alkaline soda/salty
	// columns are more scattering; karst-oligotrophic less so. Secchi and
	// chlorophyll are absent here and are honestly reported as missing.
	const clarity =
		presetKey === 'oligotrophic_karst'
			? 0.88
			: presetKey === 'soda_lake'
				? 0.42
				: presetKey === 'saline_pan'
					? 0.34
					: highSalinity
						? 0.5
						: 0.65;
	const opacity = lowOpacity + (highOpacity - lowOpacity) * clarity;
	const phText = phMin != null && phMax != null ? `pH ${phMin}–${phMax}` : tIn(locale, 'twinOptics.phMissing');
	const salText =
		salinityMax != null
			? formatMessage('evidence.waterSalinity', locale, { value: salinityMax })
			: tIn(locale, 'twinOptics.salMissing');
	const phCountText = phCount != null ? formatMessage('twinOptics.phCount', locale, { count: formatInteger(phCount, locale) }) : '';
	return {
		presetKey,
		presetLabel: presetKey,
		preset: optics,
		opacity: roundTo(clamp(opacity, lowOpacity, highOpacity), 0.01),
		clarityLabel:
			archetype === 'sea'
				? tIn(locale, 'twinOptics.claritySea')
				: presetKey === 'oligotrophic_karst'
					? tIn(locale, 'twinOptics.clarityKarst')
					: presetKey === 'soda_lake'
						? tIn(locale, 'twinOptics.claritySoda')
						: presetKey === 'saline_pan'
							? tIn(locale, 'twinOptics.claritySaline')
							: presetKey === 'wetland'
								? tIn(locale, 'twinOptics.clarityWetland')
								: tIn(locale, 'twinOptics.clarityFresh'),
		chemistryNote: formatMessage('twinOptics.chemNote', locale, {
			ph: phText,
			count: phCountText,
			sal: salText
		}),
		highSalinity,
		phMin,
		phMax,
		salinityMaxPpt: salinityMax,
		phCount
	};
}

function colorFromPalette(preset: TwinPalettePreset, key: string, fallback: Rgb): Rgb {
	const color = preset.contour_inks[key];
	return color ? colorToRgb(color) : fallback;
}

function writeColor(target: Float32Array | number[], offset: number, rgb: Rgb, alpha = 1): void {
	const linear = rgbToLinear(rgb);
	target[offset] = linear[0];
	target[offset + 1] = linear[1];
	target[offset + 2] = linear[2];
	target[offset + 3] = alpha;
}

export interface TwinWeatherRenderTint {
	snowRimIntensity: number;
	snowColor?: Rgb;
	tint?: Rgb;
	tintStrength?: number;
}

/** Build the continuous metric terrain + bathymetry mesh. */
export function buildTerrainBuffers(
	bundle: TwinBundle,
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	preset: TwinPalettePreset,
	weather?: TwinWeatherRenderTint
): TwinBufferSet {
	const { width, height } = grids;
	const count = width * height;
	const positions = new Float32Array(count * 3);
	const colors = new Float32Array(count * 4);
	const interval = bundle.contour_interval_m;
	for (let row = 0; row < height; row += 1) {
		for (let col = 0; col < width; col += 1) {
			const idx = row * width + col;
			const x = vertexX(layout, col);
			const z = vertexZ(layout, row);
			let y: number;
			let rgb: Rgb;
			if (grids.shoreMask[idx] > 0) {
				if (hasTwinBathymetry(bundle)) {
					const depth = grids.depthsM[idx];
					y = -depth * layout.verticalScale;
					rgb = bathymetryCellRgb(depth, preset);
				} else {
					// No bathymetry: honest flat water surface over the DEM, no invented basin.
					y = 0;
					rgb = terrainCellRgb(0, grids.worldcover[idx], preset);
				}
			} else {
				const above = Math.max(0, grids.elevationsM[idx] - grids.waterElevationM);
				y = terraceHeightM(above, interval) * layout.verticalScale;
				rgb = terrainCellRgb(above, grids.worldcover[idx], preset);
				if (weather && weather.tint && (weather.tintStrength ?? 0) > 0) {
					rgb = mixRgb(rgb, weather.tint, Math.min(0.35, weather.tintStrength ?? 0));
				}
				if (weather && weather.snowRimIntensity > 0) {
					let rim = false;
					if (col > 0 && grids.shoreMask[idx - 1] > 0) rim = true;
					else if (col + 1 < width && grids.shoreMask[idx + 1] > 0) rim = true;
					else if (row > 0 && grids.shoreMask[idx - width] > 0) rim = true;
					else if (row + 1 < height && grids.shoreMask[idx + width] > 0) rim = true;
					const rimWeight = rim ? 0.34 : 0;
					const highWeight = clamp((above - 100) / 900, 0, 1) * 0.42;
					const snowFactor = Math.min(0.9, (rimWeight + highWeight) * weather.snowRimIntensity * 1.35);
					if (snowFactor > 0) {
						rgb = mixRgb(rgb, weather.snowColor ?? [228, 240, 244], snowFactor);
					}
				}
			}
			positions[idx * 3] = x;
			positions[idx * 3 + 1] = y;
			positions[idx * 3 + 2] = z;
			writeColor(colors, idx * 4, rgb);
		}
	}
	const indices = new Uint32Array((width - 1) * (height - 1) * 6);
	let cursor = 0;
	for (let row = 0; row < height - 1; row += 1) {
		for (let col = 0; col < width - 1; col += 1) {
			const a = row * width + col;
			const b = a + 1;
			const c = a + width;
			const d = c + 1;
			indices[cursor++] = a;
			indices[cursor++] = c;
			indices[cursor++] = b;
			indices[cursor++] = b;
			indices[cursor++] = c;
			indices[cursor++] = d;
		}
	}
	return { positions, colors, indices };
}

/** Yield one macrotask so heavy pure-math chunks never starve input/paint. */
export function yieldToMainThread(): Promise<void> {
	return new Promise((resolve) => setTimeout(resolve, 0));
}

interface ContourBuildContext {
	landLevels: number;
	waterLevels: number;
	bathyInterval: number;
	appendLandLevel(levelIndex: number): void;
	appendWaterLevel(levelIndex: number): void;
	finalize(): { positions: Float32Array; colors: Float32Array };
}

function createContourBuildContext(
	bundle: TwinBundle,
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	preset: TwinPalettePreset
): ContourBuildContext {
	const { width, height } = grids;
	const count = width * height;
	const interval = bundle.contour_interval_m;
	if (!(interval > 0) || !Number.isFinite(interval)) {
		throw new Error('contour buffers: interval must be finite and > 0');
	}
	const landRgb = colorFromPalette(preset, 'izohips_rim', [158, 212, 209]);
	const lipRgb = colorFromPalette(preset, 'izoips_warm_rim', [232, 198, 144]);
	const waterRgb = colorFromPalette(preset, 'izobat_step', [191, 224, 220]);
	const hasBathy = hasTwinBathymetry(bundle);
	const landField = new Float32Array(count);
	const landY = new Float32Array(count);
	const waterY = new Float32Array(count);
	let maxAbove = 0;
	let maxDepth = 0;
	for (let idx = 0; idx < count; idx += 1) {
		const above = Math.max(0, grids.elevationsM[idx] - grids.waterElevationM);
		landField[idx] = above;
		landY[idx] = terraceHeightM(above, interval) * layout.verticalScale;
		waterY[idx] = -grids.depthsM[idx] * layout.verticalScale;
		if (grids.shoreMask[idx] > 0) {
			if (hasBathy && Number.isFinite(grids.depthsM[idx])) {
				maxDepth = Math.max(maxDepth, grids.depthsM[idx]);
			}
		} else {
			maxAbove = Math.max(maxAbove, above);
		}
	}
	const segments: number[] = [];
	const colors: number[] = [];
	const appendSegments = (coords: number[], rgb: Rgb, alpha: number, yOffset: number): void => {
		if (segments.length / 6 + coords.length / 6 > TWIN_MAX_CONTOUR_SEGMENTS) {
			throw new Error('contour buffers: segment cap exceeded');
		}
		const linear = rgbToLinear(rgb);
		for (let i = 0; i < coords.length; i += 3) {
			segments.push(coords[i], coords[i + 1] + yOffset, coords[i + 2]);
			colors.push(linear[0], linear[1], linear[2], alpha);
		}
	};
	const landLevels = Math.floor((maxAbove + 1e-9) / interval);
	if (landLevels > TWIN_MAX_CONTOUR_LEVELS) {
		throw new Error(`contour buffers: ${landLevels} land levels exceed cap ${TWIN_MAX_CONTOUR_LEVELS}`);
	}
	const isMixedCell = (col: number, row: number): boolean => {
		const i = row * width + col;
		return (
			grids.shoreMask[i] > 0 ||
			grids.shoreMask[i + 1] > 0 ||
			grids.shoreMask[i + width] > 0 ||
			grids.shoreMask[i + width + 1] > 0
		);
	};
	const isWaterCell = (col: number, row: number): boolean => {
		const i = row * width + col;
		return (
			grids.shoreMask[i] === 0 ||
			grids.shoreMask[i + 1] === 0 ||
			grids.shoreMask[i + width] === 0 ||
			grids.shoreMask[i + width + 1] === 0
		);
	};
	let bathyInterval = 0;
	let waterLevels = 0;
	if (hasBathy && maxDepth > 0 && layout.maxDepthM > 0) {
		bathyInterval = bathymetryIntervalM(layout.maxDepthM);
		waterLevels = Math.floor((maxDepth + 1e-9) / bathyInterval);
		if (waterLevels > TWIN_MAX_CONTOUR_LEVELS) {
			throw new Error(`contour buffers: ${waterLevels} water levels exceed cap ${TWIN_MAX_CONTOUR_LEVELS}`);
		}
	}
	return {
		landLevels,
		waterLevels,
		bathyInterval,
		appendLandLevel(levelIndex: number): void {
			const level = levelIndex * interval;
			const landInk = levelIndex % 2 === 0 ? landRgb : mixRgb(landRgb, lipRgb, 0.32);
			const coords = marchingSquaresSegments(landField, width, height, level, {
				x: (col) => worldX(layout, col),
				z: (row) => worldZ(layout, row),
				y: (col, row) => landY[row * width + col],
				skipCell: isMixedCell
			});
			appendSegments(coords, landInk, TWIN_CONTOUR_LAND_ALPHA, 0.02);
		},
		appendWaterLevel(levelIndex: number): void {
			const level = levelIndex * bathyInterval;
			const coords = marchingSquaresSegments(grids.depthsM, width, height, level, {
				x: (col) => worldX(layout, col),
				z: (row) => worldZ(layout, row),
				y: (col, row) => waterY[row * width + col],
				skipCell: isWaterCell
			});
			appendSegments(coords, waterRgb, TWIN_CONTOUR_WATER_ALPHA, 0.015);
		},
		finalize(): { positions: Float32Array; colors: Float32Array } {
			return {
				positions: new Float32Array(segments),
				colors: new Float32Array(colors)
			};
		}
	};
}

/**
 * Smooth metric contours (Marching Squares) on the terraced land surface and
 * the bathymetric basin. Vertex alpha keeps land (~0.78) and izobat (~0.88)
 * lines crisp without the old 1 m Manhattan staircase grid.
 */
export function buildContourBuffers(
	bundle: TwinBundle,
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	preset: TwinPalettePreset
): { positions: Float32Array; colors: Float32Array } {
	const ctx = createContourBuildContext(bundle, grids, layout, preset);
	for (let levelIndex = 1; levelIndex <= ctx.landLevels; levelIndex += 1) {
		ctx.appendLandLevel(levelIndex);
	}
	for (let levelIndex = 1; levelIndex <= ctx.waterLevels; levelIndex += 1) {
		ctx.appendWaterLevel(levelIndex);
	}
	return ctx.finalize();
}

/**
 * Chunked contour builder for the browser shell: identical pure math to
 * `buildContourBuffers`, yielding between contour levels so a lake switch
 * never blocks input/paint for the whole mesh build.
 */
export async function buildContourBuffersAsync(
	bundle: TwinBundle,
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	preset: TwinPalettePreset,
	yieldEveryLevels = 4
): Promise<{ positions: Float32Array; colors: Float32Array }> {
	if (!Number.isInteger(yieldEveryLevels) || yieldEveryLevels < 1) {
		throw new RangeError('contour buffers: yieldEveryLevels must be a positive integer');
	}
	const ctx = createContourBuildContext(bundle, grids, layout, preset);
	for (let levelIndex = 1; levelIndex <= ctx.landLevels; levelIndex += 1) {
		ctx.appendLandLevel(levelIndex);
		if (levelIndex % yieldEveryLevels === 0) await yieldToMainThread();
	}
	for (let levelIndex = 1; levelIndex <= ctx.waterLevels; levelIndex += 1) {
		ctx.appendWaterLevel(levelIndex);
		if (levelIndex % yieldEveryLevels === 0) await yieldToMainThread();
	}
	return ctx.finalize();
}

/** Dark architectural geological cutaway walls on all four block faces. */
export function buildCutawayBuffers(
	bundle: TwinBundle,
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	preset: TwinPalettePreset,
	waterSurfaceY = 0
): TwinBufferSet {
	const { width, height } = grids;
	const interval = bundle.contour_interval_m;
	const plinth = preset.cutaway_plinth;
	const faceLeft = plinth.face_left ? colorToRgb(plinth.face_left) : [11, 26, 34] as Rgb;
	const faceRight = plinth.face_right ? colorToRgb(plinth.face_right) : [5, 14, 19] as Rgb;
	const bandA = plinth.strata_band_a ? colorToRgb(plinth.strata_band_a) : [23, 50, 60] as Rgb;
	const bandB = plinth.strata_band_b ? colorToRgb(plinth.strata_band_b) : [36, 74, 84] as Rgb;
	const seam = plinth.fracture_seam ? colorToRgb(plinth.fracture_seam) : [200, 125, 75] as Rgb;
	const rim = plinth.corner_rim ? colorToRgb(plinth.corner_rim) : [94, 158, 162] as Rgb;
	const hasBathy = hasTwinBathymetry(bundle);
	const waterOptics = selectWaterOptics(bundle, preset).preset;
	const waterSurfaceRgb = colorToRgb(waterOptics.surface);
	const waterGlassRgb = colorToRgb(waterOptics.cutaway_glass);
	const topY = (col: number, row: number): number => {
		const idx = row * width + col;
		if (grids.shoreMask[idx] > 0) {
			return hasBathy ? -grids.depthsM[idx] * layout.verticalScale : 0;
		}
		const above = Math.max(0, grids.elevationsM[idx] - grids.waterElevationM);
		return terraceHeightM(above, interval) * layout.verticalScale;
	};
	const positions: number[] = [];
	const colors: number[] = [];
	const indices: number[] = [];
	const addFace = (
		points: Array<{ x: number; top: number; z: number }>,
		faceRgb: Rgb,
		outSign: number
	): void => {
		for (let i = 0; i < points.length; i += 1) {
			const p = points[i];
			const bottom = layout.baseY;
			const base = positions.length / 3;
			const bands = 4;
			for (let b = 0; b <= bands; b += 1) {
				const t = b / bands;
				const y = p.top + (bottom - p.top) * t;
				positions.push(p.x, y, p.z);
				let rgb: Rgb;
				if (b === 0) rgb = mixRgb(rim, faceRgb, 0.18);
				else if (b === 1) rgb = mixRgb(bandA, faceRgb, 0.12);
				else if (b === 2) rgb = mixRgb(seam, faceRgb, 0.28);
				else if (b === 3) rgb = mixRgb(bandB, faceRgb, 0.14);
				else rgb = mixRgb(faceRgb, [0, 0, 0], 0.25);
				writeColor(colors, (base + b) * 4, rgb);
			}
		}
		void outSign;
	};
	const buildEdge = (
		coords: Array<[number, number]>,
		faceRgb: Rgb,
		flip: boolean
	): void => {
		const faces = [];
		for (const [col, row] of coords) {
			faces.push({ x: vertexX(layout, col), top: topY(col, row), z: vertexZ(layout, row) });
		}
		addFace(faces, faceRgb, 1);
		const start = positions.length / 3 - faces.length * 5;
		for (let i = 0; i < faces.length - 1; i += 1) {
			const a0 = start + i * 5;
			const b0 = start + (i + 1) * 5;
			for (let b = 0; b < 4; b += 1) {
				const aTop = a0 + b;
				const aBot = a0 + b + 1;
				const bTop = b0 + b;
				const bBot = b0 + b + 1;
				if (flip) indices.push(aTop, bTop, aBot, bTop, bBot, aBot);
				else indices.push(aTop, aBot, bTop, bTop, aBot, bBot);
			}
		}
	};
	const south: Array<[number, number]> = [];
	const north: Array<[number, number]> = [];
	const east: Array<[number, number]> = [];
	const west: Array<[number, number]> = [];
	for (let col = 0; col < width; col += 1) {
		south.push([col, height - 1]);
		north.push([col, 0]);
	}
	for (let row = 0; row < height; row += 1) {
		east.push([width - 1, row]);
		west.push([0, row]);
	}
	/**
	 * Water-layer cutaway walls for bathymetric water cells: from the water
	 * surface down to the real seabed/lakebed depth, colored with the
	 * selected water-optics surface and cutaway_glass tokens. Geological
	 * plinth strata remain below the bed.
	 */
	const buildWaterEdge = (
		coords: Array<[number, number]>,
		flip: boolean
	): void => {
		if (!hasBathy) return;
		const columns = coords.map(([col, row]) => {
			const idx = row * width + col;
			const isWater = grids.shoreMask[idx] > 0;
			const depthM = isWater ? Math.max(0, grids.depthsM[idx]) : 0;
			const bedY = isWater ? -depthM * layout.verticalScale : 0;
			return {
				x: vertexX(layout, col),
				z: vertexZ(layout, row),
				isWater,
				bedY,
				topY: isWater ? Math.max(waterSurfaceY, bedY) : waterSurfaceY,
				vertex: -1
			};
		});
		for (const column of columns) {
			if (!column.isWater) continue;
			const base = positions.length / 3;
			column.vertex = base;
			positions.push(column.x, column.topY, column.z);
			writeColor(colors, base * 4, waterSurfaceRgb);
			positions.push(column.x, column.bedY, column.z);
			writeColor(colors, (base + 1) * 4, waterGlassRgb);
		}
		for (let i = 0; i < columns.length - 1; i += 1) {
			const a = columns[i];
			const b = columns[i + 1];
			if (a.vertex < 0 || b.vertex < 0) continue;
			if (a.topY - a.bedY <= 1e-9 && b.topY - b.bedY <= 1e-9) continue;
			const aTop = a.vertex;
			const aBot = aTop + 1;
			const bTop = b.vertex;
			const bBot = bTop + 1;
			if (flip) indices.push(aTop, bTop, aBot, bTop, bBot, aBot);
			else indices.push(aTop, aBot, bTop, bTop, aBot, bBot);
		}
	};
	buildEdge(south, faceRight, false);
	buildWaterEdge(south, false);
	buildEdge(east, faceLeft, true);
	buildWaterEdge(east, true);
	buildEdge(north, faceRight, true);
	buildWaterEdge(north, true);
	buildEdge(west, faceLeft, false);
	buildWaterEdge(west, false);
	return {
		positions: new Float32Array(positions),
		colors: new Float32Array(colors),
		indices: new Uint32Array(indices)
	};
}

/** Water surface quads over cells inside the real shoreline mask. */
export function buildWaterBuffers(
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	waterSurfaceY: number
): { positions: Float32Array; indices: Uint32Array } {
	const { width, height } = grids;
	const positions: number[] = [];
	const indices: number[] = [];
	const vertexCache = new Map<number, number>();
	const vertexFor = (col: number, row: number): number => {
		const key = row * (width + 1) + col;
		const existing = vertexCache.get(key);
		if (existing !== undefined) return existing;
		const index = positions.length / 3;
		// Keep the translucent water plane just above flat shoreline/terrain
		// cells to avoid z-fighting when bathymetry is absent.
		positions.push(vertexX(layout, col - 0.5), waterSurfaceY + 0.03, vertexZ(layout, row - 0.5));
		vertexCache.set(key, index);
		return index;
	};
	for (let row = 0; row < height; row += 1) {
		for (let col = 0; col < width; col += 1) {
			if (grids.shoreMask[row * width + col] === 0) continue;
			const a = vertexFor(col, row);
			const b = vertexFor(col + 1, row);
			const c = vertexFor(col, row + 1);
			const d = vertexFor(col + 1, row + 1);
			indices.push(a, c, b, b, c, d);
		}
	}
	return { positions: new Float32Array(positions), indices: new Uint32Array(indices) };
}

/** Horizontal cutaway depth plane from real bathymetry depth cells. */
export function buildDepthSliceBuffers(
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	preset: TwinPalettePreset,
	depthM: number
): TwinBufferSet | null {
	if (!(layout.maxDepthM > 0)) return null;
	const { width, height } = grids;
	const clampedDepth = clamp(depthM, 0, layout.maxDepthM);
	const y = -clampedDepth * layout.verticalScale + 0.03;
	const positions: number[] = [];
	const colors: number[] = [];
	const indices: number[] = [];
	const vertexCache = new Map<number, number>();
	const colorRgb = bathymetryCellRgb(clampedDepth, preset);
	const vertexFor = (col: number, row: number): number => {
		const key = row * (width + 1) + col;
		const existing = vertexCache.get(key);
		if (existing !== undefined) return existing;
		const index = positions.length / 3;
		positions.push(vertexX(layout, col - 0.5), y, vertexZ(layout, row - 0.5));
		writeColor(colors, index * 4, colorRgb, 0.9);
		vertexCache.set(key, index);
		return index;
	};
	let cells = 0;
	for (let row = 0; row < height; row += 1) {
		for (let col = 0; col < width; col += 1) {
			const idx = row * width + col;
			if (grids.shoreMask[idx] === 0) continue;
			if (grids.depthsM[idx] + 1e-6 < clampedDepth) continue;
			const a = vertexFor(col, row);
			const b = vertexFor(col + 1, row);
			const c = vertexFor(col, row + 1);
			const d = vertexFor(col + 1, row + 1);
			indices.push(a, c, b, b, c, d);
			cells += 1;
		}
	}
	if (cells === 0) return null;
	return {
		positions: new Float32Array(positions),
		colors: new Float32Array(colors),
		indices: new Uint32Array(indices)
	};
}

/**
 * One-call pure scene data builder shared by tests and the Svelte shell.
 */
export function buildTwinSceneBuffers(
	bundle: TwinBundle,
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	preset: TwinPalettePreset,
	options: {
		waterDeltaM: number;
		cutawayOn: boolean;
		cutawayDepthM: number;
		weather?: TwinWeatherRenderTint;
	}
): TwinSceneBuffers {
	const waterMeshY = hasTwinBathymetry(bundle)
		? options.waterDeltaM * layout.verticalScale
		: 0;
	return {
		terrain: buildTerrainBuffers(bundle, grids, layout, preset, options.weather),
		contours: buildContourBuffers(bundle, grids, layout, preset),
		cutaway: buildCutawayBuffers(bundle, grids, layout, preset, waterMeshY),
		water: buildWaterBuffers(grids, layout, waterMeshY),
		slice:
			hasTwinBathymetry(bundle) && options.cutawayOn
				? buildDepthSliceBuffers(grids, layout, preset, options.cutawayDepthM)
				: null,
		waterMeshY
	};
}

function curveValue(depth: number[], values: number[], depthM: number): number {
	if (depth.length !== values.length || depth.length === 0) return 0;
	if (depthM <= depth[0]) return values[0];
	if (depthM >= depth[depth.length - 1]) return values[values.length - 1];
	for (let i = 0; i < depth.length - 1; i += 1) {
		if (depthM >= depth[i] && depthM <= depth[i + 1]) {
			const span = depth[i + 1] - depth[i];
			const t = span > 0 ? (depthM - depth[i]) / span : 0;
			return values[i] + (values[i + 1] - values[i]) * t;
		}
	}
	return values[values.length - 1];
}

/** Interpolate the real h-A-V curves for a drawdown scenario (deltaM <= 0). */
export function scenarioMetrics(bundle: TwinBundle, requestedDeltaM: number): TwinScenarioMetrics {
	if (!hasTwinBathymetry(bundle) || !bundle.bathymetry.curves) {
		return {
			deltaM: 0,
			baselineAreaKm2: 0,
			baselineVolumeKm3: 0,
			areaKm2: 0,
			volumeKm3: 0,
			areaLossKm2: 0,
			volumeLossKm3: 0,
			volumeFractionLost: 0,
			atMaxDrawdown: false
		};
	}
	const curves = bundle.bathymetry.curves;
	const maxDepth = bundle.bathymetry.max_depth_m ?? 0;
	const curvesMax = curves.depth_m[curves.depth_m.length - 1] ?? maxDepth;
	const baselineArea = curves.area_m2[0] ?? 0;
	const baselineVolume = curves.volume_m3[curves.volume_m3.length - 1] ?? 0;
	const deltaRaw = Number.isFinite(requestedDeltaM) ? Math.min(0, requestedDeltaM) : 0;
	const drawdown = Math.min(-deltaRaw, curvesMax);
	const clamped = -deltaRaw > curvesMax;
	const remainingArea = curveValue(curves.depth_m, curves.area_m2, drawdown);
	const remainingVolume = Math.max(0, baselineVolume - curveValue(curves.depth_m, curves.volume_m3, drawdown));
	return {
		deltaM: -drawdown,
		baselineAreaKm2: baselineArea / 1e6,
		baselineVolumeKm3: baselineVolume / 1e9,
		areaKm2: remainingArea / 1e6,
		volumeKm3: remainingVolume / 1e9,
		areaLossKm2: (baselineArea - remainingArea) / 1e6,
		volumeLossKm3: (baselineVolume - remainingVolume) / 1e9,
		volumeFractionLost: baselineVolume > 0 ? (baselineVolume - remainingVolume) / baselineVolume : 0,
		atMaxDrawdown: clamped || Math.abs(drawdown - curvesMax) < 1e-9
	};
}

export function scenarioSliderBounds(bundle: TwinBundle): { min: number; max: number; step: number; initial: number } {
	if (!hasTwinBathymetry(bundle) || !bundle.bathymetry.curves) {
		return { min: 0, max: 0, step: 1, initial: 0 };
	}
	const maxDepth = bundle.bathymetry.max_depth_m ?? 0;
	const min = -Math.max(1, Math.round(Math.min(maxDepth * 0.5, 100)));
	return { min, max: 0, step: 1, initial: 0 };
}

export function entityAnchorY(
	item: TwinEntityItem,
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	bundle: TwinBundle,
	waterDeltaM: number
): number {
	const col = clamp(Math.floor(item.x), 0, grids.width - 1);
	const row = clamp(Math.floor(item.y), 0, grids.height - 1);
	const idx = row * grids.width + col;
	const isWater = grids.shoreMask[idx] > 0;
	const waterY = waterDeltaM * layout.verticalScale;
	if (item.canonical_id === 'aqua_pelagic_shimmer') {
		return waterY + 0.03;
	}
	if (isWater || item.depth_m > 0) {
		const depth = Math.max(item.depth_m, grids.depthsM[idx] * (isWater ? 1 : 0));
		if (item.guild === 'aquatic_benthic') {
			return -Math.min(depth, layout.maxDepthM) * layout.verticalScale + 0.02;
		}
		return Math.max(waterY - Math.min(depth, layout.maxDepthM) * layout.verticalScale, -layout.maxDepthM * layout.verticalScale);
	}
	const above = Math.max(0, item.elevation_m - grids.waterElevationM);
	if (item.guild === 'geology_landform' && item.depth_m > 0) {
		return waterY + 0.02;
	}
	return terraceHeightM(above, bundle.contour_interval_m) * layout.verticalScale + 0.03;
}

export function symbolicEntityHeight(layout: TwinLayout, workshop: TwinWorkshopEntity): number {
	const factor = clamp(Math.sqrt(workshop.scale_m / 4), 0.55, 1.8);
	return layout.sceneWidth * TWIN_ENTITY_SYMBOL_FRACTION * factor;
}

/** Flat-on-XZ entities (shore shelves, salt crusts, pelagic ripples). */
export function entityOrientation(canonicalId: string): TwinEntityOrientation {
	return TWIN_FLAT_ENTITY_ID_SET.has(canonicalId) ? 'flat' : 'billboard';
}

/**
 * Column-major Y rotation matching `projectPoint`/`positionCamera`: local
 * `+X = (cos yaw, 0, -sin yaw)` and `+Z = (sin yaw, 0, cos yaw)`.
 */
export function rotationMatrixY(angle: number): number[] {
	if (!Number.isFinite(angle)) throw new Error('rotation matrix: finite angle required');
	const c = Math.cos(angle);
	const s = Math.sin(angle);
	return [c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, 0, 0, 0, 1];
}

function rotationMatrixX(angle: number): number[] {
	const c = Math.cos(angle);
	const s = Math.sin(angle);
	return [1, 0, 0, 0, 0, c, s, 0, 0, -s, c, 0, 0, 0, 0, 1];
}

function multiplyColumnMajor(a: number[], b: number[]): number[] {
	const out = new Array<number>(16).fill(0);
	for (let col = 0; col < 4; col += 1) {
		for (let row = 0; row < 4; row += 1) {
			let sum = 0;
			for (let k = 0; k < 4; k += 1) sum += a[k * 4 + row] * b[col * 4 + k];
			out[col * 4 + row] = sum;
		}
	}
	return out;
}

export function composeMatrix(
	position: [number, number, number],
	scale: [number, number, number],
	yawRad: number,
	orientation: TwinEntityOrientation = 'billboard'
): number[] {
	const yaw = rotationMatrixY(yawRad);
	const r =
		orientation === 'flat'
			? multiplyColumnMajor(yaw, rotationMatrixX(-Math.PI / 2))
			: yaw;
	const [sx, sy, sz] = scale;
	return [
		r[0] * sx, r[1] * sx, r[2] * sx, 0,
		r[4] * sy, r[5] * sy, r[6] * sy, 0,
		r[8] * sz, r[9] * sz, r[10] * sz, 0,
		position[0], position[1], position[2], 1
	];
}

/**
 * Place real bundle entities into GPU instanced groups by canonical ID.
 * Never fabricates markers: only items present in the validated bundle are used.
 */
export function buildEntityBuffers(
	bundle: TwinBundle,
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	workshop: TwinWorkshopManifest,
	options: { waterDeltaM: number; yawDeg?: number }
): TwinEntityBuffers {
	const yawRad = ((options.yawDeg ?? TWIN_CAMERA_YAW_DEG) * Math.PI) / 180;
	const byId = new Map(workshop.entities.map((e) => [e.id, e]));
	const groups = new Map<
		TwinCanonicalEntityId,
		{
			canonicalId: TwinCanonicalEntityId;
			guild: string;
			blendMode: 'alpha_test' | 'alpha_blend';
			workshop: TwinWorkshopEntity;
			placements: TwinEntityPlacement[];
			itemIndices: number[];
		}
	>();
	for (let i = 0; i < bundle.entities.items.length; i += 1) {
		const item = bundle.entities.items[i];
		const ws = byId.get(item.canonical_id);
		if (!ws) continue;
		if (entityRequiresEvidence(ws)) {
			if (!item.evidence_gate?.passed || !(item.evidence_gate.evidence_ids ?? []).length) {
				continue;
			}
			if (
				(item.guild === 'fauna_underwater' || item.guild === 'fauna_birds_riparian') &&
				item.evidence_gate.status !== 'evidence_backed_occurrence'
			) {
				continue;
			}
		}
		if (!entityApplicableToArchetype(ws, bundle.archetype)) continue;
		const x = worldX(layout, item.x);
		const z = worldZ(layout, item.y);
		const anchorY = entityAnchorY(item, grids, layout, bundle, options.waterDeltaM);
		const orientation = entityOrientation(item.canonical_id);
		const y = anchorY + (orientation === 'flat' ? TWIN_FLAT_ENTITY_LIFT : 0);
		const height = symbolicEntityHeight(layout, ws);
		let group = groups.get(item.canonical_id);
		if (!group) {
			group = {
				canonicalId: item.canonical_id,
				guild: item.guild,
				blendMode: ws.blend_mode,
				workshop: ws,
				placements: [],
				itemIndices: []
			};
			groups.set(item.canonical_id, group);
		}
		group.placements.push({
			itemIndex: i,
			item,
			workshop: ws,
			position: [x, y, z],
			height,
			anchorWorld: [x, anchorY, z],
			orientation
		});
		group.itemIndices.push(i);
	}
	const result: TwinEntityBuffers['groups'] = [];
	let total = 0;
	for (const group of groups.values()) {
		const count = group.placements.length;
		const matrices = new Float32Array(count * 16);
		group.placements.forEach((placement, index) => {
			const matrix = composeMatrix(
				placement.position,
				[placement.height, placement.height, placement.height],
				yawRad,
				placement.orientation
			);
			matrices.set(matrix, index * 16);
		});
		total += count;
		result.push({ ...group, matrices });
	}
	return { groups: result, total };
}

/** Orthographic-oblik screen projection shared by the 2D fallback. */
export function projectPoint(
	x: number,
	y: number,
	z: number,
	yawDeg: number = TWIN_CAMERA_YAW_DEG,
	pitchDeg: number = TWIN_CAMERA_PITCH_DEG
): [number, number, number] {
	const yaw = (yawDeg * Math.PI) / 180;
	const pitch = (pitchDeg * Math.PI) / 180;
	const right: Rgb = [Math.cos(yaw), 0, -Math.sin(yaw)];
	const up: Rgb = [-Math.sin(yaw) * Math.sin(pitch), Math.cos(pitch), -Math.cos(yaw) * Math.sin(pitch)];
	const towardCamera: Rgb = [
		Math.sin(yaw) * Math.cos(pitch),
		Math.sin(pitch),
		Math.cos(yaw) * Math.cos(pitch)
	];
	return [
		x * right[0] + y * right[1] + z * right[2],
		x * up[0] + y * up[1] + z * up[2],
		x * towardCamera[0] + y * towardCamera[1] + z * towardCamera[2]
	];
}

/**
 * Build the pure 2D canvas/SVG fallback diagram (terraced contours, shoreline
 * water and real entity anchors) used when WebGL is unavailable.
 */
export function buildFallbackDiagram(
	bundle: TwinBundle,
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	preset: TwinPalettePreset,
	workshop: TwinWorkshopManifest | null,
	options: { waterDeltaM: number; locale?: Locale } = { waterDeltaM: 0 }
): TwinFallbackDiagram {
	const { width, height } = grids;
	const step = Math.max(1, Math.ceil(Math.max(width, height) / 64));
	const interval = bundle.contour_interval_m;
	const locale = options.locale ?? 'tr';
	const waterRgb = colorToRgb(selectWaterOptics(bundle, preset, locale).preset.surface);
	const cells: TwinFallbackCell[] = [];
	const project = (x: number, y: number, z: number): [number, number, number] => {
		const [px, py, pz] = projectPoint(x, y, z);
		return [px * 0.0112, py * 0.0112, pz];
	};
	for (let row = 0; row < height; row += step) {
		for (let col = 0; col < width; col += step) {
			const rowEnd = Math.min(height, row + step);
			const colEnd = Math.min(width, col + step);
			const midRow = Math.min(height - 1, Math.floor((row + rowEnd) / 2));
			const midCol = Math.min(width - 1, Math.floor((col + colEnd) / 2));
			const idx = midRow * width + midCol;
			const x0 = vertexX(layout, col - 0.5);
			const x1 = vertexX(layout, colEnd - 0.5);
			const z0 = vertexZ(layout, row - 0.5);
			const z1 = vertexZ(layout, rowEnd - 0.5);
			const isWater = grids.shoreMask[idx] > 0;
			let y: number;
			let rgb: Rgb;
			let contour: number;
			if (isWater) {
				y = options.waterDeltaM * layout.verticalScale;
				rgb = mixRgb(waterRgb, bathymetryCellRgb(grids.depthsM[idx], preset), 0.45);
				contour = Math.floor(grids.depthsM[idx] / Math.max(1, layout.maxDepthM / 8));
			} else {
				const above = Math.max(0, grids.elevationsM[idx] - grids.waterElevationM);
				y = terraceHeightM(above, interval) * layout.verticalScale;
				rgb = terrainCellRgb(above, grids.worldcover[idx], preset);
				contour = terraceStepIndex(above, interval);
			}
			const projected = [
				project(x0, y, z0),
				project(x1, y, z0),
				project(x1, y, z1),
				project(x0, y, z1)
			];
			const corners: Array<[number, number]> = [
				[projected[0][0], projected[0][1]],
				[projected[1][0], projected[1][1]],
				[projected[2][0], projected[2][1]],
				[projected[3][0], projected[3][1]]
			];
			const center = project((x0 + x1) / 2, y, (z0 + z1) / 2);
			cells.push({
				points: corners,
				color: rgbToHex(rgb),
				depth: center[2],
				kind: isWater ? 'water' : 'terrain',
				contour
			});
		}
	}
	cells.sort((a, b) => a.depth - b.depth);
	const entities: TwinFallbackEntity[] = [];
	if (workshop) {
		const byId = new Map(workshop.entities.map((e) => [e.id, e]));
		for (const item of bundle.entities.items) {
			const ws = byId.get(item.canonical_id);
			if (!ws) continue;
			if (entityRequiresEvidence(ws)) {
				if (!item.evidence_gate?.passed || !(item.evidence_gate.evidence_ids ?? []).length) continue;
				if (
					(item.guild === 'fauna_underwater' || item.guild === 'fauna_birds_riparian') &&
					item.evidence_gate.status !== 'evidence_backed_occurrence'
				) {
					continue;
				}
			}
			if (!entityApplicableToArchetype(ws, bundle.archetype)) continue;
			const x = worldX(layout, item.x);
			const z = worldZ(layout, item.y);
			const y = entityAnchorY(item, grids, layout, bundle, options.waterDeltaM) + symbolicEntityHeight(layout, ws) * 0.5;
			const [px, py] = project(x, y, z);
			const paletteColor = entityRequiresEvidence(ws)
				? '#F4D8A2'
				: item.guild === 'geology_landform'
					? '#BFE0DC'
					: item.guild === 'aquatic_benthic'
						? '#58BEC0'
						: item.guild === 'flora_shore'
							? '#9ED4D1'
							: '#7E96A3';
			entities.push({
				canonicalId: item.canonical_id,
				guild: item.guild,
				x: px,
				y: py,
				color: paletteColor,
				label: ws.name_tr
			});
		}
	}
	const legend = [
		...preset.elevation_strata.slice(0, 6).map((s) => ({ label: elevationStratumLabel(s, locale), color: s.color.hex })),
		{ label: tIn(locale, 'twinOptics.legendWater'), color: rgbToHex(waterRgb) }
	];
	return { cells, entities, legend, width, height };
}

/** Safe lookup of an entity's workshop definition for UI labels. */
export function workshopEntityLabel(workshop: TwinWorkshopManifest, id: string): string {
	return workshop.entities.find((e) => e.id === id)?.name_tr ?? id;
}
