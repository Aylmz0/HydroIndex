#!/usr/bin/env node
/**
 * Issue #1 E1 performance & visitor-copy regression against the BUILT dist/
 * served by FastAPI with HYDROINDEX_SERVE_UI=1 (production-like, no dev mode).
 *
 * Checks:
 *  - 5+ consecutive client-side lake switches with one persistent WebGL context
 *    (no full document reload, warm cached switch faster than cold switch).
 *  - Idle rAF/draw calls settle to 0 when stationary/paused, reduced-motion,
 *    offscreen, backgrounded and 2D fallback/data view; motion toggle animates
 *    then returns to 0 when paused.
 *  - Bounded JS heap growth after warm-up (LRU cache keeps <=2 decoded lakes).
 *  - /ikiz/1 default DOM and opened tooltip contain no banned jargon; machine
 *    provenance only appears after expanding TechnicalDetails.
 *
 * Environment: HYDROINDEX_BASE_URL (default http://127.0.0.1:8765),
 * HYDROINDEX_SHOT_DIR (default packages/web-ui/screenshots/e1-perf),
 * HYDROINDEX_SHOT_PREFIX (default "e1-perf").
 */
import { chromium } from 'playwright';
import { createHash } from 'node:crypto';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { findBannedJargon } from '../src/lib/copy.ts';

const pkgRoot = join(dirname(fileURLToPath(import.meta.url)), '..');
const SHOT_DIR = process.env.HYDROINDEX_SHOT_DIR || join(pkgRoot, 'screenshots', 'e1-perf');
const PREFIX = process.env.HYDROINDEX_SHOT_PREFIX || 'e1-perf';
const BASE = process.env.HYDROINDEX_BASE_URL || 'http://127.0.0.1:8765';
const DESKTOP = { width: 1440, height: 900 };
const MOBILE = { width: 390, height: 844 };
const failures = [];
const checks = [];
const shotRecords = [];
const metrics = {
	base: BASE,
	shotsDir: SHOT_DIR,
	switches: [],
	idle: {},
	heap: {},
	copy: {},
	screenshots: []
};

mkdirSync(SHOT_DIR, { recursive: true });

function check(name, ok, detail = '') {
	const line = `${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ` — ${detail}` : ''}`;
	checks.push(line);
	console.log(line);
	if (!ok) failures.push(`${name}${detail ? ` — ${detail}` : ''}`);
}

async function launch() {
	try {
		return await chromium.launch({
			args: ['--enable-unsafe-swiftshader', '--enable-precise-memory-info']
		});
	} catch (e1) {
		const exe = process.env.CHROMIUM_PATH || '/usr/bin/chromium';
		console.log(`bundled chromium launch failed (${e1.message.split('\n')[0]}); trying ${exe}`);
		return await chromium.launch({
			executablePath: exe,
			args: ['--enable-unsafe-swiftshader', '--enable-precise-memory-info', '--no-sandbox']
		});
	}
}

async function addPerfInstrumentation(ctx) {
	await ctx.addInitScript(() => {
		const perf = {
			rafCalls: 0,
			drawCalls: 0,
			contexts: new Set(),
			errors: [],
			csp: []
		};
		window.__perf = perf;
		window.__perfReset = () => {
			perf.rafCalls = 0;
			perf.drawCalls = 0;
		};
		window.__perfRead = () => ({
			rafCalls: perf.rafCalls,
			drawCalls: perf.drawCalls,
			contextCount: perf.contexts.size
		});
		const origRaf = window.requestAnimationFrame.bind(window);
		window.requestAnimationFrame = (cb) =>
			origRaf((ts) => {
				perf.rafCalls += 1;
				return cb(ts);
			});
		const origGetContext = HTMLCanvasElement.prototype.getContext;
		HTMLCanvasElement.prototype.getContext = function (type, ...args) {
			const ctx = origGetContext.call(this, type, ...args);
			if (typeof type === 'string' && type.startsWith('webgl') && ctx) {
				perf.contexts.add(ctx);
			}
			return ctx;
		};
		for (const proto of [
			window.WebGLRenderingContext?.prototype,
			window.WebGL2RenderingContext?.prototype
		]) {
			if (!proto) continue;
			for (const name of [
				'drawArrays',
				'drawElements',
				'drawArraysInstanced',
				'drawElementsInstanced',
				'drawRangeElements'
			]) {
				const orig = proto[name];
				if (typeof orig !== 'function') continue;
				proto[name] = function (...args) {
					perf.drawCalls += 1;
					return orig.apply(this, args);
				};
			}
		}
		document.addEventListener('securitypolicyviolation', (event) => {
			perf.csp.push({
				directive: event.violatedDirective,
				blocked: event.blockedURI
			});
		});
	});
}

