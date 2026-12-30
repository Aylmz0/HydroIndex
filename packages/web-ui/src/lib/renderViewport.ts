/**
 * Pure WebGL render-viewport sizing math shared by canvas stages.
 *
 * Three.js computes `gl.viewport` from `round(cssSize * pixelRatio)` while the
 * drawing buffer is sized with `floor(cssSize * pixelRatio)`. At fractional
 * device pixel ratios (for example 1.25 or 1.75) that one-pixel mismatch makes
 * Firefox warn that an instanced draw targets a rect smaller than the viewport.
 * Rounding the pixel buffer down first and feeding the exact logical size back
 * (`pixelWidth / pixelRatio`) makes both sides agree for every DPR.
 */

/** Hard upper bound for one drawing-buffer side (WebGL implementations vary). */
export const MAX_CANVAS_SIDE_PX = 16384;

export interface RenderViewport {
	/** Logical CSS size used for camera aspect math. */
	cssWidth: number;
	cssHeight: number;
	/** Clamped device pixel ratio actually used by the renderer. */
	pixelRatio: number;
	/** Integer drawing-buffer size (canvas.width / canvas.height). */
	pixelWidth: number;
	pixelHeight: number;
	/** Logical size handed to `renderer.setSize(..., false)`. */
	renderWidth: number;
	renderHeight: number;
}

function collapseSide(value: number, label: string): number {
	if (!Number.isFinite(value)) throw new RangeError(`${label} must be finite`);
	return Math.min(MAX_CANVAS_SIDE_PX, Math.max(1, Math.floor(value)));
}

function finiteCssSide(value: number, label: string): number {
	if (!Number.isFinite(value)) throw new RangeError(`${label} must be finite`);
	return Math.max(1, value);
}

/**
 * Compute a consistent drawing-buffer + renderer logical size.
 *
 * CSS dimensions are clamped to at least 1px (a hidden/styled-zero canvas still
 * has a valid 1×1 buffer); finite dimensions are required (fail fast).
 */
export function resolveRenderViewport(
	cssWidth: number,
	cssHeight: number,
	devicePixelRatio: number,
	maxPixelRatio: number
): RenderViewport {
	if (!Number.isFinite(devicePixelRatio) || devicePixelRatio <= 0) {
		throw new RangeError('devicePixelRatio must be a positive finite number');
	}
	if (!Number.isFinite(maxPixelRatio) || maxPixelRatio <= 0) {
		throw new RangeError('maxPixelRatio must be a positive finite number');
	}
	const width = finiteCssSide(cssWidth, 'cssWidth');
	const height = finiteCssSide(cssHeight, 'cssHeight');
	const pixelRatio = Math.min(Math.max(devicePixelRatio, 1), maxPixelRatio);
	const pixelWidth = collapseSide(width * pixelRatio, 'pixelWidth');
	const pixelHeight = collapseSide(height * pixelRatio, 'pixelHeight');
	return {
		cssWidth: width,
		cssHeight: height,
		pixelRatio,
		pixelWidth,
		pixelHeight,
		// Add a sub-pixel epsilon so `floor(renderWidth * pixelRatio)` and
		// `round(renderWidth * pixelRatio)` both land exactly on pixelWidth even
		// when the division is not representable in binary floating point.
		renderWidth: (pixelWidth + 0.25) / pixelRatio,
		renderHeight: (pixelHeight + 0.25) / pixelRatio
	};
}

/**
 * Whether Three.js's rounded viewport stays inside the actual drawing buffer.
 * Exposed for regression tests and caller assertions.
 */
export function viewportFitsDrawingBuffer(viewport: RenderViewport): boolean {
	const viewportWidth = Math.round(viewport.renderWidth * viewport.pixelRatio);
	const viewportHeight = Math.round(viewport.renderHeight * viewport.pixelRatio);
	return (
		viewportWidth <= viewport.pixelWidth &&
		viewportHeight <= viewport.pixelHeight &&
		viewport.pixelWidth <= MAX_CANVAS_SIDE_PX &&
		viewport.pixelHeight <= MAX_CANVAS_SIDE_PX
	);
}


/** Desktop (fine pointer, wide) WebGL DPR ceiling. */
export const DESKTOP_MAX_DPR = 2;
/** Mobile/touch WebGL DPR ceiling (issue #145: up to 4x cheaper fragment fill). */
export const MOBILE_MAX_DPR = 1.5;
/** Narrow viewport breakpoint matching the mobile/touch CSS glass calibration. */
export const MOBILE_DPR_MAX_WIDTH_PX = 768;

export interface MaxPixelRatioInput {
	devicePixelRatio: number;
	viewportWidth: number;
	coarsePointer?: boolean;
	desktopMax?: number;
	mobileMax?: number;
}

/**
 * Resolve the WebGL pixel-ratio ceiling for the current viewport.
 *
 * Mobile / coarse-pointer viewports (<= 768px or `pointer: coarse`) cap at
 * `min(dpr, 1.5)`; desktop keeps up to `2`. Kept pure so unit tests can lock
 * both branches without a DOM or WebGL context.
 */
export function resolveMaxPixelRatio(input: MaxPixelRatioInput): number {
	const desktopMax = input.desktopMax ?? DESKTOP_MAX_DPR;
	const mobileMax = input.mobileMax ?? MOBILE_MAX_DPR;
	if (!Number.isFinite(input.devicePixelRatio) || input.devicePixelRatio <= 0) {
		throw new RangeError('devicePixelRatio must be a positive finite number');
	}
	if (!Number.isFinite(input.viewportWidth) || input.viewportWidth < 0) {
		throw new RangeError('viewportWidth must be a non-negative finite number');
	}
	if (!Number.isFinite(desktopMax) || desktopMax <= 0) {
		throw new RangeError('desktopMax must be a positive finite number');
	}
	if (!Number.isFinite(mobileMax) || mobileMax <= 0) {
		throw new RangeError('mobileMax must be a positive finite number');
	}
	const isMobile =
		input.coarsePointer === true || input.viewportWidth <= MOBILE_DPR_MAX_WIDTH_PX;
	return isMobile ? Math.min(mobileMax, desktopMax) : desktopMax;
}
