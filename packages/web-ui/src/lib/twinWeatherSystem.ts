/**
 * Pure weather / precipitation / snow-ice / migratory flock math for Epic E5.
 *
 * All buffers are bounded and deterministic (seeded). The Three.js shell only
 * owns GPU resources; every vertex position, color mix, ice-cell mask and bird
 * transform is computed here so Node tests can verify the contract directly.
 */
import type { DecodedTwinGrids } from './twinSchema.ts';
import type { TwinLayout } from './twinRenderer.ts';
import { clamp, parseHexColor, rgbToLinear, type Rgb } from './twinRenderer.ts';
import { createSeededRng } from './twinAssembler.ts';
import {
	resolveSeasonProfile,
	type TwinSeasonProfile
} from './twinSeasons.ts';

export const TWIN_MAX_SNOW_PARTICLES = 560;
export const TWIN_MAX_RAIN_STREAKS = 420;
export const TWIN_MAX_LEAF_PARTICLES = 110;
export const TWIN_MAX_EVAPORATION_PARTICLES = 90;
export const TWIN_MAX_RIPPLES = 6;
export const TWIN_MAX_FLOCK_BIRDS = 14;
export const TWIN_WING_TRIANGLE_COUNT = 6;
export const TWIN_ICE_RIM_Y = 0.07;
export const TWIN_FLOCK_TRANSFORM_STRIDE = 6;

export interface TwinSeasonSceneArea {
	minX: number;
	maxX: number;
	minZ: number;
	maxZ: number;
	minY: number;
	maxY: number;
}

export interface TwinPrecipitationField {
	kind: 'points' | 'line_segments';
	particleKind: string;
	count: number;
	/** Normalized [0,1] base coordinates (count * 3). */
	basePositions: Float32Array;
	phases: Float32Array;
	color: string;
	opacity: number;
	speedY: number;
	driftX: number;
}

export interface TwinIceRimBuffers {
	positions: Float32Array;
	indices: Uint32Array;
	cellCount: number;
}

export interface TwinRippleSpec {
	radius: number;
	ringWidth: number;
	phase: number;
	opacity: number;
}

export interface TwinFlockBirdSpec {
	flockIndex: number;
	birdIndex: number;
	offsetX: number;
	offsetY: number;
	offsetZ: number;
	phase: number;
}

export interface TwinTaperedWingGeometry {
	positions: Float32Array;
	triangleCount: number;
	vertexCount: number;
	wingSpan: number;
}

function mod(value: number, divisor: number): number {
	const result = value % divisor;
	return result < 0 ? result + divisor : result;
}

function assertFinite(value: number, label: string): void {
	if (!Number.isFinite(value)) throw new RangeError(`${label} must be finite`);
}

function assertPositive(value: number, label: string): void {
	if (!(value > 0) || !Number.isFinite(value)) {
		throw new RangeError(`${label} must be finite and > 0`);
	}
}

function assertArea(area: TwinSeasonSceneArea): void {
	for (const [key, value] of Object.entries(area)) {
		if (!Number.isFinite(value)) throw new RangeError(`season area.${key} must be finite`);
	}
	if (!(area.maxX > area.minX)) throw new RangeError('season area maxX must exceed minX');
	if (!(area.maxZ > area.minZ)) throw new RangeError('season area maxZ must exceed minZ');
	if (!(area.maxY > area.minY)) throw new RangeError('season area maxY must exceed minY');
}

function particleBound(kind: string): number {
	switch (kind) {
		case 'snowfall':
			return TWIN_MAX_SNOW_PARTICLES;
		case 'rain_streaks':
			return TWIN_MAX_RAIN_STREAKS;
		case 'drifting_leaves':
			return TWIN_MAX_LEAF_PARTICLES;
		case 'evaporation_mist':
			return TWIN_MAX_EVAPORATION_PARTICLES;
		default:
			throw new RangeError(`unknown weather particle kind: ${String(kind)}`);
	}
}

