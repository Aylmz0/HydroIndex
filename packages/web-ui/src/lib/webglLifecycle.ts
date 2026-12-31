/**
 * WebGL context lifecycle helpers shared by MapLibre and Pixi hosts.
 *
 * `WEBGL_lose_context.loseContext()` is a diagnostic extension, and Firefox
 * logs a console warning ("WebGL context was lost.") even when a library calls
 * it deliberately during normal teardown. These hosts already dispose their own
 * GPU resources and remove the canvas; hiding only the explicit context-loss
 * extension from the per-context `getExtension` lookup lets the canvas be
 * collected without the spurious warning or an unhandled `webglcontextlost`
 * event during teardown.
 */

type GlContext = WebGLRenderingContext | WebGL2RenderingContext;

const patchedContexts = new WeakSet<object>();

/**
 * Mask `WEBGL_lose_context` on one existing context while leaving every other
 * extension lookup untouched. Idempotent per context instance.
 */
export function suppressExplicitContextLoss<T extends GlContext>(context: T): T {
	if (patchedContexts.has(context)) return context;
	patchedContexts.add(context);
	const originalGetExtension = context.getExtension.bind(context);
	context.getExtension = ((name: string) =>
		name === 'WEBGL_lose_context' ? null : originalGetExtension(name)) as T['getExtension'];
	return context;
}

/**
 * Resolve the context already attached to a canvas (if any) and mask explicit
 * context loss on it. Never creates a new context.
 */
export function suppressCanvasContextLoss(canvas: HTMLCanvasElement): GlContext | null {
	const gl =
		(canvas.getContext('webgl2') as WebGL2RenderingContext | null) ??
		(canvas.getContext('webgl') as WebGLRenderingContext | null);
	return gl ? suppressExplicitContextLoss(gl) : null;
}

/* ============================================================================
 * Pure render-scheduler state machine.
 *
 * The twin stage must never run a perpetual requestAnimationFrame loop while
 * the scene is static, paused, offscreen, hidden or switched to a data view.
 * This module owns the pure dirty/animation gate; the Svelte shell stays a
 * thin imperative adapter around requestAnimationFrame and WebGL.
 * ========================================================================== */

export interface RenderSchedulerState {
	/** A new frame is required (interaction, resize, prop/season change, ...). */
	dirty: boolean;
	/** A requestAnimationFrame callback is currently pending. */
	rafScheduled: boolean;
	/** Continuous seasonal motion (water shimmer, flocks, halo pulse) is on. */
	animating: boolean;
	/** User paused motion (also forced by prefers-reduced-motion). */
	paused: boolean;
	/** Canvas is outside the viewport. */
	offscreen: boolean;
	/** Document is backgrounded/hidden. */
	hidden: boolean;
	/** `prefers-reduced-motion: reduce` is active. */
	reducedMotion: boolean;
	/** Stage is in a non-WebGL data view / fallback mode. */
	dataView: boolean;
	/** Stage was destroyed. */
	disposed: boolean;
}

export type RenderSchedulerAction =
	| { type: 'request' }
	| { type: 'frame' }
	| { type: 'schedule' }
	| { type: 'animating'; value: boolean }
	| { type: 'paused'; value: boolean }
	| { type: 'offscreen'; value: boolean }
	| { type: 'hidden'; value: boolean }
	| { type: 'reduced-motion'; value: boolean }
	| { type: 'data-view'; value: boolean }
	| { type: 'dispose' };

export const IDLE_RENDER_SCHEDULER_STATE: RenderSchedulerState = Object.freeze({
	dirty: false,
	rafScheduled: false,
	animating: false,
	paused: false,
	offscreen: false,
	hidden: false,
	reducedMotion: false,
	dataView: false,
	disposed: false
});

export function createRenderSchedulerState(
	overrides: Partial<RenderSchedulerState> = {}
): RenderSchedulerState {
	return { ...IDLE_RENDER_SCHEDULER_STATE, ...overrides };
}

/** Pure reducer for render-scheduler transitions (returns a fresh state). */
export function reduceRenderScheduler(
	state: RenderSchedulerState,
	action: RenderSchedulerAction
): RenderSchedulerState {
	switch (action.type) {
		case 'request':
			return { ...state, dirty: true };
		case 'frame':
			return { ...state, dirty: false, rafScheduled: false };
		case 'schedule':
			return { ...state, rafScheduled: true };
		case 'animating':
			return { ...state, animating: action.value };
		case 'paused':
			return { ...state, paused: action.value };
		case 'offscreen':
			return { ...state, offscreen: action.value };
		case 'hidden':
			return { ...state, hidden: action.value };
		case 'reduced-motion':
			return { ...state, reducedMotion: action.value };
		case 'data-view':
			return { ...state, dataView: action.value };
		case 'dispose':
			return { ...state, disposed: true, dirty: false, rafScheduled: false, animating: false };
		default: {
			const exhaustive: never = action;
			throw new Error(`render scheduler: unknown action ${JSON.stringify(exhaustive)}`);
		}
	}
}

/** True when a one-off frame should be drawn now. Paused/reduced motion still
 * allow on-demand static frames (startup, drag, zoom, hover, preset, slider);
 * hidden/offscreen/data-view/disposed block rendering. */
export function needsRender(state: RenderSchedulerState): boolean {
	return (
		state.dirty &&
		!state.disposed &&
		!state.offscreen &&
		!state.hidden &&
		!state.dataView
	);
}

/** True when the continuous animation loop may run. */
export function shouldAnimate(state: RenderSchedulerState): boolean {
	return (
		state.animating &&
		!state.disposed &&
		!state.paused &&
		!state.offscreen &&
		!state.hidden &&
		!state.reducedMotion &&
		!state.dataView
	);
}

/** True when a frame must be requested at all (one-off or animation). */
export function shouldRequestFrame(state: RenderSchedulerState): boolean {
	return needsRender(state) || shouldAnimate(state);
}
