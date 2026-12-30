/**
 * Node tests for the design-system-v3 boundary parser, theme variable
 * mapping and Lucide icon map consistency.
 */
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import {
	DESIGN_SYSTEM_MAX_JSON_BYTES,
	DESIGN_SYSTEM_URL,
	DesignSystemParseError,
	designThemeVariables,
	loadDesignSystem,
	parseDesignSystem
} from './designSystem.ts';
import { DESIGN_ICON_SLUGS } from './iconSlugs.ts';

const staticDir = new URL('../../static/', import.meta.url);
const readJson = (relative: string): unknown =>
	JSON.parse(readFileSync(new URL(relative, staticDir), 'utf8'));

test('delivered design-system-v3.json parses strictly with both themes and 62 icon mappings', () => {
	const raw = readJson('entity-workshop/design-system-v3.json');
	const system = parseDesignSystem(raw);
	assert.equal(system.version, '3.0');
	assert.equal(system.license, 'CC0-1.0');
	assert.equal(system.themes.default, 'nocturne_vitrine');
	assert.equal(system.themes.toggle_available, 'daylight_imhof');
	assert.equal(system.themes.nocturne_vitrine.color_scheme, 'dark');
	assert.equal(system.themes.daylight_imhof.color_scheme, 'light');
	assert.equal(system.themes.nocturne_vitrine.surfaces.ground, '#06171C');
	assert.equal(system.themes.daylight_imhof.surfaces.ground, '#F4F6F4');
	assert.equal(system.components.min_touch_target_px, 44);
	assert.equal(system.wcag_aa_audit.all_passed, true);
	assert.equal(system.typography.numeric_feature_settings, 'tabular-nums lining-nums');
	assert.equal(system.typography.source_policy, 'bundled_ofl_woff2_only_zero_remote_fonts');
	assert.equal(Object.keys(system.water_depth_optics).length, 5);
	assert.equal(system.icons.package, '@lucide/svelte');
	assert.equal(system.icons.version, '1.96.0');
	let mappings = 0;
	const slugs = new Set<string>();
	for (const group of Object.values(system.icons.map)) {
		for (const slug of Object.values(group)) {
			mappings += 1;
			slugs.add(slug);
			assert.ok(
				Object.values(DESIGN_ICON_SLUGS).some((g) => Object.values(g).includes(slug as never)),
				`icon slug ${slug} missing from DESIGN_ICON_SLUGS`
			);
		}
	}
	assert.equal(mappings, 62);
	assert.equal(slugs.size, 60);
	assert.equal(system.themes.nocturne_vitrine.badges.observed_evidence.label_tr, 'Gözlem');
	assert.equal(system.themes.nocturne_vitrine.badges.contradiction.icon, 'triangle-alert');
	assert.equal(system.themes.nocturne_vitrine.badges.simulated_context.icon, 'info');
});

test('semantic DESIGN_ICON_SLUGS map matches design-system-v3.json icon.map exactly', () => {
	const raw = readJson('entity-workshop/design-system-v3.json') as {
		icons: { map: Record<string, Record<string, string>> };
	};
	assert.deepEqual(
		DESIGN_ICON_SLUGS as unknown as Record<string, Record<string, string>>,
		raw.icons.map
	);
});