async function newTrackedPage(browser, { mobile = false, reducedMotion = null, forceFallback = false } = {}) {
	const ctx = await browser.newContext({
		viewport: mobile ? MOBILE : DESKTOP,
		isMobile: mobile,
		hasTouch: mobile,
		deviceScaleFactor: mobile ? 2 : 1,
		...(reducedMotion ? { reducedMotion } : {})
	});
	await addPerfInstrumentation(ctx);
	if (forceFallback) {
		await ctx.addInitScript(() => {
			const orig = HTMLCanvasElement.prototype.getContext;
			HTMLCanvasElement.prototype.getContext = function (type, ...args) {
				if (typeof type === 'string' && type.startsWith('webgl')) return null;
				return orig.call(this, type, ...args);
			};
		});
	}
	const page = await ctx.newPage();
	const problems = [];
	page.on('pageerror', (error) => problems.push(`pageerror: ${error.message}`));
	page.on('console', (msg) => {
		if (msg.type() === 'error') problems.push(`console.error: ${msg.text()}`);
	});
	return { ctx, page, problems };
}

async function waitForLake(page, id, timeout = 30000) {
	await page.waitForFunction(
		(expected) => {
			const main = document.querySelector('[data-testid="twin-page"]');
			const stage = document.querySelector('[data-testid="twin-diorama"]');
			return (
				main &&
				Number(main.getAttribute('data-lake-id')) === expected &&
				main.getAttribute('data-load-state') === 'ready' &&
				stage &&
				Number(stage.getAttribute('data-water-body-id')) === expected &&
				stage.getAttribute('data-render-mode') === 'webgl'
			);
		},
		id,
		{ timeout }
	);
}

async function waitForSettle(page, ms = 600) {
	await page.waitForTimeout(ms);
	await page.evaluate(() => window.__perfReset?.());
}

async function idleWindow(page, ms = 1000) {
	await page.waitForTimeout(ms);
	return page.evaluate(() => window.__perfRead?.());
}

async function shot(page, name) {
	const buf = await page.screenshot();
	const file = join(SHOT_DIR, `${PREFIX}-${name}.png`);
	writeFileSync(file, buf);
	const sha256 = createHash('sha256').update(buf).digest('hex');
	shotRecords.push({ name, file, bytes: buf.length, sha256 });
	return file;
}

async function heapBytes(page, cdp) {
	await cdp.send('HeapProfiler.collectGarbage');
	return page.evaluate(() => performance.memory?.usedJSHeapSize ?? 0);
}

async function waitForScene(page, id, timeout = 30000) {
	await page.waitForFunction(
		(expected) =>
			Number(
				document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-scene-body-id')
			) === expected,
		id,
		{ timeout }
	);
}

async function switchLake(page, id) {
	await page.evaluate(() => performance.clearMeasures('twin-bundle-load'));
	const t0 = Date.now();
	await page.selectOption('#twin-lake-picker', String(id));
	await waitForLake(page, id);
	const dataMs = Date.now() - t0;
	const bundleLoadMs = await page.evaluate(
		() => performance.getEntriesByName('twin-bundle-load').at(-1)?.duration ?? -1
	);
	await waitForScene(page, id);
	const sceneMs = Date.now() - t0;
	return { dataMs, bundleLoadMs, sceneMs };
}

