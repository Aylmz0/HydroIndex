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

/** Explicit allowlist of legitimate proper nouns, place names and brand terms in EN mode. */
const ALLOWED_PROPER = [
	'Türkiye',
	'TÜRKİYE',
	// 52 twin/lake proper names (canonical manifest names; data, not UI chrome)
	'Van Gölü', 'Tuz Gölü', 'Beyşehir Gölü', 'Eğirdir Gölü', 'Burdur Gölü', 'Manyas Gölü',
	'Uluabat Gölü', 'Sapanca Gölü', 'Hazar Gölü', 'Köyceğiz Gölü', 'Bafa Gölü', 'Salda Gölü',
	'Abant Gölü', 'Sakarya Nehri', 'Gediz Nehri', 'Karadeniz', 'Akdeniz', 'Ege Denizi',
	'Marmara Denizi', 'Atatürk Barajı', 'Keban Barajı', 'Göksu Deltası', 'Kızılırmak Deltası',
	'Gediz Deltası', 'Fırat', 'Gölcük Gölü', 'Acıgöl', 'Gölbaşı Gölü', 'Karagöl', 'Akgöl',
	'Sülüklü Göl', 'Balık Gölü', 'Uzungöl', 'Seyfe Gölü', 'Yeniçağa gölü', 'Erçek Gölü',
	'Sücüllü Baraj Gölü', 'Demirköprü Baraj Gölü', 'Marmara Gölü', 'Eymir Gölü', 'Hafik Gölü',
	'Nazik Gölü', 'Almus Baraj Gölü', 'Bolluk Gölü', 'Yayla Gölü', 'Mogan Gölü', 'Çakıl Göleti',
	'Taşoluk Baraj Gölü', 'Derince Baraj Gölü', 'Karamık Gölü', 'Tahtalı Baraj Gölü', 'Ladik Gölü',
	// watershed/basin proper tokens, place names and section-name proper nouns
	'Van', 'Gölü', 'Tuz', 'Beyşehir', 'Eğirdir', 'Burdur', 'Manyas', 'Uluabat', 'Sapanca',
	'Hazar', 'Köyceğiz', 'Bafa', 'Salda', 'Abant', 'Sakarya', 'Gediz', 'Karadeniz', 'Akdeniz',
	'Ege', 'Marmara', 'Atatürk', 'Keban', 'Göksu', 'Kızılırmak', 'Fırat', 'Gölcük', 'Acıgöl',
	'Gölbaşı', 'Karagöl', 'Akgöl', 'Sülüklü', 'Balık', 'Uzungöl', 'Seyfe', 'Yeniçağa', 'Erçek',
	'Sücüllü', 'Demirköprü', 'Eymir', 'Hafik', 'Nazik', 'Almus', 'Bolluk', 'Yayla', 'Mogan',
	'Çakıl', 'Taşoluk', 'Derince', 'Karamık', 'Tahtalı', 'Ladik', 'Akarçay', 'Antalya', 'Aras',
	'Batı', 'Büyük', 'Menderes', 'Ceyhan', 'Dicle', 'Konya', 'Kapalı', 'Meriç', 'Seyhan',
	'Susurluk', 'Yeşilırmak', 'Çoruh', 'İzmir', 'Karaburun', 'Foça', 'Çınarcık', 'İzmit',
	'Manisa', 'Adapazarı', 'Sinop', 'Samsun', 'Finike', 'Bafra', 'Ragıppaşa', 'Anadolu', 'Toros',
	'Doğu', 'Kuzey', 'Asi', 'Küçük', 'Ergene', 'İznik', 'Çıldır'
];

const ALLOWED_PROPER_RE = new RegExp(
	`(?<![\\p{L}])(${[...new Set(ALLOWED_PROPER)]
		.sort((a, b) => b.length - a.length)
		.map((item) => item.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&'))
		.join('|')})(?![\\p{L}])`,
	'giu'
);