/** Deterministic normalized particle field matching one Studio season profile. */
export function buildPrecipitationField(
	profileInput: TwinSeasonProfile,
	seed = 'hydroindex-e5-weather'
): TwinPrecipitationField {
	const p = profileInput.particles;
	const bound = particleBound(p.kind);
	if (!Number.isInteger(p.count) || p.count < 0 || p.count > bound) {
		throw new RangeError(`weather particle count ${p.count} outside 0..${bound} for ${p.kind}`);
	}
	assertFinite(p.speed_y, 'particles.speed_y');
	assertFinite(p.drift_x, 'particles.drift_x');
	const rng = createSeededRng(seed, `${p.kind}:${profileInput.label_en}:${p.count}`);
	const basePositions = new Float32Array(p.count * 3);
	const phases = new Float32Array(p.count);
	for (let i = 0; i < p.count; i += 1) {
		basePositions[i * 3] = rng();
		basePositions[i * 3 + 1] = rng();
		basePositions[i * 3 + 2] = rng();
		phases[i] = rng() * Math.PI * 2;
	}
	return {
		kind: p.kind === 'rain_streaks' ? 'line_segments' : 'points',
		particleKind: p.kind,
		count: p.count,
		basePositions,
		phases,
		color: p.color,
		opacity: p.opacity,
		speedY: p.speed_y,
		driftX: p.drift_x
	};
}

/**
 * Write animated (or static t=0) particle positions into `out`.
 * Points: 3 floats per particle; rain line segments: 6 floats per streak.
 */
export function writePrecipitationPositions(
	field: TwinPrecipitationField,
	timeSeconds: number,
	area: TwinSeasonSceneArea,
	out: Float32Array
): Float32Array {
	assertFinite(timeSeconds, 'timeSeconds');
	assertArea(area);
	const width = area.maxX - area.minX;
	const depth = area.maxZ - area.minZ;
	const height = area.maxY - area.minY;
	const expected = field.kind === 'line_segments' ? field.count * 6 : field.count * 3;
	if (out.length < expected) {
		throw new RangeError(`weather output buffer ${out.length} < required ${expected}`);
	}
	const swayAmount = field.particleKind === 'drifting_leaves' ? 0.012 : field.particleKind === 'snowfall' ? 0.006 : 0;
	const dirLength = Math.hypot(field.driftX, field.speedY);
	const dirX = dirLength > 0 ? field.driftX / dirLength : 0;
	const dirY = dirLength > 0 ? field.speedY / dirLength : -1;
	const streakLength = 2.4;
	for (let i = 0; i < field.count; i += 1) {
		const phase = field.phases[i];
		const bx = field.basePositions[i * 3];
		const by = field.basePositions[i * 3 + 1];
		const bz = field.basePositions[i * 3 + 2];
		const sway = swayAmount > 0 ? Math.sin(timeSeconds * 1.9 + phase) * swayAmount : 0;
		const xNorm = mod(bx + (field.driftX * timeSeconds) / width + sway, 1);
		const yNorm = mod(by + (field.speedY * timeSeconds) / height, 1);
		const zNorm = mod(
			bz + (field.driftX * 0.35 * timeSeconds) / depth + Math.cos(timeSeconds * 1.3 + phase) * swayAmount * 0.6,
			1
		);
		const x = area.minX + xNorm * width;
		const y = area.minY + yNorm * height;
		const z = area.minZ + zNorm * depth;
		if (field.kind === 'line_segments') {
			const offset = i * 6;
			out[offset] = x;
			out[offset + 1] = y;
			out[offset + 2] = z;
			out[offset + 3] = x + dirX * streakLength;
			out[offset + 4] = y + dirY * streakLength;
			out[offset + 5] = z;
		} else {
			const offset = i * 3;
			out[offset] = x;
			out[offset + 1] = y;
			out[offset + 2] = z;
		}
	}
	return out;
}

/** Elevation-based winter snowline mix in [0, max_mix]. */
export function computeSnowCoverMix(
	aboveWaterM: number,
	snowline: TwinSeasonProfile['snowline']
): number {
	assertFinite(aboveWaterM, 'aboveWaterM');
	if (!snowline || !snowline.enabled) return 0;
	const start = snowline.start_above_water_m;
	const full = snowline.full_above_water_m;
	const maxMix = snowline.max_mix;
	assertFinite(start, 'snowline.start_above_water_m');
	assertFinite(full, 'snowline.full_above_water_m');
	assertFinite(maxMix, 'snowline.max_mix');
	if (!(full > start)) throw new RangeError('snowline full_above_water_m must exceed start');
	if (maxMix < 0 || maxMix > 1) throw new RangeError('snowline max_mix must be in [0, 1]');
	if (aboveWaterM <= start) return 0;
	if (aboveWaterM >= full) return maxMix;
	return ((aboveWaterM - start) / (full - start)) * maxMix;
}