async function testTwinPerf(browser) {
	const { ctx, page, problems } = await newTrackedPage(browser);
	const resp = await page.goto(`${BASE}/ikiz/1`, { waitUntil: 'domcontentloaded', timeout: 60000 });
	check('twin /ikiz/1 HTTP 200', resp?.status() === 200, `status=${resp?.status()}`);
	await waitForLake(page, 1);
	await waitForScene(page, 1);
	// Positive proof the static startup frame actually reached the GPU before
	// measuring the idle window (an idle 0/0 check alone would pass on a blank canvas).
	await page.waitForFunction(
		() => (window.__perfRead?.().drawCalls ?? 0) > 0,
		null,
		{ timeout: 10000 }
	);
	const firstFrame = await page.evaluate(() => window.__perfRead?.());
	metrics.idle.firstFrame = firstFrame;
	check(
		'twin startup static frame renders (drawCalls > 0)',
		firstFrame.drawCalls > 0 && firstFrame.contextCount === 1,
		JSON.stringify(firstFrame)
	);
	await waitForSettle(page, 900);

	// Copy cleanliness on the default visitor DOM (collapsed technical details).
	const defaultText = await page.evaluate(() => document.body.innerText);
	const defaultBanned = findBannedJargon(defaultText);
	check('twin default DOM has zero banned jargon', defaultBanned.length === 0, defaultBanned.join(', '));
	const removedPhrases = [
		'Rejim WebGL ortografik',
		'kanıtsız +',
		'Düşey abartı',
		'statik katalog',
		'çevrimdışı katalog',
		'salt okunur yerel',
		'Lego düzeneği'
	];
	const leakedPhrases = removedPhrases.filter((phrase) => defaultText.includes(phrase));
	check('twin default DOM removed listed engineering jargon', leakedPhrases.length === 0, leakedPhrases.join(', '));
	const optionTexts = await page.locator('#twin-lake-picker option').allTextContents();
	check(
		'twin lake picker options omit (#id) suffixes',
		optionTexts.length > 0 && optionTexts.every((text) => !/\(#\d+\)/.test(text)),
		optionTexts.slice(0, 2).join(' | ')
	);
	const techCollapsed = await page.evaluate(() => ({
		open: document.querySelector('[data-testid="twin-technical-details"]')?.hasAttribute('open') ?? null,
		body: Boolean(document.querySelector('[data-testid="twin-technical-details-body"]'))
	}));
	check(
		'twin technical details collapsed by default (body not in DOM)',
		techCollapsed.open === false && techCollapsed.body === false,
		JSON.stringify(techCollapsed)
	);
	metrics.copy.defaultBanned = defaultBanned;

	// Hover tooltip copy check (hover canvas center / nearby points until visible).
	const canvas = page.locator('[data-testid="twin-canvas"]');
	const box = await canvas.boundingBox();
	let tooltipVisible = false;
	if (box) {
		for (const [fx, fy] of [
			[0.5, 0.5],
			[0.45, 0.55],
			[0.55, 0.45],
			[0.6, 0.55],
			[0.4, 0.5],
			[0.5, 0.62]
		]) {
			await page.mouse.move(box.x + box.width * fx, box.y + box.height * fy);
			await page.waitForTimeout(180);
			tooltipVisible = await page.evaluate(
				() =>
					document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-tooltip-visible') === 'true'
			);
			if (tooltipVisible) break;
		}
	}
	const tooltipText = tooltipVisible
		? await page.locator('[data-testid="twin-hover-tooltip"]').innerText()
		: '';
	const tooltipBanned = tooltipVisible ? findBannedJargon(tooltipText) : [];
	check('twin opened hover tooltip visible', tooltipVisible, tooltipVisible ? '' : 'no canvas pick');
	check(
		'twin opened tooltip has zero banned jargon',
		tooltipVisible && tooltipBanned.length === 0,
		tooltipBanned.join(', ')
	);
	metrics.copy.tooltipBanned = tooltipBanned;
	// Move pointer off canvas so hover state settles before idle measurement.
	await page.mouse.move(5, 5);
	await waitForSettle(page, 700);

	// Stationary default (motion opt-in paused): 0 rAF / 0 GPU draws.
	const idleDefault = await idleWindow(page, 1000);
	metrics.idle.static = idleDefault;
	check(
		'twin stationary idle rAF = 0 and GPU draws = 0',
		idleDefault.rafCalls === 0 && idleDefault.drawCalls === 0,
		JSON.stringify(idleDefault)
	);
	check(
		'twin single WebGL context while warm',
		idleDefault.contextCount <= 1,
		`contexts=${idleDefault.contextCount}`
	);
	await shot(page, 'ikiz-1-idle');

	// Motion toggle animates, pause settles back to 0.
	await page.click('[data-testid="twin-motion-toggle"]');
	await page.waitForTimeout(250);
	await page.evaluate(() => window.__perfReset?.());
	const motionActive = await idleWindow(page, 700);
	metrics.idle.motionActive = motionActive;
	check(
		'twin motion-enabled loop renders smoothly',
		motionActive.rafCalls > 0 && motionActive.drawCalls > 0,
		JSON.stringify(motionActive)
	);
	await page.click('[data-testid="twin-motion-toggle"]');
	await waitForSettle(page, 500);
	const motionPaused = await idleWindow(page, 800);
	metrics.idle.motionPaused = motionPaused;
	check(
		'twin paused motion settles to 0 rAF / 0 draws',
		motionPaused.rafCalls === 0 && motionPaused.drawCalls === 0,
		JSON.stringify(motionPaused)
	);

	// Issue #6 (E4): the v5 workspace removes the below-the-fold scroll trap, so
	// the old body-scroll offscreen simulation is invalid. The E4-valid pause path
	// is a data view (?gorunum=life): WebGL must stop rAF/GPU draws while motion is
	// enabled, then resume cleanly in the 3D twin view. Scheduler offscreen pause
	// coverage remains unit-tested in renderViewport.test.ts.
	await page.click('[data-testid="twin-motion-toggle"]');
	await page.waitForTimeout(250);
	await page.click('[data-testid="twin-mode-tab-life"]');
	await page.waitForFunction(
		() => document.querySelector('[data-testid="twin-page"]')?.getAttribute('data-workspace-view') === 'life',
		null,
		{ timeout: 5000 }
	);
	await page.waitForTimeout(700);
	await page.evaluate(() => window.__perfReset?.());
	const dataViewPaused = await idleWindow(page, 700);
	metrics.idle.dataViewPaused = dataViewPaused;
	check(
		'twin data view (life) pauses rAF/GPU draws even with motion enabled',
		dataViewPaused.rafCalls === 0 && dataViewPaused.drawCalls === 0,
		JSON.stringify(dataViewPaused)
	);
	await page.click('[data-testid="twin-mode-tab-twin"]');
	await page.waitForFunction(
		() => document.querySelector('[data-testid="twin-page"]')?.getAttribute('data-workspace-view') === 'twin',
		null,
		{ timeout: 5000 }
	);
	await page.waitForTimeout(500);
	await page.click('[data-testid="twin-motion-toggle"]');
	await waitForSettle(page, 500);

	// 8 consecutive client-side lake switches, warm vs cold latency, context count.
	const cdp = await ctx.newCDPSession(page);
	const heapInitial = await heapBytes(page, cdp);
	await page.evaluate(() => {
		window.__perfMarker = 'no-reload';
	});
	const sequence = [5, 1, 5, 1, 17, 1, 17, 1];
	const visited = new Set([1]);
	const cold = [];
	const warm = [];
	for (const id of sequence) {
		const requests = [];
		const onRequest = (request) => {
			if (/\/twin\/lake-\d+\.json$|\/api\/v1\/water-bodies\/\d+\/twin$/.test(request.url())) {
				requests.push(request.url());
			}
		};
		page.on('request', onRequest);
		const elapsed = await switchLake(page, id);
		page.off('request', onRequest);
		const wasCold = !visited.has(id);
		visited.add(id);
		const isWarm = !wasCold;
		(isWarm ? warm : cold).push(elapsed.bundleLoadMs);
		const marker = await page.evaluate(() => ({
			marker: window.__perfMarker,
			url: window.location.pathname,
			perf: window.__perfRead()
		}));
		metrics.switches.push({
			id,
			dataMs: elapsed.dataMs,
			bundleLoadMs: elapsed.bundleLoadMs,
			sceneMs: elapsed.sceneMs,
			cold: wasCold,
			bundleRequests: requests.length,
			marker: marker.marker,
			...marker.perf
		});
		check(
			`switch ${id} client-side no reload (contexts <= 1)`,
			marker.marker === 'no-reload' && marker.url === `/ikiz/${id}` && marker.perf.contextCount <= 1,
			JSON.stringify({ ...elapsed, ...marker })
		);
		check(
			`switch ${id} ${wasCold ? 'cold fetches bundle' : 'warm cache skips bundle fetch'}`,
			wasCold ? requests.length >= 1 : requests.length === 0,
			`bundleRequests=${requests.length}`
		);
	}
	const warmAfterTwo = await heapBytes(page, cdp);
	const heapFinal = await heapBytes(page, cdp);
	await shot(page, 'ikiz-1-after-switches');
	const avg = (arr) => (arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : 0);
	const coldAvg = avg(cold);
	const warmAvg = avg(warm);
	metrics.switchesSummary = { coldAvgMs: coldAvg, warmAvgMs: warmAvg, cold, warm };
	check(
		'warm cached lake switch faster than cold decode switch',
		warm.length >= 3 && warmAvg < coldAvg,
		`coldBundleAvg=${coldAvg.toFixed(2)}ms warmBundleAvg=${warmAvg.toFixed(2)}ms`
	);
	metrics.heap = { initialBytes: heapInitial, afterWarmBytes: warmAfterTwo, finalBytes: heapFinal };
	const growthFromWarm = heapFinal - warmAfterTwo;
	const growthFromStart = heapFinal - heapInitial;
	check(
		'heap growth bounded across 8 lake switches',
		growthFromWarm < 24 * 1024 * 1024 && growthFromStart < 64 * 1024 * 1024,
		`fromWarm=${(growthFromWarm / 1048576).toFixed(2)}MiB fromStart=${(growthFromStart / 1048576).toFixed(2)}MiB`
	);

	// TechnicalDetails expansion is the only allowance for machine provenance.
	await page.click('[data-testid="twin-technical-details"] summary');
	await page.waitForSelector('[data-testid="twin-technical-details-body"]');
	const expanded = await page.evaluate(() => ({
		open: document.querySelector('[data-testid="twin-technical-details"]')?.hasAttribute('open') ?? false,
		body: Boolean(document.querySelector('[data-testid="twin-technical-details-body"]'))
	}));
	check('twin technical details expands on demand', expanded.open && expanded.body, JSON.stringify(expanded));

	const csp = await page.evaluate(() => window.__perf?.csp ?? []);
	check('twin switches zero CSP violations', csp.length === 0, JSON.stringify(csp.slice(0, 2)));
	check('twin switches zero console/page errors', problems.length === 0, problems.slice(0, 3).join(' | '));
	await ctx.close();
}

async function testReducedMotion(browser) {
	const { ctx, page, problems } = await newTrackedPage(browser, { reducedMotion: 'reduce' });
	await page.goto(`${BASE}/ikiz/1`, { waitUntil: 'domcontentloaded', timeout: 60000 });
	await waitForLake(page, 1);
	await waitForScene(page, 1);
	await waitForSettle(page, 900);
	const idle = await idleWindow(page, 1000);
	metrics.idle.reducedMotion = idle;
	check(
		'twin reduced-motion idle rAF = 0 / draws = 0',
		idle.rafCalls === 0 && idle.drawCalls === 0,
		JSON.stringify(idle)
	);
	const reducedNotice = await page.locator('[data-testid="twin-reduced-motion"]').count();
	check('twin reduced-motion notice present', reducedNotice === 1, `count=${reducedNotice}`);
	check('twin reduced-motion zero console/page errors', problems.length === 0, problems.slice(0, 2).join(' | '));
	await ctx.close();
}

async function testFallbackDataView(browser) {
	const { ctx, page, problems } = await newTrackedPage(browser, { forceFallback: true });
	await page.goto(`${BASE}/ikiz/1`, { waitUntil: 'domcontentloaded', timeout: 60000 });
	await page.waitForFunction(
		() => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode') === 'fallback',
		{ timeout: 30000 }
	);
	await waitForSettle(page, 800);
	const idle = await idleWindow(page, 900);
	metrics.idle.dataViewFallback = idle;
	check(
		'twin 2D fallback/data view idle rAF = 0',
		idle.rafCalls === 0 && idle.contextCount === 0,
		JSON.stringify(idle)
	);
	check('twin fallback zero console/page errors', problems.length === 0, problems.slice(0, 2).join(' | '));
	await ctx.close();
}

async function testMobileShot(browser) {
	const { ctx, page, problems } = await newTrackedPage(browser, { mobile: true });
	await page.goto(`${BASE}/ikiz/1`, { waitUntil: 'domcontentloaded', timeout: 60000 });
	await waitForLake(page, 1);
	await waitForScene(page, 1);
	await waitForSettle(page, 800);
	const idle = await idleWindow(page, 700);
	check(
		'twin mobile idle rAF = 0 / draws = 0',
		idle.rafCalls === 0 && idle.drawCalls === 0,
		JSON.stringify(idle)
	);
	await shot(page, 'ikiz-1-mobile-idle');
	check('twin mobile zero console/page errors', problems.length === 0, problems.slice(0, 2).join(' | '));
	await ctx.close();
}

const browser = await launch();
try {
	await testTwinPerf(browser);
	await testReducedMotion(browser);
	await testFallbackDataView(browser);
	await testMobileShot(browser);
} finally {
	await browser.close();
}

metrics.screenshots = shotRecords;
metrics.checks = checks.length;
metrics.failures = failures;
writeFileSync(join(SHOT_DIR, `${PREFIX}-report.json`), JSON.stringify(metrics, null, 2));
console.log('\n--- E1 PERF METRICS ---');
console.log(JSON.stringify(metrics, null, 2));
if (failures.length > 0) {
	console.error(`\n${failures.length} FAILURE(S):`);
	for (const failure of failures) console.error(`  - ${failure}`);
	process.exit(1);
}
console.log(`\nALL ${checks.length} PERF/COPY CHECKS PASS`);