/** High-confidence Turkish UI words that would survive a Turkish-character-only scan. */
const TURKISH_WORDS = new Set(
	[
		've bir bu ile için değil gibi kadar daha çok tümü tüm kayıt kanıt gözlem ölçüm veri kaynak sonuç ara aç kapat',
		'yükle yükleniyor seç seçili ekle incele göster gizle mevsim yaz kış ilkbahar sonbahar katman katmanlar',
		'bölge bölgeler derinlik yüzey su göl göller baraj barajlar sulak alan alanlar akarsu akarsular deniz denizler',
		'toprak kıyı kıyılar şelf kesit kesiti havza havzası vadi kireçtaşı bazalt tüf kum çakıl kaya orman bozkır',
		'sırt zirve kar sıcaklık oksijen iletkenlik tuzluluk bulanıklık akış hacim yağış konsantrasyon klorofil azot',
		'fosfor ölçekli gösterim ekseni eksen kanıtlı kanıtsız ortalanmaz ortalama sınırlı liste sayfa makale alıntı',
		'güven teknik detaylar detay kaynaklar lisans seti kümesi jeoloji coğrafi ölçümü örnek örnekler genel özet',
		'kapsama karşılaştırma seçim tür türler ekosistem canlı rehber rapor tablo grafik gösterge tarihli tarihsiz',
		'yıllık seri değer değerler aralık aralıkları çelişki çelişkili çelişen uyumlu kayıtlar hesap hesaplama girdi',
		'çıktı ayar ayarlar düğme menü pencere mobil masaüstü tema açık koyu dil ingilizce türkçe türkçeye',
		'ingilizceye geç değiştir kopyala yazdır yakınlaştır uzaklaştır sıfırla döndür duraklat başlat hareket',
		'etiket etiketler seçenek seçenekler uygula tamam iptal evet hayır hiçbir hiç kontrol değerlendirme',
		'uygunluk koşul koşulu koşulları sağladı sağlamadı geçti geçmedi doğrulandı kanıtlandı raporlanan',
		'bildirilen gösterilen listelenen kullanılan seçilen sırasında boyunca sonra önce şimdi hemen bugün dün',
		'yarın yıl yıllar gün saat dakika saniye'
	]
		.join(' ')
		.split(/\s+/)
		.filter(Boolean)
);

function stripAllowedProper(text) {
	return String(text ?? '').replace(ALLOWED_PROPER_RE, ' ');
}

