#!/usr/bin/env node
/**
 * Gate 4 production-like verification against the BUILT dist/ served by
 * FastAPI with HYDROINDEX_SERVE_UI=1 (never dev mode, zero Node runtime on VDS).
 *
 * Base URL: HYDROINDEX_BASE_URL (default http://127.0.0.1:8765).
 * Screenshots: HYDROINDEX_SHOT_DIR (default packages/web-ui/screenshots,
 * gitignored); names use HYDROINDEX_SHOT_PREFIX (default "g4").
 * Optional JSON metrics dump: HYDROINDEX_REPORT_JSON.
 *
 * Gate 4 matrix (issue #77, building on the Gate 3 full catalog):
 *  - 1440x900 desktop + 390x844 DPR2 mobile/touch on `/`, `/harita`, `/atlas`,
 *    `/karsilastir`, `/sular/1` (Van soda_lake), `/sular/40` (Sultan wetland),
 *    `/sular/4` (Eğirdir lake), `/sular/35` (Atatürk reservoir),
 *    `/sular/19` (Kızılırmak river), `/sular/34` (Marmara sea).
 *  - Shared nav + bounded picker (keyboard, limit=8), home purpose + real
 *    archetype cards + filtered map, single <main>, strict hashed CSP (no
 *    unsafe-inline/eval in script-src), zero external assets except allowed
 *    Esri tiles on `/` and `/harita`, zero console/pageerror/HTTP>=400/CSP
 *    violations.
 *  - Issue #131 retired the illustrated aiorama: `/sular/[id]` renders a
 *    clean semantic hero (lake name, basin/type/depth honesty summary, depth
 *    evidence link, Dijital ikizi aç →, Karşılaştır →, #veri) with zero legacy
 *    scene canvases/DOM hotspots and zero `/layers/` or `/textures/` fetches.
 *  - 44px targets, KPI/charts/guide/evidence drawer a11y and scientific
 *    honesty assertions remain unchanged.
 *  - KPI/charts/guide/evidence drawer ≤2 clicks, chain fields/links, amber
 *    contradiction counters without averaging, conductivity/salinity
 *    per-property sections, absence/lab + weak same_paper separate panels
 *    (UI contract probe via request interception — the real flagship
 *    snapshot carries zero taxon absence/weak rows), focus trap/Esc/return,
 *    honest empty/retry/404.
 *  - axe-core from the vendored local file (4.10.2) via Playwright evaluate:
 *    WCAG 2.0/2.1/2.2 A/AA + best-practice tags with the WCAG 2.2
 *    `target-size` rule explicitly enabled (min 24x24 CSS px), and
 *    critical/serious must be 0 on every audited state.
 *  - Bookmarkable query state: `/karsilastir?ids=…&prop=…` survives reload
 *    and `/sular/[id]?prop=…` mirrors the active chart property; chart
 *    hover/focus readouts carry value, unit, year/depth and conflict status.
 *  - Performance: page readiness, JS heap and exact network byte groups;
 *    twin WebGL lifecycle is covered by the twin renderer unit suites.
 */
import { chromium } from 'playwright';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, writeFileSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const pkgRoot = join(dirname(fileURLToPath(import.meta.url)), '..');
const repoRoot = join(pkgRoot, '..', '..');
const SHOT_DIR = process.env.HYDROINDEX_SHOT_DIR || join(pkgRoot, 'screenshots');
const PREFIX = process.env.HYDROINDEX_SHOT_PREFIX || 'g4';
const BASE = process.env.HYDROINDEX_BASE_URL || 'http://127.0.0.1:8765';
const BASE_ORIGIN = new URL(BASE).origin;
const AXE_FILE = join(
	repoRoot,
	'packages',
	'web',
	'src',
	'hydroindex_web',
	'static',
	'vendor',
	'axe.min.js'
);

mkdirSync(SHOT_DIR, { recursive: true });

const DESKTOP = { width: 1440, height: 900 };
const MOBILE = { width: 390, height: 844 };
const failures = [];
const metrics = {
	base: BASE,
	shotsDir: SHOT_DIR,
	pages: {},
	axe: [],
	checks: 0
};
const shotRecords = [];

