/**
 * Pure geometry for the Twins v5 Tactical Briefing HUD (issue #6, E4).
 *
 * The Three.js stage projects real 3D anchors with `Vector3.project(camera)`
 * and hands screen coordinates in; this module owns the bounded, testable
 * parts: NDC-to-viewport projection, live wing/bar safe bounds, callout
 * clamping, vertical collision avoidance (>= 8px push) and leader geometry.
 *
 * Hard bounds (fail-fast / bounded loops):
 *  - max 5 desktop callouts, max 3 mobile callouts,
 *  - collision solver runs at most 16 passes and never overlaps,
 *  - measured/observed lines are solid 1.2px, modeled lines use dasharray 5 3.
 */

export type BriefingHudKind = 'obs' | 'mod';

export interface TwinSceneAnchor {
	id: string;
	kind: BriefingHudKind;
	x: number;
	y: number;
}

export interface HudRect {
	left: number;
	top: number;
	right: number;
	bottom: number;
	width: number;
	height: number;
}

export interface HudViewport {
	width: number;
	height: number;
}

export interface HudBounds {
	left: number;
	top: number;
	right: number;
	bottom: number;
}

export interface BriefingCalloutPlacement {
	id: string;
	kind: BriefingHudKind;
	x: number;
	y: number;
	width: number;
	height: number;
	side: 'left' | 'right';
	anchorX: number;
	anchorY: number;
	edgeX: number;
	edgeY: number;
	elbowX: number;
	elbowY: number;
}

export interface BriefingHudLayout {
	callouts: BriefingCalloutPlacement[];
	bounds: HudBounds;
	bracketPath: string;
	leaderDash: { obs: null; mod: '5 3' };
}

export const HUD_MAX_DESKTOP = 5;
export const HUD_MAX_MOBILE = 3;
export const HUD_MIN_CALLOUT_GAP_PX = 8;
export const HUD_MAX_COLLISION_ITERATIONS = 16;
export const HUD_CALLOUT_WIDTH_DESKTOP_PX = 186;
export const HUD_CALLOUT_WIDTH_MOBILE_PX = 174;
export const HUD_CALLOUT_HEIGHT_DESKTOP_PX = 76;
export const HUD_CALLOUT_HEIGHT_MOBILE_PX = 76;
export const HUD_ELBOW_LENGTH_PX = 26;
export const HUD_LEADER_DASH = Object.freeze({ obs: null, mod: '5 3' } as const);

export function resolveHudCalloutLimit(isMobile: boolean): number {
	return isMobile ? HUD_MAX_MOBILE : HUD_MAX_DESKTOP;
}

/**
 * Project one NDC result from `THREE.Vector3.project(camera)` into CSS pixels.
 * Rejects non-finite or clipped coordinates (behind camera / outside depth).
 */
export function projectScenePoint(
	point: readonly [number, number, number],
	projectNdc: (x: number, y: number, z: number) => { x: number; y: number; z: number } | null,
	rect: { left: number; top: number; width: number; height: number }
): { x: number; y: number } | null {
	const ndc = projectNdc(point[0], point[1], point[2]);
	if (!ndc) return null;
	if (!Number.isFinite(ndc.x) || !Number.isFinite(ndc.y) || !Number.isFinite(ndc.z)) return null;
	if (ndc.z < -1 || ndc.z > 1) return null;
	if (rect.width <= 0 || rect.height <= 0) return null;
	return {
		x: rect.left + (ndc.x * 0.5 + 0.5) * rect.width,
		y: rect.top + (-ndc.y * 0.5 + 0.5) * rect.height
	};
}

export interface HudSafeBoundsArgs {
	viewport: HudViewport;
	modeBar?: HudRect | null;
	bottomDock?: HudRect | null;
	leftWing?: HudRect | null;
	rightWing?: HudRect | null;
	margin?: number;
}