function turkishChromeHits(copy) {
	const text = `${copy.text}\n${copy.attrs.join('\n')}`;
	const stripped = stripAllowedProper(text);
	const hits = new Set();
	for (const match of stripped.matchAll(/[\p{L}]*[ıİğĞşŞçÇöÖüÜ][\p{L}]*/gu)) {
		if (match[0]) hits.add(match[0]);
	}
	for (const token of stripped.toLowerCase().match(/[\p{L}]+/gu) ?? []) {
		if (TURKISH_WORDS.has(token)) hits.add(token);
	}
	return [...hits];
}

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
		en: 'Visual context · not measured',
		checkLegend: true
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
		en: 'Data, charts and habitat guide',
		checkLakeDrawer: true
	},
	{
		slug: 'ikiz-32',
		path: '/ikiz/32',
		desktopOnly: true,
		ready: () => { const el = document.querySelector('[data-testid="twin-diorama"]'); return Boolean(el && el.getAttribute('data-render-mode') !== 'loading'); },
		tr: 'Akdeniz — Antalya/Finike falez-deniz şelfi kesiti',
		en: 'Mediterranean — Antalya/Finike cliff-sea shelf section',
		checkLegend: true,
		checkSection: true,
		expectedSectionTr: 'Akdeniz — Antalya/Finike falez-deniz şelfi kesiti',
		expectedSectionEn: 'Mediterranean — Antalya/Finike cliff-sea shelf section',
		expectedRepresentationTr: 'Temsili kıyı şelfi kesiti',
		expectedRepresentationEn: 'Representative Coastal Shelf Section',
		checkGeologyDrawer: true
	},
	{
		slug: 'ikiz-42',
		path: '/ikiz/42',
		desktopOnly: true,
		ready: () => { const el = document.querySelector('[data-testid="twin-diorama"]'); return Boolean(el && el.getAttribute('data-render-mode') !== 'loading'); },
		tr: 'Kızılırmak Deltası — Bafra lagün ve sulak alan mozaiği',
		en: 'Kızılırmak Delta — Bafra lagoon and wetland mosaic',
		checkLegend: true,
		checkSection: true,
		expectedSectionTr: 'Kızılırmak Deltası — Bafra lagün ve sulak alan mozaiği',
		expectedSectionEn: 'Kızılırmak Delta — Bafra lagoon and wetland mosaic',
		expectedRepresentationTr: 'Delta mozaiği',
		expectedRepresentationEn: 'Delta Mosaic',
		checkGeologyDrawer: true
	},
	{
		slug: 'ikiz-67',
		path: '/ikiz/67',
		desktopOnly: true,
		ready: () => { const el = document.querySelector('[data-testid="twin-diorama"]'); return Boolean(el && el.getAttribute('data-render-mode') !== 'loading'); },
		tr: 'Fırat — Keban girişi vadi koridoru kesiti',
		en: 'Euphrates — Keban inlet river-corridor section',
		checkLegend: true,
		checkSection: true,
		expectedSectionTr: 'Fırat — Keban girişi vadi koridoru kesiti',
		expectedSectionEn: 'Euphrates — Keban inlet river-corridor section',
		expectedRepresentationTr: 'Temsili vadi kesiti',
		expectedRepresentationEn: 'Representative River Reach',
		checkGeologyDrawer: true
	},
	{
		slug: 'ikiz-34',
		path: '/ikiz/34',
		desktopOnly: true,
		ready: () => { const el = document.querySelector('[data-testid="twin-diorama"]'); return Boolean(el && el.getAttribute('data-render-mode') !== 'loading'); },
		tr: 'Marmara Denizi — Çınarcık/İzmit şelfi-oluk kesiti',
		en: 'Sea of Marmara — Çınarcık/İzmit shelf-trough section',
		checkLegend: true,
		checkSection: true,
		expectedSectionTr: 'Marmara Denizi — Çınarcık/İzmit şelfi-oluk kesiti',
		expectedSectionEn: 'Sea of Marmara — Çınarcık/İzmit shelf-trough section',
		expectedRepresentationTr: 'Temsili kıyı şelfi kesiti',
		expectedRepresentationEn: 'Representative Coastal Shelf Section',
		checkGeologyDrawer: true
	},
	{
		slug: 'ikiz-35',
		path: '/ikiz/35',
		desktopOnly: true,
		ready: () => { const el = document.querySelector('[data-testid="twin-diorama"]'); return Boolean(el && el.getAttribute('data-render-mode') !== 'loading'); },
		tr: 'Atatürk Barajı — tam havza',
		en: 'Atatürk Reservoir — full lake area',
		checkLegend: true,
		checkSection: true,
		expectedSectionTr: 'Atatürk Barajı — tam havza',
		expectedSectionEn: 'Atatürk Reservoir — full lake area',
		expectedRepresentationTr: 'Tam çanak',
		expectedRepresentationEn: 'Full Lake Area',
		checkGeologyDrawer: true
	},
	{
		slug: 'ikiz-17',
		path: '/ikiz/17',
		desktopOnly: true,
		ready: () => { const el = document.querySelector('[data-testid="twin-diorama"]'); return Boolean(el && el.getAttribute('data-render-mode') !== 'loading'); },
		tr: 'Görsel bağlam · ölçüm değildir',
		en: 'Visual context · not measured',
		checkLegend: true
	}
];