function check(name, ok, detail = '') {
	metrics.checks += 1;
	console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ` — ${detail}` : ''}`);
	if (!ok) failures.push(`${name}${detail ? ` — ${detail}` : ''}`);
}

/**
 * Banned visitor-copy patterns, mirrored from src/lib/copy.ts so the built dist
 * is audited at runtime on every owned route, opened drawer and tooltip.
 */
const VISITOR_BANNED_PATTERNS = [
	/\bpaper_id\b/i,
	/\bpage_no\b/i,
	/\bquote_span\b/i,
	/\bextraction_method\b/i,
	/\bh-A-V\b/,
	/\bregex_[a-z0-9_]+\b/i,
	/\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b/i,
	/\bHydroLAKES\b/i,
	/\bGLOBathy\b/i,
	/\bEMODnet\b/i,
	/\bOSM\b/,
	/\bPDF\b/,
	/\bno_bathymetry\b/i,
	/\bmarine_bathymetry_matched\b/i,
	/\bmodeled_fallback\b/i,
	/\bglobathy_matched\b/i,
	/\bscaled_corroborated\b/i,
	/\bnominal_absent\b/i,
	/\bflow_cross_section\b/i,
	/\bgeospatial_modeled\b/i,
	/\bgeospatial_measured\b/i,
	/\b(?:taxon|feature|trait|environment|unproven|littoral|pelagic|benthic|basin|simulated)\b/i,
	/\bRejim WebGL\b/i,
	/\bWebGL\b/i,
	/\bortografik\b/i,
	/Düşey abartı/i,
	/\bKontur\b/i,
	/statik katalog/i,
	/çevrimdışı katalog/i,
	/\bsalt okunur\b/i,
	/Lego düzeneği/i,
	/\bAPI\b/,
	/\(#\d+\)/
];

function findBannedVisitorJargon(text) {
	const found = new Set();
	// URLs are machine-addressed provenance, not visitor copy.
	const cleaned = String(text ?? '')
		.replace(/DergiPark PDF/g, 'DergiParkBelgesi')
		.replace(/[a-z][a-z0-9+.-]*:\/\/\S+/gi, ' ');
	for (const pattern of VISITOR_BANNED_PATTERNS) {
		const global = new RegExp(pattern.source, pattern.flags.includes('g') ? pattern.flags : `${pattern.flags}g`);
		for (const match of cleaned.matchAll(global)) {
			const token = (match[0] ?? '').trim();
			if (token) found.add(token.toLowerCase());
		}
	}
	return [...found].sort();
}

async function collectVisibleCopy(page, rootSelector = 'body') {
	return page.evaluate((selector) => {
		const root = document.querySelector(selector);
		if (!root) return { text: '', attrs: [] };
		const attrs = [];
		for (const el of root.querySelectorAll('[title],[aria-label],[placeholder],[alt]')) {
			for (const name of ['title', 'aria-label', 'placeholder', 'alt']) {
				const value = el.getAttribute(name);
				if (value) attrs.push(value);
			}
		}
		if (root !== document.body) {
			for (const name of ['title', 'aria-label']) {
				const value = root.getAttribute(name);
				if (value) attrs.push(value);
			}
		}
		// Source quotations and article titles are verbatim citation metadata; audit
		// UI copy, labels, notes and accessible attributes without altering citations.
		const parts = [];
		const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
		let node;
		while ((node = walker.nextNode())) {
			const parent = node.parentElement;
			if (!parent) continue;
			if (parent.closest('blockquote, .ev-title, script, style, noscript, template')) continue;
			const style = window.getComputedStyle(parent);
			if (style.display === 'none' || style.visibility === 'hidden') continue;
			const text = node.nodeValue?.trim();
			if (text) parts.push(text);
		}
		return { text: parts.join('\n'), attrs };
	}, rootSelector);
}

async function checkRouteCopyClean(page, label) {
	const copy = await collectVisibleCopy(page, 'body');
	const banned = findBannedVisitorJargon(`${copy.text}\n${copy.attrs.join('\n')}`);
	check(`${label} zero banned visitor jargon`, banned.length === 0, banned.slice(0, 8).join(','));
}

async function checkDrawerCopyClean(page, label) {
	await expandDrawerTechnicalPanels(page);
	const copy = await collectVisibleCopy(page, '[data-testid="evidence-drawer"]');
	const banned = findBannedVisitorJargon(`${copy.text}\n${copy.attrs.join('\n')}`);
	check(`${label} opened drawer zero banned visitor jargon (incl technical details)`, banned.length === 0, banned.slice(0, 8).join(','));
}

function pngSize(buf) {
	if (buf.slice(12, 16).toString('ascii') !== 'IHDR') return null;
	return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) };
}

async function shot(page, name) {
	const buf = await page.screenshot();
	const file = join(SHOT_DIR, `${name}.png`);
	writeFileSync(file, buf);
	const sha256 = createHash('sha256').update(buf).digest('hex');
	const size = pngSize(buf);
	shotRecords.push({ name, file, bytes: buf.length, sha256, ...size });
	return buf;
}

async function launch() {
	try {
		return await chromium.launch({ args: ['--enable-unsafe-swiftshader'] });
	} catch (e1) {
		const exe = process.env.CHROMIUM_PATH || '/usr/bin/chromium';
		console.log(`bundled chromium launch failed (${e1.message.split('\n')[0]}); trying ${exe}`);
		return await chromium.launch({
			executablePath: exe,
			args: ['--enable-unsafe-swiftshader', '--no-sandbox']
		});
	}
}

function trackPage(page, label, { allowHttp = false } = {}) {
	const state = {
		label,
		allowHttp,
		requests: [],
		responses: [],
		problems: [],
		esri: [],
		docStatus: 0,
		docCsp: ''
	};
	page.on('console', (msg) => {
		if (msg.type() !== 'error') return;
		if (allowHttp && /Failed to load resource/.test(msg.text())) return;
		state.problems.push(`${label} console: ${msg.text().slice(0, 300)}`);
	});
	page.on('pageerror', (err) => {
		state.problems.push(`${label} pageerror: ${String(err).slice(0, 300)}`);
	});
	page.on('requestfailed', (req) => {
		const err = req.failure()?.errorText ?? '';
		if (err.includes('ERR_ABORTED')) return;
		state.problems.push(`${label} requestfailed: ${req.url().slice(0, 200)} ${err}`);
	});
	page.on('request', (req) => state.requests.push(req.url()));
	page.on('response', (res) => {
		const url = res.url();
		const status = res.status();
		const headers = res.headers();
		const bytes = Number(headers['content-length'] || 0) || 0;
		state.responses.push({
			url,
			status,
			bytes,
			ct: headers['content-type'] || ''
		});
		if (url.includes('server.arcgisonline.com')) state.esri.push(status);
		if (status >= 400 && !allowHttp) {
			state.problems.push(`${label} HTTP ${status}: ${url.slice(0, 200)}`);
		}
	});
	return state;
}

async function createContext(browser, { mobile = false, reducedMotion = null, lowGpu = false } = {}) {
	const ctx = await browser.newContext({
		viewport: mobile ? MOBILE : DESKTOP,
		isMobile: mobile,
		hasTouch: mobile,
		deviceScaleFactor: mobile ? 2 : 1,
		...(reducedMotion ? { reducedMotion } : {})
	});
	await ctx.addInitScript(() => {
		window.__hydroCspViolations = [];
		document.addEventListener('securitypolicyviolation', (event) => {
			window.__hydroCspViolations.push({
				directive: event.violatedDirective,
				blocked: event.blockedURI,
				source: event.sourceFile,
				line: event.lineNumber
			});
		});
	});
	void lowGpu;
	return ctx;
}

async function openRoute(
	browser,
	{ path, mobile = false, reducedMotion = null, lowGpu = false, allowHttp = false, label }
) {
	const ctx = await createContext(browser, { mobile, reducedMotion, lowGpu });
	const page = await ctx.newPage();
	const state = trackPage(page, label || path, { allowHttp });
	const resp = await page.goto(`${BASE}${path}`, {
		waitUntil: 'domcontentloaded',
		timeout: 60000
	});
	state.docStatus = resp?.status() ?? 0;
	state.docCsp = resp?.headers()['content-security-policy'] ?? '';
	check(`${state.label} HTTP 200`, state.docStatus === 200, `status=${state.docStatus}`);
	return { ctx, page, state };
}

async function waitFor(page, fn, timeoutMs, label, arg) {
	const t0 = Date.now();
	for (;;) {
		const value = await page.evaluate(fn, arg).catch(() => null);
		if (value) return value;
		if (Date.now() - t0 > timeoutMs) throw new Error(`timeout waiting ${label}`);
		await page.waitForTimeout(100);
	}
}

function directives(csp) {
	const out = {};
	for (const part of (csp || '').split(';')) {
		const trimmed = part.trim();
		if (!trimmed) continue;
		const idx = trimmed.indexOf(' ');
		if (idx < 0) out[trimmed] = '';
		else out[trimmed.slice(0, idx)] = trimmed.slice(idx + 1).trim();
	}
	return out;
}

function validateCsp(csp) {
	const dirs = directives(csp);
	const script = dirs['script-src'] || '';
	const c = {
		defSelf: (dirs['default-src'] || '') === "'self'",
		scriptSelf: /(^| )'self'( |$)/.test(script),
		scriptHash: /'sha256-[A-Za-z0-9+/=]+'/.test(script),
		noUnsafeInlineScript: !/unsafe-inline/.test(script),
		noUnsafeEval: !/unsafe-eval/.test(csp || ''),
		objectNone: dirs['object-src'] === "'none'",
		frameNone: dirs['frame-ancestors'] === "'none'"
	};
	c.ok = Object.values(c).every(Boolean);
	c.summary = `script-src=${script.slice(0, 80)}`;
	return c;
}

async function finishCommon(page, state, routePath, { mobile = false } = {}) {
	const csp = validateCsp(state.docCsp);
	check(`${state.label} strict hashed CSP (no unsafe-inline/eval JS)`, csp.ok, csp.summary);

	const violations = await page.evaluate(() => window.__hydroCspViolations || []);
	check(
		`${state.label} zero CSP violations`,
		violations.length === 0,
		violations.length ? JSON.stringify(violations.slice(0, 3)) : ''
	);

	const external = [
		...new Set(
			state.requests.filter((u) => {
				if (!/^https?:\/\//i.test(u)) return false;
				return new URL(u).origin !== BASE_ORIGIN;
			})
		)
	];
	const allowEsri = routePath === '/' || routePath === '/harita';
	const badExternal = external.filter(
		(u) => !(allowEsri && new URL(u).hostname === 'server.arcgisonline.com')
	);
	check(
		`${state.label} no external assets`,
		badExternal.length === 0,
		badExternal.length ? badExternal.slice(0, 3).map((u) => u.slice(0, 80)).join(',') : `external=${external.length}`
	);
	if (allowEsri) {
		check(
			`${state.label} Esri tile requests 200`,
			state.esri.length > 0 && state.esri.every((s) => s === 200),
			`tiles=${state.esri.length} statuses=${[...new Set(state.esri)].join(',')}`
		);
	}

	const dom = await page.evaluate(() => ({
		mains: document.querySelectorAll('main').length,
		overview: document.documentElement.scrollWidth - window.innerWidth,
		nav: Boolean(document.querySelector('[data-testid="global-nav"]')),
		navLinks: [...document.querySelectorAll('[data-testid="global-nav"] nav a')].map((a) =>
			a.getAttribute('href')
		),
		subnavTwin: Boolean(document.querySelector('main nav a[href="/ikiz"]')),
		navActive: document.querySelector('[data-testid="global-nav"] nav a[aria-current="page"]')?.getAttribute('data-testid') ?? '',
		pickerRole: document.querySelector('#wb-picker-input')?.getAttribute('role') ?? '',
		skipLink: document.querySelector('.skip-link')?.getAttribute('href') ?? '',
		navGeom: (() => {
			const navEl = document.querySelector('[data-testid="global-nav"]');
			const navRect = navEl?.getBoundingClientRect();
			const brand = navEl?.querySelector('.nav-brand')?.getBoundingClientRect();
			const links = navEl?.querySelector('.nav-links')?.getBoundingClientRect();
			const picker = document.querySelector('#wb-picker-input')?.getBoundingClientRect();
			const hit = (a, b) =>
				a && b
					? Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) *
						Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top))
					: 0;
			const linkTargets = [...(navEl?.querySelectorAll('.nav-links a') ?? [])].map((a) => {
				const r = a.getBoundingClientRect();
				return { href: a.getAttribute('href'), w: Math.round(r.width), h: Math.round(r.height) };
			});
			return {
				height: Math.round(navRect?.height ?? 0),
				brandLinksOverlap: hit(brand, links),
				linksPickerOverlap: hit(links, picker),
				brandPickerOverlap: hit(brand, picker),
				pickerWidth: Math.round(picker?.width ?? 0),
				linksBottom: links ? Math.round(links.bottom) : 0,
				pickerTop: picker ? Math.round(picker.top) : 0,
				linkTargets
			};
		})()
	}));
	check(`${state.label} single <main>`, dom.mains === 1, `mains=${dom.mains}`);
	check(`${state.label} no horizontal overflow`, dom.overview <= 1, `delta=${dom.overview}`);
	check(
		`${state.label} shared nav + combobox picker + skip link`,
		dom.nav &&
			dom.pickerRole === 'combobox' &&
			dom.skipLink === '#icerik' &&
			JSON.stringify(dom.navLinks) === JSON.stringify(['/', '/ikiz', '/harita', '/karsilastir', '/atlas']),
		`links=${dom.navLinks.join(',')} picker=${dom.pickerRole} skip=${dom.skipLink}`
	);
	if (['/harita', '/atlas', '/karsilastir'].includes(routePath)) {
		check(
			`${state.label} sub-nav links Dijital İkizler`,
			dom.subnavTwin,
			`active=${dom.navActive}`
		);
	}
	if (mobile) {
		const navG = dom.navGeom;
		check(
			`${state.label} 390px two-row nav clean (brand+links row, full-width picker, zero overlap, >=44px links)`,
			navG.height >= 88 &&
				navG.brandLinksOverlap === 0 &&
				navG.linksPickerOverlap === 0 &&
				navG.brandPickerOverlap === 0 &&
				navG.pickerTop >= navG.linksBottom - 1 &&
				navG.pickerWidth >= 366 &&
				navG.linkTargets.length === 5 &&
				navG.linkTargets.every((t) => t.w >= 44 - 0.5 && t.h >= 44 - 0.5),
			JSON.stringify(navG)
		);
	}
	check(
		`${state.label} zero console/pageerror/HTTP>=400`,
		state.problems.length === 0,
		state.problems.slice(0, 5).join(' | ')
	);
	await checkRouteCopyClean(page, state.label);
	return { csp, external, dom };
}

const axeSource = readFileSync(AXE_FILE, 'utf8');

async function runAxe(page, label) {
	await page.evaluate(() => document.fonts?.ready);
	await page.waitForTimeout(350);
	await page.evaluate(axeSource);
	const result = await page.evaluate(async () => {
		const run = await window.axe.run(document, {
			runOnly: {
				type: 'tag',
				values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice']
			},
			// WCAG 2.2 AA 2.5.8: axe ships target-size disabled by default.
			// Gate 4 audits it on every route and viewport (min 24x24 CSS px).
			rules: { 'target-size': { enabled: true } }
		});
		return {
			version: window.axe.version,
			violations: run.violations.map((v) => ({
				id: v.id,
				impact: v.impact,
				nodes: v.nodes.length,
				targets: v.nodes.slice(0, 4).map((n) => n.target)
			}))
		};
	});
	const criticalSerious = result.violations.filter(
		(v) => v.impact === 'critical' || v.impact === 'serious'
	);
	metrics.axe.push({
		label,
		version: result.version,
		criticalSerious: criticalSerious.length,
		violations: result.violations
	});
	check(
		`axe critical/serious 0 — ${label}`,
		criticalSerious.length === 0,
		criticalSerious.length
			? JSON.stringify(criticalSerious).slice(0, 450)
			: `axe-core ${result.version}`
	);
	return result;
}

function summarizeBytes(responses) {
	const ok = responses.filter((r) => r.status < 400);
	const sum = (predicate) =>
		ok
			.filter((r) => {
				try {
					return predicate(r, new URL(r.url));
				} catch {
					return false;
				}
			})
			.reduce((acc, r) => acc + r.bytes, 0);
	return {
		totalBytes: ok.reduce((acc, r) => acc + r.bytes, 0),
		jsCssBytes: sum((r, u) => u.pathname.startsWith('/_app/')),
		fontsBytes: sum((r, u) => /\.woff2$/.test(u.pathname)),
		apiBytes: sum((r, u) => u.pathname.startsWith('/api/v1/')),
		panoramaAssetBytes: sum(
			(r, u) => u.pathname.startsWith('/layers/') || u.pathname.startsWith('/textures/')
		)
	};
}

async function measurePagePerf(page, state, label, { mobile = false } = {}) {
	const startedAt = Date.now();
	await waitFor(
		page,
		() =>
			Boolean(document.querySelector('[data-testid="lake-hero"]')) &&
			Boolean(document.querySelector('[data-testid="kpi-strip"]')),
		25000,
		`${label} hero + kpi strip`
	);
	const readyMs = Date.now() - startedAt;
	const cdp = await ctxSession(page);
	let metricMap = {};
	if (cdp) {
		try {
			await cdp.send('Performance.enable');
			const cdpMetrics = await cdp.send('Performance.getMetrics');
			metricMap = Object.fromEntries(cdpMetrics.metrics.map((m) => [m.name, m.value]));
			await cdp.detach().catch(() => undefined);
		} catch {
			/* optional CDP metrics */
		}
	}
	const bytes = summarizeBytes(state.responses);
	const summary = {
		label,
		viewport: mobile ? '390x844@2' : '1440x900',
		readyMs,
		heapUsedMB: Number((((metricMap.JSHeapUsedSize ?? 0) / 1048576)).toFixed(2)),
		bytes
	};
	metrics.pages[label] = summary;
	check(`${label} page readiness measured`, typeof summary.readyMs === 'number', `readyMs=${summary.readyMs}`);
	check(
		`${label} zero panorama layer/texture requests`,
		bytes.panoramaAssetBytes === 0,
		`panoramaAssetBytes=${bytes.panoramaAssetBytes}`
	);
	return summary;
}

async function ctxSession(page) {
	try {
		return await page.context().newCDPSession(page);
	} catch {
		return null;
	}
}

async function expandDrawerTechnicalPanels(page) {
	await page.evaluate(() => {
		const drawer = document.querySelector('[data-testid="evidence-drawer"]');
		if (!drawer) return;
		for (const details of drawer.querySelectorAll('details[data-testid="row-technical-details"]')) {
			if (!details.open) details.querySelector('summary')?.click();
		}
	});
	await page.waitForTimeout(150);
}

async function drawerState(page) {
	await expandDrawerTechnicalPanels(page);
	return page.evaluate(() => {
		const drawer = document.querySelector('[data-testid="evidence-drawer"]');
		if (!drawer) return null;
		const rows = [...drawer.querySelectorAll('[data-testid="evidence-row"]')];
		const text = drawer.innerText;
		return {
			role: drawer.getAttribute('role'),
			ariaModal: drawer.getAttribute('aria-modal'),
			rows: rows.length,
			rowText: rows.slice(0, 6).map((r) => r.innerText.replace(/\s+/g, ' ')),
			text,
			hasPaperId: /Makale\s+\d+/.test(text),
			hasPageNo: /Sayfa\s+\d+/.test(text),
			hasQuote: /Alıntı/.test(text),
			hasMethod: /Çıkarım yöntemi/.test(text),
			rawMethods: [...drawer.querySelectorAll('[data-testid="evidence-extraction-method"]')]
				.map((el) => el.getAttribute('data-raw-method') ?? '')
				.filter(Boolean),
			hasArticleLink: Boolean(drawer.querySelector('[data-testid="evidence-article-link"]')),
			hasPdfLink: Boolean(drawer.querySelector('[data-testid="evidence-pdf-link"]')),
			contradictions: [...drawer.querySelectorAll('.nv-contradiction')].map((el) =>
				el.innerText.replace(/\s+/g, ' ')
			),
			conflictSummaries: [...drawer.querySelectorAll('[data-testid="conflict-summary"]')].map((el) =>
				el.textContent.trim()
			),
			compatible: drawer.querySelectorAll('[data-testid="compatible-sources"]').length,
			envSections: [...drawer.querySelectorAll('[data-testid="env-property-section"]')].map((el) => ({
				property: el.dataset.property,
				rows: el.querySelectorAll('[data-testid="evidence-row"]').length,
				summaries: [...el.querySelectorAll('[data-testid="conflict-summary"], [data-testid="property-summary"]')].map(
					(x) => x.textContent.replace(/\s+/g, ' ').trim()
				),
				text: el.innerText.replace(/\s+/g, ' ').slice(0, 500)
			})),
			absencePanel: drawer.querySelector('[data-testid="absence-lab-panel"]')?.innerText.replace(/\s+/g, ' ') ?? null,
			weakPanel: drawer.querySelector('[data-testid="weak-links-panel"]')?.innerText.replace(/\s+/g, ' ') ?? null,
			focusedId: document.activeElement?.id ?? '',
			bodyOverflow: document.body.style.overflow
		};
	});
}

async function focusTrapCheck(page, label) {
	const before = await page.evaluate(() => ({
		active: document.activeElement?.getAttribute('data-testid') ?? document.activeElement?.tagName,
		focusInDrawer: Boolean(document.activeElement?.closest('[data-testid="evidence-drawer"]')),
		drawerOpen: Boolean(document.querySelector('[data-testid="evidence-drawer"]'))
	}));
	check(
		`${label} drawer dialog focus starts inside heading`,
		before.drawerOpen && before.focusInDrawer,
		JSON.stringify(before)
	);
	let trapped = true;
	for (let i = 0; i < 8; i++) {
		await page.keyboard.press('Tab');
		const inside = await page.evaluate(() =>
			Boolean(document.activeElement?.closest('[data-testid="evidence-drawer"]'))
		);
		if (!inside) trapped = false;
	}
	await page.keyboard.press('Shift+Tab');
	const insideBack = await page.evaluate(() =>
		Boolean(document.activeElement?.closest('[data-testid="evidence-drawer"]'))
	);
	check(`${label} drawer focus trap Tab/Shift+Tab`, trapped && insideBack, `tab=${trapped} shift=${insideBack}`);
}

async function closeDrawerWithEscape(page, openerTestId, label) {
	await page.keyboard.press('Escape');
	await waitFor(
		page,
		() => !document.querySelector('[data-testid="evidence-drawer"]'),
		5000,
		`${label} drawer closed`
	);
	if (openerTestId != null) {
		await waitFor(
			page,
			(testid) => {
				const active = document.activeElement;
				return (
					active?.getAttribute('data-testid') === testid ||
					active?.closest(`[data-testid="${testid}"]`) != null
				);
			},
			4000,
			`${label} focus restore`,
			openerTestId
		).catch(() => undefined);
	} else {
		await page.waitForTimeout(350);
	}
	const state = await page.evaluate((testid) => {
		const drawer = document.querySelector('[data-testid="evidence-drawer"]');
		const active = document.activeElement;
		return {
			closed: !drawer,
			restored:
				testid != null &&
				(active?.getAttribute('data-testid') === testid || active?.closest(`[data-testid="${testid}"]`) != null),
			active: active?.getAttribute('data-testid') ?? active?.tagName ?? '',
			overflow: document.body.style.overflow
		};
	}, openerTestId);
	check(
		`${label} drawer Escape closes + focus returns to trigger`,
		state.closed && (openerTestId == null || state.restored),
		JSON.stringify(state)
	);
	return state;
}

async function check44px(page, label) {
	const selectors = [
		'[data-testid="global-nav"] a',
		'#wb-picker-input',
		'[data-testid="veri-jump-link"]',
		'[data-testid="scene-twin-link"]',
		'[data-testid="hero-compare-link"]',
		'[data-testid="depth-evidence-link"]',
		'[data-testid="compare-link"]',
		'[data-testid="twin-link"]',
		'button[data-testid^="kpi-"]',
		'[data-testid^="habitat-filter-"]',
		'[data-testid^="habitat-card-"]'
	];
	const results = await page.evaluate((sels) => {
		const bad = [];
		let checked = 0;
		for (const sel of sels) {
			for (const el of document.querySelectorAll(sel)) {
				const rect = el.getBoundingClientRect();
				if (rect.width === 0 || rect.height === 0) continue;
				checked += 1;
				if (rect.width < 44 - 0.5 || rect.height < 44 - 0.5) {
					bad.push(
						`${sel}:${el.dataset.testid || el.textContent.trim().slice(0, 10)}=${Math.round(rect.width)}x${Math.round(rect.height)}`
					);
				}
			}
		}
		return { checked, bad };
	}, selectors);
	check(
		`${label} 44px touch target matrix`,
		results.bad.length === 0 && results.checked > 10,
		results.bad.length ? results.bad.slice(0, 6).join(', ') : `checked=${results.checked}`
	);
}

async function testHome(browser, mobile) {
	const label = mobile ? 'home-mobile' : 'home-desktop';
	const { ctx, page, state } = await openRoute(browser, { path: '/', mobile, label });
	await waitFor(
		page,
		() =>
			document.querySelectorAll('[data-testid="home-cards"] [data-testid^="home-card-"]').length === 6 &&
			Boolean(document.querySelector('[data-testid="home-twin-strip"]')) &&
			[...document.querySelectorAll('[data-testid^="home-card-"]')].every((card) =>
				/^\/ikiz\/\d+$/.test(card.getAttribute('href') || '')
			),
		30000,
		'home cards + twin manifest'
	);
	// Skip link is first Tab stop.
	await page.keyboard.press('Tab');
	const skipFocus = await page.evaluate(() => ({
		text: document.activeElement?.textContent?.trim() ?? '',
		href: document.activeElement?.getAttribute('href') ?? ''
	}));
	check(
		`${label} first Tab focuses skip link`,
		skipFocus.href === '#icerik' && /İçeriğe geç/i.test(skipFocus.text),
		JSON.stringify(skipFocus)
	);
	await page.evaluate(() => window.scrollTo(0, 0));
	const home = await page.evaluate(() => ({
		title: document.querySelector('[data-testid="home-title"]')?.textContent?.trim() ?? '',
		lede: document.querySelector('.lede')?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
		heroTwinHref: document.querySelector('[data-testid="home-cta-twin"]')?.getAttribute('href') ?? '',
		heroTwinText: document.querySelector('[data-testid="home-cta-twin"]')?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
		heroMapHref: document.querySelector('[data-testid="home-cta-map"]')?.getAttribute('href') ?? '',
		heroAtlasHref: document.querySelector('[data-testid="home-cta-atlas"]')?.getAttribute('href') ?? '',
		twinSummary: document.querySelector('[data-testid="home-twin-summary"]')?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
		twinArchLinks: [...document.querySelectorAll('[data-testid^="home-twin-arch-"]')].map((a) => ({
			href: a.getAttribute('href'),
			text: a.textContent.replace(/\s+/g, ' ').trim()
		})),
		pathLinks: [...document.querySelectorAll('.paths a')].map((a) => a.getAttribute('href')),
		cards: [...document.querySelectorAll('[data-testid^="home-card-"]')].map((card) => ({
			id: card.dataset.testid,
			href: card.getAttribute('href'),
			arch: card.dataset.archetype,
			twinEnabled: card.dataset.twinEnabled,
			twinBadge: card.querySelector('[data-testid^="home-twin-badge-"]')?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
			cta: card.querySelector('.card-cta')?.textContent?.trim() ?? '',
			text: card.textContent.replace(/\s+/g, ' ').trim(),
			legacyPreviews: card.querySelectorAll('.card-preview img').length
		})),
		mapReady:
			document.querySelector('[data-testid="home-map-section"] [data-testid="atlas-root"]')
				?.dataset.mapReady ?? '',
		mapZoom:
			document.querySelector('[data-testid="home-map-section"] [data-testid="atlas-root"]')
				?.dataset.zoom ?? ''
	}));
	check(
		`${label} purpose headline + evidence lede in first view`,
		/kanıtlı atlası/i.test(home.title) && /Her sayı/i.test(home.lede) && /kaynağına ve alıntısına/i.test(home.lede),
		home.title
	);
	check(
		`${label} primary hero CTA + secondary map/atlas links`,
		home.heroTwinHref === '/ikiz' &&
			home.heroTwinText === 'Dijital ikizleri keşfet →' &&
			home.heroMapHref === '/harita' &&
			home.heroAtlasHref === '/atlas',
		`twin=${home.heroTwinHref}:${home.heroTwinText} map=${home.heroMapHref} atlas=${home.heroAtlasHref}`
	);
	check(
		`${label} manifest-driven 52-twin archetype strip`,
		home.twinSummary === '30 Göl · 11 Baraj · 4 Sulak Alan · 3 Akarsu · 4 Deniz' &&
			JSON.stringify(home.twinArchLinks.map((l) => l.href)) ===
				JSON.stringify([
					'/ikiz?archetype=lake',
					'/ikiz?archetype=reservoir',
					'/ikiz?archetype=wetland',
					'/ikiz?archetype=river',
					'/ikiz?archetype=sea'
				]) &&
			home.pathLinks.includes('/ikiz'),
		`summary=${home.twinSummary} links=${home.twinArchLinks.map((l) => l.href).join(',')}`
	);
	check(
		`${label} 6 flagship cards [1,42,4,35,67,34] route to /ikiz/{id}`,
		home.cards.length === 6 &&
			JSON.stringify(home.cards.map((card) => card.id)) ===
				JSON.stringify([
					'home-card-1',
					'home-card-42',
					'home-card-4',
					'home-card-35',
					'home-card-67',
					'home-card-34'
				]) &&
			['soda_lake', 'wetland', 'lake', 'reservoir', 'river', 'sea'].every((arch) =>
				home.cards.some((card) => card.arch === arch)
			) &&
			['Van Gölü', 'Kızılırmak Deltası', 'Eğirdir Gölü', 'Atatürk Barajı', 'Fırat', 'Marmara Denizi'].every(
				(name) => home.cards.some((card) => card.text.includes(name))
			) &&
			home.cards.every(
				(card) =>
					card.href === `/ikiz/${card.id.replace('home-card-', '')}` &&
					card.twinEnabled === 'true' &&
					card.twinBadge.length > 0 &&
					card.cta === 'Dijital ikizi aç →' &&
					card.legacyPreviews === 0
			),
		JSON.stringify(home.cards.map((card) => [card.id, card.href, card.arch, card.cta, card.twinBadge, card.legacyPreviews]))
	);
	// Issue #145: embedded Atlas is lazily imported when the map section
	// approaches the viewport; scroll to it before waiting for MapLibre ready.
	await page.locator('[data-testid="home-map-section"]').scrollIntoViewIfNeeded();
	await waitFor(
		page,
		() =>
			document.querySelector('[data-testid="home-map-section"] [data-testid="atlas-root"]')
				?.dataset.mapReady === 'true',
		45000,
		'home embedded map ready'
	);
	const zoom = Number(
		await page.getAttribute(
			'[data-testid="home-map-section"] [data-testid="atlas-root"]',
			'data-zoom'
		)
	);
	const homeZoomMin = mobile ? 3.0 : 4.5;
	check(`${label} filtered embedded atlas zoom>=${homeZoomMin}`, zoom >= homeZoomMin, `zoom=${zoom}`);
	await page.selectOption('#atlas-type', 'wetland');
	await waitFor(
		page,
		() =>
			document.querySelector('[data-testid="atlas-results"]')?.textContent?.includes('Kızılırmak Deltası'),
		20000,
		'home filtered map results'
	);
	const wetlandResults = await page.textContent('[data-testid="atlas-results"]');
	check(
		`${label} wetland filter lists live 52-body wetlands (Kızılırmak/Göksu Deltası)`,
		/Kızılırmak Deltası/.test(wetlandResults ?? '') && /Göksu Deltası/.test(wetlandResults ?? ''),
		(wetlandResults ?? '').replace(/\s+/g, ' ').slice(0, 140)
	);
	const filterReq = state.requests.find(
		(u) =>
			u.includes('/api/v1/water-bodies?') &&
			u.includes('limit=12') &&
			u.includes('type=wetland')
	);
	check(`${label} filtered map bounded API request`, Boolean(filterReq), filterReq || 'missing');
	const bodyText = (await page.textContent('body')) ?? '';
	check(
		`${label} no CartoDB/OSM watermark text`,
		!/carto|openstreetmap/i.test(bodyText),
		''
	);

	await page.evaluate(() => window.scrollTo(0, 0));
	await page.waitForTimeout(250);
	await shot(page, `${PREFIX}-home-${mobile ? 'mobile-390' : 'desktop-1440'}`);

	// Shared nav picker: focus → bounded limit=8, keyboard combobox flow.
	const picker = page.locator('#wb-picker-input');
	await picker.focus();
	await waitFor(
		page,
		() => document.querySelectorAll('[data-testid^="wb-picker-option-"]').length > 0,
		15000,
		'picker options'
	);
	const pickerReq = state.requests
		.filter((u) => u.includes('/api/v1/water-bodies?') && new URL(u).searchParams.get('limit') === '8')
		.at(-1);
	check(`${label} picker request limit=8`, Boolean(pickerReq), pickerReq || 'missing');
	const optionCount = await page.locator('[data-testid^="wb-picker-option-"]').count();
	check(`${label} picker results <=8`, optionCount > 0 && optionCount <= 8, `count=${optionCount}`);
	if (!mobile) {
		await shot(page, `${PREFIX}-home-desktop-1440-picker`);
	}
	await runAxe(page, `${label} picker open`);
	await finishCommon(page, state, '/');

	if (mobile) {
		await picker.press('Escape');
		await page.waitForTimeout(200);
		check(
			`${label} picker Escape closes listbox`,
			(await page.locator('[data-testid="wb-picker-pop"]').count()) === 0,
			''
		);
	} else {
		await picker.fill('Van');
		await waitFor(
			page,
			() => document.querySelector('[data-testid="wb-picker-option-1"]'),
			15000,
			'picker Van option'
		);
		await picker.press('ArrowDown');
		const active = await picker.getAttribute('aria-activedescendant');
		check(`${label} picker ArrowDown sets active option`, Boolean(active), `active=${active}`);
		await Promise.all([
			page.waitForURL(/\/ikiz\/1$/, { timeout: 15000 }).catch(() => null),
			picker.press('Enter')
		]);
		check(
			`${label} picker Enter on Van navigates to /ikiz/1`,
			/\/ikiz\/1$/.test(page.url()),
			page.url()
		);
	}
	await ctx.close();
}

async function testTwinManifestFallback(browser) {
	const label = 'manifest-fallback';
	const ctx = await createContext(browser, { mobile: false });
	const page = await ctx.newPage();
	const state = trackPage(page, label);
	await page.route('**/twin/manifest.json', (route) =>
		route.fulfill({
			status: 200,
			contentType: 'application/json',
			body: JSON.stringify({ schema: 'invalid-manifest' })
		})
	);
	await page.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 60000 });
	await waitFor(
		page,
		() =>
			document.querySelectorAll('[data-testid="home-cards"] [data-testid^="home-card-"]').length === 6 &&
			[...document.querySelectorAll('[data-testid^="home-card-"]')].every((card) =>
				/^\/sular\/\d+$/.test(card.getAttribute('href') || '')
			),
		30000,
		'home cards fallback to /sular'
	);
	const hrefs = await page.evaluate(() =>
		[...document.querySelectorAll('[data-testid^="home-card-"]')].map((c) => c.getAttribute('href'))
	);
	check(
		`${label} non-twin / manifest failure falls back to /sular/{id}`,
		hrefs.length === 6 && hrefs.every((href) => /^\/sular\/\d+$/.test(href || '')),
		hrefs.join(',')
	);
	await page.waitForLoadState('networkidle');
	check(
		`${label} fallback page has no HTTP/console errors`,
		state.problems.length === 0,
		state.problems.slice(0, 4).join(' | ')
	);
	await ctx.close();
}

async function testAtlasRoute(browser, { path, label, waitFn, shotName, checkZoom = false, extra = null }) {
	const results = [];
	for (const mobile of [false, true]) {
		// Each route's `extra` callback may open a drawer; close it before finishCommon.
		const fullLabel = `${label}-${mobile ? 'mobile' : 'desktop'}`;
		const { ctx, page, state } = await openRoute(browser, { path, mobile, label: fullLabel });
		await waitFn(page);
		if (extra) await extra(page, fullLabel, state);
		if (checkZoom) {
			const zoom = Number(await page.getAttribute('[data-testid="atlas-root"]', 'data-zoom'));
			const zoomMin = mobile ? 3.0 : 4.5;
			check(`${fullLabel} map zoom>=${zoomMin}`, zoom >= zoomMin, `zoom=${zoom}`);
		}
		const text = (await page.textContent('body')) ?? '';
		check(`${fullLabel} no CartoDB/OSM watermark`, !/carto|openstreetmap/i.test(text), '');
		if (shotName && !mobile) {
			await page.evaluate(() => window.scrollTo(0, 0));
			await page.waitForTimeout(200);
			await shot(page, `${PREFIX}-${shotName}-desktop-1440`);
		}
		if (shotName && mobile) {
			await page.evaluate(() => window.scrollTo(0, 0));
			await shot(page, `${PREFIX}-${shotName}-mobile-390`);
		}
		await runAxe(page, fullLabel);
		await finishCommon(page, state, path, { mobile });
		results.push({ state, page });
		await ctx.close();
	}
	return results;
}

async function testVanDesktop(browser) {
	const { ctx, page, state } = await openRoute(browser, {
		path: '/sular/1',
		mobile: false,
		label: 'van-desktop'
	});
	await waitFor(
		page,
		() => document.querySelector('[data-testid="lake-title"]')?.textContent?.trim() === 'Van Gölü',
		25000,
		'Van title'
	);
	const pageTitle = await page.title();
	check('van-desktop H1 + <title> Van Gölü', /Van Gölü/.test(pageTitle), pageTitle);

	const hero = await page.evaluate(() => {
		const root = document.querySelector('[data-testid="lake-page"]');
		const heroEl = document.querySelector('[data-testid="lake-hero"]');
		const text = (sel) => document.querySelector(sel)?.textContent?.replace(/\s+/g, ' ').trim() ?? '';
		const link = document.querySelector('[data-testid="depth-evidence-link"]');
		const twin = document.querySelector('[data-testid="scene-twin-link"]');
		const veri = document.querySelector('[data-testid="veri-jump-link"]');
		const compare = document.querySelector('[data-testid="hero-compare-link"]');
		const twinRect = twin?.getBoundingClientRect();
		const veriRect = veri?.getBoundingClientRect();
		return {
			root: { ...root.dataset },
			heroPresent: Boolean(heroEl),
			heroText: heroEl?.innerText.replace(/\s+/g, ' ').trim() ?? '',
			title: text('[data-testid="lake-title"]'),
			summary: text('[data-testid="lake-summary"]'),
			bands: text('[data-testid="depth-bands"]'),
			note: text('[data-testid="axis-note"]'),
			deepestBadge: text('[data-testid="deepest-badge"]'),
			linkHref: link?.getAttribute('href') ?? '',
			linkText: link?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
			twinHref: twin?.getAttribute('href') ?? '',
			twinText: twin?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
			twinVisible: Boolean(twinRect && twinRect.width > 0 && twinRect.height > 0 && twinRect.top < window.innerHeight),
			twinMin: twinRect ? Math.min(twinRect.width, twinRect.height) : 0,
			veriHref: veri?.getAttribute('href') ?? '',
			veriMin: veriRect ? Math.min(veriRect.width, veriRect.height) : 0,
			compareHref: compare?.getAttribute('href') ?? '',
			compareText: compare?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
			legacySceneNodes: document.querySelectorAll(
				'[data-testid="scene-stage"], [data-testid="scene-track"], [data-testid="scene-host"], [data-testid="entity-layer"], [data-testid="depth-hud"], canvas'
			).length,
			overflow: document.documentElement.scrollWidth - window.innerWidth
		};
	});
	check(
		'van-desktop clean semantic hero (no legacy aiorama scene/canvas/hotspots)',
		hero.heroPresent && hero.legacySceneNodes === 0 && hero.overflow <= 1,
		JSON.stringify({
			hero: hero.heroPresent,
			legacy: hero.legacySceneNodes,
			overflow: hero.overflow
		})
	);
	check(
		'van-desktop hero lake name + basin/type/depth summary',
		hero.title === 'Van Gölü' &&
			/TUZLU GÖL|GÖL/i.test(hero.summary) &&
			/Van/i.test(hero.heroText) &&
			/Kanıtlı en derin 460 m/.test(hero.summary),
		`${hero.title} | ${hero.summary}`
	);
	check(
		'van-desktop starts scaled_corroborated with 0–115 / 115–299 / 299–460 m bands',
		hero.root.depthBand === 'scaled' &&
			hero.root.depthRegime === 'scaled_corroborated' &&
			hero.root.axisMode === 'scaled_corroborated' &&
			/0–115 m/.test(hero.bands) &&
			/115–299 m/.test(hero.bands) &&
			/299–460 m/.test(hero.bands) &&
			/Ölçek: kanıtlı en derin 460 m/.test(hero.note) &&
			hero.deepestBadge === '',
		`${hero.root.depthRegime} ${hero.bands}`
	);
	check(
		'van-desktop depth evidence link Turkish paper/page/method labels',
		hero.linkHref === 'https://dergipark.org.tr/tr/pub/bitlisfen/article/545926' &&
			/^Kanıt: 460 m · Sayfa 2 · Metin kalıbı eşleştirmesi$/.test(hero.linkText) &&
			!/\/makaleler\//.test(hero.linkHref),
		`${hero.linkHref} ${hero.linkText}`
	);
	check(
		'van-desktop above-the-fold Dijital ikizi aç + Karşılaştır + #veri links (44px)',
		hero.twinHref === '/ikiz/1' &&
			hero.twinText === 'Dijital ikizi aç →' &&
			hero.twinVisible &&
			hero.twinMin >= 44 - 0.5 &&
			hero.veriHref === '#veri' &&
			hero.veriMin >= 44 - 0.5 &&
			hero.compareHref === '/karsilastir?ids=1' &&
			hero.compareText === 'Karşılaştır →',
		JSON.stringify(hero)
	);

	await page.locator('[data-testid="veri-jump-link"]').click();
	await page.waitForTimeout(450);
	const veriJump = await page.evaluate(() => {
		const r = document.querySelector('[data-testid="lake-data"]')?.getBoundingClientRect();
		return r ? Math.round(r.top) : null;
	});
	check(
		'van-desktop #veri jump reaches the scientific dossier',
		veriJump != null && veriJump < 400,
		`top=${veriJump}`
	);

	const perf = await measurePagePerf(page, state, 'van-desktop', { mobile: false });
	check('van-desktop perf measured', perf.readyMs >= 0, `readyMs=${perf.readyMs}`);
	await shot(page, `${PREFIX}-van-desktop-1440-hero`);
	await page.evaluate(() => window.scrollTo(0, 0));

	// KPI strip + evidence drawer (1 click), chain fields/links, focus trap, Escape return.
	await waitFor(
		page,
		() => document.querySelectorAll('button[data-testid^="kpi-"]').length >= 5,
		15000,
		'Van KPI strip'
	);
	const kpiCount = await page.locator('button[data-testid^="kpi-"]').count();
	check('van-desktop KPI strip 5 evidence buttons', kpiCount === 5, `count=${kpiCount}`);
	await page.locator('[data-testid="kpi-depth"]').click();
	await waitFor(page, () => document.querySelector('[data-testid="evidence-drawer"]'), 10000, 'KPI drawer');
	await waitFor(
		page,
		() => document.querySelectorAll('[data-testid="evidence-row"]').length > 0,
		10000,
		'KPI drawer rows'
	);
	await page.waitForTimeout(250);
	const depthDrawer = await drawerState(page);
	await checkDrawerCopyClean(page, 'van-desktop depth');
	check(
		'van-desktop KPI depth drawer ≤2 clicks with evidence chain',
		depthDrawer.rows > 0 &&
			depthDrawer.hasPaperId &&
			depthDrawer.hasPageNo &&
			depthDrawer.hasQuote &&
			depthDrawer.hasMethod &&
			depthDrawer.hasArticleLink &&
			/110906/.test(depthDrawer.text) &&
			/pattern-v1/.test(depthDrawer.rawMethods.join(',')) &&
			/Metin kalıbı eşleştirmesi/.test(depthDrawer.text),
		`rows=${depthDrawer.rows} articleLink=${depthDrawer.hasArticleLink} pdfLink=${depthDrawer.hasPdfLink} rawMethods=${depthDrawer.rawMethods.join(',')}`
	);
	check(
		'van-desktop drawer role/aria-modal + scroll lock',
		depthDrawer.role === 'dialog' && depthDrawer.ariaModal === 'true',
		`role=${depthDrawer.role} modal=${depthDrawer.ariaModal}`
	);
	await runAxe(page, 'van-desktop drawer depth');
	await focusTrapCheck(page, 'van-desktop');
	await shot(page, `${PREFIX}-van-desktop-1440-drawer-kpi`);
	await closeDrawerWithEscape(page, 'kpi-depth', 'van-desktop');

	// Conflicts KPI: amber counters, no averaging, truncated honest note.
	await page.locator('[data-testid="kpi-conflicts"]').click();
	await waitFor(
		page,
		() => document.querySelectorAll('[data-testid="conflict-summary"]').length > 0,
		12000,
		'conflicts drawer'
	);
	await page.waitForTimeout(300);
	const conflictDrawer = await drawerState(page);
	await checkDrawerCopyClean(page, 'van-desktop conflicts');
	const summaries = conflictDrawer.conflictSummaries;
	check(
		'van-desktop conflicts drawer counters N kaynak · M uyumlu · K çelişkili',
		summaries.length > 0 &&
			summaries.every((s) => /^\d+ kaynak · \d+ uyumlu · \d+ çelişkili$/.test(s)) &&
			conflictDrawer.contradictions.length > 0 &&
			/Değerler ortalanmaz/.test(conflictDrawer.text) &&
			!/ortalama değer/i.test(conflictDrawer.text),
		summaries.slice(0, 3).join(' | ')
	);
	check(
		'van-desktop conflicts drawer honest truncation note',
		/122/.test(conflictDrawer.text) && /50/.test(conflictDrawer.text) && /sınır/.test(conflictDrawer.text),
		conflictDrawer.text.slice(0, 180).replace(/\s+/g, ' ')
	);
	await shot(page, `${PREFIX}-van-desktop-1440-drawer-conflicts`);
	await runAxe(page, 'van-desktop drawer conflicts');
	await closeDrawerWithEscape(page, 'kpi-conflicts', 'van-desktop');

	// Charts: temporal points, outlier badge/axis, depth empty; click point opens drawer.
	await page.locator('[data-testid="temporal-heading"]').scrollIntoViewIfNeeded();
	await page.waitForTimeout(300);
	await page.selectOption('[data-testid="trend-property-select"]', 'temperature');
	await waitFor(
		page,
		() => document.querySelector('[data-testid="temporal-plot"] [data-testid^="temporal-point-"]'),
		15000,
		'Van temporal points'
	);
	const chart = await page.evaluate(() => ({
		points: document.querySelectorAll('[data-testid="temporal-plot"] button[data-testid^="temporal-point-"]').length,
		outlierBadge: document.querySelector('[data-testid="temporal-outlier-badge"]')?.textContent?.trim() ?? '',
		outlierStrip: document.querySelectorAll('[data-testid="temporal-outlier-strip"] button').length,
		figcaption: document.querySelector('[data-testid="temporal-heading"] ~ figure figcaption')?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
		table: document.querySelectorAll('details.table-wrap table').length,
		depthEmpty: document.querySelector('[data-testid="depth-empty"]')?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
		conflictBadge: document.querySelector('[data-testid="temporal-conflict-badge"]')?.textContent?.trim() ?? ''
	}));
	check(
		'van-desktop temporal chart outlier disclosure + semantic table',
		chart.points > 0 &&
			/uç değer/.test(chart.outlierBadge) &&
			chart.outlierStrip > 0 &&
			chart.table >= 1 &&
			/Şekil/i.test(chart.figcaption),
		`points=${chart.points} outlier="${chart.outlierBadge}" strip=${chart.outlierStrip} table=${chart.table}`
	);
	check(
		'van-desktop depth chart honest empty (depth_m NULL no bathymetry)',
		/link_note|Derinlik|derinlik bağı/i.test(chart.depthEmpty) &&
			/kayıtta yok|üretilmez|bağı/i.test(chart.depthEmpty),
		chart.depthEmpty.slice(0, 140)
	);
	const firstPoint = page.locator('[data-testid="temporal-plot"] button[data-testid^="temporal-point-"]').first();
	await firstPoint.focus();
	await page.waitForTimeout(150);
	const focusReadout = (await page.textContent('[data-testid="temporal-readout"]')) ?? '';
	check(
		'van-desktop chart focus readout exact value/unit/year before click',
		/: .+ · \d{4}/.test(focusReadout) && !/Noktaya gelin/.test(focusReadout),
		focusReadout.slice(0, 140)
	);
	const conflictPoint = page.locator('[data-testid="temporal-plot"] button.conflict').first();
	if ((await conflictPoint.count()) > 0) {
		await conflictPoint.focus();
		await page.waitForTimeout(150);
		const conflictReadout = (await page.textContent('[data-testid="temporal-readout"]')) ?? '';
		check(
			'van-desktop conflict point readout marks conflicting source',
			/çelişkili kaynak/.test(conflictReadout),
			conflictReadout.slice(0, 140)
		);
	}
	const compareHref = await page.getAttribute('[data-testid="compare-link"]', 'href');
	check(
		'van-desktop direct compare entry links ?ids=1',
		compareHref === '/karsilastir?ids=1',
		String(compareHref)
	);
	const optionValues = await page.$$eval('#trend-property option', (opts) =>
		opts.map((opt) => opt.getAttribute('value') ?? '')
	);
	const altProp = optionValues.find((value) => value && value !== 'temperature');
	if (altProp) {
		await page.selectOption('[data-testid="trend-property-select"]', altProp);
		await page.waitForLoadState('networkidle');
		const syncedUrl = page.url();
		check('van-desktop ?prop= syncs chart selection', syncedUrl.includes(`prop=${altProp}`), syncedUrl);
		await page.goto(syncedUrl, { waitUntil: 'networkidle' });
		await waitFor(
			page,
			() => document.querySelector('#trend-property'),
			20000,
			'trend select after URL reload'
		);
		const restoredProp = await page.inputValue('#trend-property');
		check(
			'van-desktop ?prop= survives reload (bookmarkable)',
			restoredProp === altProp,
			`restored=${restoredProp} expected=${altProp}`
		);
		await page.selectOption('[data-testid="trend-property-select"]', 'temperature');
		await page.waitForTimeout(200);
	}
	await firstPoint.click();
	await waitFor(page, () => document.querySelector('[data-testid="evidence-drawer"]'), 10000, 'chart point drawer');
	await waitFor(
		page,
		() => document.querySelectorAll('[data-testid="evidence-row"]').length > 0,
		10000,
		'chart drawer rows'
	);
	const pointDrawer = await drawerState(page);
	await checkDrawerCopyClean(page, 'van-desktop chart point');
	check(
		'van-desktop chart point opens evidence drawer ≤2 clicks',
		pointDrawer.rows > 0 && pointDrawer.hasPaperId && pointDrawer.hasPageNo && pointDrawer.hasQuote && pointDrawer.hasMethod,
		`rows=${pointDrawer.rows}`
	);
	await closeDrawerWithEscape(page, null, 'van-desktop chart');

	// Habitat guide filters + entity drawer (env:ph), no averaging.
	await page.locator('[data-testid="habitat-guide"]').scrollIntoViewIfNeeded();
	await page.locator('[data-testid="habitat-filter-K0"]').click();
	await page.waitForTimeout(300);
	const guideK0 = await page.evaluate(
		() => document.querySelectorAll('[data-testid^="habitat-card-"]').length
	);
	check('van-desktop habitat guide K0 filter shows evidenced cards', guideK0 > 0, `cards=${guideK0}`);
	await page.locator('[data-testid="habitat-filter-all"]').click();
	await page.locator('[data-testid="habitat-card-env:ph"]').click();
	await waitFor(page, () => document.querySelector('[data-testid="evidence-drawer"]'), 10000, 'entity drawer');
	await waitFor(
		page,
		() => document.querySelectorAll('[data-testid="evidence-row"]').length > 0,
		10000,
		'entity drawer rows'
	);
	await page.waitForTimeout(300);
	const envDrawer = await drawerState(page);
	await checkDrawerCopyClean(page, 'van-desktop env entity');
	check(
		'van-desktop env entity drawer ≤2 clicks + chain fields',
		envDrawer.rows > 0 &&
			envDrawer.hasPaperId &&
			envDrawer.hasPageNo &&
			envDrawer.hasQuote &&
			envDrawer.hasMethod &&
			envDrawer.envSections.some((section) => section.property === 'ph'),
		`rows=${envDrawer.rows} props=${envDrawer.envSections.map((s) => s.property).join(',')}`
	);
	check(
		'van-desktop env conflicts keep amber counters, no averaging',
		envDrawer.contradictions.length > 0 &&
			envDrawer.conflictSummaries.every((s) => /^\d+ kaynak · \d+ uyumlu · \d+ çelişkili$/.test(s)) &&
			/Değerler ortalanmaz/.test(envDrawer.text),
		envDrawer.conflictSummaries.slice(0, 2).join(' | ')
	);
	await closeDrawerWithEscape(page, 'habitat-card-env:ph', 'van-desktop entity');

	await runAxe(page, 'van-desktop dossier');
	await finishCommon(page, state, '/sular/1');
	await ctx.close();
}

async function testVanMobile(browser) {
	const { ctx, page, state } = await openRoute(browser, {
		path: '/sular/1',
		mobile: true,
		label: 'van-mobile'
	});
	await waitFor(
		page,
		() => document.querySelector('[data-testid="lake-title"]')?.textContent?.trim() === 'Van Gölü',
		25000,
		'Van mobile title'
	);
	await waitFor(
		page,
		() => Boolean(document.querySelector('[data-testid="lake-hero"]')) && Boolean(document.querySelector('[data-testid="kpi-strip"]')),
		25000,
		'Van mobile hero + kpi'
	);
	check(
		'van-mobile DPR2 context',
		(await page.evaluate(() => window.devicePixelRatio)) === 2,
		String(await page.evaluate(() => window.devicePixelRatio))
	);
	const mobileHero = await page.evaluate(() => {
		const twin = document.querySelector('[data-testid="scene-twin-link"]');
		const veri = document.querySelector('[data-testid="veri-jump-link"]');
		const rect = twin?.getBoundingClientRect();
		const veriRect = veri?.getBoundingClientRect();
		return {
			title: document.querySelector('[data-testid="lake-title"]')?.textContent?.trim() ?? '',
			twinHref: twin?.getAttribute('href') ?? '',
			twinMin: rect ? Math.min(rect.width, rect.height) : 0,
			veriMin: veriRect ? Math.min(veriRect.width, veriRect.height) : 0,
			legacySceneNodes: document.querySelectorAll(
				'[data-testid="scene-stage"], [data-testid="scene-host"], [data-testid="entity-layer"], canvas'
			).length,
			overflow: document.documentElement.scrollWidth - window.innerWidth
		};
	});
	check(
		'van-mobile clean hero + 44px Dijital ikizi aç/#veri + no legacy scene/no overflow',
		mobileHero.title === 'Van Gölü' &&
			mobileHero.twinHref === '/ikiz/1' &&
			mobileHero.twinMin >= 44 - 0.5 &&
			mobileHero.veriMin >= 44 - 0.5 &&
			mobileHero.legacySceneNodes === 0 &&
			mobileHero.overflow <= 1,
		JSON.stringify(mobileHero)
	);
	const perf = await measurePagePerf(page, state, 'van-mobile', { mobile: true });
	check('van-mobile perf measured', perf.readyMs >= 0, `readyMs=${perf.readyMs}`);
	await check44px(page, 'van-mobile');
	await shot(page, `${PREFIX}-van-mobile-390-hero`);

	// Mobile drawer bottom sheet.
	await page.locator('[data-testid="kpi-conflicts"]').scrollIntoViewIfNeeded();
	await page.locator('[data-testid="kpi-conflicts"]').click();
	await waitFor(
		page,
		() => document.querySelectorAll('[data-testid="conflict-summary"]').length > 0,
		12000,
		'Van mobile conflicts drawer'
	);
	await page.waitForTimeout(300);
	await checkDrawerCopyClean(page, 'van-mobile conflicts');
	await shot(page, `${PREFIX}-van-mobile-390-drawer`);
	await runAxe(page, 'van-mobile drawer conflicts');
	await closeDrawerWithEscape(page, 'kpi-conflicts', 'van-mobile');

	await page.evaluate(() =>
		document.querySelector('[data-testid="lake-data"]').scrollIntoView({ block: 'start' })
	);
	await page.waitForTimeout(350);
	const dataTop = await page.evaluate(() => ({
		headingVisible: (() => {
			const r = document.querySelector('[data-testid="lake-data-heading"]')?.getBoundingClientRect();
			return Boolean(r && r.top >= 0 && r.top < window.innerHeight);
		})(),
		overflow: document.documentElement.scrollWidth - window.innerWidth
	}));
	check(
		'van-mobile dossier heading reachable without overflow',
		dataTop.headingVisible && dataTop.overflow <= 1,
		JSON.stringify(dataTop)
	);
	await runAxe(page, 'van-mobile dossier');
	await finishCommon(page, state, '/sular/1', { mobile: true });
	await ctx.close();
}

async function testSultan(browser, mobile) {
	const label = mobile ? 'sultan-mobile' : 'sultan-desktop';
	const { ctx, page, state } = await openRoute(browser, {
		path: '/sular/40',
		mobile,
		label
	});
	await waitFor(
		page,
		() => document.querySelector('[data-testid="lake-title"]')?.textContent?.trim() === 'Sultan Sazlığı',
		25000,
		'Sultan title'
	);
	await waitFor(
		page,
		() => Boolean(document.querySelector('[data-testid="lake-hero"]')) && Boolean(document.querySelector('[data-testid="kpi-strip"]')),
		25000,
		'Sultan hero + kpi'
	);
	const axis = await page.evaluate(() => {
		const root = document.querySelector('[data-testid="lake-page"]');
		const text = (sel) => document.querySelector(sel)?.textContent?.replace(/\s+/g, ' ').trim() ?? '';
		return {
			root: { ...root.dataset },
			bands: text('[data-testid="depth-bands"]'),
			note: text('[data-testid="axis-note"]'),
			deepestBadge: text('[data-testid="deepest-badge"]'),
			kpiDepth: text('[data-testid="kpi-depth"]'),
			legacySceneNodes: document.querySelectorAll(
				'[data-testid="scene-stage"], [data-testid="scene-host"], [data-testid="entity-layer"], canvas'
			).length,
			overflow: document.documentElement.scrollWidth - window.innerWidth
		};
	});
	check(
		`${label} flow_cross_section percent bands without metre axis`,
		axis.root.depthRegime === 'flow_cross_section' &&
			axis.root.depthBand === 'flow' &&
			axis.bands.includes('%0–25') &&
			axis.bands.includes('%25–65') &&
			axis.bands.includes('%65–100') &&
			!/\d+\s*m/.test(axis.bands) &&
			/Akış kesiti/i.test(axis.note),
		`regime=${axis.root.depthRegime} bands=${axis.bands}`
	);
	check(
		`${label} uncorroborated 0.3 m never becomes metric axis`,
		axis.deepestBadge === '' && /Kanıtlanmamış tekil değer/i.test(axis.kpiDepth),
		`badge=${axis.deepestBadge} kpi=${axis.kpiDepth.slice(0, 120)}`
	);
	check(
		`${label} no legacy aiorama scene/canvas + no overflow`,
		axis.legacySceneNodes === 0 && axis.overflow <= 1,
		`legacy=${axis.legacySceneNodes} overflow=${axis.overflow}`
	);
	const perf = await measurePagePerf(page, state, label, { mobile });
	check(`${label} perf measured`, perf.readyMs >= 0, `readyMs=${perf.readyMs}`);
	if (mobile) await check44px(page, label);
	await shot(page, `${PREFIX}-${label}-${mobile ? '390' : '1440'}-hero`);

	// Honest empty: habitat unproven filter + depth chart + temporal empty (temperature).
	await page.locator('[data-testid="habitat-guide"]').scrollIntoViewIfNeeded();
	await page.locator('[data-testid="habitat-filter-unproven"]').click();
	await waitFor(
		page,
		() => document.querySelector('[data-testid="habitat-filter-empty"]'),
		8000,
		'Sultan empty filter'
	);
	const emptyText = (await page.locator('[data-testid="habitat-filter-empty"]').textContent())?.trim() ?? '';
	check(
		`${label} honest empty habitat filter (no invented taxa)`,
		/Bu filtrede kanıtlı varlık yok/.test(emptyText) && /uydurma/i.test(emptyText),
		emptyText
	);
	await page.locator('[data-testid="habitat-filter-all"]').click();
	await page.selectOption('[data-testid="trend-property-select"]', 'temperature');
	await waitFor(
		page,
		() => document.querySelector('[data-testid="temporal-empty"]'),
		12000,
		'Sultan temporal empty'
	);
	const sultanEmpty = await page.evaluate(() => ({
		temporal: document.querySelector('[data-testid="temporal-empty"]')?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
		depth: document.querySelector('[data-testid="depth-empty"]')?.textContent?.replace(/\s+/g, ' ').trim() ?? ''
	}));
	check(
		`${label} temporal + depth chart honest empty states`,
		/tarihli kanıt satırı kayıtta yok/i.test(sultanEmpty.temporal) &&
			/derinlik bağı kurulu kanıt satırı kayıtta yok/i.test(sultanEmpty.depth),
		`temporal="${sultanEmpty.temporal.slice(0, 80)}" depth="${sultanEmpty.depth.slice(0, 80)}"`
	);

	await page.evaluate(() => window.scrollTo(0, 0));
	await waitFor(page, () => window.scrollY === 0, 5000, 'sultan scroll top');
	await page.waitForTimeout(400);
	await runAxe(page, `${label} dossier`);
	await finishCommon(page, state, '/sular/40', { mobile });
	await ctx.close();
}

async function testEgirdir(browser, mobile) {
	const label = mobile ? 'egirdir-mobile' : 'egirdir-desktop';
	const { ctx, page, state } = await openRoute(browser, {
		path: '/sular/4',
		mobile,
		label
	});
	await waitFor(
		page,
		() => document.querySelector('[data-testid="lake-title"]')?.textContent?.trim() === 'Eğirdir Gölü',
		25000,
		'Eğirdir title'
	);
	await waitFor(
		page,
		() => Boolean(document.querySelector('[data-testid="lake-hero"]')) && Boolean(document.querySelector('[data-testid="kpi-strip"]')),
		25000,
		'Eğirdir hero + kpi'
	);
	const axis = await page.evaluate(() => {
		const root = document.querySelector('[data-testid="lake-page"]');
		return {
			root: { ...root.dataset },
			bands: document.querySelector('[data-testid="depth-bands"]')?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
			legacySceneNodes: document.querySelectorAll(
				'[data-testid="scene-stage"], [data-testid="scene-host"], [data-testid="entity-layer"], canvas'
			).length
		};
	});
	check(
		`${label} corroborated 13.5 m scaled bands`,
		axis.root.depthRegime === 'scaled_corroborated' &&
			axis.bands.includes('0–3,4 m') &&
			axis.bands.includes('3,4–8,8 m') &&
			axis.bands.includes('8,8–13,5 m') &&
			axis.legacySceneNodes === 0,
		axis.bands
	);
	const perf = await measurePagePerf(page, state, label, { mobile });
	check(`${label} perf measured`, perf.readyMs >= 0, `readyMs=${perf.readyMs}`);
	if (mobile) await check44px(page, label);
	await shot(page, `${PREFIX}-${label}-${mobile ? '390' : '1440'}-hero`);

	if (!mobile) {
		// Conductivity/salinity per-property separation. The API's 33 rows begin with
		// 12 conductivity rows, so the 12-row drawer window omits the real salinity
		// row (13th in limit=50). Probe the UI contract with 11 real conductivity
		// rows + the real API salinity row within the same 12-row window.
		const conductivityResp = await (
			await fetch(
				`${BASE}/api/v1/water-bodies/4/habitat/entities/env%3Aconductivity_salinity/evidence?limit=50`
			)
		).json();
		const conductivityRows = conductivityResp.items.filter((i) => i.property_key === 'conductivity');
		const salinityRow = conductivityResp.items.find((i) => i.property_key === 'salinity');
		check(
			'egirdir-desktop real API has both conductivity and salinity rows',
			conductivityRows.length >= 11 && Boolean(salinityRow),
			`conductivity=${conductivityRows.length} salinity=${salinityRow ? 1 : 0}`
		);
		const conductivityPattern =
			/\/api\/v1\/water-bodies\/4\/habitat\/entities\/env(:|%3A)conductivity_salinity\/evidence/;
		await page.route(conductivityPattern, async (route) => {
			const response = await route.fetch();
			const json = await response.json();
			json.items = [...conductivityRows.slice(0, 11), salinityRow];
			json.truncated = true;
			await route.fulfill({ response, json });
		});
		await page.locator('[data-testid="habitat-guide"]').scrollIntoViewIfNeeded();
		await page.locator('[data-testid="habitat-card-env:conductivity_salinity"]').click();
		await waitFor(
			page,
			() => document.querySelectorAll('[data-testid="env-property-section"]').length >= 2,
			12000,
			'Eğirdir conductivity/salinity drawer'
		);
		await page.waitForTimeout(350);
		const props = await drawerState(page);
		await checkDrawerCopyClean(page, 'egirdir-desktop conductivity/salinity');
		const propNames = props.envSections.map((e) => e.property);
		const conductivitySection = props.envSections.find((e) => e.property === 'conductivity');
		const salinitySection = props.envSections.find((e) => e.property === 'salinity');
		check(
			'egirdir-desktop conductivity/salinity per-property separation preserved',
			propNames.includes('conductivity') &&
				propNames.includes('salinity') &&
				Boolean(conductivitySection?.rows) &&
				Boolean(salinitySection?.rows) &&
				[...(conductivitySection?.summaries ?? []), ...(salinitySection?.summaries ?? [])]
					.length >= 2 &&
				props.envSections.every(
					(e) =>
						e.summaries.length > 0 &&
						e.summaries.every((summary) => /^\d+ kaynak · \d+ uyumlu · \d+ çelişkili$/.test(summary))
				) &&
				/Değerler ortalanmaz/.test(props.text),
			JSON.stringify(
				props.envSections.map((e) => ({
					property: e.property,
					rows: e.rows,
					summaries: e.summaries
				}))
			)
		);
		await shot(page, `${PREFIX}-egirdir-desktop-1440-drawer`);
		await runAxe(page, 'egirdir-desktop drawer conductivity/salinity');
		await closeDrawerWithEscape(page, 'habitat-card-env:conductivity_salinity', 'egirdir-desktop');
		await page.unroute(conductivityPattern);

		// UI contract probe: absence/lab + weak same_paper stay in separate panels
		// (real flagship snapshot has zero taxon absence/weak rows, so intercept
		// only this entity evidence response with labelled probe rows).
		const probePattern = /\/api\/v1\/water-bodies\/4\/habitat\/entities\/feature%3Areed_bed\/evidence/;
		await page.route(probePattern, async (route) => {
			const response = await route.fetch();
			const json = await response.json();
			json.other_mention_rows = [
				{
					mention_id: 'probe-absence-lab',
					paper_id: 1,
					page_no: 2,
					quote_span: 'laboratuvar yokluk kaydı — ölçüm değeri değildir',
					extraction_method: 'taxon-mentions-v1',
					mention_type: 'absence',
					link_scope: 'same_page',
					source: 'DergiPark',
					source_label: 'DergiPark',
					evidence_link: '/makaleler/1'
				}
			];
			json.weak_links = [
				{
					mention_id: 'probe-weak-same-paper',
					paper_id: 1,
					page_no: 4,
					quote_span: 'zayıf aynı-makale bağlantısı — ayrı panelde kalır',
					extraction_method: 'taxon-mentions-v1',
					mention_type: 'presence',
					link_scope: 'same_paper',
					source: 'DergiPark',
					source_label: 'DergiPark',
					evidence_link: '/makaleler/1'
				}
			];
			await route.fulfill({ response, json });
		});
		await page.locator('[data-testid="habitat-card-feature:reed_bed"]').click();
		await waitFor(
			page,
			() =>
				document.querySelector('[data-testid="absence-lab-panel"]') &&
				document.querySelector('[data-testid="weak-links-panel"]'),
			12000,
			'Eğirdir separate panels'
		);
		await page.waitForTimeout(300);
		const separated = await drawerState(page);
		await checkDrawerCopyClean(page, 'egirdir-desktop separate panels');
		check(
			'egirdir-desktop absence/lab + weak same-makale separate panels',
			Boolean(separated.absencePanel) &&
				Boolean(separated.weakPanel) &&
				/laboratuvar yokluk/i.test(separated.absencePanel || '') &&
				/zayıf aynı-makale/i.test(separated.weakPanel || '') &&
				/ayrı kayıt panelinde|ayrı panelde/.test(separated.text),
			`absence=${Boolean(separated.absencePanel)} weak=${Boolean(separated.weakPanel)}`
		);
		await shot(page, `${PREFIX}-egirdir-desktop-1440-drawer-separated`);
		await closeDrawerWithEscape(page, 'habitat-card-feature:reed_bed', 'egirdir-desktop separated');
		await page.unroute(probePattern);
		await runAxe(page, 'egirdir-desktop');
	} else {
		await runAxe(page, 'egirdir-mobile');
	}
	await finishCommon(page, state, '/sular/4', { mobile });
	await ctx.close();
}

const CATALOG_ROUTES = [
	{ archetype: 'reservoir', path: '/sular/35', title: 'Atatürk Barajı' },
	{ archetype: 'river', path: '/sular/19', title: 'Kızılırmak' },
	{ archetype: 'sea', path: '/sular/34', title: 'Marmara Denizi' }
];

async function testCatalogArchetype(browser, mobile, spec) {
	const deviceLabel = mobile ? '390' : '1440';
	const label = `${spec.archetype}-${mobile ? 'mobile' : 'desktop'}`;
	const { ctx, page, state } = await openRoute(browser, {
		path: spec.path,
		mobile,
		label
	});
	await waitFor(
		page,
		(title) => document.querySelector('[data-testid="lake-title"]')?.textContent?.trim() === title,
		25000,
		`${spec.archetype} title`,
		spec.title
	);
	await waitFor(
		page,
		() => Boolean(document.querySelector('[data-testid="lake-hero"]')) && Boolean(document.querySelector('[data-testid="kpi-strip"]')),
		25000,
		`${spec.archetype} hero + kpi`
	);
	const stateInfo = await page.evaluate(() => {
		const root = document.querySelector('[data-testid="lake-page"]');
		return {
			hero: Boolean(document.querySelector('[data-testid="lake-hero"]')),
			kpi: Boolean(document.querySelector('[data-testid="kpi-strip"]')),
			legacySceneNodes: document.querySelectorAll(
				'[data-testid="scene-stage"], [data-testid="scene-host"], [data-testid="entity-layer"], canvas'
			).length,
			axisMode: root?.dataset.axisMode ?? '',
			overflow: document.documentElement.scrollWidth - window.innerWidth
		};
	});
	check(
		`${label} clean semantic hero + scientific dossier`,
		stateInfo.hero && stateInfo.kpi && stateInfo.legacySceneNodes === 0 && stateInfo.overflow <= 1,
		JSON.stringify(stateInfo)
	);
	const perf = await measurePagePerf(page, state, label, { mobile });
	check(`${label} perf measured`, perf.readyMs >= 0, `readyMs=${perf.readyMs}`);
	if (mobile) await check44px(page, label);
	await shot(page, `${PREFIX}-${spec.archetype}-${mobile ? 'mobile' : 'desktop'}-${deviceLabel}-hero`);
	await runAxe(page, `${label} dossier`);
	await finishCommon(page, state, spec.path, { mobile });
	await ctx.close();
}

async function testTwinCatalog(browser, mobile) {
	const label = mobile ? 'twin-catalog-mobile' : 'twin-catalog-desktop';
	const { ctx, page, state } = await openRoute(browser, { path: '/ikiz', mobile, label });
	await waitFor(
		page,
		() =>
			document.querySelector('[data-testid="twin-catalog-title"]')?.textContent?.trim() === '52 Dijital İkiz' &&
			document.querySelectorAll('[data-testid="twin-catalog-list"] [data-testid^="twin-catalog-link-"]').length === 52,
		30000,
		'twin catalog ready'
	);
	const catalog = await page.evaluate(() => ({
		title: document.querySelector('[data-testid="twin-catalog-title"]')?.textContent?.trim() ?? '',
		count: document.querySelector('[data-testid="twin-catalog-count"]')?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
		cards: document.querySelectorAll('[data-testid="twin-catalog-list"] [data-testid^="twin-catalog-link-"]').length,
		overflow: document.documentElement.scrollWidth - window.innerWidth
	}));
	check(
		`${label} catalog renders 52 twins with clean count/overflow`,
		catalog.title === '52 Dijital İkiz' &&
			catalog.cards === 52 &&
			catalog.overflow <= 1 &&
			!/çevrimdışı|statik/i.test(catalog.count),
		JSON.stringify(catalog)
	);
	await runAxe(page, `${label} catalog`);
	await finishCommon(page, state, '/ikiz', { mobile });
	await ctx.close();
}

async function testReducedMotion(browser) {
	const { ctx, page, state } = await openRoute(browser, {
		path: '/sular/1',
		mobile: false,
		reducedMotion: 'reduce',
		label: 'van-reduced-motion'
	});
	await waitFor(
		page,
		() =>
			document.querySelector('[data-testid="lake-title"]')?.textContent?.trim() === 'Van Gölü' &&
			Boolean(document.querySelector('[data-testid="lake-hero"]')) &&
			Boolean(document.querySelector('[data-testid="kpi-strip"]')),
		25000,
		'reduced-motion hero + dossier'
	);
	const media = await page.evaluate(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches);
	check('reduced-motion media query active', media === true, `matches=${media}`);
	const clean = await page.evaluate(() => ({
		hero: Boolean(document.querySelector('[data-testid="lake-hero"]')),
		legacySceneNodes: document.querySelectorAll(
			'[data-testid="scene-stage"], [data-testid="scene-host"], [data-testid="entity-layer"], canvas'
		).length
	}));
	check(
		'reduced-motion detail renders clean semantic hero without legacy scene',
		clean.hero && clean.legacySceneNodes === 0,
		JSON.stringify(clean)
	);
	await finishCommon(page, state, '/sular/1');
	await ctx.close();
}

async function testRetryAnd404(browser) {
	// Honest error + retry: first detail request returns 500, retry succeeds on real API.
	const ctx = await createContext(browser, { mobile: false });
	const page = await ctx.newPage();
	const state = trackPage(page, 'egirdir-retry', { allowHttp: true });
	let failedOnce = false;
	await page.route(/\/api\/v1\/water-bodies\/4$/, async (route) => {
		if (!failedOnce) {
			failedOnce = true;
			await route.fulfill({
				status: 500,
				contentType: 'application/json',
				body: JSON.stringify({ detail: 'probe failure' })
			});
			return;
		}
		await route.continue();
	});
	const resp = await page.goto(`${BASE}/sular/4`, { waitUntil: 'domcontentloaded', timeout: 60000 });
	state.docStatus = resp?.status() ?? 0;
	state.docCsp = resp?.headers()['content-security-policy'] ?? '';
	await waitFor(page, () => document.querySelector('[data-testid="load-error"]'), 15000, 'retry load error');
	const errorText = (await page.locator('[data-testid="load-error"]').textContent())?.replace(/\s+/g, ' ').trim() ?? '';
	check(
		'honest API 500 error + retry button',
		/Veri yüklenemedi/.test(errorText) &&
			(await page.locator('[data-testid="load-retry"]').count()) === 1,
		errorText
	);
	await page.locator('[data-testid="load-retry"]').click();
	await waitFor(
		page,
		() =>
			document.querySelector('[data-testid="lake-title"]')?.textContent?.trim() === 'Eğirdir Gölü' &&
			document.querySelector('[data-testid="kpi-strip"]'),
		25000,
		'retry success'
	);
	check('retry recovers to real Eğirdir data', true, 'Eğirdir Gölü + KPI strip');
	check(
		'retry page bounded state clean (expected 500 only)',
		state.problems.length === 0,
		state.problems.slice(0, 4).join(' | ')
	);
	await ctx.close();

	// Unknown water body: honest 404 message.
	const ctx404 = await createContext(browser, { mobile: false });
	const page404 = await ctx404.newPage();
	const state404 = trackPage(page404, 'unknown-404', { allowHttp: true });
	await page404.goto(`${BASE}/sular/999999`, { waitUntil: 'domcontentloaded', timeout: 60000 });
	await waitFor(page404, () => document.querySelector('[data-testid="load-error"]'), 15000, '404 error');
	const text404 = (await page404.locator('[data-testid="load-error"]').textContent())?.replace(/\s+/g, ' ').trim() ?? '';
	check(
		'unknown water body honest 404 message',
		/Bu su kütlesi kayıtta yok \(404\)/.test(text404) && /Haritaya dön/.test(text404),
		text404
	);
	await ctx404.close();
}

async function testTwinWorkspaceE4(browser) {
	const measureGpu = async (page, label) => {
		return page.evaluate((label) => {
			const all = [...document.querySelectorAll('*')];
			const bfEls = all
				.filter((el) => {
					const s = window.getComputedStyle(el);
					return s.backdropFilter && s.backdropFilter !== 'none';
				})
				.map((el) => ({
					tag: el.tagName,
					cls: String(el.className || ''),
					bf: window.getComputedStyle(el).backdropFilter,
					ancestorBf: (() => {
						let p = el.parentElement;
						while (p) {
							const s = window.getComputedStyle(p);
							if (s.backdropFilter && s.backdropFilter !== 'none') return true;
							p = p.parentElement;
						}
						return false;
					})()
				}));
			const blurFilters = all
				.filter((el) => {
					const s = window.getComputedStyle(el);
					return s.filter && s.filter !== 'none' && /blur\(/i.test(s.filter);
				})
				.map((el) => ({ tag: el.tagName, cls: String(el.className || ''), filter: window.getComputedStyle(el).filter }));
			const maxBlur = bfEls.reduce((max, item) => {
				const m = item.bf.match(/blur\(([\d.]+)px\)/);
				return m ? Math.max(max, Number(m[1])) : max;
			}, 0);
			const plumeBokeh = [...document.querySelectorAll('.lg-plume, .lg-bokeh')].map((el) => {
				const s = window.getComputedStyle(el);
				return {
					cls: String(el.className),
					display: s.display,
					animationName: s.animationName
				};
			});
			const floating = ['.twin-callout', '.twin-edge-pill', '.twin-hover-tooltip', '.mobile-bottom-bar', '.mobile-sheet']
				.flatMap((sel) => [...document.querySelectorAll(sel)])
				.map((el) => ({ cls: String(el.className), bf: window.getComputedStyle(el).backdropFilter }));
			const innerRows = ['.twin-card', '.twin-entity-card', '.twin-layer-btn', '.twin-btn', '.twin-select', '.twin-picker', '.twin-detail-toggle']
				.flatMap((sel) => [...document.querySelectorAll(sel)])
				.map((el) => ({ cls: String(el.className), bf: window.getComputedStyle(el).backdropFilter }));
			const navEl = document.querySelector('.global-nav .lg-nav');
			const wingEls = [...document.querySelectorAll('.twin-wing')];
			const modeEl = document.querySelector('.twin-mode-bar');
			const dockEl = document.querySelector('.twin-season-dock');
			return {
				label,
				bfCount: bfEls.length,
				bfEls,
				nestedBfCount: bfEls.filter((x) => x.ancestorBf).length,
				maxBlur,
				blurFilterCount: blurFilters.length,
				blurFilters,
				plumeBokehVisible: plumeBokeh.every((x) => x.display !== 'none'),
				plumeBokehStatic: plumeBokeh.every((x) => x.animationName === 'none'),
				plumeBokehCount: plumeBokeh.length,
				floatingNonZero: floating.filter((x) => x.bf && x.bf !== 'none'),
				innerNonZero: innerRows.filter((x) => x.bf && x.bf !== 'none'),
				rootBlurToken: window
					.getComputedStyle(document.documentElement)
					.getPropertyValue('--twin-webgl-blur')
					.trim(),
				navBf: navEl ? window.getComputedStyle(navEl).backdropFilter : null,
				wingBfs: wingEls.map((el) => window.getComputedStyle(el).backdropFilter),
				modeBf: modeEl ? window.getComputedStyle(modeEl).backdropFilter : null,
				dockBf: dockEl ? window.getComputedStyle(dockEl).backdropFilter : null,
				gpuTier: document.documentElement.dataset.gpuTier ?? ''
			};
		}, label);
	};

	const { ctx, page, state } = await openRoute(browser, {
		path: '/ikiz/1?mevsim=kis',
		mobile: false,
		label: 'e4-desktop'
	});
	await waitFor(
		page,
		() => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode') === 'webgl',
		30000,
		'e4 desktop twin ready'
	);
	await page.evaluate(() => document.fonts?.ready);
	await page.waitForTimeout(700);

	check(
		'e4 desktop twin default IA + 4 mode tabs',
		(await page.getAttribute('[data-testid="twin-page"]', 'data-workspace-view')) === 'twin' &&
			(await page.locator('[data-testid="twin-mode-bar"] [role="tab"]').count()) === 4 &&
			(await page.locator('[data-testid="twin-mode-tab-twin"]').getAttribute('aria-selected')) === 'true',
		''
	);
	const tabLabelsTr = await page.locator('[data-testid="twin-mode-bar"] [role="tab"]').evaluateAll((els) =>
		els.map((el) => ({
			aria: el.getAttribute('aria-label'),
			title: el.getAttribute('title'),
			text: el.innerText.replace(/\s+/g, ' ').trim(),
			svg: Boolean(el.querySelector('svg'))
		}))
	);
	check(
		'e4 desktop TR mode icon labels/tooltips exact + symbol-only tabs',
		JSON.stringify(tabLabelsTr.map((t) => t.aria)) ===
			JSON.stringify(['3B İkiz', 'Katmanlı Yaşam', 'Yıllara Göre Değişim', 'Kaynaklar']) &&
			tabLabelsTr.every((t) => t.title === t.aria && t.svg && t.text === ''),
		JSON.stringify(tabLabelsTr)
	);
	const panelAudit = await page.evaluate(() => {
		const left = document.querySelector('[data-testid="twin-wing-briefing"]');
		const right = document.querySelector('[data-testid="twin-wing-atelier"]');
		const floaters = [...document.querySelectorAll('.twin-wing')].map((el) => ({
			testid: el.getAttribute('data-testid'),
			cls: String(el.className),
			w: el.getBoundingClientRect().width,
			h: el.getBoundingClientRect().height,
			left: el.getBoundingClientRect().left,
			top: el.getBoundingClientRect().top,
			right: el.getBoundingClientRect().right
		}));
		const hide = [...document.querySelectorAll('[data-testid="twin-collapse-briefing"],[data-testid="twin-collapse-atelier"]')].map((el) => {
			const r = el.getBoundingClientRect();
			return {
				text: el.innerText.trim(),
				aria: el.getAttribute('aria-label'),
				title: el.getAttribute('title'),
				svg: Boolean(el.querySelector('svg')),
				w: r.width,
				h: r.height
			};
		});
		const controlButtons = [...document.querySelectorAll('.twin-controls-dock button')].map((el) => {
			const r = el.getBoundingClientRect();
			return {
				testid: el.getAttribute('data-testid'),
				text: el.innerText.trim(),
				aria: el.getAttribute('aria-label'),
				title: el.getAttribute('title'),
				svg: Boolean(el.querySelector('svg')),
				w: r.width,
				h: r.height
			};
		});
		const leftControls = left?.querySelector('.twin-controls');
		const oldLeft = {
			hasBack: /Bilimsel dosya/.test(left?.innerText ?? ''),
			hasSwitcher: Boolean(left?.querySelector('[data-testid="twin-switcher"]')),
			hasTitle: left?.querySelector('.hud-title[data-testid="twin-title"]')?.textContent?.trim(),
			hasControls: Boolean(leftControls),
			controlsPosition: leftControls ? getComputedStyle(leftControls).position : null,
			outerControls: [...document.querySelectorAll('.twin-controls')].filter((el) => !el.closest('.twin-wing')).length,
			controlsTitle: leftControls?.querySelector('.controls-title')?.textContent?.trim(),
			desktopControlRow: Boolean(leftControls?.querySelector('.button-row')),
			hasOldClasses: /twin-hud/.test(left?.className ?? '') && /lg-hud-bar/.test(left?.className ?? '') && /lg-surface/.test(left?.className ?? ''),
			bg: left ? getComputedStyle(left).backgroundImage : '',
			radius: left ? getComputedStyle(left).borderRadius : ''
		};
		const oldRight = {
			title: right?.querySelector('.wp-title')?.textContent?.trim(),
			hasHide: Boolean(right?.querySelector('[data-testid="twin-collapse-atelier"]')),
			cards: [...(right?.querySelectorAll('.twin-card-title') ?? [])].map((el) => el.textContent?.replace(/\s+/g, ' ').trim()),
			entities: right?.querySelectorAll('.twin-entity-card').length ?? 0,
			layers: right?.querySelectorAll('.twin-layer-btn').length ?? 0,
			cta: right?.querySelector('.wp-cta')?.textContent?.replace(/\s+/g, ' ').trim(),
			hasOldClasses: /twin-side/.test(right?.className ?? '') && /lg-workshop-panel/.test(right?.className ?? '') && /lg-surface/.test(right?.className ?? ''),
			bg: right ? getComputedStyle(right).backgroundImage : '',
			radius: right ? getComputedStyle(right).borderRadius : ''
		};
		const tabs = [...document.querySelectorAll('.twin-mode-tab')].map((el) => {
			const cs = getComputedStyle(el);
			const r = el.getBoundingClientRect();
			return {
				cls: String(el.className),
				active: el.getAttribute('aria-selected') === 'true',
				aria: el.getAttribute('aria-label'),
				title: el.getAttribute('title'),
				text: el.innerText.trim(),
				svg: Boolean(el.querySelector('svg')),
				bg: cs.backgroundImage,
				bgColor: cs.backgroundColor,
				radius: cs.borderRadius,
				w: r.width,
				h: r.height
			};
		});
		const utilButtons = [...document.querySelectorAll('.twin-util-btn')].map((el) => {
			const r = el.getBoundingClientRect();
			return {
				testid: el.getAttribute('data-testid'),
				aria: el.getAttribute('aria-label'),
				title: el.getAttribute('title'),
				text: el.innerText.trim(),
				svg: Boolean(el.querySelector('svg')),
				w: r.width,
				h: r.height
			};
		});
		const seasons = [...document.querySelectorAll('.twin-season-switcher .sd-btn')].map((el) => {
			const r = el.getBoundingClientRect();
			return {
				aria: el.getAttribute('aria-label'),
				title: el.getAttribute('title'),
				text: el.innerText.trim(),
				svg: Boolean(el.querySelector('svg')),
				pressed: el.getAttribute('aria-pressed') === 'true',
				w: r.width,
				h: r.height
			};
		});
		const dockEl = document.querySelector('.twin-season-dock');
		const dockRect = dockEl?.getBoundingClientRect();
		const dockStyle = dockEl ? getComputedStyle(dockEl) : null;
		const mode = document.querySelector('.twin-mode-bar');
		const modeRect = mode?.getBoundingClientRect();
		const modeStyle = mode ? getComputedStyle(mode) : null;
		return {
			vw: window.innerWidth,
			vh: window.innerHeight,
			floaters,
			hide,
			controlButtons,
			oldLeft,
			oldRight,
			tabs,
			utilButtons,
			seasons,
			sdCueCount: document.querySelectorAll('.sd-cue').length,
			mode: {
				count: document.querySelectorAll('[data-testid="twin-mode-bar"]').length,
				cls: String(mode?.className ?? ''),
				radius: modeStyle?.borderRadius,
				left: modeRect?.left,
				right: modeRect?.right,
				top: modeRect?.top,
				w: modeRect?.width,
				h: modeRect?.height
			},
			dock: {
				cls: String(dockEl?.className ?? ''),
				radius: dockStyle?.borderRadius,
				bg: dockStyle?.backgroundImage,
				left: dockRect?.left,
				right: dockRect?.right,
				top: dockRect?.top,
				bottom: dockRect?.bottom,
				w: dockRect?.width,
				h: dockRect?.height,
				modeInside: Boolean(dockEl?.querySelector('[data-testid="twin-mode-bar"]')),
				hasControls: Boolean(dockEl?.querySelector('.twin-controls-dock')),
				hasSeasons: Boolean(dockEl?.querySelector('.twin-season-switcher')),
				hasSlice: Boolean(dockEl?.querySelector('.slice-readout')),
				hasEvidence: Boolean(dockEl?.querySelector('.sd-evidence-btn'))
			},
			draggables: document.querySelectorAll('[draggable="true"]').length,
			reorderAffordances: document.querySelectorAll('.sec-mini-btn, .sec-title-btn, .sec-move-btns').length
		};
	});
	check(
		'e4 left single merged panel restores live old briefing + scene controls inside one old-style glass panel',
		panelAudit.floaters.length === 2 &&
			panelAudit.floaters.find((p) => p.testid === 'twin-wing-briefing')?.w === 340 &&
			panelAudit.floaters.find((p) => p.testid === 'twin-wing-atelier')?.w === 340 &&
			panelAudit.oldLeft.hasBack &&
			panelAudit.oldLeft.hasSwitcher &&
			panelAudit.oldLeft.hasTitle === 'Van Gölü' &&
			panelAudit.oldLeft.hasControls &&
			panelAudit.oldLeft.controlsPosition === 'static' &&
			panelAudit.oldLeft.outerControls === 0 &&
			panelAudit.oldLeft.desktopControlRow === false &&
			/Sahne kontrolleri/i.test(panelAudit.oldLeft.controlsTitle ?? '') &&
			panelAudit.oldLeft.hasOldClasses &&
			/linear-gradient/.test(panelAudit.oldLeft.bg) &&
			panelAudit.oldLeft.radius === '24px',
		JSON.stringify(panelAudit.oldLeft)
	);
	const paLeft = panelAudit.floaters.find((p) => p.testid === 'twin-wing-briefing');
	const paRight = panelAudit.floaters.find((p) => p.testid === 'twin-wing-atelier');
	check(
		'e4 left/right floating panels equal narrowed width + height, symmetric positions',
		Boolean(paLeft && paRight) &&
			paLeft.w === paRight.w &&
			paLeft.w === 340 &&
			paLeft.h === paRight.h &&
			Math.abs(paLeft.h - 640) <= 1 &&
			paLeft.top === paRight.top &&
			Math.abs(paLeft.left - (panelAudit.vw - paRight.right)) <= 1,
		JSON.stringify({ paLeft, paRight, vw: panelAudit.vw })
	);
	check(
		'e4 right Varlık Atölyesi restores live old header/content/rows/CTA/glass',
		panelAudit.oldRight.title === 'Varlık Atölyesi' &&
			panelAudit.oldRight.hasHide &&
			panelAudit.oldRight.cards.some((c) => /Varlık İşaretleri · \d+/.test(c ?? '')) &&
			panelAudit.oldRight.cards.some((c) => /Su optiği ve kesit/.test(c ?? '')) &&
			panelAudit.oldRight.cards.some((c) => /Ölçek ve lejant/.test(c ?? '')) &&
			panelAudit.oldRight.entities >= 4 &&
			panelAudit.oldRight.layers === 4 &&
			/Bilimsel dosyaya git/.test(panelAudit.oldRight.cta ?? '') &&
			panelAudit.oldRight.hasOldClasses &&
			/linear-gradient/.test(panelAudit.oldRight.bg) &&
			panelAudit.oldRight.radius === '24px',
		JSON.stringify(panelAudit.oldRight)
	);
	check(
		'e4 every floating panel has eye-icon hide button (>=44px, TR/EN title/aria, no text)',
		panelAudit.hide.length === 2 &&
			panelAudit.hide.every(
				(h) =>
					h.text === '' &&
					h.svg &&
					h.title === 'Gizle' &&
					/gizle/i.test(h.aria ?? '') &&
					h.w >= 44 &&
					h.h >= 44
			),
		JSON.stringify(panelAudit.hide)
	);
	check(
		'e4 bottom bar carries symbol-only zoom/rotate/reset/motion/label buttons with TR aria/title',
		panelAudit.controlButtons.length === 7 &&
			panelAudit.controlButtons.every((b) => b.svg && b.text === '' && b.aria && b.title === b.aria && b.w >= 44 && b.h >= 44) &&
			/Yakınlaştır/.test(panelAudit.controlButtons.find((b) => b.testid === 'twin-zoom-in')?.aria ?? '') &&
			/Uzaklaştır/.test(panelAudit.controlButtons.find((b) => b.testid === 'twin-zoom-out')?.aria ?? '') &&
			/Döndür/.test(panelAudit.controlButtons.find((b) => b.testid === 'twin-orbit-left')?.aria ?? '') &&
			/Döndür/.test(panelAudit.controlButtons.find((b) => b.testid === 'twin-orbit-right')?.aria ?? '') &&
			/sıfırla/i.test(panelAudit.controlButtons.find((b) => b.testid === 'twin-reset-camera')?.aria ?? '') &&
			/Hareket/i.test(panelAudit.controlButtons.find((b) => b.testid === 'twin-motion-toggle')?.aria ?? '') &&
			/Etiketler/.test(panelAudit.controlButtons.find((b) => b.testid === 'twin-hotspot-toggle')?.aria ?? ''),
		JSON.stringify(panelAudit.controlButtons)
	);
	check(
		'e4 one persistent bottom dock combines compact icon mode tabs + util + camera + icon seasons + evidence; season names/cue text removed',
		panelAudit.mode.count === 1 &&
			panelAudit.dock.cls.includes('twin-season-dock') &&
			panelAudit.dock.cls.includes('lg-surface') &&
			panelAudit.dock.cls.includes('lg-season-dock') &&
			panelAudit.dock.radius === '9999px' &&
			/linear-gradient/.test(panelAudit.dock.bg ?? '') &&
			Math.abs((panelAudit.dock.left ?? 0) + (panelAudit.dock.w ?? 0) / 2 - panelAudit.vw / 2) <= 1 &&
			Math.abs((panelAudit.dock.bottom ?? 0) - (panelAudit.vh - 18)) <= 2 &&
			(panelAudit.dock.w ?? 9999) <= 1260 &&
			(panelAudit.dock.h ?? 999) <= 60 &&
			(panelAudit.dock.top ?? 0) > ((paLeft?.top ?? 0) + (paLeft?.h ?? 0)) + 20 &&
			panelAudit.dock.modeInside &&
			panelAudit.dock.hasControls &&
			panelAudit.dock.hasSeasons &&
			panelAudit.dock.hasSlice &&
			panelAudit.dock.hasEvidence &&
			panelAudit.tabs.length === 4 &&
			panelAudit.tabs.every((t) => t.h >= 44 && t.w >= 44 && t.radius === '9999px' && t.svg && t.text === '' && t.aria && t.title === t.aria) &&
			panelAudit.tabs.filter((t) => t.active).length === 1 &&
			panelAudit.tabs.every((t) => (t.active ? /lg-pill-primary/.test(t.cls) : /lg-pill-glass/.test(t.cls))) &&
			panelAudit.tabs.filter((t) => t.active).every((t) => /rgb\(255, 255, 255\)/.test(t.bg)) &&
			panelAudit.tabs.filter((t) => !t.active).every((t) => /linear-gradient/.test(t.bg)) &&
			panelAudit.utilButtons.length === 3 &&
			panelAudit.utilButtons.every((b) => b.svg && b.text === '' && b.aria && b.title === b.aria && b.w >= 44 && b.h >= 44) &&
			panelAudit.seasons.length === 4 &&
			JSON.stringify(panelAudit.seasons.map((b) => b.aria)) === JSON.stringify(['İlkbahar', 'Yaz', 'Sonbahar', 'Kış']) &&
			panelAudit.seasons.every((b) => b.svg && b.text === '' && b.title === b.aria && b.w >= 44 && b.h >= 44) &&
			panelAudit.seasons.filter((b) => b.pressed).length === 1 &&
			panelAudit.sdCueCount === 0,
		JSON.stringify({ dock: panelAudit.dock, tabs: panelAudit.tabs, util: panelAudit.utilButtons, seasons: panelAudit.seasons, sdCue: panelAudit.sdCueCount, paLeft, paRight })
	);
	check(
		'e4 panels have no content drag/reorder affordances (whole-panel drag only)',
		panelAudit.draggables === 0 && panelAudit.reorderAffordances === 0,
		`draggables=${panelAudit.draggables} reorder=${panelAudit.reorderAffordances}`
	);
	const hudAudit = await page.evaluate(() => {
		const callouts = [...document.querySelectorAll('.twin-callout')].map((el) => {
			const r = el.getBoundingClientRect();
			return { id: el.getAttribute('data-callout-id'), kind: el.getAttribute('data-kind'), left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height, text: el.innerText.replace(/\s+/g, ' ') };
		});
		const wings = [...document.querySelectorAll('.twin-wing')].map((el) => el.getBoundingClientRect());
		const lines = [...document.querySelectorAll('.twin-hud-svg polyline')].map((el) => ({
			stroke: el.getAttribute('stroke'),
			width: el.getAttribute('stroke-width'),
			dash: el.getAttribute('stroke-dasharray')
		}));
		const overlap = (a, b) => !(a.right <= b.left || a.left >= b.right || a.bottom <= b.top || a.top >= b.bottom);
		let wingOverlap = 0;
		let calloutOverlap = 0;
		for (const c of callouts) {
			for (const w of wings) if (overlap(c, { left: w.left, top: w.top, right: w.right, bottom: w.bottom })) wingOverlap += 1;
		}
		for (let i = 0; i < callouts.length; i += 1) {
			for (let j = i + 1; j < callouts.length; j += 1) {
				if (callouts[i].left < callouts[j].right && callouts[i].right > callouts[j].left && callouts[i].top < callouts[j].bottom + 7.9 && callouts[i].bottom > callouts[j].top - 7.9) calloutOverlap += 1;
			}
		}
		return { callouts, lines, wingOverlap, calloutOverlap, hud: document.documentElement.dataset.briefingHud };
	});
	check(
		'e4 desktop HUD <=5 callouts with measured/modeled + labels',
		hudAudit.callouts.length > 0 &&
			hudAudit.callouts.length <= 5 &&
			hudAudit.callouts.some((c) => c.kind === 'obs' && /ölçüm/i.test(c.text)) &&
			hudAudit.callouts.some((c) => c.kind === 'mod' && /model/i.test(c.text)),
		JSON.stringify(hudAudit.callouts.map((c) => [c.id, c.kind]))
	);
	check(
		'e4 desktop HUD leader lines solid vs dashed 5 3 @1.2px',
		hudAudit.lines.length > 0 &&
			hudAudit.lines.every((l) => l.width === '1.2') &&
			hudAudit.lines.some((l) => l.dash === null) &&
			hudAudit.lines.some((l) => l.dash === '5 3'),
		JSON.stringify(hudAudit.lines.slice(0, 4))
	);
	check(
		'e4 desktop HUD respects open wings and avoids overlap (>=8px)',
		hudAudit.wingOverlap === 0 && hudAudit.calloutOverlap === 0,
		`wingOverlap=${hudAudit.wingOverlap} calloutOverlap=${hudAudit.calloutOverlap}`
	);

	const gpuDesktop = await measureGpu(page, 'desktop-twin');
	check(
		'e4 desktop GPU budget: live LG4 outer glass shells (nav + 2 wings + combined bottom dock) share identical live 24px .lg-surface blur, 0 nested, 0 blur filter, static visible plumes',
		gpuDesktop.bfCount === 4 &&
			gpuDesktop.bfEls.every((x) => /lg-nav|twin-wing--left|twin-wing--right|twin-season-dock/.test(x.cls)) &&
			gpuDesktop.maxBlur <= 24 &&
			/blur\(24px\)/.test(gpuDesktop.navBf ?? '') &&
			gpuDesktop.wingBfs.length === 2 &&
			gpuDesktop.wingBfs.every((v) => v === gpuDesktop.navBf) &&
			gpuDesktop.modeBf === 'none' &&
			gpuDesktop.dockBf === gpuDesktop.navBf &&
			gpuDesktop.nestedBfCount === 0 &&
			gpuDesktop.blurFilterCount === 0 &&
			gpuDesktop.plumeBokehVisible &&
			gpuDesktop.plumeBokehStatic &&
			gpuDesktop.plumeBokehCount > 0 &&
			gpuDesktop.floatingNonZero.length === 0 &&
			gpuDesktop.innerNonZero.length === 0,
		JSON.stringify(gpuDesktop)
	);
	const liquidGlassAudit = await page.evaluate(() => {
		const pseudo = (sel, which, prop) => {
			const el = document.querySelector(sel);
			return el ? window.getComputedStyle(el, which)[prop] : null;
		};
		const style = (sel) => {
			const el = document.querySelector(sel);
			if (!el) return null;
			const s = window.getComputedStyle(el);
			return {
				cls: String(el.className),
				bg: s.backgroundImage,
				bgColor: s.backgroundColor,
				radius: s.borderRadius,
				shadow: s.boxShadow,
				bf: s.backdropFilter,
				font: s.fontFamily
			};
		};
		return {
			bodyFont: window.getComputedStyle(document.body).fontFamily,
			pageBg: getComputedStyle(document.querySelector('.twin-page')).backgroundImage,
			tv5Nodes: document.querySelectorAll('[class*="tv5"], .tv5-bg-grid').length,
			backdropPresent: Boolean(document.querySelector('.lg-backdrop')),
			plumesVisible: [...document.querySelectorAll('.lg-backdrop .lg-plume')].map((el) => getComputedStyle(el).display),
			wing: style('.twin-wing'),
			mode: style('.twin-bottom-dock'),
			dock: style('.twin-season-dock'),
			callout: style('.twin-callout'),
			lakeTitle: style('.hud-title'),
			coVal: style('.co-val'),
			section: style('.twin-card'),
			wingBefore: pseudo('.twin-wing', '::before', 'backgroundImage'),
			wingAfter: pseudo('.twin-wing', '::after', 'backgroundImage'),
			calloutBefore: pseudo('.twin-callout', '::before', 'backgroundImage'),
			calloutAfter: pseudo('.twin-callout', '::after', 'backgroundImage'),
			calloutBeforeBorder: pseudo('.twin-callout', '::before', 'borderTopWidth'),
			hudPathCount: document.querySelectorAll('.twin-hud-svg path').length,
			dataCard: style('.twin-data-card'),
			targets: [...document.querySelectorAll('button, a[href], select, [role="tab"], [role="separator"]')]
				.filter((el) => {
					const r = el.getBoundingClientRect();
					return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
				})
				.map((el) => {
					const r = el.getBoundingClientRect();
					return { cls: String(el.className), w: r.width, h: r.height };
				})
				.filter((t) => t.w < 44 - 0.5 || t.h < 44 - 0.5)
		};
	});
	check(
		'e4 LG4 tokens-twin-v5.css removed + zero tv5-bg-grid/nodes + transparent page shows live backdrop & static plumes',
		!existsSync(join(pkgRoot, 'src', 'lib', 'tokens-twin-v5.css')) &&
			liquidGlassAudit.tv5Nodes === 0 &&
			liquidGlassAudit.pageBg === 'none' &&
			liquidGlassAudit.backdropPresent &&
			liquidGlassAudit.plumesVisible.length > 0 &&
			liquidGlassAudit.plumesVisible.every((d) => d !== 'none'),
		JSON.stringify(liquidGlassAudit)
	);
	const workspaceCssSource = readFileSync(join(pkgRoot, 'src', 'lib', 'twin-workspace-v5.css'), 'utf8');
	const twinPageSource = readFileSync(join(pkgRoot, 'src', 'routes', 'ikiz', '[id]', '+page.svelte'), 'utf8');
	check(
		'e4 LG4 CSS source: no tv5 tokens/import, 0px blur token under mobile/eco/reduced-transparency/@supports-not',
		!/--tv5-/.test(workspaceCssSource) &&
			!/tokens-twin-v5\.css/.test(twinPageSource) &&
			/@supports not \(backdrop-filter: blur\(1px\)\)[\s\S]*?--twin-webgl-blur:\s*0px/.test(workspaceCssSource) &&
			/prefers-reduced-transparency: reduce[\s\S]*?--twin-webgl-blur:\s*0px/.test(workspaceCssSource) &&
			/data-gpu-tier='eco'[\s\S]*?--twin-webgl-blur:\s*0px/.test(workspaceCssSource) &&
			/@media \(max-width: 768px\)[\s\S]*?--twin-webgl-blur:\s*0px/.test(workspaceCssSource),
		''
	);
	check(
		'e4 restored live panels markup/CSS: old twin-hud/twin-side classes, no section reorder drag affordances',
		/twin-hud/.test(twinPageSource) &&
			/twin-side/.test(twinPageSource) &&
			/twin-hud/.test(workspaceCssSource) &&
			/twin-side/.test(workspaceCssSource) &&
			!/moveTwinSection|sec-mini-btn|sec-move-btns/.test(twinPageSource) &&
			!/moveTwinSection|sec-mini-btn|sec-move-btns/.test(workspaceCssSource) &&
			!/draggable=/.test(twinPageSource),
		''
	);
	check(
		'e4 LG4 typography: Bricolage Grotesque body, Fraunces display, JetBrains Mono tabular',
		/Bricolage Grotesque/.test(liquidGlassAudit.bodyFont) &&
			/Fraunces/.test(liquidGlassAudit.lakeTitle?.font ?? '') &&
			/JetBrains Mono/.test(liquidGlassAudit.coVal?.font ?? ''),
		JSON.stringify({ body: liquidGlassAudit.bodyFont, title: liquidGlassAudit.lakeTitle?.font, co: liquidGlassAudit.coVal?.font })
	);
	check(
		'e4 LG4 side wings use live .lg-surface fill/rim/dome/24px radius, no matte slabs',
		/twin-wing/.test(liquidGlassAudit.wing?.cls) &&
			/lg-surface/.test(liquidGlassAudit.wing?.cls) &&
			liquidGlassAudit.wing?.radius === '24px' &&
			/linear-gradient/.test(liquidGlassAudit.wing?.bg ?? '') &&
			/linear-gradient/.test(liquidGlassAudit.wingBefore ?? '') &&
			/gradient/.test(liquidGlassAudit.wingAfter ?? '') &&
			liquidGlassAudit.wing?.shadow !== 'none' &&
			!liquidGlassAudit.wing?.bg.includes('rgb(6, 54, 76)'),
		JSON.stringify(liquidGlassAudit.wing)
	);
	check(
		'e4 LG4 mode bar + season dock + hud callouts are rounded glass capsules; zero square L-brackets/paths',
		/lg-surface/.test(liquidGlassAudit.mode?.cls ?? '') &&
			liquidGlassAudit.mode?.radius === '9999px' &&
			/lg-surface/.test(liquidGlassAudit.dock?.cls ?? '') &&
			/lg-season-dock/.test(liquidGlassAudit.dock?.cls ?? '') &&
			liquidGlassAudit.callout?.radius === '18px' &&
			/linear-gradient/.test(liquidGlassAudit.callout?.bg ?? '') &&
			/linear-gradient/.test(liquidGlassAudit.calloutBefore ?? '') &&
			/gradient/.test(liquidGlassAudit.calloutAfter ?? '') &&
			liquidGlassAudit.calloutBeforeBorder === '0px' &&
			liquidGlassAudit.hudPathCount === 0,
		JSON.stringify({ mode: liquidGlassAudit.mode, dock: liquidGlassAudit.dock, callout: liquidGlassAudit.callout })
	);
	check(
		'e4 LG4 >=44px visible workspace targets',
		liquidGlassAudit.targets.length === 0,
		JSON.stringify(liquidGlassAudit.targets.slice(0, 6))
	);
	const navFromHome = await (async () => {
		const homeCtx = await createContext(browser, { mobile: false });
		const homePage = await homeCtx.newPage();
		await homePage.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 60000 });
		await waitFor(homePage, () => Boolean(document.querySelector('.global-nav .lg-nav')), 15000, 'home nav ready');
		const navHome = await homePage.evaluate(() => {
			const el = document.querySelector('.global-nav .lg-nav');
			const s = getComputedStyle(el);
			return { bg: s.backgroundImage, bgColor: s.backgroundColor, bf: s.backdropFilter, radius: s.borderRadius, h: s.height, w: s.width, font: s.fontFamily };
		});
		await homeCtx.close();
		return navHome;
	})();
	const navIkiz = await page.evaluate(() => {
		const el = document.querySelector('.global-nav .lg-nav');
		const s = getComputedStyle(el);
		return { bg: s.backgroundImage, bgColor: s.backgroundColor, bf: s.backdropFilter, radius: s.borderRadius, h: s.height, w: s.width, font: s.fontFamily };
	});
	check(
		'e4 LG4 GlobalNav 100% identical on /ikiz/[id] vs live home (un-overridden)',
		JSON.stringify(navIkiz) === JSON.stringify(navFromHome),
		JSON.stringify({ navIkiz, navFromHome })
	);
	await runAxe(page, 'e4 desktop twin');
	await finishCommon(page, state, '/ikiz/1', { mobile: false });
	await shot(page, 'e4-twin-desktop-default-winter');

	// Entity markers toggle via Tags icon; non-entity briefing callouts toggle via HUD button + H shortcut.
	const markerInitial = await page.evaluate(() => ({
		entity: document.querySelectorAll('.twin-callout--entity').length,
		briefing: document.querySelectorAll('.twin-callout--briefing').length,
		attr: document.querySelector('[data-testid="twin-page"]')?.getAttribute('data-entity-markers')
	}));
	await page.click('[data-testid="twin-hotspot-toggle"]');
	await page.waitForTimeout(220);
	const markersOff = await page.evaluate(() => ({
		entity: document.querySelectorAll('.twin-callout--entity').length,
		briefing: document.querySelectorAll('.twin-callout--briefing').length,
		attr: document.querySelector('[data-testid="twin-page"]')?.getAttribute('data-entity-markers'),
		pressed: document.querySelector('[data-testid="twin-hotspot-toggle"]')?.getAttribute('aria-pressed')
	}));
	await page.click('[data-testid="twin-hotspot-toggle"]');
	await page.waitForTimeout(220);
	const markersOn = await page.evaluate(() => ({
		entity: document.querySelectorAll('.twin-callout--entity').length,
		briefing: document.querySelectorAll('.twin-callout--briefing').length,
		attr: document.querySelector('[data-testid="twin-page"]')?.getAttribute('data-entity-markers')
	}));
	check(
		'e4 Tags icon toggles all entity markers independently of briefing callouts',
		markerInitial.entity > 0 &&
			markerInitial.briefing > 0 &&
			markerInitial.attr === 'on' &&
			markersOff.entity === 0 &&
			markersOff.briefing === markerInitial.briefing &&
			markersOff.attr === 'off' &&
			markersOff.pressed === 'false' &&
			markersOn.entity === markerInitial.entity &&
			markersOn.briefing === markerInitial.briefing &&
			markersOn.attr === 'on',
		JSON.stringify({ markerInitial, markersOff, markersOn })
	);
	await page.click('[data-testid="twin-hud-toggle"]');
	await page.waitForTimeout(220);
	const hudOff = await page.evaluate(() => ({
		attr: document.querySelector('[data-testid="twin-page"]')?.getAttribute('data-briefing-hud'),
		briefing: document.querySelectorAll('.twin-callout--briefing').length,
		entity: document.querySelectorAll('.twin-callout--entity').length,
		svg: document.querySelectorAll('.twin-hud-svg').length,
		canvas: Boolean(document.querySelector('[data-testid="twin-canvas"]')),
		render: document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode')
	}));
	check(
		'e4 HUD off via button hides briefing elevation/depth callouts, keeps entity markers + WebGL canvas/raycast',
		hudOff.attr === 'off' &&
			hudOff.briefing === 0 &&
			hudOff.entity > 0 &&
			hudOff.svg > 0 &&
			hudOff.canvas &&
			hudOff.render === 'webgl',
		JSON.stringify(hudOff)
	);
	await page.keyboard.press('h');
	await page.waitForTimeout(300);
	const hudOn = await page.evaluate(() => ({
		attr: document.querySelector('[data-testid="twin-page"]')?.getAttribute('data-briefing-hud'),
		briefing: document.querySelectorAll('.twin-callout--briefing').length,
		entity: document.querySelectorAll('.twin-callout--entity').length
	}));
	check(
		'e4 HUD on via H shortcut restores briefing callouts alongside entity markers',
		hudOn.attr === 'on' && hudOn.briefing > 0 && hudOn.entity > 0,
		JSON.stringify(hudOn)
	);
	await page.keyboard.press('h');
	await page.waitForTimeout(100);
	await page.keyboard.press('h');
	await page.waitForTimeout(250);

	// Data views pause WebGL, hide fixed panels, keep header strip, sync ?gorunum preserving ?mevsim.
	for (const [key, id] of [['2', 'life'], ['3', 'timeline'], ['4', 'sources']]) {
		await page.keyboard.press(key);
		await page.waitForTimeout(260);
		const st = await page.evaluate(() => ({
			view: document.querySelector('[data-testid="twin-page"]')?.getAttribute('data-workspace-view'),
			search: window.location.search,
			active: document.querySelector('[data-testid="twin-mode-bar"] [aria-selected="true"]')?.getAttribute('data-view'),
			stageHidden: document.querySelector('#view-twin')?.hasAttribute('hidden'),
			wings: document.querySelectorAll('.twin-wing').length,
			hud: document.querySelectorAll('.twin-hud-svg').length,
			dock: document.querySelectorAll('.twin-season-dock').length,
			seasonControls: document.querySelectorAll('.twin-season-switcher, .twin-controls-dock').length,
			modeDock: document.querySelectorAll('[data-testid="twin-mode-bar"] [role="tab"]').length,
			paused: document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-workspace-paused'),
			header: document.querySelector('[data-header-strip]')?.innerText.replace(/\s+/g, ' ').trim() ?? '',
			overflow: document.documentElement.scrollWidth - window.innerWidth
		}));
		check(
			`e4 view ${id} via ${key}: synced URL, paused WebGL, hidden wings/HUD/season controls, persistent mode dock, header strip`,
			st.view === id &&
				st.search.includes(`gorunum=${id}`) &&
				st.search.includes('mevsim=kis') &&
				st.active === id &&
				st.stageHidden &&
				st.wings === 0 &&
				st.hud === 0 &&
				st.dock === 1 &&
				st.seasonControls === 0 &&
				st.modeDock === 4 &&
				st.paused === 'true' &&
				st.header.includes('Van Gölü') &&
				st.header.includes('3B sahne duraklatıldı') &&
				st.overflow <= 1,
			JSON.stringify(st)
		);
		if (id === 'life') {
			const lifeGlass = await page.evaluate(() => {
				const card = document.querySelector('.twin-data-card');
				const s = card ? getComputedStyle(card) : null;
				const pseudo = (which, prop) => (card ? getComputedStyle(card, which)[prop] : null);
				const inner = [...document.querySelectorAll('.twin-data-shell .twin-data-card *')]
					.map((el) => ({ cls: String(el.className), bf: getComputedStyle(el).backdropFilter }))
					.filter((x) => x.bf && x.bf !== 'none');
				return {
					cls: card ? String(card.className) : '',
					radius: s?.borderRadius,
					bg: s?.backgroundImage,
					shadow: s?.boxShadow,
					beforeBg: pseudo('::before', 'backgroundImage'),
					afterBg: pseudo('::after', 'backgroundImage'),
					innerNonZero: inner,
					cards: document.querySelectorAll('.twin-data-shell .twin-data-card.lg-surface.lg-glass-card').length
				};
			});
			check(
				'e4 LG4 data view cards are live .lg-surface.lg-glass-card (24px, glass fill, Fresnel rim, dome) with zero nested blur',
				lifeGlass.cards >= 6 &&
					/lg-surface/.test(lifeGlass.cls) &&
					/lg-glass-card/.test(lifeGlass.cls) &&
					lifeGlass.radius === '24px' &&
					/linear-gradient/.test(lifeGlass.bg ?? '') &&
					lifeGlass.shadow !== 'none' &&
					/linear-gradient/.test(lifeGlass.beforeBg ?? '') &&
					/gradient/.test(lifeGlass.afterBg ?? '') &&
					lifeGlass.innerNonZero.length === 0,
				JSON.stringify(lifeGlass)
			);
		}
		await runAxe(page, `e4 desktop ${id}`);
		if (id === 'life') await shot(page, 'e4-twin-desktop-mode-life');
		if (id === 'timeline') await shot(page, 'e4-twin-desktop-mode-timeline');
		if (id === 'sources') await shot(page, 'e4-twin-desktop-mode-sources');
	}
	await page.keyboard.press('1');
	await page.waitForTimeout(300);
	check(
		'e4 key 1 returns to twin active',
		(await page.getAttribute('[data-testid="twin-page"]', 'data-workspace-view')) === 'twin' &&
			(await page.getAttribute('[data-testid="twin-diorama"]', 'data-workspace-paused')) === 'false',
		''
	);

	// Approved copy fixes visible TR; switch EN via shared GlobalNav locale toggle.
	const trText = await page.evaluate(() => document.body.innerText);
	check(
		'e4 TR relief copy exact',
		trText.includes('Derinlik ölçeği görünürlük için ×4,2 vurgulanmıştır. Çelişen kaynaklar ortalanmaz.'),
		''
	);
	await page.keyboard.press('2');
	await page.waitForTimeout(220);
	const trLife = await page.locator('.twin-data-shell').innerText();
	check(
		'e4 TR missing underwater fauna copy exact',
		trLife.includes('Bu gölde konumlu su içi gözlem kaydı henüz yok; kanıt olmadan tür eklenmez.'),
		''
	);
	await page.click('[data-testid="locale-toggle"]');
	await page.waitForTimeout(250);
	const enLife = await page.locator('.twin-data-shell').innerText();
	const enLabels = await page.locator('[data-testid="twin-mode-bar"] [role="tab"]').evaluateAll((els) =>
		els.map((el) => el.getAttribute('aria-label'))
	);
	await page.keyboard.press('1');
	await page.waitForTimeout(250);
	const enTwin = await page.evaluate(() => document.body.innerText);
	const enA11y = await page.evaluate(() => ({
		hud: document.querySelector('[data-testid="twin-hud-toggle"]')?.getAttribute('title'),
		swap: document.querySelector('[data-testid="twin-swap-btn"]')?.getAttribute('title'),
		reset: document.querySelector('[data-testid="twin-reset-layout"]')?.getAttribute('title'),
		hide: [...document.querySelectorAll('.inspector-toggle')].map((el) => el.getAttribute('title')),
		zoomIn: document.querySelector('[data-testid="twin-zoom-in"]')?.getAttribute('title'),
		orbitLeft: document.querySelector('[data-testid="twin-orbit-left"]')?.getAttribute('title')
	}));
	check(
		'e4 EN mode labels exact + EN relief/fauna copy + EN icon tooltips',
		JSON.stringify(enLabels) === JSON.stringify(['3D Twin', 'Layered Life', 'Timeline', 'Sources']) &&
			enA11y.hud === 'Briefing HUD' &&
			enA11y.swap === '⇆ Swap Panels' &&
			enA11y.reset === 'Reset Layout' &&
			enA11y.hide.length === 2 &&
			enA11y.hide.every((t) => t === 'Hide') &&
			enA11y.zoomIn === 'Zoom in +' &&
			enA11y.orbitLeft === 'Orbit ↺' &&
			enTwin.includes('Depth relief scaled ×4.2 for clarity. Conflicting sources are never averaged.') &&
			enLife.includes('No georeferenced underwater records for this lake yet; unverified species are never placed.'),
		JSON.stringify({ enLabels, enA11y })
	);
	await page.click('[data-testid="locale-toggle"]');
	await page.waitForTimeout(200);

	// Panel visibility (Gizle -> edge arrow tabs), whole-panel drag, swap, reset.
	await page.click('[data-testid="twin-collapse-briefing"]');
	await page.click('[data-testid="twin-collapse-atelier"]');
	await page.waitForTimeout(300);
	const collapsed = await page.evaluate(() => ({
		pills: [...document.querySelectorAll('.twin-edge-pill')].map((el) => {
			const r = el.getBoundingClientRect();
			return {
				testid: el.getAttribute('data-testid'),
				h: r.height,
				w: r.width,
				text: el.innerText.replace(/\s+/g, ' ').trim(),
				aria: el.getAttribute('aria-label'),
				arrow: el.querySelector('.twin-edge-arrow')?.textContent?.trim()
			};
		}),
		wings: document.querySelectorAll('.twin-wing').length,
		storage: JSON.parse(localStorage.getItem('hydroindex.twin.layout.v5') || 'null')
	}));
	const briefingPill = collapsed.pills.find((p) => p.testid === 'twin-edge-briefing');
	const atelierPill = collapsed.pills.find((p) => p.testid === 'twin-edge-atelier');
	check(
		'e4 Gizle on both panels -> two edge tabs with arrows (>=44px, labeled) + persisted',
		collapsed.pills.length === 2 &&
			collapsed.pills.every((p) => p.h >= 44 && p.w >= 44 && p.arrow && /Paneli göster/.test(p.aria ?? '')) &&
			briefingPill?.arrow === '›' &&
			atelierPill?.arrow === '‹' &&
			collapsed.wings === 0 &&
			collapsed.storage?.briefingCollapsed === true &&
			collapsed.storage?.atelierCollapsed === true,
		JSON.stringify(collapsed)
	);
	const gpuCollapsed = await measureGpu(page, 'desktop-collapsed');
	check(
		'e4 collapsed GPU budget: live LG4 outer shells (nav + combined bottom dock) share live 24px blur, edge tabs no blur, 0 nested, 0 blur filter',
		gpuCollapsed.bfCount === 2 &&
			gpuCollapsed.bfEls.every((x) => /lg-nav|twin-season-dock/.test(x.cls)) &&
			/blur\(24px\)/.test(gpuCollapsed.navBf ?? '') &&
			gpuCollapsed.modeBf === 'none' &&
			gpuCollapsed.dockBf === gpuCollapsed.navBf &&
			gpuCollapsed.nestedBfCount === 0 &&
			gpuCollapsed.blurFilterCount === 0 &&
			gpuCollapsed.floatingNonZero.length === 0 &&
			gpuCollapsed.plumeBokehVisible &&
			gpuCollapsed.plumeBokehStatic,
		JSON.stringify(gpuCollapsed)
	);
	await shot(page, 'e4-twin-desktop-collapsed-winter');
	await page.click('[data-testid="twin-edge-briefing"]');
	await page.waitForTimeout(250);
	const reopenedOne = await page.evaluate(() => ({
		wings: document.querySelectorAll('.twin-wing').length,
		briefing: Boolean(document.querySelector('[data-testid="twin-wing-briefing"]')),
		atelier: Boolean(document.querySelector('[data-testid="twin-wing-atelier"]')),
		pills: document.querySelectorAll('.twin-edge-pill').length
	}));
	check(
		'e4 edge arrow reopens left merged panel (right remains collapsed)',
		reopenedOne.wings === 1 && reopenedOne.briefing && !reopenedOne.atelier && reopenedOne.pills === 1,
		JSON.stringify(reopenedOne)
	);
	await page.click('[data-testid="twin-edge-atelier"]');
	await page.waitForTimeout(250);
	check(
		'e4 edge arrow reopens right panel -> both panels visible, zero edge tabs',
		(await page.locator('.twin-wing').count()) === 2 && (await page.locator('.twin-edge-pill').count()) === 0,
		''
	);

	// Whole-panel drag: header/body press-and-drag moves the entire panel and persists.
	const dragBefore = await page.locator('[data-testid="twin-wing-briefing"]').boundingBox();
	const dragGrip = await page.locator('[data-testid="twin-wing-briefing"] .hud-meta').boundingBox();
	if (dragBefore && dragGrip) {
		const sx = dragGrip.x + 24;
		const sy = dragGrip.y + dragGrip.height / 2;
		await page.mouse.move(sx, sy);
		await page.mouse.down();
		await page.mouse.move(sx + 70, sy - 30, { steps: 8 });
		await page.mouse.up();
		await page.waitForTimeout(250);
	}
	const dragged = await page.evaluate(() => {
		const r = document.querySelector('[data-testid="twin-wing-briefing"]')?.getBoundingClientRect();
		return {
			left: r?.left,
			top: r?.top,
			width: r?.width,
			height: r?.height,
			offsets: JSON.parse(localStorage.getItem('hydroindex.twin.layout.v5') || 'null')?.panelOffsets?.briefing
		};
	});
	check(
		'e4 whole-panel drag moves entire left panel + persists offset',
		Boolean(dragBefore) &&
			Math.abs((dragged.left ?? 0) - ((dragBefore?.x ?? 0) + 70)) <= 1 &&
			Math.abs((dragged.top ?? 0) - ((dragBefore?.y ?? 0) - 30)) <= 1 &&
			Math.abs((dragged.width ?? 0) - (dragBefore?.width ?? 0)) <= 1 &&
			dragged.offsets?.x === 70 &&
			dragged.offsets?.y === -30,
		JSON.stringify({ dragBefore, dragged })
	);

	// Persisted offset survives reload.
	await page.reload({ waitUntil: 'domcontentloaded', timeout: 60000 });
	await waitFor(
		page,
		() => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode') === 'webgl',
		30000,
		'e4 drag persistence reload'
	);
	await page.evaluate(() => document.fonts?.ready);
	await page.waitForTimeout(300);
	const reloadedOffset = await page.evaluate(() => {
		const r = document.querySelector('[data-testid="twin-wing-briefing"]')?.getBoundingClientRect();
		return { left: r?.left, top: r?.top, offsets: JSON.parse(localStorage.getItem('hydroindex.twin.layout.v5') || 'null')?.panelOffsets?.briefing };
	});
	check(
		'e4 whole-panel drag offset persists across reload',
		Math.abs((reloadedOffset.left ?? 0) - 94) <= 1 &&
			Math.abs((reloadedOffset.top ?? 0) - 118) <= 1 &&
			reloadedOffset.offsets?.x === 70 &&
			reloadedOffset.offsets?.y === -30,
		JSON.stringify(reloadedOffset)
	);

	// Restore default before interactive exclusion / clamp tests.
	await page.click('[data-testid="twin-reset-layout"]');
	await page.waitForTimeout(250);
	const beforeExclusion = await page.evaluate(() => {
		const r = document.querySelector('[data-testid="twin-wing-briefing"]')?.getBoundingClientRect();
		return { left: r?.left, top: r?.top, offsets: JSON.parse(localStorage.getItem('hydroindex.twin.layout.v5') || 'null')?.panelOffsets?.briefing };
	});
	const pickerBox = await page.locator('[data-testid="twin-wing-briefing"] [data-testid="twin-lake-picker"]').boundingBox();
	if (pickerBox) {
		await page.mouse.move(pickerBox.x + pickerBox.width / 2, pickerBox.y + pickerBox.height / 2);
		await page.mouse.down();
		await page.mouse.move(pickerBox.x + pickerBox.width / 2 + 70, pickerBox.y + pickerBox.height / 2 - 30, { steps: 6 });
		await page.mouse.up();
		await page.waitForTimeout(180);
	}
	const afterExclusion = await page.evaluate(() => {
		const r = document.querySelector('[data-testid="twin-wing-briefing"]')?.getBoundingClientRect();
		return { left: r?.left, top: r?.top, offsets: JSON.parse(localStorage.getItem('hydroindex.twin.layout.v5') || 'null')?.panelOffsets?.briefing };
	});
	check(
		'e4 drag starting on interactive control (select) is excluded; panel does not move',
		afterExclusion.offsets?.x === 0 &&
			afterExclusion.offsets?.y === 0 &&
			Math.abs((afterExclusion.left ?? 0) - (beforeExclusion.left ?? 0)) <= 0.5 &&
			Math.abs((afterExclusion.top ?? 0) - (beforeExclusion.top ?? 0)) <= 0.5,
		JSON.stringify({ beforeExclusion, afterExclusion })
	);

	// Clamp dragged panel inside viewport margin.
	const clampGrip = await page.locator('[data-testid="twin-wing-briefing"] .hud-meta').boundingBox();
	if (clampGrip) {
		const sx = clampGrip.x + 24;
		const sy = clampGrip.y + clampGrip.height / 2;
		await page.mouse.move(sx, sy);
		await page.mouse.down();
		await page.mouse.move(sx - 2000, sy - 2000, { steps: 6 });
		await page.mouse.up();
		await page.waitForTimeout(250);
	}
	const clampedDrag = await page.evaluate(() => {
		const r = document.querySelector('[data-testid="twin-wing-briefing"]')?.getBoundingClientRect();
		return {
			left: r?.left,
			top: r?.top,
			right: r?.right,
			bottom: r?.bottom,
			vw: window.innerWidth,
			vh: window.innerHeight,
			offsets: JSON.parse(localStorage.getItem('hydroindex.twin.layout.v5') || 'null')?.panelOffsets?.briefing
		};
	});
	check(
		'e4 whole-panel drag is clamped inside viewport margin',
		(clampedDrag.left ?? 0) >= 7.5 &&
			(clampedDrag.top ?? 0) >= 7.5 &&
			(clampedDrag.right ?? 9999) <= clampedDrag.vw - 7.5 &&
			(clampedDrag.bottom ?? 9999) <= clampedDrag.vh - 7.5 &&
			clampedDrag.offsets?.x === -16 &&
			clampedDrag.offsets?.y === -140,
		JSON.stringify(clampedDrag)
	);

	await page.click('[data-testid="twin-swap-btn"]');
	await page.waitForTimeout(350);
	const swapped = await page.evaluate(() => ({
		briefing: document.querySelector('[data-testid="twin-wing-briefing"]')?.className,
		atelier: document.querySelector('[data-testid="twin-wing-atelier"]')?.className,
		storage: JSON.parse(localStorage.getItem('hydroindex.twin.layout.v5') || 'null')?.swapped
	}));
	check(
		'e4 swap panels swaps left/right + persists',
		swapped.briefing?.includes('twin-wing--right') &&
			swapped.atelier?.includes('twin-wing--left') &&
			swapped.storage === true,
		JSON.stringify(swapped)
	);
	await page.keyboard.press('r');
	await page.waitForTimeout(300);
	const reset = await page.evaluate(() => JSON.parse(localStorage.getItem('hydroindex.twin.layout.v5') || 'null'));
	check(
		'e4 R shortcut reset layout restores defaults (panels visible, offsets 0, no swap, HUD on) and refreshes storage',
		reset?.briefingCollapsed === false &&
			reset?.atelierCollapsed === false &&
			reset?.swapped === false &&
			reset?.briefingHudVisible === true &&
			reset?.panelOffsets?.briefing?.x === 0 &&
			reset?.panelOffsets?.briefing?.y === 0 &&
			reset?.panelOffsets?.atelier?.x === 0 &&
			reset?.panelOffsets?.atelier?.y === 0,
		JSON.stringify(reset)
	);

	// Malformed persistence recovers explicitly.
	await page.evaluate(() => localStorage.setItem('hydroindex.twin.layout.v5', '{broken'));
	await page.reload({ waitUntil: 'domcontentloaded', timeout: 60000 });
	await waitFor(
		page,
		() => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode') === 'webgl',
		30000,
		'e4 malformed storage reload'
	);
	check(
		'e4 malformed persisted layout recovers to defaults with explicit error flag',
		(await page.getAttribute('[data-testid="twin-page"]', 'data-layout-error')) === 'true' &&
			(await page.locator('.twin-wing').count()) === 2,
		''
	);
	check(
		'e4 desktop zero console/page/HTTP errors',
		state.problems.length === 0,
		state.problems.slice(0, 5).join(' | ')
	);
	await ctx.close();

	// Responsive bottom-dock regression: tablet / narrow-desktop widths must fit with zero clipping,
	// zero page overflow, >=44px controls inside viewport, and reachable/clickable Kanıt Zinciri.
	const dockCtx = await createContext(browser, { mobile: false });
	const dockPage = await dockCtx.newPage();
	const dockState = trackPage(dockPage, 'e4-dock-breakpoints');
	const dockResp = await dockPage.goto(`${BASE}/ikiz/1?mevsim=kis`, {
		waitUntil: 'domcontentloaded',
		timeout: 60000
	});
	dockState.docStatus = dockResp?.status() ?? 0;
	dockState.docCsp = dockResp?.headers()['content-security-policy'] ?? '';
	await waitFor(
		dockPage,
		() => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode') === 'webgl',
		30000,
		'e4 dock breakpoints twin ready'
	);
	await dockPage.evaluate(() => document.fonts?.ready);
	await dockPage.waitForTimeout(400);
	for (const breakpointWidth of [1440, 1180, 1024, 900, 820, 769]) {
		await dockPage.setViewportSize({ width: breakpointWidth, height: 900 });
		await dockPage.waitForTimeout(300);
		const dockAudit = await dockPage.evaluate(() => {
			const dock = document.querySelector('.twin-bottom-dock');
			if (!dock) return null;
			const r = dock.getBoundingClientRect();
			const evidence = dock.querySelector('.sd-evidence-btn')?.getBoundingClientRect();
			const controls = [...dock.querySelectorAll('button, a[href], select, input, [role="tab"], [role="button"]')]
				.filter((el) => {
					const q = el.getBoundingClientRect();
					return q.width > 0 && q.height > 0 && getComputedStyle(el).visibility !== 'hidden';
				})
				.map((el) => {
					const q = el.getBoundingClientRect();
					return {
						testid: el.getAttribute('data-testid') ?? '',
						left: q.left,
						right: q.right,
						top: q.top,
						bottom: q.bottom,
						w: q.width,
						h: q.height
					};
				});
			const panels = [...document.querySelectorAll('.twin-wing')].map((el) => el.getBoundingClientRect());
			return {
				vw: window.innerWidth,
				vh: window.innerHeight,
				left: r.left,
				right: r.right,
				top: r.top,
				bottom: r.bottom,
				w: r.width,
				h: r.height,
				scrollW: dock.scrollWidth,
				clientW: dock.clientWidth,
				evidence: evidence
					? { left: evidence.left, right: evidence.right, top: evidence.top, bottom: evidence.bottom, w: evidence.width, h: evidence.height }
					: null,
				panels,
				controls,
				pageOverflow: document.documentElement.scrollWidth - window.innerWidth
			};
		});
		const inViewport = (rect) =>
			Boolean(rect) &&
			rect.left >= -0.5 &&
			rect.right <= breakpointWidth + 0.5 &&
			rect.top >= -0.5 &&
			rect.bottom <= 900 + 0.5;
		const controlsOk = Boolean(dockAudit) &&
			dockAudit.controls.length >= 16 &&
			dockAudit.controls.every((c) => inViewport(c) && c.w >= 44 - 0.5 && c.h >= 44 - 0.5);
		const panelsClear = Boolean(dockAudit) &&
			dockAudit.panels.every((panel) => panel.bottom <= (dockAudit.top ?? 0) + 1);
		let evidenceClickable = false;
		if (dockAudit && inViewport(dockAudit.evidence)) {
			try {
				await dockPage.click('.sd-evidence-btn');
				await dockPage.waitForSelector('[data-testid="evidence-drawer"]', { timeout: 5000 });
				evidenceClickable = true;
				await dockPage.click('[data-testid="evidence-drawer-close"]');
				await dockPage.waitForTimeout(220);
			} catch {
				evidenceClickable = false;
			}
		}
		check(
			`e4 dock breakpoint ${breakpointWidth}: fits viewport (scrollW<=clientW), all dock controls inside + >=44px, no panel overlap, zero overflow, Kanıt Zinciri clickable`,
			Boolean(dockAudit) &&
				dockAudit.left >= -0.5 &&
				dockAudit.right <= breakpointWidth + 0.5 &&
				dockAudit.scrollW <= dockAudit.clientW + 1 &&
				dockAudit.pageOverflow <= 1 &&
				controlsOk &&
				panelsClear &&
				evidenceClickable,
			JSON.stringify(dockAudit)
		);
	}
	check(
		'e4 dock breakpoints zero console/page/HTTP errors',
		dockState.problems.length === 0,
		dockState.problems.slice(0, 5).join(' | ')
	);
	await dockCtx.close();

	// Mobile 390px workspace checks.
	const mobileCtx = await createContext(browser, { mobile: true });
	const mobilePage = await mobileCtx.newPage();
	const mobileState = trackPage(mobilePage, 'e4-mobile');
	const mobileResp = await mobilePage.goto(`${BASE}/ikiz/1?mevsim=kis`, { waitUntil: 'domcontentloaded', timeout: 60000 });
	mobileState.docStatus = mobileResp?.status() ?? 0;
	mobileState.docCsp = mobileResp?.headers()['content-security-policy'] ?? '';
	await waitFor(
		mobilePage,
		() => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode') === 'webgl',
		30000,
		'e4 mobile twin ready'
	);
	await mobilePage.evaluate(() => document.fonts?.ready);
	await mobilePage.waitForTimeout(600);
	const mobileAudit = await mobilePage.evaluate(() => {
		const bar = document.querySelector('[data-testid="twin-mode-bar"]');
		const barRect = bar?.getBoundingClientRect();
		const tabs = [...document.querySelectorAll('.twin-mode-tab')].map((el) => {
			const r = el.getBoundingClientRect();
			return {
				aria: el.getAttribute('aria-label'),
				title: el.getAttribute('title'),
				text: el.innerText.trim(),
				svg: Boolean(el.querySelector('svg')),
				left: r.left,
				right: r.right,
				h: r.height,
				w: r.width
			};
		});
		const bottom = document.querySelector('.mobile-bottom-bar')?.getBoundingClientRect();
		const bottomButtons = [...document.querySelectorAll('.mobile-bottom-bar .mb-btn')].map((el) => el.getBoundingClientRect().height);
		const targetsBelow44 = [...document.querySelectorAll('button, a[href], select, [role="tab"], [role="separator"]')]
			.filter((el) => {
				const r = el.getBoundingClientRect();
				return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
			})
			.map((el) => {
				const r = el.getBoundingClientRect();
				return { cls: String(el.className), w: r.width, h: r.height };
			})
			.filter((t) => t.w < 44 - 0.5 || t.h < 44 - 0.5);
		return {
			tabs,
			targetsBelow44,
			barLeft: barRect?.left,
			barRight: barRect?.right,
			barScrollW: bar?.scrollWidth,
			barClientW: bar?.clientWidth,
			callouts: document.querySelectorAll('.twin-callout').length,
			wings: document.querySelectorAll('.twin-wing').length,
			dock: document.querySelectorAll('.twin-season-dock').length,
			seasonControlsVisible: [...document.querySelectorAll('.twin-season-controls, .twin-season-switcher, .twin-controls-dock')].some((el) => getComputedStyle(el).display !== 'none'),
			dockTop: document.querySelector('.twin-bottom-dock')?.getBoundingClientRect().top,
			bottomHeight: bottom?.height,
			bottomButtons,
			overflow: document.documentElement.scrollWidth - window.innerWidth
		};
	});
	check(
		'e4 mobile 390 compact icon-only mode dock, centered, no clipping/overflow',
		mobileAudit.tabs.length === 4 &&
			JSON.stringify(mobileAudit.tabs.map((t) => t.aria)) ===
				JSON.stringify(['3B İkiz', 'Katmanlı Yaşam', 'Yıllara Göre Değişim', 'Kaynaklar']) &&
			mobileAudit.tabs.every(
				(t) =>
					t.svg &&
					t.text === '' &&
					t.title === t.aria &&
					t.w >= 44 &&
					t.h >= 44 &&
					(t.left ?? 0) >= 0 &&
					(t.right ?? 0) <= 390
			) &&
			(mobileAudit.barLeft ?? 0) >= 0 &&
			(mobileAudit.barRight ?? 999) <= 390 &&
			Math.abs(((mobileAudit.barLeft ?? 0) + (mobileAudit.barRight ?? 0)) / 2 - 195) <= 1 &&
			(mobileAudit.barScrollW ?? 9999) <= (mobileAudit.barClientW ?? 0) + 1 &&
			mobileAudit.overflow <= 1,
		JSON.stringify(mobileAudit)
	);
	check(
		'e4 mobile <=3 HUD callouts, bottom bar 3x>=48, desktop wings hidden, compact mode dock top, season/camera controls hidden',
		mobileAudit.callouts > 0 &&
			mobileAudit.callouts <= 3 &&
			mobileAudit.wings === 0 &&
			mobileAudit.dock === 1 &&
			mobileAudit.seasonControlsVisible === false &&
			Math.abs((mobileAudit.dockTop ?? 0) - 116) <= 1 &&
			(mobileAudit.bottomHeight ?? 0) >= 48 &&
			mobileAudit.bottomButtons.length === 3 &&
			mobileAudit.bottomButtons.every((h) => h >= 48) &&
			mobileAudit.targetsBelow44.length === 0,
		JSON.stringify(mobileAudit)
	);
	const gpuMobile = await measureGpu(mobilePage, 'mobile-twin');
	check(
		'e4 mobile GPU budget: 0 backdrop-filter, 0 blur filter, token 0px, static visible plumes',
		gpuMobile.bfCount === 0 &&
			gpuMobile.nestedBfCount === 0 &&
			gpuMobile.blurFilterCount === 0 &&
			gpuMobile.rootBlurToken === '0px' &&
			gpuMobile.plumeBokehVisible &&
			gpuMobile.plumeBokehStatic,
		JSON.stringify(gpuMobile)
	);
	await runAxe(mobilePage, 'e4 mobile twin');
	await finishCommon(mobilePage, mobileState, '/ikiz/1', { mobile: true });
	await shot(mobilePage, 'e4-twin-mobile-default-winter');

	await mobilePage.locator('.mobile-bottom-bar .mb-btn').nth(0).click();
	await mobilePage.waitForTimeout(250);
	const sheet = await mobilePage.evaluate(() => {
		const el = document.querySelector('.mobile-sheet');
		const r = el?.getBoundingClientRect();
		const close = el?.querySelector('.ms-close')?.getBoundingClientRect();
		return {
			open: Boolean(el),
			display: el ? getComputedStyle(el).display : null,
			height: r?.height,
			maxHeight: el ? getComputedStyle(el).maxHeight : null,
			limit: window.innerHeight * 0.58,
			closeW: close?.width,
			closeH: close?.height
		};
	});
	check(
		'e4 mobile sheet max-height 58dvh + 44px handle/close',
		sheet.open &&
			sheet.display === 'flex' &&
			(sheet.height ?? 9999) <= sheet.limit + 2 &&
			sheet.maxHeight !== 'none' &&
			(sheet.closeW ?? 0) >= 44 &&
			(sheet.closeH ?? 0) >= 44,
		JSON.stringify(sheet)
	);
	await runAxe(mobilePage, 'e4 mobile briefing sheet');
	await shot(mobilePage, 'e4-twin-mobile-sheet');
	await mobilePage.locator('.ms-close').click();
	await mobilePage.waitForTimeout(180);
	await mobilePage.keyboard.press('2');
	await mobilePage.waitForTimeout(220);
	check(
		'e4 mobile data view header + no overflow',
		(await mobilePage.getAttribute('[data-testid="twin-page"]', 'data-workspace-view')) === 'life' &&
			(await mobilePage.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)) <= 1,
		''
	);
	await runAxe(mobilePage, 'e4 mobile life');
	check(
		'e4 mobile zero console/page/HTTP errors',
		mobileState.problems.length === 0,
		mobileState.problems.slice(0, 5).join(' | ')
	);
	await mobileCtx.close();

	// Issue #6 E4: prefers-reduced-transparency: reduce must set the token to
	// 0px and win specificity over the 3-surface allowlist on /ikiz.
	const reducedTransparencyCtx = await createContext(browser, { mobile: false });
	const reducedTransparencyPage = await reducedTransparencyCtx.newPage();
	const reducedTransparencyState = trackPage(reducedTransparencyPage, 'e4-reduced-transparency');
	const transparencyCdp = await reducedTransparencyCtx.newCDPSession(reducedTransparencyPage);
	await transparencyCdp.send('Emulation.setEmulatedMedia', {
		features: [{ name: 'prefers-reduced-transparency', value: 'reduce' }]
	});
	const reducedTransparencyResp = await reducedTransparencyPage.goto(`${BASE}/ikiz/1?mevsim=kis`, {
		waitUntil: 'domcontentloaded',
		timeout: 60000
	});
	reducedTransparencyState.docStatus = reducedTransparencyResp?.status() ?? 0;
	reducedTransparencyState.docCsp =
		reducedTransparencyResp?.headers()['content-security-policy'] ?? '';
	await waitFor(
		reducedTransparencyPage,
		() => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode') === 'webgl',
		30000,
		'e4 reduced-transparency twin ready'
	);
	await reducedTransparencyPage.evaluate(() => document.fonts?.ready);
	await reducedTransparencyPage.waitForTimeout(300);
	const reducedTransparencyMedia = await reducedTransparencyPage.evaluate(() =>
		window.matchMedia('(prefers-reduced-transparency: reduce)').matches
	);
	const gpuReducedTransparency = await measureGpu(reducedTransparencyPage, 'desktop-reduced-transparency');
	check(
		'e4 reduced-transparency: media matches, --twin-webgl-blur 0px, nav/wings/modebar/dock backdrop-filter none, 0 blur filters, glass geometry + static plumes intact',
		reducedTransparencyMedia === true &&
			gpuReducedTransparency.rootBlurToken === '0px' &&
			gpuReducedTransparency.bfCount === 0 &&
			gpuReducedTransparency.nestedBfCount === 0 &&
			gpuReducedTransparency.blurFilterCount === 0 &&
			gpuReducedTransparency.plumeBokehVisible &&
			gpuReducedTransparency.plumeBokehStatic &&
			gpuReducedTransparency.navBf === 'none' &&
			gpuReducedTransparency.modeBf === 'none' &&
			gpuReducedTransparency.dockBf === 'none' &&
			gpuReducedTransparency.wingBfs.length === 2 &&
			gpuReducedTransparency.wingBfs.every((value) => value === 'none'),
		JSON.stringify({ reducedTransparencyMedia, ...gpuReducedTransparency })
	);
	check(
		'e4 reduced-transparency zero console/page/HTTP errors',
		reducedTransparencyState.problems.length === 0,
		reducedTransparencyState.problems.slice(0, 5).join(' | ')
	);
	await reducedTransparencyCtx.close();

	// Issue #6 E4: html[data-gpu-tier='eco'] must also zero the blur token and
	// all backdrop-filter blur on nav/wings.
	const ecoCtx = await createContext(browser, { mobile: false });
	const ecoPage = await ecoCtx.newPage();
	const ecoState = trackPage(ecoPage, 'e4-eco-gpu');
	const ecoResp = await ecoPage.goto(`${BASE}/ikiz/1?mevsim=kis`, {
		waitUntil: 'domcontentloaded',
		timeout: 60000
	});
	ecoState.docStatus = ecoResp?.status() ?? 0;
	ecoState.docCsp = ecoResp?.headers()['content-security-policy'] ?? '';
	await waitFor(
		ecoPage,
		() => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode') === 'webgl',
		30000,
		'e4 eco tier twin ready'
	);
	await ecoPage.evaluate(() => {
		document.documentElement.dataset.gpuTier = 'eco';
	});
	await ecoPage.waitForTimeout(250);
	const gpuEco = await measureGpu(ecoPage, 'desktop-eco-gpu');
	check(
		'e4 eco GPU tier: data-gpu-tier=eco, --twin-webgl-blur 0px, nav/wings/modebar/dock backdrop-filter none, 0 blur filters, glass geometry + static plumes intact',
		gpuEco.gpuTier === 'eco' &&
			gpuEco.rootBlurToken === '0px' &&
			gpuEco.bfCount === 0 &&
			gpuEco.nestedBfCount === 0 &&
			gpuEco.blurFilterCount === 0 &&
			gpuEco.plumeBokehVisible &&
			gpuEco.plumeBokehStatic &&
			gpuEco.navBf === 'none' &&
			gpuEco.modeBf === 'none' &&
			gpuEco.dockBf === 'none' &&
			gpuEco.wingBfs.length === 2 &&
			gpuEco.wingBfs.every((value) => value === 'none'),
		JSON.stringify(gpuEco)
	);
	check(
		'e4 eco GPU tier zero console/page/HTTP errors',
		ecoState.problems.length === 0,
		ecoState.problems.slice(0, 5).join(' | ')
	);
	await ecoCtx.close();

	// Catalog /ikiz matte flattening repair (PR #9 regression): cards keep
	// luminous fill/rim/dome with zero card blur, while nav/filter dock blur.
	const catalogCtx = await createContext(browser, { mobile: false });
	const catalogPage = await catalogCtx.newPage();
	const catalogState = trackPage(catalogPage, 'e4-catalog-lg4');
	const catalogResp = await catalogPage.goto(`${BASE}/ikiz`, {
		waitUntil: 'domcontentloaded',
		timeout: 60000
	});
	catalogState.docStatus = catalogResp?.status() ?? 0;
	catalogState.docCsp = catalogResp?.headers()['content-security-policy'] ?? '';
	await waitFor(
		catalogPage,
		() => document.querySelectorAll('[data-testid="twin-catalog-list"] [data-testid^="twin-catalog-link-"]').length === 52,
		30000,
		'e4 catalog 52 cards ready'
	);
	await catalogPage.evaluate(() => document.fonts?.ready);
	await catalogPage.waitForTimeout(400);
	const catalogGlass = await catalogPage.evaluate(() => {
		const card = document.querySelector('.ikiz-card');
		const s = card ? getComputedStyle(card) : null;
		const pseudo = (which, prop) => (card ? getComputedStyle(card, which)[prop] : null);
		const nav = document.querySelector('.global-nav .lg-nav');
		const dock = document.querySelector('.lg-filter-dock');
		return {
			cards: document.querySelectorAll('.ikiz-card').length,
			cardCls: card ? String(card.className) : '',
			cardBf: s?.backdropFilter,
			cardBg: s?.backgroundImage,
			cardBgColor: s?.backgroundColor,
			cardRadius: s?.borderRadius,
			cardShadow: s?.boxShadow,
			cardBeforeBg: pseudo('::before', 'backgroundImage'),
			cardAfterBg: pseudo('::after', 'backgroundImage'),
			navBf: nav ? getComputedStyle(nav).backdropFilter : null,
			dockBf: dock ? getComputedStyle(dock).backdropFilter : null
		};
	});
	check(
		'e4 catalog live parity: 52 .ikiz-card .lg-glass-card.lg-surface use live nav-fill + Fresnel rim + dome + live 24px blur; nav + filter dock identical live blur',
		catalogGlass.cards === 52 &&
			/lg-glass-card/.test(catalogGlass.cardCls) &&
			/lg-surface/.test(catalogGlass.cardCls) &&
			catalogGlass.cardBf === catalogGlass.navBf &&
			/blur\(24px\)/.test(catalogGlass.cardBf ?? '') &&
			/linear-gradient/.test(catalogGlass.cardBg ?? '') &&
			catalogGlass.cardRadius === '24px' &&
			catalogGlass.cardShadow !== 'none' &&
			/linear-gradient/.test(catalogGlass.cardBeforeBg ?? '') &&
			/gradient/.test(catalogGlass.cardAfterBg ?? '') &&
			/blur\(24px\)/.test(catalogGlass.navBf ?? '') &&
			catalogGlass.dockBf === catalogGlass.navBf,
		JSON.stringify(catalogGlass)
	);
	await runAxe(catalogPage, 'e4 catalog lg4');
	check(
		'e4 catalog zero console/page/HTTP errors',
		catalogState.problems.length === 0,
		catalogState.problems.slice(0, 5).join(' | ')
	);
	await catalogCtx.close();
}

async function testTwinSeasonsE5(browser) {
	const PROFILE_EXPECT = {
		spring: { kind: 'rain_streaks', particles: '420', snow: 'off', ice: 'off', flock: '5' },
		summer: { kind: 'evaporation_mist', particles: '90', snow: 'off', ice: 'off', flock: '4' },
		autumn: { kind: 'drifting_leaves', particles: '110', snow: 'off', ice: 'off', flock: '14' },
		winter: { kind: 'snowfall', particles: '560', snow: 'on', ice: 'on', flock: '0' }
	};
	const readSeasonState = (page) =>
		page.evaluate(() => {
			const stage = document.querySelector('[data-testid="twin-diorama"]');
			const badge = document.querySelector('[data-testid="twin-season-honesty-badge"]');
			const badgeRect = badge?.getBoundingClientRect();
			const cards = [...document.querySelectorAll('.twin-entity-card')].map((el) =>
				el.getAttribute('data-testid') ?? ''
			);
			const all = [...document.querySelectorAll('*')];
			const bf = all.filter((el) => {
				const s = getComputedStyle(el);
				return s.backdropFilter && s.backdropFilter !== 'none';
			});
			const blur = all.filter((el) => {
				const s = getComputedStyle(el);
				return s.filter && s.filter !== 'none' && /blur\(/i.test(s.filter);
			});
			return {
				stageSeason: stage?.getAttribute('data-season'),
				pageSeason: document.querySelector('[data-testid="twin-page"]')?.getAttribute('data-season'),
				kind: stage?.getAttribute('data-weather-kind'),
				particles: stage?.getAttribute('data-weather-particles'),
				snow: stage?.getAttribute('data-snowline'),
				ice: stage?.getAttribute('data-ice-rim'),
				flock: stage?.getAttribute('data-flock-birds'),
				foliage: stage?.getAttribute('data-foliage-hex'),
				terrainBuilds: stage?.getAttribute('data-terrain-builds'),
				terrainGeometryId: stage?.getAttribute('data-terrain-geometry-id'),
				seasonSwitches: stage?.getAttribute('data-season-switches'),
				entityCount: document.querySelector('[data-testid="twin-page"]')?.getAttribute('data-season-entity-count'),
				cards,
				badgeText: badge?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
				badgeVisible: Boolean(badgeRect && badgeRect.width > 0 && badgeRect.height > 0 && badgeRect.left >= 0 && badgeRect.right <= window.innerWidth + 0.5),
				badgeBackdropFilter: badge ? getComputedStyle(badge).backdropFilter : null,
				gpuBfCount: bf.length,
				gpuBlurFilterCount: blur.length,
				theme: document.documentElement.dataset.theme ?? '',
				lang: document.documentElement.lang ?? '',
				motionPressed: document.querySelector('[data-testid="twin-motion-toggle"]')?.getAttribute('aria-pressed')
			};
		});
	const waitSeason = async (page, season) => {
		await waitFor(
			page,
			(s) => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-season') === s,
			10000,
			`e5 season ${season}`,
			season
		);
		await page.waitForTimeout(360);
	};
	const closeStateOk = (state, label) => {
		check(`e5 ${label} zero console/page/HTTP errors`, state.problems.length === 0, state.problems.slice(0, 5).join(' | '));
	};

	// Desktop dark 1440: all 4 seasons, profile attributes, entity changes, zero terrain rebuild, GPU budget.
	const darkCtx = await createContext(browser, { mobile: false });
	await darkCtx.addInitScript(() => {
		try {
			localStorage.setItem('hydroindex.design.theme', 'deep-sapphire');
		} catch {
			/* storage unavailable */
		}
	});
	const darkPage = await darkCtx.newPage();
	const darkState = trackPage(darkPage, 'e5-desktop-dark');
	const darkResp = await darkPage.goto(`${BASE}/ikiz/1?mevsim=kis`, { waitUntil: 'domcontentloaded', timeout: 60000 });
	darkState.docStatus = darkResp?.status() ?? 0;
	darkState.docCsp = darkResp?.headers()['content-security-policy'] ?? '';
	await waitFor(
		darkPage,
		() => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode') === 'webgl',
		30000,
		'e5 desktop dark twin ready'
	);
	await darkPage.evaluate(() => document.fonts?.ready);
	await darkPage.waitForTimeout(650);
	const baseline = await readSeasonState(darkPage);
	check(
		'e5 desktop dark baseline winter profile + visible TR honesty badge + theme',
		baseline.stageSeason === 'winter' &&
			baseline.kind === PROFILE_EXPECT.winter.kind &&
			baseline.particles === PROFILE_EXPECT.winter.particles &&
			baseline.snow === 'on' &&
			baseline.ice === 'on' &&
			baseline.flock === '0' &&
			baseline.foliage === '#C8DDE9' &&
			baseline.badgeVisible &&
			baseline.badgeText === 'Görsel bağlam · ölçüm değildir' &&
			baseline.theme === 'deep-sapphire' &&
			baseline.lang === 'tr',
		JSON.stringify({ baseline })
	);
	check(
		'e5 desktop dark baseline GPU budget (<=4 outer backdrop-filter, 0 blur filter, badge no blur)',
		baseline.gpuBfCount <= 4 &&
			baseline.gpuBfCount >= 2 &&
			baseline.gpuBlurFilterCount === 0 &&
			baseline.badgeBackdropFilter === 'none',
		JSON.stringify({ bf: baseline.gpuBfCount, blur: baseline.gpuBlurFilterCount, badge: baseline.badgeBackdropFilter })
	);
	let prevSwitches = Number(baseline.seasonSwitches ?? '0');
	const darkCounts = {};
	for (const season of ['spring', 'summer', 'autumn', 'winter']) {
		await darkPage.click(`[data-testid="twin-season-${season}"]`);
		await waitSeason(darkPage, season);
		const st = await readSeasonState(darkPage);
		const expected = PROFILE_EXPECT[season];
		darkCounts[season] = { cards: st.cards.length, entityCount: st.entityCount };
		check(
			`e5 dark ${season}: profile kind/count/snow/ice/flock + honesty badge + zero terrain geometry rebuild`,
			st.stageSeason === season &&
				st.pageSeason === season &&
				st.kind === expected.kind &&
				st.particles === expected.particles &&
				st.snow === expected.snow &&
				st.ice === expected.ice &&
				st.flock === expected.flock &&
				st.terrainBuilds === baseline.terrainBuilds &&
				st.terrainGeometryId === baseline.terrainGeometryId &&
				Number(st.seasonSwitches) === prevSwitches + 1 &&
				st.badgeVisible &&
				st.badgeText === 'Görsel bağlam · ölçüm değildir' &&
				st.gpuBlurFilterCount === 0 &&
				st.gpuBfCount <= 4,
			JSON.stringify({ st, expected, baselineBuilds: baseline.terrainBuilds })
		);
		prevSwitches = Number(st.seasonSwitches);
		if (season === 'autumn') {
			check(
				'e5 autumn seasonal entity metadata: flora_autumn_poplar absent on this lake but winter-only exclusions visible vs spring',
				!st.cards.includes('twin-entity-flora_autumn_poplar'),
				JSON.stringify(st.cards.slice(0, 12))
			);
		}
		if (season === 'spring') {
			check(
				'e5 spring seasonal entity metadata includes halophyte + macrophyte cards',
				st.cards.includes('twin-entity-flora_halophyte') &&
					st.cards.includes('twin-entity-aqua_macrophyte'),
				JSON.stringify(st.cards.filter((x) => /halophyte|macrophyte/.test(x)))
			);
		}
		if (season === 'winter') {
			check(
				'e5 winter seasonal entity metadata removes halophyte + macrophyte cards and changes visible count',
				!st.cards.includes('twin-entity-flora_halophyte') &&
					!st.cards.includes('twin-entity-aqua_macrophyte') &&
					darkCounts.spring.cards > darkCounts.winter.cards &&
					darkCounts.spring.cards !== darkCounts.winter.cards,
				JSON.stringify(darkCounts)
			);
		}
		await shot(darkPage, `e5-season-${season}-dark`);
		if (season === 'autumn') await runAxe(darkPage, 'e5 desktop autumn dark');
	}
	check(
		'e5 desktop dark all four seasons unmistakable + zero rebuild total switches',
		prevSwitches === 4 &&
			Number(baseline.terrainBuilds) === 1,
		JSON.stringify({ prevSwitches, builds: baseline.terrainBuilds })
	);
	closeStateOk(darkState, 'desktop dark seasons');
	await darkCtx.close();

	// Desktop light 1440: all 4 seasons + EN locale honesty badge/season labels.
	const lightCtx = await createContext(browser, { mobile: false });
	const lightPage = await lightCtx.newPage();
	const lightState = trackPage(lightPage, 'e5-desktop-light');
	const lightResp = await lightPage.goto(`${BASE}/ikiz/1?mevsim=kis`, { waitUntil: 'domcontentloaded', timeout: 60000 });
	lightState.docStatus = lightResp?.status() ?? 0;
	lightState.docCsp = lightResp?.headers()['content-security-policy'] ?? '';
	await waitFor(
		lightPage,
		() => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode') === 'webgl',
		30000,
		'e5 desktop light twin ready'
	);
	await lightPage.evaluate(() => document.fonts?.ready);
	await lightPage.waitForTimeout(500);
	// Advance motion briefly and pause so light echoes differ from the E4 paused t=0 baseline while staying crisp.
	await lightPage.click('[data-testid="twin-motion-toggle"]');
	await lightPage.waitForTimeout(280);
	await lightPage.click('[data-testid="twin-motion-toggle"]');
	await lightPage.waitForTimeout(140);
	const lightInitial = await readSeasonState(lightPage);
	check(
		'e5 desktop light baseline theme sunlit-aqua + honesty badge',
		lightInitial.theme === 'sunlit-aqua' && lightInitial.badgeText === 'Görsel bağlam · ölçüm değildir',
		JSON.stringify({ theme: lightInitial.theme, badge: lightInitial.badgeText })
	);
	for (const season of ['spring', 'summer', 'autumn', 'winter']) {
		await lightPage.click(`[data-testid="twin-season-${season}"]`);
		await waitSeason(lightPage, season);
		const st = await readSeasonState(lightPage);
		const expected = PROFILE_EXPECT[season];
		check(
			`e5 light ${season}: profile active + zero terrain rebuild + GPU budget`,
			st.stageSeason === season &&
				st.kind === expected.kind &&
				st.particles === expected.particles &&
				st.snow === expected.snow &&
				st.ice === expected.ice &&
				st.flock === expected.flock &&
				st.terrainBuilds === lightInitial.terrainBuilds &&
				st.terrainGeometryId === lightInitial.terrainGeometryId &&
				st.gpuBlurFilterCount === 0 &&
				st.gpuBfCount <= 4,
			JSON.stringify({ st, expected })
		);
		await shot(lightPage, `e5-season-${season}-light`);
	}
	await lightPage.click('[data-testid="locale-toggle"]');
	await lightPage.waitForTimeout(260);
	const enState = await lightPage.evaluate(() => ({
		badge: document.querySelector('[data-testid="twin-season-honesty-badge"]')?.textContent?.replace(/\s+/g, ' ').trim() ?? '',
		lang: document.documentElement.lang,
		seasonAria: [...document.querySelectorAll('.twin-season-switcher .sd-btn')].map((el) => el.getAttribute('aria-label'))
	}));
	check(
		'e5 EN locale via $lib/i18n: honesty badge + season selector labels',
		enState.lang === 'en' &&
			enState.badge === 'Visual context · not measured' &&
			JSON.stringify(enState.seasonAria) === JSON.stringify(['Spring', 'Summer', 'Autumn', 'Winter']),
		JSON.stringify(enState)
	);
	await lightPage.click('[data-testid="locale-toggle"]');
	await lightPage.waitForTimeout(180);
	closeStateOk(lightState, 'desktop light seasons');
	await lightCtx.close();

	// Reduced motion: crisp static frame, byte-identical across 650ms idle, still switches seasons.
	const rmCtx = await createContext(browser, { mobile: false, reducedMotion: 'reduce' });
	const rmPage = await rmCtx.newPage();
	const rmState = trackPage(rmPage, 'e5-reduced-motion');
	const rmResp = await rmPage.goto(`${BASE}/ikiz/1?mevsim=autumn`, { waitUntil: 'domcontentloaded', timeout: 60000 });
	rmState.docStatus = rmResp?.status() ?? 0;
	rmState.docCsp = rmResp?.headers()['content-security-policy'] ?? '';
	await waitFor(
		rmPage,
		() => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode') === 'webgl',
		30000,
		'e5 reduced-motion twin ready'
	);
	await rmPage.evaluate(() => document.fonts?.ready);
	await rmPage.waitForTimeout(550);
	const rmMedia = await rmPage.evaluate(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches);
	const rmState1 = await readSeasonState(rmPage);
	const rmCanvas1 = await rmPage.locator('[data-testid="twin-canvas"]').screenshot();
	const rmBuf1 = await rmPage.screenshot();
	await rmPage.waitForTimeout(650);
	const rmCanvas2 = await rmPage.locator('[data-testid="twin-canvas"]').screenshot();
	writeFileSync(join(SHOT_DIR, `${PREFIX}-e5-reduced-motion-autumn.png`), rmBuf1);
	const rmDock = await rmPage.evaluate(() => {
		const dock = document.querySelector('.twin-season-dock')?.getBoundingClientRect();
		return { left: dock?.left ?? -1, right: dock?.right ?? -1, vw: window.innerWidth };
	});
	check(
		'e5 reduced-motion autumn: media active, paused, crisp static identical canvas frames, centered dock, profile active',
		rmMedia === true &&
			rmState1.stageSeason === 'autumn' &&
			rmState1.kind === 'drifting_leaves' &&
			rmState1.particles === '110' &&
			rmState1.flock === '14' &&
			rmState1.motionPressed === 'false' &&
			rmDock.left >= 0 &&
			rmDock.right <= rmDock.vw + 0.5 &&
			Math.abs((rmDock.left + rmDock.right) / 2 - rmDock.vw / 2) <= 1 &&
			rmCanvas1.equals(rmCanvas2),
		JSON.stringify({ rmMedia, st: rmState1, rmDock, identical: rmCanvas1.equals(rmCanvas2) })
	);
	await rmPage.click('[data-testid="twin-season-winter"]');
	await waitSeason(rmPage, 'winter');
	const rmWinter = await readSeasonState(rmPage);
	check(
		'e5 reduced-motion season switch keeps static fallback + zero rebuild',
		rmWinter.stageSeason === 'winter' &&
			rmWinter.snow === 'on' &&
			rmWinter.ice === 'on' &&
			rmWinter.kind === 'snowfall' &&
			rmWinter.terrainGeometryId === rmState1.terrainGeometryId,
		JSON.stringify(rmWinter)
	);
	await runAxe(rmPage, 'e5 reduced-motion autumn');
	closeStateOk(rmState, 'reduced-motion');
	await rmCtx.close();

	// Mobile 390: dark winter + light autumn, badge visible within viewport, no overflow.
	const mobileCtx = await createContext(browser, { mobile: true });
	await mobileCtx.addInitScript(() => {
		try {
			localStorage.setItem('hydroindex.design.theme', 'deep-sapphire');
		} catch {
			/* storage unavailable */
		}
	});
	const mobilePage = await mobileCtx.newPage();
	const mobileState = trackPage(mobilePage, 'e5-mobile');
	const mobileResp = await mobilePage.goto(`${BASE}/ikiz/1?mevsim=kis`, { waitUntil: 'domcontentloaded', timeout: 60000 });
	mobileState.docStatus = mobileResp?.status() ?? 0;
	mobileState.docCsp = mobileResp?.headers()['content-security-policy'] ?? '';
	await waitFor(
		mobilePage,
		() => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode') === 'webgl',
		30000,
		'e5 mobile twin ready'
	);
	await mobilePage.evaluate(() => document.fonts?.ready);
	await mobilePage.waitForTimeout(600);
	const mobileWinter = await readSeasonState(mobilePage);
	const mobileOverflow = await mobilePage.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
	check(
		'e5 mobile 390 winter dark: profile, badge visible in viewport, zero overflow',
		mobileWinter.stageSeason === 'winter' &&
			mobileWinter.kind === 'snowfall' &&
			mobileWinter.particles === '560' &&
			mobileWinter.badgeVisible &&
			mobileWinter.badgeText === 'Görsel bağlam · ölçüm değildir' &&
			mobileWinter.theme === 'deep-sapphire' &&
			mobileWinter.gpuBfCount === 0 &&
			mobileOverflow <= 1,
		JSON.stringify({ mobileWinter, mobileOverflow })
	);
	await runAxe(mobilePage, 'e5 mobile winter dark');
	await shot(mobilePage, 'e5-mobile-390-winter-dark');
	// Open the season sheet, switch to autumn, toggle light theme.
	await mobilePage.locator('.mobile-bottom-bar .mb-btn').nth(1).click();
	await mobilePage.waitForSelector('.mobile-sheet', { timeout: 5000 });
	await mobilePage.locator('.ms-season-btn').nth(2).click();
	await waitSeason(mobilePage, 'autumn');
	await mobilePage.click('[data-testid="theme-toggle"]');
	await mobilePage.waitForTimeout(420);
	const mobileAutumn = await readSeasonState(mobilePage);
	check(
		'e5 mobile 390 autumn light: sheet season switch + theme toggle + badge',
		mobileAutumn.stageSeason === 'autumn' &&
			mobileAutumn.kind === 'drifting_leaves' &&
			mobileAutumn.flock === '14' &&
			mobileAutumn.theme === 'sunlit-aqua' &&
			mobileAutumn.badgeVisible &&
			mobileAutumn.badgeText === 'Görsel bağlam · ölçüm değildir',
		JSON.stringify(mobileAutumn)
	);
	await shot(mobilePage, 'e5-mobile-390-autumn-light');
	closeStateOk(mobileState, 'mobile seasons');
	await mobileCtx.close();

	// E4 nit proof: 769/820/900 narrow panels (250px) keep "Bilimsel dosya" fully inside the panel.
	const narrowCtx = await createContext(browser, { mobile: false });
	const narrowPage = await narrowCtx.newPage();
	const narrowState = trackPage(narrowPage, 'e5-narrow-backlink');
	const narrowResp = await narrowPage.goto(`${BASE}/ikiz/1?mevsim=kis`, { waitUntil: 'domcontentloaded', timeout: 60000 });
	narrowState.docStatus = narrowResp?.status() ?? 0;
	narrowState.docCsp = narrowResp?.headers()['content-security-policy'] ?? '';
	await waitFor(
		narrowPage,
		() => document.querySelector('[data-testid="twin-diorama"]')?.getAttribute('data-render-mode') === 'webgl',
		30000,
		'e5 narrow twin ready'
	);
	await narrowPage.evaluate(() => document.fonts?.ready);
	await narrowPage.waitForTimeout(450);
	for (const width of [1440, 900, 820, 769]) {
		await narrowPage.setViewportSize({ width, height: 900 });
		await narrowPage.waitForTimeout(300);
		const narrow = await narrowPage.evaluate(() => {
			const panel = document.querySelector('[data-testid="twin-wing-briefing"]');
			const btn = document.querySelector('[data-testid="twin-back-link"]');
			const label = btn?.querySelector('span:last-child');
			const hudTop = document.querySelector('[data-testid="twin-wing-briefing"] .hud-top');
			const pr = panel?.getBoundingClientRect();
			const br = btn?.getBoundingClientRect();
			const lr = label?.getBoundingClientRect();
			return {
				panelW: Math.round(pr?.width ?? 0),
				panelRight: pr?.right ?? 0,
				btnLeft: br?.left ?? 0,
				btnRight: br?.right ?? 0,
				btnClientW: btn?.clientWidth ?? 0,
				btnScrollW: btn?.scrollWidth ?? 0,
				labelLeft: lr?.left ?? 0,
				labelRight: lr?.right ?? 0,
				labelClientW: label?.clientWidth ?? 0,
				labelScrollW: label?.scrollWidth ?? 0,
				labelText: label?.textContent?.trim() ?? '',
				labelVisible: Boolean(lr && lr.width > 0 && lr.height > 0),
				hudTopWrap: hudTop ? getComputedStyle(hudTop).flexWrap : '',
				pageOverflow: document.documentElement.scrollWidth - window.innerWidth
			};
		});
		check(
			`e5 narrow ${width}px: panel ${narrow.panelW}px back-link "Bilimsel dosya" fully visible unclipped inside panel` +
				(width === 1440 ? ' (1440 look untouched: nowrap header)' : ''),
			narrow.labelText === 'Bilimsel dosya' &&
				narrow.labelVisible &&
				narrow.labelLeft >= narrow.btnLeft - 0.5 &&
				narrow.labelRight <= narrow.btnRight + 0.5 &&
				narrow.btnRight <= narrow.panelRight + 0.5 &&
				narrow.labelScrollW <= narrow.labelClientW + 1 &&
				narrow.btnScrollW <= narrow.btnClientW + 1 &&
				narrow.pageOverflow <= 1 &&
				(width === 1440 ? narrow.hudTopWrap === 'nowrap' : true),
			JSON.stringify(narrow)
		);
		if (width !== 1440) await shot(narrowPage, `e5-narrow-${width}-backlink`);
	}
	closeStateOk(narrowState, 'narrow back-link proof');
	await narrowCtx.close();
}


async function testLocaleSwitching(browser) {
	for (const spec of [
		{ path: '/', label: 'i18n-home', wait: () => document.querySelector('[data-testid="home-title"]') && document.querySelectorAll('[data-testid^="home-card-"]').length >= 3, tr: 'kanıtlı atlası', en: 'evidenced atlas' },
		{ path: '/sular/1', label: 'i18n-lake', wait: () => Boolean(document.querySelector('[data-testid="lake-title"]') && document.querySelector('[data-testid="kpi-strip"]')), tr: 'Veri ve kanıt', en: 'Data and evidence' }
	]) {
		const { ctx, page, state } = await openRoute(browser, { path: spec.path, mobile: false, label: spec.label });
		await waitFor(page, spec.wait, 30000, `${spec.label} ready`);
		await page.waitForTimeout(250);
		const tr = await page.evaluate(() => ({
			lang: document.documentElement.lang,
			stored: localStorage.getItem('hydroindex.locale'),
			text: document.body.innerText,
			toggle: (() => { const r = document.querySelector('[data-testid="locale-toggle"]')?.getBoundingClientRect(); return { w: r?.width ?? 0, h: r?.height ?? 0, pressed: document.querySelector('[data-testid="locale-toggle"]')?.getAttribute('aria-pressed') }; })()
		}));
		check(
			`${spec.label} TR default lang=tr, switcher >=44px, Turkish copy, zero banned jargon`,
			tr.lang === 'tr' &&
				tr.stored === null &&
				tr.toggle.w >= 44 &&
				tr.toggle.h >= 44 &&
				tr.toggle.pressed === 'false' &&
				tr.text.includes(spec.tr) &&
				findBannedVisitorJargon(`${tr.text}\n${(await collectVisibleCopy(page, 'body')).attrs.join('\n')}`).length === 0,
			JSON.stringify({ lang: tr.lang, stored: tr.stored, toggle: tr.toggle })
		);
		await page.click('[data-testid="locale-toggle"]');
		await waitFor(page, () => document.documentElement.lang === 'en', 5000, `${spec.label} EN lang`);
		await page.waitForTimeout(250);
		const en = await page.evaluate(() => ({
			lang: document.documentElement.lang,
			stored: localStorage.getItem('hydroindex.locale'),
			text: document.body.innerText,
			pressed: document.querySelector('[data-testid="locale-toggle"]')?.getAttribute('aria-pressed')
		}));
		const enCopy = await collectVisibleCopy(page, 'body');
		check(
			`${spec.label} EN switch updates lang/localStorage/copy + zero banned jargon`,
			en.lang === 'en' &&
				en.stored === 'en' &&
				en.pressed === 'true' &&
				en.text.includes(spec.en) &&
				findBannedVisitorJargon(`${enCopy.text}\n${enCopy.attrs.join('\n')}`).length === 0,
			JSON.stringify({ lang: en.lang, stored: en.stored, pressed: en.pressed, banned: findBannedVisitorJargon(`${enCopy.text}\n${enCopy.attrs.join('\n')}`).slice(0, 5) })
		);
		await page.reload({ waitUntil: 'domcontentloaded' });
		await waitFor(page, spec.wait, 30000, `${spec.label} reload ready`);
		await page.waitForTimeout(250);
		const reloaded = await page.evaluate(() => ({
			lang: document.documentElement.lang,
			stored: localStorage.getItem('hydroindex.locale'),
			pressed: document.querySelector('[data-testid="locale-toggle"]')?.getAttribute('aria-pressed'),
			text: document.body.innerText
		}));
		check(
			`${spec.label} EN persists across reload`,
			reloaded.lang === 'en' && reloaded.stored === 'en' && reloaded.pressed === 'true' && reloaded.text.includes(spec.en),
			JSON.stringify({ lang: reloaded.lang, stored: reloaded.stored, pressed: reloaded.pressed })
		);
		await page.click('[data-testid="locale-toggle"]');
		await waitFor(page, () => document.documentElement.lang === 'tr', 5000, `${spec.label} back TR`);
		const back = await page.evaluate(() => ({
			lang: document.documentElement.lang,
			stored: localStorage.getItem('hydroindex.locale'),
			pressed: document.querySelector('[data-testid="locale-toggle"]')?.getAttribute('aria-pressed')
		}));
		check(
			`${spec.label} switch back to TR updates lang/localStorage`,
			back.lang === 'tr' && back.stored === 'tr' && back.pressed === 'false',
			JSON.stringify(back)
		);
		check(`${spec.label} zero console/page/HTTP errors`, state.problems.length === 0, state.problems.slice(0, 4).join(' | '));
		await ctx.close();
	}
}

const browser = await launch();
async function timed(name, fn) {
	const t0 = Date.now();
	const out = await fn();
	console.log(`[SECTION] ${name}: ${((Date.now() - t0) / 1000).toFixed(1)}s`);
	return out;
}
try {
	if (process.env.HYDROINDEX_E4_ONLY === '1') {
		await timed('e4-twin-workspace', () => testTwinWorkspaceE4(browser));
		await timed('e5-twin-seasons', () => testTwinSeasonsE5(browser));
		await timed('i18n-locale', () => testLocaleSwitching(browser));
	} else {
	await timed('e4-twin-workspace', () => testTwinWorkspaceE4(browser));
	await timed('e5-twin-seasons', () => testTwinSeasonsE5(browser));
	await timed('i18n-locale', () => testLocaleSwitching(browser));
	await timed('home-desktop', () => testHome(browser, false));
	await timed('home-mobile', () => testHome(browser, true));
	await timed('manifest-fallback', () => testTwinManifestFallback(browser));

	await timed('harita', () => testAtlasRoute(browser, {
		path: '/harita',
		label: 'harita',
		shotName: 'harita',
		checkZoom: true,
		waitFn: (page) =>
			waitFor(
				page,
				() => document.querySelector('[data-testid="atlas-root"]')?.dataset.mapReady === 'true',
				45000,
				'harita map ready'
			),
		extra: async (page, label, state) => {
			await page.selectOption('#atlas-type', 'wetland');
			await waitFor(
				page,
				() => {
					const text = document.querySelector('[data-testid="atlas-results"]')?.textContent ?? '';
					return text.includes('Kızılırmak Deltası') && text.includes('Göksu Deltası');
				},
				20000,
				'harita wetland filter results'
			);
			const wetlandResults = (await page.textContent('[data-testid="atlas-results"]')) ?? '';
			const wetlandReq = state.requests.find(
				(u) =>
					u.includes('/api/v1/water-bodies?') &&
					u.includes('limit=12') &&
					u.includes('type=wetland')
			);
			check(
				`${label} /harita wetland filter lists live Kızılırmak/Göksu Deltası`,
				/Kızılırmak Deltası/.test(wetlandResults) && /Göksu Deltası/.test(wetlandResults),
				wetlandResults.replace(/\s+/g, ' ').slice(0, 140)
			);
			check(
				`${label} /harita wetland filter bounded API request`,
				Boolean(wetlandReq),
				wetlandReq || 'missing'
			);
		}
	}));
	await timed('atlas', () => testAtlasRoute(browser, {
		path: '/atlas',
		label: 'atlas',
		shotName: 'atlas',
		waitFn: (page) =>
			waitFor(
				page,
				() =>
					document.querySelector('[data-testid="atlas-overview"]') &&
					document.querySelector('[data-testid="kpi-observations-value"]')?.textContent?.trim() &&
					document.querySelectorAll('[data-testid^="coverage-cell-"]').length > 0,
				30000,
				'atlas overview ready'
			),
		extra: async (page, label) => {
			const cell = page.locator('[data-testid^="coverage-cell-"]').first();
			await cell.scrollIntoViewIfNeeded();
			await cell.click();
			await waitFor(
				page,
				() =>
					document.querySelectorAll('[data-testid="evidence-drawer"] [data-testid="evidence-row"]').length > 0,
				15000,
				'atlas coverage drawer rows'
			);
			await page.waitForTimeout(200);
			await checkDrawerCopyClean(page, `${label} atlas coverage`);
			await closeDrawerWithEscape(page, null, `${label} atlas coverage`);
		}
	}));
	await timed('karsilastir', () => testAtlasRoute(browser, {
		path: '/karsilastir',
		label: 'karsilastir',
		shotName: 'karsilastir',
		waitFn: (page) =>
			waitFor(
				page,
				() =>
					document.querySelector('[data-testid="atlas-compare"]') &&
					document.querySelectorAll('[data-testid^="compare-body-"]').length >= 2,
				30000,
				'compare ready'
			),
		extra: async (page, label) => {
			const initial = await page.evaluate(() => ({
				search: window.location.search,
				on: document.querySelectorAll('[data-testid^="compare-body-"][aria-pressed="true"]').length
			}));
			check(
				`${label} url mirrors compare selection (?ids=&prop=)`,
				/ids=\d/.test(initial.search) && /prop=/.test(initial.search) && initial.on >= 2,
				JSON.stringify(initial)
			);
			const target = page.locator('[data-testid^="compare-body-"][aria-pressed="false"]').first();
			let after = initial.search;
			if (await target.count()) {
				await target.click();
				await page.waitForLoadState('networkidle');
				after = await page.evaluate(() => window.location.search);
				check(`${label} url updates when a body is picked`, after !== initial.search && /ids=/.test(after), after);
			}
			await page.reload({ waitUntil: 'networkidle' });
			await waitFor(
				page,
				() => document.querySelectorAll('[data-testid^="compare-body-"]').length >= 2,
				30000,
				'compare reload'
			);
			const restored = await page.evaluate(() => ({
				search: window.location.search,
				on: document.querySelectorAll('[data-testid^="compare-body-"][aria-pressed="true"]').length
			}));
			check(
				`${label} url survives reload (bookmarkable)`,
				restored.search === after && restored.on >= 2,
				JSON.stringify(restored)
			);
			const range = page.locator('[data-testid^="compare-range-"]').first();
			await range.scrollIntoViewIfNeeded();
			await range.click();
			await waitFor(
				page,
				() =>
					document.querySelectorAll('[data-testid="evidence-drawer"] [data-testid="evidence-row"]').length > 0,
				15000,
				'compare range drawer rows'
			);
			await page.waitForTimeout(200);
			await checkDrawerCopyClean(page, `${label} compare range`);
			await closeDrawerWithEscape(page, null, `${label} compare range`);
		}
	}));

	await timed('twin-catalog-desktop', () => testTwinCatalog(browser, false));
	await timed('twin-catalog-mobile', () => testTwinCatalog(browser, true));

	await timed('van-desktop', () => testVanDesktop(browser));
	await timed('van-mobile', () => testVanMobile(browser));
	await timed('sultan-desktop', () => testSultan(browser, false));
	await timed('sultan-mobile', () => testSultan(browser, true));
	await timed('egirdir-desktop', () => testEgirdir(browser, false));
	await timed('egirdir-mobile', () => testEgirdir(browser, true));
	for (const spec of CATALOG_ROUTES) {
		await timed(`${spec.archetype}-desktop`, () => testCatalogArchetype(browser, false, spec));
		await timed(`${spec.archetype}-mobile`, () => testCatalogArchetype(browser, true, spec));
	}
	await timed('reduced-motion', () => testReducedMotion(browser));
	await timed('retry-404', () => testRetryAnd404(browser));
	}
} finally {
	await browser.close();
}

// Screenshot index: sizes + all distinct sha256.
for (const record of shotRecords) {
	if (record.name.includes('desktop')) {
		check(
			`${record.name} size 1440x900`,
			record.width === 1440 && record.height === 900,
			`${record.width}x${record.height}`
		);
	} else if (record.name.includes('mobile')) {
		check(
			`${record.name} size 780x1688 (390x844@2)`,
			record.width === 780 && record.height === 1688,
			`${record.width}x${record.height}`
		);
	}
}
const seenHashes = new Map();
let duplicateShots = 0;
for (const record of shotRecords) {
	if (seenHashes.has(record.sha256)) {
		duplicateShots += 1;
		failures.push(`duplicate screenshot hash ${record.name} == ${seenHashes.get(record.sha256)}`);
	} else seenHashes.set(record.sha256, record.name);
}
check(
	'all new screenshots distinct sha256',
	duplicateShots === 0 && shotRecords.length > 0,
	`count=${shotRecords.length} duplicate=${duplicateShots}`
);

metrics.screenshots = shotRecords;
metrics.axeCriticalSerious = metrics.axe.reduce((acc, a) => acc + a.criticalSerious, 0);

const reportPath = process.env.HYDROINDEX_REPORT_JSON;
if (reportPath) {
	writeFileSync(
		reportPath,
		JSON.stringify(
			{
				...metrics,
				failures,
				ok: failures.length === 0
			},
			null,
			2
		)
	);
	console.log(`\nWrote metrics JSON: ${reportPath}`);
}
console.log('\n--- METRICS JSON ---');
console.log(
	JSON.stringify(
		{
			checks: metrics.checks,
			pages: metrics.pages,
			axe: metrics.axe.map((a) => ({
				label: a.label,
				version: a.version,
				criticalSerious: a.criticalSerious
			})),
			screenshots: shotRecords.map((s) => ({
				name: s.name,
				width: s.width,
				height: s.height,
				bytes: s.bytes,
				sha256: s.sha256
			}))
		},
		null,
		2
	)
);
if (failures.length) {
	console.error(`\nVERIFY FAILED (${failures.length}):`);
	for (const failure of failures) console.error(`  ${failure}`);
	process.exit(1);
}
console.log('\nVERIFY PROD GATE 4: ALL PASS');
