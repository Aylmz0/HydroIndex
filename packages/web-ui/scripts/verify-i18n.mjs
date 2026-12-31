#!/usr/bin/env node
/**
 * E3b TR↔EN Playwright verification matrix.
 *
 * Base URL: HYDROINDEX_BASE_URL (default http://127.0.0.1:8765).
 * Screenshots: HYDROINDEX_SHOT_DIR (default packages/web-ui/screenshots-i18n),
 * names use HYDROINDEX_SHOT_PREFIX (default "e3b").
 *
 * Checks on every route/viewport:
 *  - TR default, <html lang="tr">, switcher target >=44px, no raw keys, no banned jargon.
 *  - Click TR|EN switcher → EN text, lang="en", localStorage hydroindex.locale=en,
 *    aria-pressed=true, zero Turkish UI chrome, zero banned jargon, zero raw keys.
 *  - Reload persists EN (lang + localStorage + EN chrome), then return to TR.
 *  - TR and EN screenshots for `/`, `/ikiz`, `/ikiz/1`, `/harita`,
 *    `/karsilastir`, `/atlas`, `/sular/1` at 1440 and 390.
 */
import { chromium } from 'playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { findBannedJargon } from '../src/lib/copy.ts';
import { TR_DICTIONARY } from '../src/lib/i18n/dictionary.ts';

const pkgRoot = join(dirname(fileURLToPath(import.meta.url)), '..');
const SHOT_DIR = process.env.HYDROINDEX_SHOT_DIR || join(pkgRoot, 'screenshots-i18n');
const PREFIX = process.env.HYDROINDEX_SHOT_PREFIX || 'e3b';
const BASE = process.env.HYDROINDEX_BASE_URL || 'http://127.0.0.1:8765';
mkdirSync(SHOT_DIR, { recursive: true });

const DESKTOP = { width: 1440, height: 900 };
const MOBILE = { width: 390, height: 844 };
const failures = [];
const checks = [];
const stateLog = [];

function check(name, ok, detail = '') {
	checks.push({ name, ok, detail });
	console.log(`${ok ? 'PASS' : 'FAIL'} ${name}${detail ? ` — ${detail}` : ''}`);
	if (!ok) failures.push(`${name}${detail ? ` — ${detail}` : ''}`);
}

const RAW_KEYS = Object.keys(TR_DICTIONARY);
const TURKISH_UI_RE =
	/(?:Keşfet|İkizler|Karşılaştır|Atlas Özeti|Haritada keşfet|Yükleniyor|Kanıt Zinciri|Kanıtı|Gözlem|Kayıtta yok|kayıtta yok|Veri ve kanıt|Tekrar dene|yüklenemedi|Kanıtlı|Ölçüm Satırı|Tümü|İncele|Bilimsel dosya|Varlık Atölyesi|Sahne kontrolleri|Bilgi Paneli|Kaynak makale|Gözlem satırı|Kaynaklar|Katmanlı Yaşam|Yıllara Göre Değişim|Türkiye Su Haritası|Çoklu Göl Karşılaştırması|Yan Yana|Zamansal Eğilim|Derinlik Profili|Habitat Rehberi|Tüm derinlikler|Başlangıç yılı|Bitiş yılı|Değerler ortalanmaz|Kaynak aralıkları|Kapsama|Havza|Göller|Barajlar|Sulak Alanlar|Akarsular|Denizler)/;

const ROUTES = [
	{
		slug: 'home',
		path: '/',
		ready: () => document.querySelector('[data-testid="home-title"]') && document.querySelectorAll('[data-testid^="home-card-"]').length >= 3,
		tr: 'kanıtlı atlası',
		en: 'evidenced atlas'
	},
	{
		slug: 'ikiz',
		path: '/ikiz',
		ready: () => document.querySelector('[data-testid="twin-catalog-title"]') && document.querySelectorAll('[data-testid^="twin-catalog-link-"]').length === 52,
		tr: '52 Dijital İkiz',
		en: '52 Digital Twins'
	},
	{
		slug: 'ikiz-1',
		path: '/ikiz/1',
		ready: () => { const el = document.querySelector('[data-testid="twin-diorama"]'); return Boolean(el && el.getAttribute('data-render-mode') !== 'loading'); },
		tr: 'Görsel bağlam · ölçüm değildir',
		en: 'Visual context · not measured'
	},
	{
		slug: 'harita',
		path: '/harita',
		ready: () => document.querySelector('[data-testid="atlas-root"]')?.dataset.mapReady === 'true',
		tr: 'Türkiye Su Haritası',
		en: 'Türkiye Water Map'
	},
	{
		slug: 'karsilastir',
		path: '/karsilastir',
		ready: () => document.querySelectorAll('[data-testid^="compare-body-"]').length >= 2 && document.querySelector('h1')?.textContent?.length > 0,
		tr: 'Yan Yana Kanıtlı Karşılaştırma',
		en: 'Side-by-Side Evidenced Comparison'
	},
	{
		slug: 'atlas',
		path: '/atlas',
		ready: () => document.querySelector('[data-testid="atlas-overview"]') && document.querySelectorAll('[data-testid^="coverage-cell-"]').length > 0,
		tr: 'Atlas Özeti',
		en: 'Atlas Overview'
	},
	{
		slug: 'sular-1',
		path: '/sular/1',
		ready: () => Boolean(document.querySelector('[data-testid="lake-title"]') && document.querySelector('[data-testid="kpi-strip"]')),
		tr: 'Veri, grafikler ve habitat rehberi',
		en: 'Data, charts and habitat guide'
	}
];