async function collectAudit(page, rootSelector = 'body') {
	return page.evaluate((selector) => {
		const root = document.querySelector(selector);
		if (!root) throw new Error(`audit root not found: ${selector}`);
		const attrs = [];
		for (const el of root.querySelectorAll('[title],[aria-label],[placeholder],[alt]')) {
			for (const name of ['title', 'aria-label', 'placeholder', 'alt']) {
				const value = el.getAttribute(name);
				if (value) attrs.push(value);
			}
		}
		for (const name of ['title', 'aria-label']) {
			const value = root.getAttribute(name);
			if (value) attrs.push(value);
		}
		const parts = [];
		const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
		let node;
		while ((node = walker.nextNode())) {
			const parent = node.parentElement;
			if (!parent) continue;
			if (parent.closest('blockquote, .ev-title, .nv-quote, script, style, noscript, template')) continue;
			const style = window.getComputedStyle(parent);
			if (style.display === 'none' || style.visibility === 'hidden') continue;
			const text = node.nodeValue?.trim();
			if (text) parts.push(text);
		}
		const toggle = document.querySelector('[data-testid="locale-toggle"]');
		const tr = toggle?.getBoundingClientRect();
		const rootStyle = root === document.body ? null : window.getComputedStyle(root);
		return {
			lang: document.documentElement.lang,
			htmlLang: document.documentElement.getAttribute('lang'),
			stored: localStorage.getItem('hydroindex.locale'),
			text: parts.join('\n'),
			attrs,
			rootVisible: root === document.body || Boolean(rootStyle && rootStyle.display !== 'none' && rootStyle.visibility !== 'hidden'),
			toggle: {
				exists: Boolean(toggle),
				w: tr?.width ?? 0,
				h: tr?.height ?? 0,
				pressed: toggle?.getAttribute('aria-pressed'),
				label: toggle?.getAttribute('aria-label')
			}
		};
	}, rootSelector);
}

function rawKeyHits(copy) {
	const haystack = `${copy.text}\n${copy.attrs.join('\n')}`;
	return RAW_KEYS.filter((key) => haystack.includes(key));
}

function bannedHits(copy) {
	return findBannedJargon(`${copy.text}\n${copy.attrs.join('\n')}`);
}