test('theme variables expose v3 tokens and distinct daylight palette', () => {
	const system = parseDesignSystem(readJson('entity-workshop/design-system-v3.json'));
	const dark = designThemeVariables(system, 'nocturne_vitrine');
	const light = designThemeVariables(system, 'daylight_imhof');
	assert.equal(dark['--nv-bg'], '#06171C');
	assert.equal(dark['--nv-text'], '#F4EAD8');
	assert.equal(dark['--nv-bio'], '#BFE0DC');
	assert.equal(dark['--nv-gold'], '#F4D8A2');
	assert.equal(light['--nv-bg'], '#F4F6F4');
	assert.equal(light['--nv-text'], '#1B363C');
	assert.equal(light['--nv-text-on-accent'], '#FFFFFF');
	assert.notEqual(dark['--nv-bg'], light['--nv-bg']);
	for (const value of [...Object.values(dark), ...Object.values(light)]) {
		assert.equal(/url\(|;|\{|\}/i.test(value), false);
	}
});

test('design-system parser fails loud on malformed shapes, remote fonts and bad icons', () => {
	const base = (): Record<string, any> =>
		JSON.parse(JSON.stringify(readJson('entity-workshop/design-system-v3.json')));
	const badSchema = base();
	badSchema.schema = 2;
	assert.throws(() => parseDesignSystem(badSchema), /design\.schema/);
	const badToggle = base();
	badToggle.themes.toggle_available = 'midnight';
	assert.throws(() => parseDesignSystem(badToggle), /toggle_available/);
	const remoteFont = base();
	remoteFont.typography.families[0].files[0].file = 'https://example.com/inter.woff2';
	assert.throws(() => parseDesignSystem(remoteFont), /local relative \.woff2/);
	const badIcon = base();
	badIcon.icons.map.navigation.home = '<script>';
	assert.throws(() => parseDesignSystem(badIcon), /invalid icon slug/);
	const missingIcon = base();
	delete missingIcon.icons.map.observation;
	missingIcon.icons.map.navigation.observation = 'shield-check';
	missingIcon.icons.map.navigation.foo = 'shield-check';
	missingIcon.icons.map.navigation.bar = 'shield-check';
	missingIcon.icons.map.navigation.baz = 'shield-check';
	assert.throws(() => parseDesignSystem(missingIcon), /icon mappings/);
	const touch = base();
	touch.components.min_touch_target_px = 32;
	assert.throws(() => parseDesignSystem(touch), /min_touch_target_px/);
	const contrast = base();
	contrast.wcag_aa_audit.all_passed = false;
	assert.throws(() => parseDesignSystem(contrast), /all_passed/);
	const remotePolicy = base();
	remotePolicy.typography.source_policy = 'google_fonts';
	assert.throws(() => parseDesignSystem(remotePolicy), /source_policy/);
	const badMotion = base();
	badMotion.motion.reduced_motion_duration_ms = 200;
	assert.throws(() => parseDesignSystem(badMotion), /reduced_motion_duration_ms/);
	const unsafeCss = base();
	unsafeCss.themes.daylight_imhof.borders.subtle = 'rgba(0,0,0,0.2); background:url(x)';
	assert.throws(() => parseDesignSystem(unsafeCss), /unsafe CSS token|expected hex or rgba/);
});

test('loadDesignSystem fetches once at the fixed URL and bounds response size', async () => {
	const body = readFileSync(
		new URL('entity-workshop/design-system-v3.json', staticDir),
		'utf8'
	);
	const calls: string[] = [];
	const fetchMock = (async (input: RequestInfo | URL) => {
		calls.push(String(input));
		return new Response(body, { status: 200, headers: { 'content-type': 'application/json' } });
	}) as typeof fetch;
	const loaded = await loadDesignSystem(fetchMock);
	assert.equal(loaded.version, '3.0');
	assert.deepEqual(calls, [DESIGN_SYSTEM_URL]);
	assert.ok(body.length < DESIGN_SYSTEM_MAX_JSON_BYTES);

	const missing = (async () => new Response('missing', { status: 404 })) as unknown as typeof fetch;
	await assert.rejects(() => loadDesignSystem(missing), /404/);
	const huge = (async () =>
		new Response('x'.repeat(DESIGN_SYSTEM_MAX_JSON_BYTES + 1), { status: 200 })) as unknown as typeof fetch;
	await assert.rejects(() => loadDesignSystem(huge), DesignSystemParseError);
});

import {
	DESIGN_SYSTEM_V4_MAX_JSON_BYTES,
	DESIGN_SYSTEM_V4_URL,
	DesignSystemV4ParseError,
	applyLiquidGlassTheme,
	loadLiquidGlassDesignSystem,
	normalizeLiquidGlassTheme,
	parseLiquidGlassDesignSystem
} from './designSystemV4.ts';

test('delivered design-system-v4.json parses strictly: sunlit-aqua default light + deep-sapphire toggle', () => {
	const raw = readJson('entity-workshop/design-system-v4.json');
	const system = parseLiquidGlassDesignSystem(raw);
	assert.equal(system.version, '4.0');
	assert.equal(system.license, 'CC0-1.0');
	assert.equal(system.status, 'approved');
	assert.equal(system.themes.default, 'light');
	assert.equal(system.themes.default_theme_id, 'sunlit-aqua');
	assert.equal(system.themes.alternate, 'dark');
	assert.equal(system.themes.alternate_theme_id, 'deep-sapphire');
	assert.equal(system.themes['sunlit-aqua'].color_scheme, 'light');
	assert.equal(system.themes['deep-sapphire'].color_scheme, 'dark');
	assert.equal(system.themes['sunlit-aqua'].background_solid, '#0D4C64');
	assert.equal(system.themes['deep-sapphire'].background_solid, '#051326');
	assert.equal(system.themes['sunlit-aqua'].glass.blur_px, 24);
	assert.equal(system.themes['sunlit-aqua'].glass.saturate_pct, 180);
	assert.equal(system.themes['deep-sapphire'].glass.saturate_pct, 168);
	assert.equal(system.typography.source_policy, 'bundled_ofl_woff2_only_zero_remote_fonts');
	assert.equal(system.typography.display.family, 'Fraunces');
	assert.equal(system.typography.body.family, 'Bricolage Grotesque');
	assert.equal(system.typography.mono.family, 'JetBrains Mono');
	assert.equal(system.layout_symmetry_contract.container_max_px, 1180);
	assert.equal(system.layout_symmetry_contract.nav_pill_max_px, 1120);
	assert.equal(system.accessibility_and_perf.min_touch_target_px, 44);
	assert.equal(system.accessibility_and_perf.total_visual_asset_budget_mb, 15);
	assert.equal(system.wcag_aa_audit.ratios.light_muted_on_glass >= 4.5, true);
	assert.equal(system.wcag_aa_audit.ratios.dark_muted_on_glass >= 4.5, true);
	assert.equal(system.icons.package, '@lucide/svelte');
	assert.equal(system.icons.version, '1.96.0');
	assert.equal(system.themes['sunlit-aqua'].badges.observed_evidence.label_tr, 'Gözlem');
	assert.equal(system.themes['sunlit-aqua'].badges.contradiction.label_tr, 'Çelişki');
	assert.equal(system.themes['sunlit-aqua'].badges.simulated_context.label_tr, 'Model / Bağlam');
});

test('v4 theme application sets strict theme/version attributes without inline token overrides', () => {
	const system = parseLiquidGlassDesignSystem(readJson('entity-workshop/design-system-v4.json'));
	assert.equal(normalizeLiquidGlassTheme('light'), 'sunlit-aqua');
	assert.equal(normalizeLiquidGlassTheme('sunlit-aqua'), 'sunlit-aqua');
	assert.equal(normalizeLiquidGlassTheme('dark'), 'deep-sapphire');
	assert.equal(normalizeLiquidGlassTheme('deep-sapphire'), 'deep-sapphire');
	assert.equal(normalizeLiquidGlassTheme('midnight'), 'sunlit-aqua');
	assert.equal(normalizeLiquidGlassTheme(null), 'sunlit-aqua');
	const injected: string[] = [];
	const fakeRoot = {
		dataset: {} as Record<string, string>,
		style: { setProperty: (k: string) => void injected.push(k) }
	} as unknown as HTMLElement;
	applyLiquidGlassTheme(system, 'deep-sapphire', fakeRoot);
	assert.equal(fakeRoot.dataset.theme, 'deep-sapphire');
	assert.equal(fakeRoot.dataset.designSystem, '4.0');
	assert.deepEqual(injected, []);
});

test('v4 parser fails loud on malformed theme/default/remote font/unsafe tokens', () => {
	const base = (): Record<string, any> =>
		JSON.parse(JSON.stringify(readJson('entity-workshop/design-system-v4.json')));
	const badDefault = base();
	badDefault.themes.default_theme_id = 'nocturne_vitrine';
	assert.throws(() => parseLiquidGlassDesignSystem(badDefault), /default_theme_id/);
	const badVersion = base();
	badVersion.version = '3.0';
	assert.throws(() => parseLiquidGlassDesignSystem(badVersion), /expected v4/);
	const badFont = base();
	badFont.typography.body.family = 'Inter';
	assert.throws(() => parseLiquidGlassDesignSystem(badFont), /Bricolage Grotesque/);
	const remote = base();
	remote.typography.body.source_bundle[0].file = 'https://example.com/x.woff2';
	assert.throws(() => parseLiquidGlassDesignSystem(remote), /local bundled file/);
	const unsafe = base();
	unsafe.themes['sunlit-aqua'].background_gradient = 'linear-gradient(red, blue); url(x)';
	assert.throws(() => parseLiquidGlassDesignSystem(unsafe), /unsafe CSS token/);
	const lowContrast = base();
	lowContrast.wcag_aa_audit.ratios.light_muted_on_glass = 3.1;
	assert.throws(() => parseLiquidGlassDesignSystem(lowContrast), /below WCAG AA/);
	const badMotion = base();
	badMotion.accessibility_and_perf.reduced_motion = 'none';
	assert.throws(() => parseLiquidGlassDesignSystem(badMotion), /reduced-motion/);
	const touch = base();
	touch.accessibility_and_perf.min_touch_target_px = 32;
	assert.throws(() => parseLiquidGlassDesignSystem(touch), /min_touch_target_px/);
	const noFallback = base();
	noFallback.accessibility_and_perf.fallbacks = ['@supports not (backdrop-filter: blur(1px))'];
	assert.throws(() => parseLiquidGlassDesignSystem(noFallback), /reduced transparency/);
});

test('loadLiquidGlassDesignSystem fetches v4 at fixed URL and bounds response size', async () => {
	const body = readFileSync(new URL('entity-workshop/design-system-v4.json', staticDir), 'utf8');
	const calls: string[] = [];
	const fetchMock = (async (input: RequestInfo | URL) => {
		calls.push(String(input));
		return new Response(body, { status: 200, headers: { 'content-type': 'application/json' } });
	}) as typeof fetch;
	const loaded = await loadLiquidGlassDesignSystem(fetchMock);
	assert.equal(loaded.version, '4.0');
	assert.deepEqual(calls, [DESIGN_SYSTEM_V4_URL]);
	assert.ok(body.length < DESIGN_SYSTEM_V4_MAX_JSON_BYTES);

	const missing = (async () => new Response('missing', { status: 404 })) as unknown as typeof fetch;
	await assert.rejects(() => loadLiquidGlassDesignSystem(missing), /404/);
	const huge = (async () =>
		new Response('x'.repeat(DESIGN_SYSTEM_V4_MAX_JSON_BYTES + 1), { status: 200 })) as unknown as typeof fetch;
	await assert.rejects(() => loadLiquidGlassDesignSystem(huge), DesignSystemV4ParseError);
});

test('local Bricolage Grotesque font bundle matches approved delivery hashes and Turkish OFL license', () => {
	const files = [
		['bricolage-grotesque-latin.woff2', 'a756882d8a7802ebd4663b4544a62ebedafc7227c1c159ab95eea61393af3f8e'],
		['bricolage-grotesque-latin-ext.woff2', 'e1a04c169c022f63ad24fc1b6fbd932dee1ded62ac08734eeb1d5d51afee38dd'],
		['OFL-bricolage-grotesque.txt', '4b5a7d8f37f5602621c8a8d7358a6a2e71317e6c231c661e15aef0275d3e07ba']
	] as const;
	for (const [name, expected] of files) {
		const bytes = readFileSync(new URL(`fonts/${name}`, staticDir));
		const digest = createHash('sha256').update(bytes).digest('hex');
		assert.equal(digest, expected, name);
	}
	const license = readFileSync(new URL('fonts/OFL-bricolage-grotesque.txt', staticDir), 'utf8');
	assert.match(license, /SIL OPEN FONT LICENSE Version 1\.1/);
});
