/**
 * Strict boundary parser and theme mapper for the owner-approved
 * `design-system-v4.json` (Liquid Glass dual-theme: Sunlit Aqua default light
 * + Deep Sapphire dark toggle, Fraunces/Bricolage Grotesque/JetBrains Mono).
 *
 * Pure module: no DOM/Svelte imports so Node tests validate the delivered JSON
 * directly. Unknown shapes, remote fonts or unsafe CSS tokens fail loud at the
 * boundary instead of leaking into CSS custom properties.
 */

export const DESIGN_SYSTEM_V4_URL = '/entity-workshop/design-system-v4.json';
export const DESIGN_SYSTEM_V4_MAX_JSON_BYTES = 64 * 1024;

export type LiquidGlassThemeName = 'sunlit-aqua' | 'deep-sapphire';
export type LiquidGlassThemeAlias = 'light' | 'dark';

export interface LiquidGlassBadgeSpec {
	label_tr: string;
	bg: string;
	fg: string;
	icon: string;
}

export interface LiquidGlassThemeTokens {
	aliases: LiquidGlassThemeAlias[];
	color_scheme: 'light' | 'dark';
	background_solid: string;
	background_gradient: string;
	text: { primary: string; body: string; muted: string };
	glass: {
		solid_fallback: string;
		blur_px: number;
		saturate_pct: number;
		brightness: number;
		fill_rgba: string;
		drawer_fill_rgba: string;
		nav_fill_rgba: string;
		fresnel_rim_top_left: string;
		fresnel_rim_bottom_right: string;
		bloom_composite_hex: string;
	};
	ctas: {
		primary: { bg: string; fg: string };
		secondary_glass: { bg_rgba: string; fg: string };
		focus_ring: string;
	};
	badges: {
		observed_evidence: LiquidGlassBadgeSpec;
		contradiction: LiquidGlassBadgeSpec;
		simulated_context: LiquidGlassBadgeSpec;
	};
}

export interface LiquidGlassDesignSystem {
	schema: 1;
	version: string;
	license: string;
	task_id?: string;
	status: 'approved';
	owner_review: 'approved';
	themes: {
		default: 'light';
		default_theme_id: 'sunlit-aqua';
		alternate: 'dark';
		alternate_theme_id: 'deep-sapphire';
		'sunlit-aqua': LiquidGlassThemeTokens;
		'deep-sapphire': LiquidGlassThemeTokens;
	};
	typography: {
		source_policy: string;
		status: string;
		display: { css_token: string; family: string; css_value: string; weight_range: string; tracking: string; license: string; full_turkish_ok: true };
		body: { css_token: string; family: string; css_value: string; weight_range: string; fallback: string; license: string; full_turkish_ok: true };
		mono: { css_token: string; family: string; css_value: string; weight_range: string; tabular: true; license: string };
		unicode_range_note: string;
	};
	layout_symmetry_contract: {
		container_max_px: 1180;
		nav_pill_max_px: 1120;
		grid_columns: 12;
		gutter_desktop_px: 24;
		gutter_mobile_px: 16;
		spacing_scale_px: number[];
		routes: Record<string, string>;
	};
	accessibility_and_perf: {
		min_touch_target_px: 44;
		backdrop_filter_scope: string;
		fallbacks: string[];
		reduced_motion: string;
		total_visual_asset_budget_mb: 15;
	};
	wcag_aa_audit: { standard: string; ratios: Record<string, number> };
	icons: {
		package: string;
		version: string;
		license: string;
		framework: string;
		import_pattern: string;
		default_size_px: number;
		stroke_width: number;
		map: Record<string, Record<string, string>>;
	};
}

function fail(path: string, message: string): never {
	throw new DesignSystemV4ParseError(`${path}: ${message}`);
}

export class DesignSystemV4ParseError extends Error {
	constructor(message: string) {
		super(message);
		this.name = 'DesignSystemV4ParseError';
	}
}