/** Derive the free stage rectangle from live DOM rects (open wings included). */
export function computeHudSafeBounds(args: HudSafeBoundsArgs): HudBounds {
	const margin = Number.isFinite(args.margin) ? Math.max(0, args.margin ?? 12) : 12;
	const width = Math.max(0, args.viewport.width);
	const height = Math.max(0, args.viewport.height);
	let left = margin;
	let right = width - margin;
	let top = margin;
	let bottom = height - margin;
	if (args.leftWing) left = Math.max(left, args.leftWing.right + margin);
	if (args.rightWing) right = Math.min(right, args.rightWing.left - margin);
	if (args.modeBar) top = Math.max(top, args.modeBar.bottom + margin);
	if (args.bottomDock) bottom = Math.min(bottom, args.bottomDock.top - margin);
	if (right < left) {
		const center = (left + right) / 2;
		left = center;
		right = center;
	}
	if (bottom < top) {
		const center = (top + bottom) / 2;
		top = center;
		bottom = center;
	}
	return { left, top, right, bottom };
}

export function rectsOverlap(
	a: { x: number; y: number; width: number; height: number },
	b: { x: number; y: number; width: number; height: number },
	gap = 0
): boolean {
	return !(
		a.x + a.width + gap <= b.x ||
		a.x >= b.x + b.width + gap ||
		a.y + a.height + gap <= b.y ||
		a.y >= b.y + b.height + gap
	);
}

export interface HudLayoutArgs {
	anchors: readonly TwinSceneAnchor[];
	viewport: HudViewport;
	modeBar?: HudRect | null;
	bottomDock?: HudRect | null;
	leftWing?: HudRect | null;
	rightWing?: HudRect | null;
	isMobile: boolean;
	maxCallouts?: number;
}

function preferredSide(anchor: TwinSceneAnchor): 'left' | 'right' {
	return anchor.id === 'elev' || anchor.id === 'max_depth_obs' ? 'left' : 'right';
}

function clampNumber(value: number, min: number, max: number): number {
	if (max < min) return min;
	return Math.max(min, Math.min(max, value));
}

function buildStageBracketPath(bounds: HudBounds): string {
	const x1 = bounds.left + 4;
	const x2 = bounds.right - 4;
	const y1 = bounds.top + 4;
	const y2 = bounds.bottom - 4;
	if (x2 - x1 < 36 || y2 - y1 < 36) return '';
	const len = 14;
	return [
		`M${x1},${y1 + len} V${y1} H${x1 + len}`,
		`M${x2 - len},${y1} H${x2} V${y1 + len}`,
		`M${x1},${y2 - len} V${y2} H${x1 + len}`,
		`M${x2 - len},${y2} H${x2} V${y2 - len}`
	].join(' ');
}

/**
 * Place up to the bounded callout count without overlapping each other or
 * crossing the live safe bounds. Vertical collisions always resolve with at
 * least `HUD_MIN_CALLOUT_GAP_PX` (8px) separation.
 */
