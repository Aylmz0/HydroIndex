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