function isRecord(value: unknown): value is Record<string, unknown> {
	return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function record(value: unknown, path: string): Record<string, unknown> {
	if (!isRecord(value)) fail(path, 'must be an object');
	return value;
}

function text(value: unknown, path: string, maxLength = 240): string {
	if (typeof value !== 'string' || !value.trim()) fail(path, 'must be a non-empty string');
	if (value.length > maxLength) fail(path, `exceeds ${maxLength} characters`);
	return value;
}

function safeCss(value: unknown, path: string, maxLength = 240): string {
	const valueText = text(value, path, maxLength);
	if (/[;{}<>]|url\(|expression\(/i.test(valueText)) fail(path, 'unsafe CSS token');
	return valueText;
}

function hexColor(value: unknown, path: string): string {
	const valueText = text(value, path, 16);
	if (!/^#[0-9a-fA-F]{6}$/.test(valueText)) fail(path, 'expected #rrggbb');
	return valueText;
}

function colorToken(value: unknown, path: string): string {
	const valueText = safeCss(value, path, 120);
	if (
		!/^#[0-9a-fA-F]{6}$/.test(valueText) &&
		!/^rgba\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*(?:0|1|0?\.\d+)\s*\)$/.test(valueText)
	) {
		fail(path, 'expected hex or rgba colour');
	}
	return valueText;
}

function positiveNumber(value: unknown, path: string): number {
	if (typeof value !== 'number' || !Number.isFinite(value) || value <= 0) fail(path, 'must be > 0');
	return value;
}

function requireKeys(obj: Record<string, unknown>, keys: readonly string[], path: string): void {
	for (const key of keys) {
		if (!(key in obj)) fail(`${path}.${key}`, 'is required');
	}
}

function parseBadge(value: unknown, path: string, knownSlugs: Set<string>): LiquidGlassBadgeSpec {
	const badge = record(value, path);
	requireKeys(badge, ['label_tr', 'bg', 'fg', 'icon'], path);
	const icon = text(badge.icon, `${path}.icon`, 64);
	if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(icon)) fail(`${path}.icon`, 'invalid icon slug');
	if (!knownSlugs.has(icon)) fail(`${path}.icon`, `unknown icon slug ${icon}`);
	return {
		label_tr: text(badge.label_tr, `${path}.label_tr`, 80),
		bg: colorToken(badge.bg, `${path}.bg`),
		fg: colorToken(badge.fg, `${path}.fg`),
		icon
	};
}

function parseTheme(
	value: unknown,
	path: string,
	expectedScheme: 'light' | 'dark',
	expectedAlias: LiquidGlassThemeAlias,
	knownSlugs: Set<string>
): LiquidGlassThemeTokens {
	const theme = record(value, path);
	if (theme.color_scheme !== expectedScheme) fail(`${path}.color_scheme`, `expected ${expectedScheme}`);
	if (!Array.isArray(theme.aliases) || !theme.aliases.includes(expectedAlias)) {
		fail(`${path}.aliases`, `expected alias ${expectedAlias}`);
	}
	const textRaw = record(theme.text, `${path}.text`);
	requireKeys(textRaw, ['primary', 'body', 'muted'], `${path}.text`);
	const glassRaw = record(theme.glass, `${path}.glass`);
	requireKeys(
		glassRaw,
		[
			'solid_fallback',
			'blur_px',
			'saturate_pct',
			'brightness',
			'fill_rgba',
			'drawer_fill_rgba',
			'nav_fill_rgba',
			'fresnel_rim_top_left',
			'fresnel_rim_bottom_right',
			'bloom_composite_hex'
		],
		`${path}.glass`
	);
	const ctasRaw = record(theme.ctas, `${path}.ctas`);
	const primaryRaw = record(ctasRaw.primary, `${path}.ctas.primary`);
	const secondaryRaw = record(ctasRaw.secondary_glass, `${path}.ctas.secondary_glass`);
	requireKeys(primaryRaw, ['bg', 'fg'], `${path}.ctas.primary`);
	requireKeys(secondaryRaw, ['bg_rgba', 'fg'], `${path}.ctas.secondary_glass`);
	const badgesRaw = record(theme.badges, `${path}.badges`);
	return {
		aliases: [expectedAlias],
		color_scheme: expectedScheme,
		background_solid: hexColor(theme.background_solid, `${path}.background_solid`),
		background_gradient: safeCss(theme.background_gradient, `${path}.background_gradient`),
		text: {
			primary: hexColor(textRaw.primary, `${path}.text.primary`),
			body: hexColor(textRaw.body, `${path}.text.body`),
			muted: hexColor(textRaw.muted, `${path}.text.muted`)
		},
		glass: {
			solid_fallback: hexColor(glassRaw.solid_fallback, `${path}.glass.solid_fallback`),
			blur_px: positiveNumber(glassRaw.blur_px, `${path}.glass.blur_px`),
			saturate_pct: positiveNumber(glassRaw.saturate_pct, `${path}.glass.saturate_pct`),
			brightness: positiveNumber(glassRaw.brightness, `${path}.glass.brightness`),
			fill_rgba: colorToken(glassRaw.fill_rgba, `${path}.glass.fill_rgba`),
			drawer_fill_rgba: colorToken(glassRaw.drawer_fill_rgba, `${path}.glass.drawer_fill_rgba`),
			nav_fill_rgba: colorToken(glassRaw.nav_fill_rgba, `${path}.glass.nav_fill_rgba`),
			fresnel_rim_top_left: colorToken(glassRaw.fresnel_rim_top_left, `${path}.glass.fresnel_rim_top_left`),
			fresnel_rim_bottom_right: colorToken(
				glassRaw.fresnel_rim_bottom_right,
				`${path}.glass.fresnel_rim_bottom_right`
			),
			bloom_composite_hex: hexColor(glassRaw.bloom_composite_hex, `${path}.glass.bloom_composite_hex`)
		},
		ctas: {
			primary: {
				bg: hexColor(primaryRaw.bg, `${path}.ctas.primary.bg`),
				fg: hexColor(primaryRaw.fg, `${path}.ctas.primary.fg`)
			},
			secondary_glass: {
				bg_rgba: colorToken(secondaryRaw.bg_rgba, `${path}.ctas.secondary_glass.bg_rgba`),
				fg: hexColor(secondaryRaw.fg, `${path}.ctas.secondary_glass.fg`)
			},
			focus_ring: hexColor(ctasRaw.focus_ring, `${path}.ctas.focus_ring`)
		},
		badges: {
			observed_evidence: parseBadge(badgesRaw.observed_evidence, `${path}.badges.observed_evidence`, knownSlugs),
			contradiction: parseBadge(badgesRaw.contradiction, `${path}.badges.contradiction`, knownSlugs),
			simulated_context: parseBadge(
				badgesRaw.simulated_context,
				`${path}.badges.simulated_context`,
				knownSlugs
			)
		}
	};
}

/** Strictly parse `design-system-v4.json`. */
export function parseLiquidGlassDesignSystem(raw: unknown): LiquidGlassDesignSystem {
	const root = record(raw, 'design');
	if (root.schema !== 1) fail('design.schema', 'expected 1');
	const version = text(root.version, 'design.version', 32);
	const major = Number.parseInt(version.split('.')[0] ?? '0', 10);
	if (!Number.isFinite(major) || major < 4) fail('design.version', 'expected v4 design system');
	const license = text(root.license, 'design.license', 40);
	if (license !== 'CC0-1.0') fail('design.license', 'expected CC0-1.0');
	if (root.status !== 'approved') fail('design.status', 'expected approved');
	if (root.owner_review !== 'approved') fail('design.owner_review', 'expected approved');

	const iconsRaw = record(root.icons, 'design.icons');
	if (iconsRaw.package !== '@lucide/svelte') fail('design.icons.package', 'expected @lucide/svelte');
	if (iconsRaw.license !== 'ISC') fail('design.icons.license', 'expected ISC');
	const importPattern = text(iconsRaw.import_pattern, 'design.icons.import_pattern', 160);
	if (!/@lucide\/svelte\/icons\/<slug>/.test(importPattern)) {
		fail('design.icons.import_pattern', 'expected local @lucide/svelte/icons/<slug> pattern');
	}
	const defaultSize = positiveNumber(iconsRaw.default_size_px, 'design.icons.default_size_px');
	const strokeWidth = positiveNumber(iconsRaw.stroke_width, 'design.icons.stroke_width');
	const mapRaw = record(iconsRaw.map, 'design.icons.map');
	const map: Record<string, Record<string, string>> = {};
	let total = 0;
	const knownSlugs = new Set<string>();
	for (const [group, groupValue] of Object.entries(mapRaw)) {
		if (!/^[a-z_]+$/.test(group)) fail(`design.icons.map.${group}`, 'invalid group');
		const groupRecord = record(groupValue, `design.icons.map.${group}`);
		const entries = Object.entries(groupRecord);
		if (entries.length === 0 || entries.length > 64) {
			fail(`design.icons.map.${group}`, 'expected bounded non-empty icon map');
		}
		const parsed: Record<string, string> = {};
		for (const [key, value] of entries) {
			if (!/^[a-z0-9_]+$/.test(key)) fail(`design.icons.map.${group}.${key}`, 'invalid key');
			const slug = text(value, `design.icons.map.${group}.${key}`, 64);
			if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug)) {
				fail(`design.icons.map.${group}.${key}`, 'invalid icon slug');
			}
			parsed[key] = slug;
			knownSlugs.add(slug);
			total += 1;
		}
		map[group] = parsed;
	}
	if (total < 60 || total > 80) fail('design.icons.map', `expected 60-80 icon mappings, got ${total}`);
	for (const slug of ['shield-check', 'triangle-alert', 'info']) {
		if (!knownSlugs.has(slug)) fail('design.icons.map', `missing required semantic icon ${slug}`);
	}

	const themesRaw = record(root.themes, 'design.themes');
	if (themesRaw.default !== 'light') fail('design.themes.default', 'expected light');
	if (themesRaw.default_theme_id !== 'sunlit-aqua') {
		fail('design.themes.default_theme_id', 'expected sunlit-aqua');
	}
	if (themesRaw.alternate !== 'dark') fail('design.themes.alternate', 'expected dark');
	if (themesRaw.alternate_theme_id !== 'deep-sapphire') {
		fail('design.themes.alternate_theme_id', 'expected deep-sapphire');
	}
	const themes = {
		default: 'light' as const,
		default_theme_id: 'sunlit-aqua' as const,
		alternate: 'dark' as const,
		alternate_theme_id: 'deep-sapphire' as const,
		'sunlit-aqua': parseTheme(themesRaw['sunlit-aqua'], 'design.themes.sunlit-aqua', 'light', 'light', knownSlugs),
		'deep-sapphire': parseTheme(
			themesRaw['deep-sapphire'],
			'design.themes.deep-sapphire',
			'dark',
			'dark',
			knownSlugs
		)
	};

	const typoRaw = record(root.typography, 'design.typography');
	if (typoRaw.source_policy !== 'bundled_ofl_woff2_only_zero_remote_fonts') {
		fail('design.typography.source_policy', 'must use bundled OFL local fonts only');
	}
	if (typoRaw.status !== 'locked_hybrid_12_of_12_turkish') {
		fail('design.typography.status', 'expected locked_hybrid_12_of_12_turkish');
	}
	const displayRaw = record(typoRaw.display, 'design.typography.display');
	const bodyRaw = record(typoRaw.body, 'design.typography.body');
	const monoRaw = record(typoRaw.mono, 'design.typography.mono');
	if (displayRaw.family !== 'Fraunces') fail('design.typography.display.family', 'expected Fraunces');
	if (bodyRaw.family !== 'Bricolage Grotesque') {
		fail('design.typography.body.family', 'expected Bricolage Grotesque');
	}
	if (monoRaw.family !== 'JetBrains Mono') fail('design.typography.mono.family', 'expected JetBrains Mono');
	if (displayRaw.license !== 'OFL-1.1' || bodyRaw.license !== 'OFL-1.1' || monoRaw.license !== 'OFL-1.1') {
		fail('design.typography', 'expected OFL-1.1 local fonts');
	}
	if (bodyRaw.full_turkish_ok !== true || displayRaw.full_turkish_ok !== true) {
		fail('design.typography', 'expected full Turkish glyph coverage');
	}
	if (!Array.isArray(bodyRaw.source_bundle) || bodyRaw.source_bundle.length < 3) {
		fail('design.typography.body.source_bundle', 'expected font files + license');
	}
	for (const [i, entry] of bodyRaw.source_bundle.entries()) {
		const fp = `design.typography.body.source_bundle[${i}]`;
		const file = record(entry, fp);
		const rel = text(file.file, `${fp}.file`, 160);
		if (rel.includes('..') || rel.startsWith('/') || /https?:|url\(/i.test(rel)) {
			fail(`${fp}.file`, 'expected local bundled file');
		}
		const sha = text(file.sha256, `${fp}.sha256`, 64).toLowerCase();
		if (!/^[0-9a-f]{64}$/.test(sha)) fail(`${fp}.sha256`, 'expected 64 hex characters');
		positiveNumber(file.bytes, `${fp}.bytes`);
	}

	const layoutRaw = record(root.layout_symmetry_contract, 'design.layout_symmetry_contract');
	if (layoutRaw.container_max_px !== 1180) fail('design.layout_symmetry_contract.container_max_px', 'expected 1180');
	if (layoutRaw.nav_pill_max_px !== 1120) fail('design.layout_symmetry_contract.nav_pill_max_px', 'expected 1120');
	if (layoutRaw.grid_columns !== 12) fail('design.layout_symmetry_contract.grid_columns', 'expected 12');
	if (layoutRaw.gutter_desktop_px !== 24 || layoutRaw.gutter_mobile_px !== 16) {
		fail('design.layout_symmetry_contract', 'expected 24px desktop / 16px mobile gutter');
	}
	if (
		!Array.isArray(layoutRaw.spacing_scale_px) ||
		JSON.stringify(layoutRaw.spacing_scale_px) !== JSON.stringify([8, 16, 24, 32, 48, 64])
	) {
		fail('design.layout_symmetry_contract.spacing_scale_px', 'expected [8,16,24,32,48,64]');
	}
	const routesRaw = record(layoutRaw.routes, 'design.layout_symmetry_contract.routes');
	const requiredRoutes = ['/', '/ikiz', '/ikiz/[id]', '/harita', '/sular/[id]', '/atlas', '/karsilastir', 'EvidenceDrawer'];
	for (const route of requiredRoutes) {
		if (!(route in routesRaw)) fail(`design.layout_symmetry_contract.routes.${route}`, 'is required');
		text(routesRaw[route], `design.layout_symmetry_contract.routes.${route}`, 400);
	}

	const a11yRaw = record(root.accessibility_and_perf, 'design.accessibility_and_perf');
	if (a11yRaw.min_touch_target_px !== 44) {
		fail('design.accessibility_and_perf.min_touch_target_px', 'expected 44px');
	}
	if (a11yRaw.total_visual_asset_budget_mb !== 15) {
		fail('design.accessibility_and_perf.total_visual_asset_budget_mb', 'expected 15 MB');
	}
	if (!Array.isArray(a11yRaw.fallbacks) || a11yRaw.fallbacks.length < 2) {
		fail('design.accessibility_and_perf.fallbacks', 'expected reduced transparency/backdrop fallbacks');
	}
	const fallbacks = a11yRaw.fallbacks.map((value, i) => text(value, `design.accessibility_and_perf.fallbacks[${i}]`, 120));
	if (!fallbacks.some((v) => /prefers-reduced-transparency/.test(v))) {
		fail('design.accessibility_and_perf.fallbacks', 'missing reduced transparency fallback');
	}
	const reducedMotion = text(a11yRaw.reduced_motion, 'design.accessibility_and_perf.reduced_motion', 200);
	if (!/prefers-reduced-motion/.test(reducedMotion)) {
		fail('design.accessibility_and_perf.reduced_motion', 'missing reduced-motion rule');
	}

	const auditRaw = record(root.wcag_aa_audit, 'design.wcag_aa_audit');
	const ratiosRaw = record(auditRaw.ratios, 'design.wcag_aa_audit.ratios');
	const ratios: Record<string, number> = {};
	for (const [key, value] of Object.entries(ratiosRaw)) {
		const n = positiveNumber(value, `design.wcag_aa_audit.ratios.${key}`);
		if (n < 4.5) fail(`design.wcag_aa_audit.ratios.${key}`, 'below WCAG AA 4.5:1');
		ratios[key] = n;
	}
	if (Object.keys(ratios).length < 20) fail('design.wcag_aa_audit.ratios', 'expected full light+dark audit');

	return {
		schema: 1,
		version,
		license,
		...(typeof root.task_id === 'string' ? { task_id: root.task_id } : {}),
		status: 'approved',
		owner_review: 'approved',
		themes,
		typography: {
			source_policy: typoRaw.source_policy,
			status: typoRaw.status,
			display: {
				css_token: text(displayRaw.css_token, 'design.typography.display.css_token', 60),
				family: 'Fraunces',
				css_value: safeCss(displayRaw.css_value, 'design.typography.display.css_value', 120),
				weight_range: text(displayRaw.weight_range, 'design.typography.display.weight_range', 80),
				tracking: text(displayRaw.tracking, 'design.typography.display.tracking', 30),
				license: 'OFL-1.1',
				full_turkish_ok: true
			},
			body: {
				css_token: text(bodyRaw.css_token, 'design.typography.body.css_token', 60),
				family: 'Bricolage Grotesque',
				css_value: safeCss(bodyRaw.css_value, 'design.typography.body.css_value', 160),
				weight_range: text(bodyRaw.weight_range, 'design.typography.body.weight_range', 80),
				fallback: safeCss(bodyRaw.fallback, 'design.typography.body.fallback', 120),
				license: 'OFL-1.1',
				full_turkish_ok: true
			},
			mono: {
				css_token: text(monoRaw.css_token, 'design.typography.mono.css_token', 60),
				family: 'JetBrains Mono',
				css_value: safeCss(monoRaw.css_value, 'design.typography.mono.css_value', 120),
				weight_range: text(monoRaw.weight_range, 'design.typography.mono.weight_range', 80),
				tabular: true,
				license: 'OFL-1.1'
			},
			unicode_range_note: text(typoRaw.unicode_range_note, 'design.typography.unicode_range_note', 260)
		},
		layout_symmetry_contract: {
			container_max_px: 1180,
			nav_pill_max_px: 1120,
			grid_columns: 12,
			gutter_desktop_px: 24,
			gutter_mobile_px: 16,
			spacing_scale_px: [8, 16, 24, 32, 48, 64],
			routes: Object.fromEntries(
				requiredRoutes.map((route) => [route, String(routesRaw[route])])
			)
		},
		accessibility_and_perf: {
			min_touch_target_px: 44,
			backdrop_filter_scope: text(a11yRaw.backdrop_filter_scope, 'design.accessibility_and_perf.backdrop_filter_scope', 200),
			fallbacks,
			reduced_motion: reducedMotion,
			total_visual_asset_budget_mb: 15
		},
		wcag_aa_audit: {
			standard: text(auditRaw.standard, 'design.wcag_aa_audit.standard', 120),
			ratios
		},
		icons: {
			package: '@lucide/svelte',
			version: text(iconsRaw.version, 'design.icons.version', 32),
			license: 'ISC',
			framework: text(iconsRaw.framework, 'design.icons.framework', 80),
			import_pattern: importPattern,
			default_size_px: defaultSize,
			stroke_width: strokeWidth,
			map
		}
	};
}

/** Normalize strict theme enum/aliases; unknown values fail closed to light default. */
export function normalizeLiquidGlassTheme(
	value: string | null | undefined,
	fallback: LiquidGlassThemeName = 'sunlit-aqua'
): LiquidGlassThemeName {
	const normalized = (value ?? '').trim().toLowerCase();
	if (normalized === 'sunlit-aqua' || normalized === 'light') return 'sunlit-aqua';
	if (normalized === 'deep-sapphire' || normalized === 'dark') return 'deep-sapphire';
	return fallback;
}

/**
 * Apply one v4 theme's data attributes to a root element. The Liquid Glass
 * full-suite token stylesheet (`tokens-liquid-glass-v4.css`) is the single
 * source of CSS custom properties, so runtime state must not inject a second
 * palette on top of it.
 */
export function applyLiquidGlassTheme(
	system: LiquidGlassDesignSystem,
	themeName: LiquidGlassThemeName,
	root: HTMLElement
): void {
	const canonical = normalizeLiquidGlassTheme(themeName);
	root.dataset.theme = canonical;
	root.dataset.designSystem = system.version;
}

/** Fetch and strictly parse the static v4 design system (size-capped). */
export async function loadLiquidGlassDesignSystem(
	fetchImpl: typeof fetch = fetch,
	url = DESIGN_SYSTEM_V4_URL
): Promise<LiquidGlassDesignSystem> {
	const response = await fetchImpl(url, { headers: { accept: 'application/json' } });
	if (!response.ok) {
		const error = new Error(`${url} → HTTP ${response.status}`) as Error & { status?: number };
		error.status = response.status;
		throw error;
	}
	const body = await response.text();
	if (body.length > DESIGN_SYSTEM_V4_MAX_JSON_BYTES) {
		throw new DesignSystemV4ParseError(`${url}: response exceeds ${DESIGN_SYSTEM_V4_MAX_JSON_BYTES} bytes`);
	}
	let raw: unknown;
	try {
		raw = JSON.parse(body);
	} catch {
		throw new DesignSystemV4ParseError(`${url}: invalid JSON`);
	}
	return parseLiquidGlassDesignSystem(raw);
}