async function collectAudit(page) {
	return page.evaluate(() => {
		const attrs = [];
		for (const el of document.querySelectorAll('[title],[aria-label],[placeholder],[alt]')) {
			for (const name of ['title', 'aria-label', 'placeholder', 'alt']) {
				const value = el.getAttribute(name);
				if (value) attrs.push(value);
			}
		}
		const parts = [];
		const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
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
		const toggle = document.querySelector('[data-testid="locale-toggle"]');
		const tr = toggle?.getBoundingClientRect();
		return {
			lang: document.documentElement.lang,
			htmlLang: document.documentElement.getAttribute('lang'),
			stored: localStorage.getItem('hydroindex.locale'),
			text: parts.join('\n'),
			attrs,
			toggle: {
				exists: Boolean(toggle),
				w: tr?.width ?? 0,
				h: tr?.height ?? 0,
				pressed: toggle?.getAttribute('aria-pressed'),
				label: toggle?.getAttribute('aria-label')
			}
		};
	});
}

function rawKeyHits(copy) {
	const haystack = `${copy.text}\n${copy.attrs.join('\n')}`;
	return RAW_KEYS.filter((key) => haystack.includes(key));
}

function bannedHits(copy) {
	return findBannedJargon(`${copy.text}\n${copy.attrs.join('\n')}`);
}

function turkishChromeHits(copy) {
	const withoutData = copy.text
		.split('\n')
		.filter((line) => !/^(?:Van|Eğirdir|Kızılırmak|Göksu|Atatürk|Marmara|Sultan|Salda|Beyşehir|Tuz)/i.test(line))
		.join('\n');
	const text = `${withoutData}\n${copy.attrs.join('\n')}`;
	const hits = new Set();
	for (const match of text.matchAll(new RegExp(TURKISH_UI_RE.source, TURKISH_UI_RE.flags.includes('g') ? TURKISH_UI_RE.flags : `${TURKISH_UI_RE.flags}g`))) {
		hits.add(match[0]);
	}
	return [...hits];
}

async function waitFor(page, predicate, timeout, label, arg) {
	const start = Date.now();
	for (;;) {
		const ok = await page.evaluate(predicate, arg);
		if (ok) return;
		if (Date.now() - start > timeout) throw new Error(`timeout waiting for ${label}`);
		await page.waitForTimeout(160);
	}
}

async function launch() {
	try {
		return await chromium.launch({ args: ['--enable-unsafe-swiftshader'] });
	} catch (e1) {
		console.log(`bundled chromium failed (${e1.message.split('\n')[0]}); using /usr/bin/chromium`);
		return await chromium.launch({ executablePath: '/usr/bin/chromium', args: ['--enable-unsafe-swiftshader', '--no-sandbox'] });
	}
}

