import assert from 'node:assert/strict';
import test from 'node:test';
import {
	DESKTOP_MAX_DPR,
	MAX_CANVAS_SIDE_PX,
	MOBILE_MAX_DPR,
	resolveMaxPixelRatio,
	resolveRenderViewport,
	viewportFitsDrawingBuffer
} from './renderViewport.ts';
import {
	createRenderSchedulerState,
	needsRender,
	reduceRenderScheduler,
	shouldAnimate,
	shouldRequestFrame,
	suppressExplicitContextLoss
} from './webglLifecycle.ts';

test('fractional DPR buffers never let Three viewport exceed drawing buffer', () => {
	for (const dpr of [1, 1.1, 1.25, 1.5, 1.75, 2, 2.5]) {
		for (const [w, h] of [
			[1030, 520],
			[1440, 900],
			[390, 844],
			[1029, 519]
		]) {
			const viewport = resolveRenderViewport(w, h, dpr, 2);
			assert.ok(viewportFitsDrawingBuffer(viewport), `${w}x${h}@${dpr}`);
			const threeViewportWidth = Math.round(viewport.renderWidth * viewport.pixelRatio);
			const threeViewportHeight = Math.round(viewport.renderHeight * viewport.pixelRatio);
			const threeCanvasWidth = Math.floor(viewport.renderWidth * viewport.pixelRatio);
			const threeCanvasHeight = Math.floor(viewport.renderHeight * viewport.pixelRatio);
			assert.equal(threeCanvasWidth, viewport.pixelWidth, `canvas width ${w}x${h}@${dpr}`);
			assert.equal(threeCanvasHeight, viewport.pixelHeight, `canvas height ${w}x${h}@${dpr}`);
			assert.equal(threeViewportWidth, viewport.pixelWidth, `viewport width ${w}x${h}@${dpr}`);
			assert.equal(threeViewportHeight, viewport.pixelHeight, `viewport height ${w}x${h}@${dpr}`);
		}
	}
});

test('DPR is clamped into [1, maxPixelRatio] and sizes stay bounded', () => {
	const low = resolveRenderViewport(100, 50, 0.5, 2);
	assert.equal(low.pixelRatio, 1);
	assert.equal(low.pixelWidth, 100);
	const high = resolveRenderViewport(100, 50, 4, 2);
	assert.equal(high.pixelRatio, 2);
	assert.equal(high.pixelWidth, 200);
	const huge = resolveRenderViewport(50000, 50000, 2, 2);
	assert.equal(huge.pixelWidth, MAX_CANVAS_SIDE_PX);
	assert.ok(viewportFitsDrawingBuffer(huge));
	const hidden = resolveRenderViewport(0, -10, 1.25, 2);
	assert.equal(hidden.pixelWidth, 1);
	assert.equal(hidden.pixelHeight, 1);
});

test('invalid DPR inputs fail fast', () => {
	assert.throws(() => resolveRenderViewport(100, 100, Number.NaN, 2), RangeError);
	assert.throws(() => resolveRenderViewport(100, 100, 1, 0), RangeError);
	assert.throws(() => resolveRenderViewport(Number.POSITIVE_INFINITY, 100, 1, 2), RangeError);
});

test('explicit context-loss extension is masked on one context only and idempotently', () => {
	const calls: string[] = [];
	const extension = { loseContext() {} };
	const fakeContext = {
		getExtension(name: string) {
			calls.push(name);
			return name === 'WEBGL_lose_context' ? extension : { name };
		}
	} as unknown as WebGLRenderingContext;
	const once = suppressExplicitContextLoss(fakeContext);
	assert.equal(once, fakeContext);
	suppressExplicitContextLoss(fakeContext);
	assert.equal(fakeContext.getExtension('WEBGL_lose_context'), null);
	assert.equal((fakeContext.getExtension('EXT_texture_filter_anisotropic') as { name?: string })?.name, 'EXT_texture_filter_anisotropic');
	// Original lookup still runs for every non-loss extension and the mask is
	// idempotent (the second call does not wrap again).
	assert.deepEqual(calls, ['EXT_texture_filter_anisotropic']);
});