async function runRouteStates(page, route, base, locale, viewportName) {
	if (viewportName !== 'desktop') return;
	const checkCopy = (copy, label, requireCleanTurkish) => {
		check(`${label} zero raw keys`, rawKeyHits(copy).length === 0, rawKeyHits(copy).slice(0, 5).join(','));
		check(`${label} zero banned jargon`, bannedHits(copy).length === 0, bannedHits(copy).slice(0, 8).join(','));
		if (requireCleanTurkish) {
			const hits = turkishChromeHits(copy);
			check(`${label} zero untranslated Turkish chrome (broad scan)`, hits.length === 0, hits.slice(0, 10).join(','));
		}
	};

	if (route.checkLegend) {
		const legend = page.locator('.legend-list');
		await legend.scrollIntoViewIfNeeded().catch(() => {});
		if ((await legend.count()) === 0) {
			check(`${base} ${locale} legend list present`, false, 'missing .legend-list');
		} else {
			const legendCopy = await collectAudit(page, '.legend-list');
			stateLog.push({ slug: route.slug, viewport: viewportName, phase: `${locale}-legend`, text: legendCopy.text.replace(/\n/g, ' | ') });
			checkCopy(legendCopy, `${base} ${locale} legend`, locale === 'en');
			if (route.slug === 'ikiz-1') {
				const expected = locale === 'en'
					? ['Shoreline Belt', 'Shore / Wetland', 'Anatolian Steppe', 'Montane Conifer Forest', 'Karstic Limestone Belt', 'Volcanic Basalt & Tuff']
					: ['Kıyı Şeridi', 'Kıyı / Sulak Alan', 'Anadolu Bozkırı', 'İğne Yapraklı Orman', 'Karstik Kireçtaşı', 'Volkanik Bazalt & Tüf'];
				check(
					`${base} ${locale} legend labels localized`,
					expected.every((label) => legendCopy.text.includes(label)),
					JSON.stringify({ expected, actual: legendCopy.text })
				);
				await legend.screenshot({ path: join(SHOT_DIR, `${PREFIX}-${base}-${locale}-legend.png`) });
			}
		}
	}

	if (route.checkSection) {
		const chip = page.locator('[data-testid="twin-section-metadata"]');
		await chip.scrollIntoViewIfNeeded().catch(() => {});
		if ((await chip.count()) === 0) {
			check(`${base} ${locale} section metadata chip present`, false, 'missing [data-testid=twin-section-metadata]');
		} else {
			const sectionText = (await chip.innerText()).replace(/\s+/g, ' ').trim();
			const expected = locale === 'en' ? route.expectedSectionEn : route.expectedSectionTr;
			check(`${base} ${locale} localized section metadata chip`, sectionText.includes(expected), JSON.stringify({ expected, sectionText }));
			const chipCopy = await collectAudit(page, '[data-testid="twin-section-metadata"]');
			checkCopy(chipCopy, `${base} ${locale} section chip`, locale === 'en');
			await page.screenshot({ path: join(SHOT_DIR, `${PREFIX}-${base}-${locale}-section.png`) });
		}
	}

	if (route.checkGeologyDrawer) {
		const btn = page.locator('[data-testid="twin-open-geology"]');
		if ((await btn.count()) === 0) {
			check(`${base} ${locale} geology layer button present`, false, 'missing [data-testid=twin-open-geology]');
		} else {
			await btn.scrollIntoViewIfNeeded().catch(() => {});
			await btn.click();
			await waitFor(page, () => document.querySelectorAll('[data-testid="evidence-drawer"]').length === 1, 10000, `${base} ${locale} geology drawer`);
			await page.waitForTimeout(250);
			const drawerCopy = await collectAudit(page, '[data-testid="evidence-drawer"]');
			stateLog.push({ slug: route.slug, viewport: viewportName, phase: `${locale}-geology-drawer`, text: drawerCopy.text.replace(/\n/g, ' | ').slice(0, 1200) });
			checkCopy(drawerCopy, `${base} ${locale} geology drawer`, locale === 'en');
			const note = (await page.locator('[data-testid="evidence-drawer"] .drawer-note').first().innerText()).replace(/\s+/g, ' ').trim();
			const expectedSection = locale === 'en' ? route.expectedSectionEn : route.expectedSectionTr;
			const expectedRepresentation = locale === 'en' ? route.expectedRepresentationEn : route.expectedRepresentationTr;
			const expectedNoteLabel = locale === 'en' ? 'Section representation:' : 'Kesit gösterimi:';
			check(
				`${base} ${locale} geology drawer note localized section/declaration`,
				note.includes(expectedSection) && note.includes(expectedNoteLabel) && note.includes(expectedRepresentation),
				JSON.stringify({ expectedSection, expectedRepresentation, note: note.slice(0, 500) })
			);
			if (route.slug === 'ikiz-32' || route.slug === 'ikiz-42') {
				await page.screenshot({ path: join(SHOT_DIR, `${PREFIX}-${base}-${locale}-drawer.png`) });
			}
			await page.keyboard.press('Escape');
			await waitFor(page, () => document.querySelectorAll('[data-testid="evidence-drawer"]').length === 0, 5000, `${base} ${locale} drawer close`);
		}
	}

	if (route.checkLakeDrawer) {
		const btn = page.locator('[data-testid="kpi-depth"]');
		await btn.scrollIntoViewIfNeeded().catch(() => {});
		await btn.click();
		await waitFor(page, () => document.querySelectorAll('[data-testid="evidence-drawer"]').length === 1, 10000, `${base} ${locale} lake drawer`);
		await page.waitForTimeout(250);
		const drawerCopy = await collectAudit(page, '[data-testid="evidence-drawer"]');
		stateLog.push({ slug: route.slug, viewport: viewportName, phase: `${locale}-lake-drawer`, text: drawerCopy.text.replace(/\n/g, ' | ').slice(0, 1200) });
		checkCopy(drawerCopy, `${base} ${locale} lake evidence drawer`, locale === 'en');
		if (locale === 'en') await page.screenshot({ path: join(SHOT_DIR, `${PREFIX}-${base}-${locale}-drawer.png`) });
		await page.keyboard.press('Escape');
		await waitFor(page, () => document.querySelectorAll('[data-testid="evidence-drawer"]').length === 0, 5000, `${base} ${locale} lake drawer close`);
	}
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
			if (route.desktopOnly && viewport.name !== 'desktop') continue;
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
				await runRouteStates(page, route, base, 'tr', viewport.name);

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
				check(`${base} EN zero untranslated Turkish UI chrome`, trChrome.length === 0, trChrome.slice(0, 10).join(','));
				await page.screenshot({ path: join(SHOT_DIR, `${PREFIX}-${base}-en.png`) });
				await runRouteStates(page, route, base, 'en', viewport.name);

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