export function computeBriefingHudLayout(args: HudLayoutArgs): BriefingHudLayout {
	const isMobile = args.isMobile;
	const bounds = computeHudSafeBounds({
		viewport: args.viewport,
		modeBar: args.modeBar,
		bottomDock: args.bottomDock,
		leftWing: args.leftWing,
		rightWing: args.rightWing,
		margin: isMobile ? 10 : 12
	});
	const hardLimit = resolveHudCalloutLimit(isMobile);
	const limit = Math.max(
		0,
		Math.min(hardLimit, Number.isFinite(args.maxCallouts) ? Math.trunc(args.maxCallouts ?? hardLimit) : hardLimit)
	);
	const width = isMobile ? HUD_CALLOUT_WIDTH_MOBILE_PX : HUD_CALLOUT_WIDTH_DESKTOP_PX;
	const height = isMobile ? HUD_CALLOUT_HEIGHT_MOBILE_PX : HUD_CALLOUT_HEIGHT_DESKTOP_PX;
	const viewportW = Math.max(0, args.viewport.width);
	const viewportH = Math.max(0, args.viewport.height);
	const safeWidthOk = bounds.right - bounds.left >= width;
	const safeHeightOk = bounds.bottom - bounds.top >= height;
	const placed: Array<{
		x: number;
		y: number;
		width: number;
		height: number;
		id: string;
		kind: BriefingHudKind;
		side: 'left' | 'right';
		anchorX: number;
		anchorY: number;
	}> = [];

	if (safeWidthOk && safeHeightOk) {
		const candidates = args.anchors
			.filter(
				(anchor) =>
					Number.isFinite(anchor.x) &&
					Number.isFinite(anchor.y) &&
					anchor.x >= 0 &&
					anchor.x <= viewportW &&
					anchor.y >= 0 &&
					anchor.y <= viewportH
			)
			.slice(0, limit);

		for (const anchor of candidates) {
			const side = preferredSide(anchor);
			const desiredX =
				side === 'left' ? bounds.left : Math.max(bounds.left, bounds.right - width);
			const x = clampNumber(Math.round(desiredX), bounds.left, bounds.right - width);
			let y = clampNumber(
				Math.round(anchor.y - height / 2),
				bounds.top,
				bounds.bottom - height
			);
			let valid = true;
			for (let iteration = 0; iteration < HUD_MAX_COLLISION_ITERATIONS; iteration += 1) {
				const hit = placed.find((other) =>
					rectsOverlap(
						{ x, y, width, height },
						{ x: other.x, y: other.y, width: other.width, height: other.height },
						HUD_MIN_CALLOUT_GAP_PX
					)
				);
				if (!hit) break;
				const below = hit.y + hit.height + HUD_MIN_CALLOUT_GAP_PX;
				const above = hit.y - height - HUD_MIN_CALLOUT_GAP_PX;
				const belowFits = below + height <= bounds.bottom;
				const aboveFits = above >= bounds.top;
				const preferred = y >= hit.y ? below : above;
				const nextY =
					preferred >= bounds.top && preferred + height <= bounds.bottom
						? preferred
						: belowFits && (y >= hit.y || !aboveFits)
							? below
							: aboveFits
								? above
								: -1;
				if (nextY < 0) {
					valid = false;
					break;
				}
				y = Math.round(nextY);
			}
			if (!valid) continue;
			const collides = placed.some((other) =>
				rectsOverlap(
					{ x, y, width, height },
					{ x: other.x, y: other.y, width: other.width, height: other.height },
					HUD_MIN_CALLOUT_GAP_PX
				)
			);
			if (collides) continue;
			placed.push({
				x,
				y,
				width,
				height,
				id: anchor.id,
				kind: anchor.kind,
				side,
				anchorX: anchor.x,
				anchorY: anchor.y
			});
		}
	}

	const callouts: BriefingCalloutPlacement[] = placed.map((slot) => {
		const edgeX = slot.side === 'left' ? slot.x + slot.width : slot.x;
		const edgeY = slot.y + 28;
		const elbowX = isMobile
			? edgeX
			: slot.side === 'left'
				? edgeX + HUD_ELBOW_LENGTH_PX
				: edgeX - HUD_ELBOW_LENGTH_PX;
		return {
			id: slot.id,
			kind: slot.kind,
			x: slot.x,
			y: slot.y,
			width: slot.width,
			height: slot.height,
			side: slot.side,
			anchorX: slot.anchorX,
			anchorY: slot.anchorY,
			edgeX,
			edgeY,
			elbowX,
			elbowY: edgeY
		};
	});

	return {
		callouts,
		bounds,
		bracketPath: isMobile ? '' : buildStageBracketPath(bounds),
		leaderDash: HUD_LEADER_DASH
	};
}

/** SVG polyline point string for one leader line (mobile uses a direct rule). */
export function formatLeaderPoints(callout: BriefingCalloutPlacement): string {
	const ax = callout.anchorX.toFixed(1);
	const ay = callout.anchorY.toFixed(1);
	if (callout.elbowX === callout.edgeX) {
		return `${ax},${ay} ${callout.edgeX.toFixed(1)},${callout.edgeY.toFixed(1)}`;
	}
	return `${ax},${ay} ${callout.elbowX.toFixed(1)},${callout.elbowY.toFixed(1)} ${callout.edgeX.toFixed(1)},${callout.edgeY.toFixed(1)}`;
}

/** Measured lines are solid; modeled lines are dashed 5 3 (never color-only). */
export function leaderDashArray(kind: BriefingHudKind): string | undefined {
	return kind === 'mod' ? HUD_LEADER_DASH.mod : undefined;
}