/**
 * Write season-tinted terrain vertex colors in place without rebuilding
 * geometry. Base colors are linear RGBA from `buildTerrainBuffers`.
 */
export function writeSeasonTerrainColors(
	baseColors: Float32Array,
	grids: DecodedTwinGrids,
	profileInput: TwinSeasonProfile,
	out: Float32Array = new Float32Array(baseColors.length)
): Float32Array {
	const count = grids.width * grids.height;
	if (baseColors.length < count * 4) {
		throw new RangeError(`terrain base colors ${baseColors.length} < required ${count * 4}`);
	}
	if (out.length < count * 4) {
		throw new RangeError(`terrain output colors ${out.length} < required ${count * 4}`);
	}
	if (out === baseColors) throw new RangeError('terrain output colors must not alias base colors');
	const strength = profileInput.foliage_blend.strength;
	assertFinite(strength, 'foliage_blend.strength');
	if (strength < 0 || strength > 1) throw new RangeError('foliage_blend.strength must be in [0, 1]');
	const foliage = rgbToLinear(parseHexColor(profileInput.foliage_blend.hex));
	const snowline = profileInput.snowline;
	const snowColor = snowline?.enabled
		? rgbToLinear(parseHexColor(snowline.color))
		: ([0, 0, 0] as Rgb);
	for (let idx = 0; idx < count; idx += 1) {
		const offset = idx * 4;
		let r = baseColors[offset];
		let g = baseColors[offset + 1];
		let b = baseColors[offset + 2];
		const a = baseColors[offset + 3];
		if (grids.shoreMask[idx] === 0) {
			r += (foliage[0] - r) * strength;
			g += (foliage[1] - g) * strength;
			b += (foliage[2] - b) * strength;
			if (snowline?.enabled) {
				const above = Math.max(0, grids.elevationsM[idx] - grids.waterElevationM);
				const mix = computeSnowCoverMix(above, snowline);
				r += (snowColor[0] - r) * mix;
				g += (snowColor[1] - g) * mix;
				b += (snowColor[2] - b) * mix;
			}
		}
		out[offset] = r;
		out[offset + 1] = g;
		out[offset + 2] = b;
		out[offset + 3] = a;
	}
	return out;
}

/** Mark shallow-shore water cells within `shoreWidthCells` of land and <= depth cap. */
export function buildIceRimMask(
	grids: DecodedTwinGrids,
	depthMaxM: number,
	shoreWidthCells: number
): Uint8Array {
	assertFinite(depthMaxM, 'ice depthMaxM');
	if (depthMaxM < 0) throw new RangeError('ice depthMaxM must be >= 0');
	if (!Number.isInteger(shoreWidthCells) || shoreWidthCells < 1) {
		throw new RangeError('ice shoreWidthCells must be a positive integer');
	}
	const { width, height } = grids;
	const count = width * height;
	const mask = new Uint8Array(count);
	const distance = new Int32Array(count);
	distance.fill(-1);
	const queue = new Int32Array(count);
	let head = 0;
	let tail = 0;
	for (let row = 0; row < height; row += 1) {
		for (let col = 0; col < width; col += 1) {
			const idx = row * width + col;
			if (grids.shoreMask[idx] === 0) continue;
			const touchesLand =
				(col > 0 && grids.shoreMask[idx - 1] === 0) ||
				(col + 1 < width && grids.shoreMask[idx + 1] === 0) ||
				(row > 0 && grids.shoreMask[idx - width] === 0) ||
				(row + 1 < height && grids.shoreMask[idx + width] === 0);
			if (touchesLand) {
				distance[idx] = 1;
				queue[tail++] = idx;
			}
		}
	}
	while (head < tail) {
		const idx = queue[head++];
		const d = distance[idx];
		if (d >= shoreWidthCells) continue;
		const col = idx % width;
		const row = (idx - col) / width;
		const neighbors: Array<[number, number]> = [
			[col - 1, row],
			[col + 1, row],
			[col, row - 1],
			[col, row + 1]
		];
		for (const [nc, nr] of neighbors) {
			if (nc < 0 || nr < 0 || nc >= width || nr >= height) continue;
			const ni = nr * width + nc;
			if (grids.shoreMask[ni] === 0 || distance[ni] >= 0) continue;
			distance[ni] = d + 1;
			queue[tail++] = ni;
		}
	}
	for (let idx = 0; idx < count; idx += 1) {
		const d = distance[idx];
		if (d > 0 && d <= shoreWidthCells && grids.depthsM[idx] <= depthMaxM) mask[idx] = 1;
	}
	return mask;
}