test('mobile/coarse WebGL DPR caps at 1.5 while desktop keeps 2', () => {
	assert.equal(DESKTOP_MAX_DPR, 2);
	assert.equal(MOBILE_MAX_DPR, 1.5);
	// 390px phone DPR3 -> 1.5 cap, not 2.
	const mobile = resolveRenderViewport(
		390,
		844,
		3,
		resolveMaxPixelRatio({ devicePixelRatio: 3, viewportWidth: 390, coarsePointer: true })
	);
	assert.equal(mobile.pixelRatio, 1.5);
	assert.equal(mobile.pixelWidth, 585);
	assert.equal(mobile.pixelHeight, 1266);
	// Narrow viewport caps even without a coarse pointer hint.
	assert.equal(resolveMaxPixelRatio({ devicePixelRatio: 3, viewportWidth: 390 }), 1.5);
	assert.equal(resolveMaxPixelRatio({ devicePixelRatio: 2, viewportWidth: 768 }), 1.5);
	// Coarse touch laptop/tablet caps regardless of width.
	assert.equal(resolveMaxPixelRatio({ devicePixelRatio: 2, viewportWidth: 1440, coarsePointer: true }), 1.5);
	// Desktop fine pointer keeps <=2.
	const desktop = resolveRenderViewport(
		1440,
		900,
		3,
		resolveMaxPixelRatio({ devicePixelRatio: 3, viewportWidth: 1440, coarsePointer: false })
	);
	assert.equal(desktop.pixelRatio, 2);
	assert.equal(resolveMaxPixelRatio({ devicePixelRatio: 1, viewportWidth: 1440 }), 2);
	// Mobile DPR below cap stays untouched.
	assert.equal(resolveMaxPixelRatio({ devicePixelRatio: 1.25, viewportWidth: 390 }), 1.5);
	const low = resolveRenderViewport(390, 844, 1.25, resolveMaxPixelRatio({ devicePixelRatio: 1.25, viewportWidth: 390 }));
	assert.equal(low.pixelRatio, 1.25);
});

test('resolveMaxPixelRatio rejects invalid inputs', () => {
	assert.throws(() => resolveMaxPixelRatio({ devicePixelRatio: 0, viewportWidth: 390 }), RangeError);
	assert.throws(() => resolveMaxPixelRatio({ devicePixelRatio: 2, viewportWidth: -1 }), RangeError);
	assert.throws(() => resolveMaxPixelRatio({ devicePixelRatio: 2, viewportWidth: 390, mobileMax: 0 }), RangeError);
});

test('render scheduler is idle by default and renders only when dirty and visible', () => {
	let state = createRenderSchedulerState();
	assert.equal(needsRender(state), false);
	assert.equal(shouldAnimate(state), false);
	assert.equal(shouldRequestFrame(state), false);

	state = reduceRenderScheduler(state, { type: 'request' });
	assert.equal(needsRender(state), true);
	assert.equal(shouldRequestFrame(state), true);

	// Frame clears the dirty flag; no animation loop remains scheduled.
	state = reduceRenderScheduler(state, { type: 'frame' });
	assert.equal(needsRender(state), false);
	assert.equal(shouldAnimate(state), false);

	// Hidden, offscreen and data-view states block frames.
	for (const action of [
		{ type: 'hidden', value: true },
		{ type: 'offscreen', value: true },
		{ type: 'data-view', value: true }
	] as const) {
		const blocked = reduceRenderScheduler(
			reduceRenderScheduler(state, { type: 'request' }),
			action
		);
		assert.equal(needsRender(blocked), false, action.type);
		assert.equal(shouldRequestFrame(blocked), false, action.type);
		// Reverting the blocker leaves the pending dirty frame intact.
		const reverted = reduceRenderScheduler(blocked, {
			...action,
			value: false
		} as never);
		assert.equal(needsRender(reverted), true, action.type);
	}
});

test('render scheduler paused allows one-off dirty frames but blocks animation', () => {
	let state = createRenderSchedulerState({ paused: true, animating: true });
	assert.equal(needsRender(state), false);
	assert.equal(shouldAnimate(state), false);
	// Startup/static frame or an interaction while motion is paused still renders once.
	state = reduceRenderScheduler(state, { type: 'request' });
	assert.equal(needsRender(state), true);
	assert.equal(shouldRequestFrame(state), true);
	assert.equal(shouldAnimate(state), false);
	// The one-off frame clears dirty and does not start a continuous loop.
	state = reduceRenderScheduler(state, { type: 'frame' });
	assert.equal(needsRender(state), false);
	assert.equal(shouldAnimate(state), false);
	assert.equal(shouldRequestFrame(state), false);
});

test('render scheduler animates only when enabled and not reduced-motion', () => {
	let state = createRenderSchedulerState({ paused: false, animating: true });
	assert.equal(shouldAnimate(state), true);
	assert.equal(shouldRequestFrame(state), true);
	state = reduceRenderScheduler(state, { type: 'reduced-motion', value: true });
	assert.equal(shouldAnimate(state), false);
	// Reduced motion still allows an on-demand static render.
	state = reduceRenderScheduler(state, { type: 'request' });
	assert.equal(needsRender(state), true);
	assert.equal(shouldRequestFrame(state), true);
	// Offscreen/hidden stop the animation loop even when motion is enabled.
	state = reduceRenderScheduler(
		createRenderSchedulerState({ paused: false, animating: true }),
		{ type: 'offscreen', value: true }
	);
	assert.equal(shouldAnimate(state), false);
	assert.equal(shouldRequestFrame(state), false);
	// Dispose clears pending work permanently.
	state = reduceRenderScheduler(
		reduceRenderScheduler(state, { type: 'request' }),
		{ type: 'dispose' }
	);
	assert.equal(needsRender(state), false);
	assert.equal(shouldAnimate(state), false);
	assert.equal(shouldRequestFrame(state), false);
});