const browser = await launch();
try {
	for (const viewport of [
		{ name: 'desktop', opts: { viewport: DESKTOP, deviceScaleFactor: 1 } },
		{ name: 'mobile', opts: { viewport: MOBILE, deviceScaleFactor: 2, isMobile: true, hasTouch: true } }
	]) {
		for (const route of ROUTES) {
			const ctx = await browser.newContext(viewport.opts);
			const page = await ctx.newPage();
			const problems = [];
			page.on('pageerror', (error) => problems.push(`pageerror: ${error.message}`));
			page.on('console', (msg) => {
				if (msg.type() === 'error') problems.push(`console: ${msg.text()}`);
			});
			page.on('response', (res) => {
				if (res.status() >= 400 && !/\/api\/v1\/water-bodies\/\d+\/unavailable/.test(res.url())) {
					problems.push(`http ${res.status()}: ${res.url()}`);
				}
			});
			const base = `${route.slug}-${viewport.name}`;
			try {
				const resp = await page.goto(`${BASE}${route.path}`, { waitUntil: 'domcontentloaded', timeout: 60000 });
				check(`${base} HTTP 200`, resp?.status() === 200, String(resp?.status()));
				await page.evaluate(() => localStorage.removeItem('hydroindex.locale'));
				await page.reload({ waitUntil: 'domcontentloaded', timeout: 60000 });
				await waitFor(page, route.ready, 45000, `${base} ready`);
				await page.waitForTimeout(350);
				const tr = await collectAudit(page);
				stateLog.push({ slug: route.slug, viewport: viewport.name, phase: 'tr', lang: tr.lang, stored: tr.stored, toggle: tr.toggle });
				check(`${base} TR default lang=tr`, tr.lang === 'tr', tr.lang);
				check(`${base} TR switcher >=44px + aria-pressed=false`, tr.toggle.exists && tr.toggle.w >= 44 && tr.toggle.h >= 44 && tr.toggle.pressed === 'false', JSON.stringify(tr.toggle));
				check(`${base} TR expected copy`, tr.text.includes(route.tr), route.tr);
				check(`${base} TR zero raw keys`, rawKeyHits(tr).length === 0, rawKeyHits(tr).slice(0, 5).join(','));
				check(`${base} TR zero banned jargon`, bannedHits(tr).length === 0, bannedHits(tr).slice(0, 8).join(','));
				await page.screenshot({ path: join(SHOT_DIR, `${PREFIX}-${base}-tr.png`) });

				await page.click('[data-testid="locale-toggle"]');
				await waitFor(page, () => document.documentElement.lang === 'en', 5000, `${base} EN lang`);
				await page.waitForTimeout(350);
				const en = await collectAudit(page);
				stateLog.push({ slug: route.slug, viewport: viewport.name, phase: 'en', lang: en.lang, stored: en.stored, toggle: en.toggle });
				check(`${base} EN switch updates lang + localStorage + aria-pressed`, en.lang === 'en' && en.stored === 'en' && en.toggle.pressed === 'true', JSON.stringify({ lang: en.lang, stored: en.stored, pressed: en.toggle.pressed }));
				check(`${base} EN switcher >=44px`, en.toggle.w >= 44 && en.toggle.h >= 44, `${en.toggle.w}x${en.toggle.h}`);
				check(`${base} EN expected copy`, en.text.includes(route.en), route.en);
				check(`${base} EN zero raw keys`, rawKeyHits(en).length === 0, rawKeyHits(en).slice(0, 5).join(','));
				check(`${base} EN zero banned jargon`, bannedHits(en).length === 0, bannedHits(en).slice(0, 8).join(','));
				const trChrome = turkishChromeHits(en);
				check(`${base} EN zero untranslated Turkish UI chrome`, trChrome.length === 0, trChrome.slice(0, 8).join(','));
				await page.screenshot({ path: join(SHOT_DIR, `${PREFIX}-${base}-en.png`) });

				// Persistence across reload.
				await page.reload({ waitUntil: 'domcontentloaded', timeout: 60000 });
				await waitFor(page, route.ready, 45000, `${base} reload ready`);
				await page.waitForTimeout(300);
				const reloaded = await collectAudit(page);
				stateLog.push({ slug: route.slug, viewport: viewport.name, phase: 'reload-en', lang: reloaded.lang, stored: reloaded.stored, toggle: reloaded.toggle });
				check(`${base} reload persists EN lang + localStorage + copy`, reloaded.lang === 'en' && reloaded.stored === 'en' && reloaded.toggle.pressed === 'true' && reloaded.text.includes(route.en), JSON.stringify({ lang: reloaded.lang, stored: reloaded.stored, pressed: reloaded.toggle.pressed }));
				if (route.slug === 'home' && viewport.name === 'desktop') {
					await page.screenshot({ path: join(SHOT_DIR, `${PREFIX}-${base}-en-reload.png`) });
					// Keyboard toggle: focus switcher and activate with Enter back to TR.
					await page.focus('[data-testid="locale-toggle"]');
					await page.keyboard.press('Enter');
					await waitFor(page, () => document.documentElement.lang === 'tr', 5000, `${base} keyboard TR`);
					const afterKey = await collectAudit(page);
					check(`${base} keyboard Enter toggles back to TR + persists`, afterKey.lang === 'tr' && afterKey.stored === 'tr' && afterKey.toggle.pressed === 'false', JSON.stringify({ lang: afterKey.lang, stored: afterKey.stored }));
				}
				check(`${base} zero console/page/HTTP>=400 errors`, problems.length === 0, problems.slice(0, 4).join(' | '));
			} catch (error) {
				check(`${base} completed matrix`, false, error instanceof Error ? error.message : String(error));
			} finally {
				await ctx.close();
			}
		}
	}
} finally {
	await browser.close();
}

const report = { checks: checks.length, passed: checks.filter((c) => c.ok).length, failures, states: stateLog };
writeFileSync(join(SHOT_DIR, `${PREFIX}-locale-matrix.json`), JSON.stringify(report, null, 2));
console.log(`\nWrote locale matrix evidence: ${join(SHOT_DIR, `${PREFIX}-locale-matrix.json`)}`);
if (failures.length) {
	console.error(`\nI18N VERIFICATION FAILED (${failures.length}):`);
	for (const failure of failures) console.error(`  ${failure}`);
	process.exit(1);
}
console.log(`\nI18N VERIFICATION PASSED (${checks.length} checks)`);