export function buildIceRimMaskForProfile(
	grids: DecodedTwinGrids,
	profileInput: TwinSeasonProfile
): Uint8Array {
	const ice = profileInput.ice_rim;
	if (!ice.enabled) return new Uint8Array(grids.width * grids.height);
	if (typeof ice.shallow_depth_max_m !== 'number' || typeof ice.shore_width_cells !== 'number') {
		throw new RangeError('enabled ice_rim profile requires shallow_depth_max_m and shore_width_cells');
	}
	return buildIceRimMask(grids, ice.shallow_depth_max_m, ice.shore_width_cells);
}

/** Build water-surface quads for the frozen shallow-shore ice rim. */
export function buildIceRimBuffers(
	grids: DecodedTwinGrids,
	layout: TwinLayout,
	profileInput: TwinSeasonProfile
): TwinIceRimBuffers {
	const mask = buildIceRimMaskForProfile(grids, profileInput);
	let cellCount = 0;
	for (let i = 0; i < mask.length; i += 1) if (mask[i]) cellCount += 1;
	if (cellCount === 0) {
		return { positions: new Float32Array(0), indices: new Uint32Array(0), cellCount: 0 };
	}
	const positions = new Float32Array(cellCount * 4 * 3);
	const indices = new Uint32Array(cellCount * 6);
	let v = 0;
	let ii = 0;
	let base = 0;
	const { width, height } = grids;
	for (let row = 0; row < height; row += 1) {
		for (let col = 0; col < width; col += 1) {
			if (!mask[row * width + col]) continue;
			const x0 = (col / width - 0.5) * layout.sceneWidth;
			const x1 = ((col + 1) / width - 0.5) * layout.sceneWidth;
			const z0 = (row / height - 0.5) * layout.sceneHeight;
			const z1 = ((row + 1) / height - 0.5) * layout.sceneHeight;
			const y = TWIN_ICE_RIM_Y;
			positions[v++] = x0;
			positions[v++] = y;
			positions[v++] = z0;
			positions[v++] = x0;
			positions[v++] = y;
			positions[v++] = z1;
			positions[v++] = x1;
			positions[v++] = y;
			positions[v++] = z0;
			positions[v++] = x1;
			positions[v++] = y;
			positions[v++] = z1;
			indices[ii++] = base;
			indices[ii++] = base + 1;
			indices[ii++] = base + 2;
			indices[ii++] = base + 2;
			indices[ii++] = base + 1;
			indices[ii++] = base + 3;
			base += 4;
		}
	}
	return { positions, indices, cellCount };
}

/** Mean world center of real water cells (fallback origin when empty). */
export function waterCentroidWorld(
	grids: DecodedTwinGrids,
	layout: TwinLayout
): { x: number; z: number; cells: number } {
	let sumX = 0;
	let sumZ = 0;
	let cells = 0;
	for (let row = 0; row < grids.height; row += 1) {
		for (let col = 0; col < grids.width; col += 1) {
			if (grids.shoreMask[row * grids.width + col] === 0) continue;
			sumX += ((col + 0.5) / layout.width - 0.5) * layout.sceneWidth;
			sumZ += ((row + 0.5) / layout.height - 0.5) * layout.sceneHeight;
			cells += 1;
		}
	}
	return cells > 0 ? { x: sumX / cells, z: sumZ / cells, cells } : { x: 0, z: 0, cells: 0 };
}

/** Concentric surface ripple rings for spring. */
export function buildRippleSpecs(
	profileInput: TwinSeasonProfile,
	baseRadius: number
): TwinRippleSpec[] {
	const ripples = profileInput.surface_ripples;
	if (!ripples || !ripples.enabled) return [];
	assertPositive(baseRadius, 'ripple baseRadius');
	if (
		!Number.isInteger(ripples.ring_count) ||
		ripples.ring_count < 0 ||
		ripples.ring_count > TWIN_MAX_RIPPLES
	) {
		throw new RangeError(`ripple ring_count ${ripples.ring_count} outside 0..${TWIN_MAX_RIPPLES}`);
	}
	const specs: TwinRippleSpec[] = [];
	const spacing = baseRadius * 0.62;
	for (let i = 0; i < ripples.ring_count; i += 1) {
		specs.push({
			radius: baseRadius + i * spacing,
			ringWidth: Math.max(0.22, baseRadius * 0.075),
			phase: i * 0.78,
			opacity: Math.max(0.16, 0.44 - i * 0.045)
		});
	}
	return specs;
}

/** Subtle static/motion ripple pulse factors (bounded). */
export function ripplePulse(timeSeconds: number, phase: number): { scale: number; opacity: number } {
	assertFinite(timeSeconds, 'ripple timeSeconds');
	assertFinite(phase, 'ripple phase');
	return {
		scale: 1 + Math.sin(timeSeconds * 1.1 + phase) * 0.075,
		opacity: 0.78 + Math.sin(timeSeconds * 1.4 + phase) * 0.22
	};
}

/** Deterministic V-formation bird slots for the active season mode. */
export function buildFlockBirdSpecs(profileInput: TwinSeasonProfile): TwinFlockBirdSpec[] {
	const birds = profileInput.birds;
	if (!Number.isInteger(birds.flock_count) || birds.flock_count < 0) {
		throw new RangeError('birds.flock_count must be a non-negative integer');
	}
	if (!Number.isInteger(birds.birds_per_flock) || birds.birds_per_flock < 0) {
		throw new RangeError('birds.birds_per_flock must be a non-negative integer');
	}
	const total = birds.flock_count * birds.birds_per_flock;
	if (total > TWIN_MAX_FLOCK_BIRDS) {
		throw new RangeError(`flock bird total ${total} exceeds ${TWIN_MAX_FLOCK_BIRDS}`);
	}
	if (total === 0) return [];
	if (!['spring_arrival', 'summer_glide', 'migrating_v_flock', 'wintering_waterfowl_only'].includes(birds.mode)) {
		throw new RangeError(`unknown bird mode: ${String(birds.mode)}`);
	}
	const wingSpan = birds.wing_span_scene_units ?? 1.9;
	assertPositive(wingSpan, 'birds wing span');
	const spacing = wingSpan * 1.1;
	const specs: TwinFlockBirdSpec[] = [];
	for (let flock = 0; flock < birds.flock_count; flock += 1) {
		for (let bird = 0; bird < birds.birds_per_flock; bird += 1) {
			let offsetX = 0;
			let offsetY = 0;
			let offsetZ = 0;
			if (bird > 0) {
				const rank = Math.floor((bird + 1) / 2);
				const side = bird % 2 === 1 ? -1 : 1;
				offsetX = -rank * spacing;
				offsetY = (side * rank) * 0.08;
				offsetZ = side * rank * spacing * 0.72;
			}
			specs.push({
				flockIndex: flock,
				birdIndex: bird,
				offsetX,
				offsetY,
				offsetZ,
				phase: flock * 2.17 + bird * 0.73
			});
		}
	}
	return specs;
}

/**
 * Tapered 6-triangle wing billboard mesh (3 triangles per wing).
 * Vertices are non-indexed in the XY plane; z=0.
 */
export function buildTaperedWingGeometryBuffers(wingSpan = 1): TwinTaperedWingGeometry {
	assertPositive(wingSpan, 'wingSpan');
	const positions = new Float32Array(TWIN_WING_TRIANGLE_COUNT * 3 * 3);
	let p = 0;
	const push = (x: number, y: number): void => {
		positions[p++] = x;
		positions[p++] = y;
		positions[p++] = 0;
	};
	for (const side of [-1, 1] as const) {
		const rootTop: [number, number] = [0, 0.55 * wingSpan];
		const rootBottom: [number, number] = [0, -0.45 * wingSpan];
		const midLead: [number, number] = [side * 0.30 * wingSpan, 0.26 * wingSpan];
		const midTrail: [number, number] = [side * 0.25 * wingSpan, -0.12 * wingSpan];
		const tip: [number, number] = [side * 0.50 * wingSpan, 0.06 * wingSpan];
		// Inner leading wing
		push(rootTop[0], rootTop[1]);
		push(midLead[0], midLead[1]);
		push(midTrail[0], midTrail[1]);
		// Outer tapered tip
		push(midLead[0], midLead[1]);
		push(tip[0], tip[1]);
		push(midTrail[0], midTrail[1]);
		// Inner trailing wing to tail
		push(rootTop[0], rootTop[1]);
		push(midTrail[0], midTrail[1]);
		push(rootBottom[0], rootBottom[1]);
	}
	return {
		positions,
		triangleCount: TWIN_WING_TRIANGLE_COUNT,
		vertexCount: TWIN_WING_TRIANGLE_COUNT * 3,
		wingSpan
	};
}

/**
 * Write bird world transforms into a preallocated `count * 6` Float32Array:
 * [x, y, z, scale, roll, 0]. Flock billboards stay in the profile bounds.
 */
export function writeFlockBirdTransforms(
	profileInput: TwinSeasonProfile,
	area: TwinSeasonSceneArea,
	timeSeconds: number,
	out: Float32Array
): Float32Array {
	assertFinite(timeSeconds, 'flock timeSeconds');
	assertArea(area);
	const specs = buildFlockBirdSpecs(profileInput);
	const required = specs.length * TWIN_FLOCK_TRANSFORM_STRIDE;
	if (out.length < required) {
		throw new RangeError(`flock output buffer ${out.length} < required ${required}`);
	}
	if (specs.length === 0) return out;
	const width = area.maxX - area.minX;
	const depth = area.maxZ - area.minZ;
	const height = area.maxY - area.minY;
	const mode = profileInput.birds.mode;
	const wingSpan = profileInput.birds.wing_span_scene_units ?? 1.9;
	const marginX = width * 0.12;
	const speed =
		mode === 'migrating_v_flock' ? 0.032 : mode === 'summer_glide' ? 0.046 : 0.055;
	const flockCount = profileInput.birds.flock_count;
	const phaseShift = mode === 'migrating_v_flock' ? 0.42 : 0.2;
	for (let i = 0; i < specs.length; i += 1) {
		const spec = specs[i];
		const flock = spec.flockIndex;
		const direction = flock % 2 === 0 ? 1 : -1;
		const flockProgress = mod(timeSeconds * speed + flock * phaseShift, 1);
		const lane = flockCount > 1 ? 0.32 + (flock / (flockCount - 1)) * 0.38 : 0.48;
		const cx =
			direction > 0
				? area.minX + marginX + flockProgress * (width - marginX * 2)
				: area.maxX - marginX - flockProgress * (width - marginX * 2);
		const cz =
			area.minZ + depth * lane + Math.sin(timeSeconds * 0.7 + flock * 1.7) * depth * 0.04;
		const cy =
			area.minY +
			height * (mode === 'migrating_v_flock' ? 0.66 : 0.72) +
			Math.sin(timeSeconds * 1.1 + flock * 2.1) * height * 0.025;
		const x = cx + direction * spec.offsetX;
		const y = cy + spec.offsetY + Math.sin(timeSeconds * 2.4 + spec.phase) * 0.18;
		const z = cz + spec.offsetZ;
		const scale = wingSpan * (0.94 + 0.06 * Math.sin(timeSeconds * 1.6 + spec.phase));
		const roll =
			Math.sin(timeSeconds * 4.2 + spec.phase) * (mode === 'migrating_v_flock' ? 0.32 : 0.22) +
			direction * 0.1;
		const offset = i * TWIN_FLOCK_TRANSFORM_STRIDE;
		out[offset] = clamp(x, area.minX, area.maxX);
		out[offset + 1] = clamp(y, area.minY, area.maxY);
		out[offset + 2] = clamp(z, area.minZ, area.maxZ);
		out[offset + 3] = scale;
		out[offset + 4] = roll;
		out[offset + 5] = 0;
	}
	return out;
}

/** Convenience profile lookup kept in this module for callers that only import weather. */
export function weatherProfileFor(season: string): TwinSeasonProfile {
	return resolveSeasonProfile(season);
}
