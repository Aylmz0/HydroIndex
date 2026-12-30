/**
 * Strict boundary parser and theme mapper for the
 * `design-system-v3.json` (Concept 01 Nocturne Vitrine Atelier + data-only
 * `daylight_imhof` toggle).
 *
 * Pure module: no DOM/Svelte imports so Node tests can validate the delivered
 * JSON shape directly. Invalid token shapes fail loud at the boundary instead
 * of leaking unknown values into CSS custom properties.
 */

export const DESIGN_SYSTEM_URL = '/entity-workshop/design-system-v3.json';
export const DESIGN_SYSTEM_MAX_JSON_BYTES = 256 * 1024;

export type DesignThemeName = 'nocturne_vitrine' | 'daylight_imhof';

export interface DesignBadgeTokens {
	label_tr: string;
	fg: string;
	bg: string;
	border: string;
	icon: string;
}

export interface DesignThemeTokens {
	color_scheme: 'dark' | 'light';
	note?: string;
	surfaces: {
		ground: string;
		surface: string;
		surface_elevated: string;
		petrol: string;
		drawer_solid: string;
		drawer_glass_rgba: string;
	};
	text: {
		primary: string;
		body: string;
		muted: string;
		on_accent: string;
	};
	accents: {
		teal: string;
		bioluminescent?: string;
		gold?: string;
		amber: string;
		slate_context: string;
		shallow_teal?: string;
		focus_ring: string;
	};
	borders: { subtle: string; strong: string; amber: string };
	badges: {
		observed_evidence: DesignBadgeTokens;
		contradiction: DesignBadgeTokens;
		simulated_context: DesignBadgeTokens;
	};
	sky_atmosphere_ramps: Record<string, string[]>;
}

export interface DesignSystem {
	schema: number;
	version: string;
	license: string;
	task_id?: string;
	approved_concept?: Record<string, unknown>;
	themes: {
		default: DesignThemeName;
		toggle_available: DesignThemeName;
		nocturne_vitrine: DesignThemeTokens;
		daylight_imhof: DesignThemeTokens;
	};
	water_depth_optics: Record<
		string,
		{ label_tr: string; surface: string; shallow: string; mid: string; deep: string; abyssal: string }
	>;
	wcag_aa_audit: {
		standard: string;
		min_body_ratio_required: number;
		min_ui_ratio_required: number;
		all_passed: boolean;
		verified_ratios: Record<string, number>;
	};
	typography: {
		source_policy: string;
		numeric_feature_settings: string;
		families: Array<{
			family: string;
			slug: string;
			roles: string[];
			license: string;
			files: Array<{ file: string; sha256?: string; weight?: number | null; style?: string }>;
		}>;
		scale: Record<
			string,
			{ family: string; size: string; weight: number; line_height: number; [k: string]: unknown }
		>;
	};
	components: {
		min_touch_target_px: number;
		focus_ring: Record<string, unknown>;
		button_primary: Record<string, unknown>;
		button_secondary: Record<string, unknown>;
		card_specimen: Record<string, unknown>;
		pill_badge: Record<string, unknown>;
		filter_chip: Record<string, unknown>;
		evidence_drawer_desktop: Record<string, unknown>;
		bottom_sheet_mobile: Record<string, unknown>;
	};
	motion: Record<string, unknown>;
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

export class DesignSystemParseError extends Error {
	constructor(message: string) {
		super(message);
		this.name = 'DesignSystemParseError';
	}
}

function fail(path: string, message: string): never {
	throw new DesignSystemParseError(`${path}: ${message}`);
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

function finiteNumber(value: unknown, path: string): number {
	if (typeof value !== 'number' || !Number.isFinite(value)) fail(path, 'must be a finite number');
	return value;
}

function positiveNumber(value: unknown, path: string): number {
	const n = finiteNumber(value, path);
	if (n <= 0) fail(path, 'must be > 0');
	return n;
}

function hexColor(value: unknown, path: string): string {
	const valueText = text(value, path, 16);
	if (!/^#[0-9a-fA-F]{6}$/.test(valueText)) fail(path, 'expected #rrggbb');
	return valueText;
}

function cssColor(value: unknown, path: string): string {
	const valueText = text(value, path, 200);
	if (/[;{}<>]|url\(/i.test(valueText)) fail(path, 'unsafe CSS token');
	if (
		!/^#[0-9a-fA-F]{6}$/.test(valueText) &&
		!/^rgba\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*(?:0|1|0?\.\d+)\s*\)$/.test(valueText)
	) {
		fail(path, 'expected hex or rgba colour');
	}
	return valueText;
}

function cssLengthOrText(value: unknown, path: string): string {
	const valueText = text(value, path, 160);
	if (/[;{}<>]|url\(/i.test(valueText)) fail(path, 'unsafe CSS token');
	return valueText;
}

function requireKeys(obj: Record<string, unknown>, keys: readonly string[], path: string): void {
	for (const key of keys) {
		if (!(key in obj)) fail(`${path}.${key}`, 'is required');
	}
}

function parseBadge(value: unknown, path: string, knownSlugs: Set<string>): DesignBadgeTokens {
	const badge = record(value, path);
	return {
		label_tr: text(badge.label_tr, `${path}.label_tr`, 80),
		fg: hexColor(badge.fg, `${path}.fg`),
		bg: hexColor(badge.bg, `${path}.bg`),
		border: hexColor(badge.border, `${path}.border`),
		icon: (() => {
			const icon = text(badge.icon, `${path}.icon`, 64);
			if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(icon)) fail(`${path}.icon`, 'invalid icon slug');
			if (!knownSlugs.has(icon)) fail(`${path}.icon`, `unknown icon slug ${icon}`);
			return icon;
		})()
	};
}

function parseTheme(
	value: unknown,
	path: string,
	expectedScheme: 'dark' | 'light',
	knownSlugs: Set<string>,
	seasons: readonly string[]
): DesignThemeTokens {
	const theme = record(value, path);
	if (theme.color_scheme !== expectedScheme) {
		fail(`${path}.color_scheme`, `expected ${expectedScheme}`);
	}
	const surfacesRaw = record(theme.surfaces, `${path}.surfaces`);
	requireKeys(
		surfacesRaw,
		['ground', 'surface', 'surface_elevated', 'petrol', 'drawer_solid', 'drawer_glass_rgba'],
		`${path}.surfaces`
	);
	const surfaces = {
		ground: hexColor(surfacesRaw.ground, `${path}.surfaces.ground`),
		surface: hexColor(surfacesRaw.surface, `${path}.surfaces.surface`),
		surface_elevated: hexColor(surfacesRaw.surface_elevated, `${path}.surfaces.surface_elevated`),
		petrol: hexColor(surfacesRaw.petrol, `${path}.surfaces.petrol`),
		drawer_solid: hexColor(surfacesRaw.drawer_solid, `${path}.surfaces.drawer_solid`),
		drawer_glass_rgba: cssColor(surfacesRaw.drawer_glass_rgba, `${path}.surfaces.drawer_glass_rgba`)
	};
	const textRaw = record(theme.text, `${path}.text`);
	requireKeys(textRaw, ['primary', 'body', 'muted', 'on_accent'], `${path}.text`);
	const textTokens = {
		primary: hexColor(textRaw.primary, `${path}.text.primary`),
		body: hexColor(textRaw.body, `${path}.text.body`),
		muted: hexColor(textRaw.muted, `${path}.text.muted`),
		on_accent: hexColor(textRaw.on_accent, `${path}.text.on_accent`)
	};
	const accentsRaw = record(theme.accents, `${path}.accents`);
	requireKeys(accentsRaw, ['teal', 'amber', 'slate_context', 'focus_ring'], `${path}.accents`);
	const accents: DesignThemeTokens['accents'] = {
		teal: hexColor(accentsRaw.teal, `${path}.accents.teal`),
		amber: hexColor(accentsRaw.amber, `${path}.accents.amber`),
		slate_context: hexColor(accentsRaw.slate_context, `${path}.accents.slate_context`),
		focus_ring: hexColor(accentsRaw.focus_ring, `${path}.accents.focus_ring`)
	};
	for (const optional of ['bioluminescent', 'gold', 'shallow_teal'] as const) {
		if (accentsRaw[optional] !== undefined) {
			accents[optional] = hexColor(accentsRaw[optional], `${path}.accents.${optional}`);
		}
	}
	const bordersRaw = record(theme.borders, `${path}.borders`);
	requireKeys(bordersRaw, ['subtle', 'strong', 'amber'], `${path}.borders`);
	const borders = {
		subtle: cssColor(bordersRaw.subtle, `${path}.borders.subtle`),
		strong: cssColor(bordersRaw.strong, `${path}.borders.strong`),
		amber: cssColor(bordersRaw.amber, `${path}.borders.amber`)
	};
	const badgesRaw = record(theme.badges, `${path}.badges`);
	const badges = {
		observed_evidence: parseBadge(
			badgesRaw.observed_evidence,
			`${path}.badges.observed_evidence`,
			knownSlugs
		),
		contradiction: parseBadge(badgesRaw.contradiction, `${path}.badges.contradiction`, knownSlugs),
		simulated_context: parseBadge(
			badgesRaw.simulated_context,
			`${path}.badges.simulated_context`,
			knownSlugs
		)
	};
	const rampsRaw = record(theme.sky_atmosphere_ramps, `${path}.sky_atmosphere_ramps`);
	const ramps: Record<string, string[]> = {};
	for (const season of seasons) {
		const ramp = rampsRaw[season];
		if (!Array.isArray(ramp) || ramp.length !== 4) {
			fail(`${path}.sky_atmosphere_ramps.${season}`, 'expected four colour stops');
		}
		ramps[season] = ramp.map((stop, i) => hexColor(stop, `${path}.sky_atmosphere_ramps.${season}[${i}]`));
	}
	return {
		color_scheme: expectedScheme,
		...(theme.note !== undefined ? { note: text(theme.note, `${path}.note`, 300) } : {}),
		surfaces,
		text: textTokens,
		accents,
		borders,
		badges,
		sky_atmosphere_ramps: ramps
	};
}

function parseIcons(value: unknown): DesignSystem['icons'] {
	const icons = record(value, 'design.icons');
	if (icons.package !== '@lucide/svelte') fail('design.icons.package', 'expected @lucide/svelte');
	if (icons.license !== 'ISC') fail('design.icons.license', 'expected ISC');
	const version = text(icons.version, 'design.icons.version', 32);
	const framework = text(icons.framework, 'design.icons.framework', 80);
	const importPattern = text(icons.import_pattern, 'design.icons.import_pattern', 160);
	if (!/@lucide\/svelte\/icons\/<slug>/.test(importPattern)) {
		fail('design.icons.import_pattern', 'expected local @lucide/svelte/icons/<slug> pattern');
	}
	const defaultSize = positiveNumber(icons.default_size_px, 'design.icons.default_size_px');
	const strokeWidth = positiveNumber(icons.stroke_width, 'design.icons.stroke_width');
	const mapRaw = record(icons.map, 'design.icons.map');
	const requiredGroups = [
		'navigation',
		'archetypes',
		'seasons',
		'climate_weather',
		'wildlife_habitat',
		'evidence_drawer',
		'compare_and_controls'
	];
	if (JSON.stringify(Object.keys(mapRaw).sort()) !== JSON.stringify([...requiredGroups].sort())) {
		fail('design.icons.map', `expected groups ${requiredGroups.join(',')}`);
	}
	const map: Record<string, Record<string, string>> = {};
	let total = 0;
	for (const group of requiredGroups) {
		const groupRaw = record(mapRaw[group], `design.icons.map.${group}`);
		const entries = Object.entries(groupRaw);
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
			total += 1;
		}
		map[group] = parsed;
	}
	if (total !== 62) fail('design.icons.map', `expected 62 icon mappings, got ${total}`);
	for (const slug of ['shield-check', 'triangle-alert', 'info']) {
		if (!Object.values(map).some((group) => Object.values(group).includes(slug))) {
			fail('design.icons.map', `missing required semantic icon ${slug}`);
		}
	}
	return {
		package: '@lucide/svelte',
		version,
		license: 'ISC',
		framework,
		import_pattern: importPattern,
		default_size_px: defaultSize,
		stroke_width: strokeWidth,
		map
	};
}

/**
 * Strictly parse `design-system-v3.json`.
 *
 * Raises:
 *   DesignSystemParseError: With a failed field path on any malformed shape.
 */
export function parseDesignSystem(raw: unknown): DesignSystem {
	const root = record(raw, 'design');
	if (root.schema !== 1) fail('design.schema', 'expected 1');
	const version = text(root.version, 'design.version', 32);
	const major = Number.parseInt(version.split('.')[0] ?? '0', 10);
	if (!Number.isFinite(major) || major < 3) fail('design.version', 'expected v3 design system');
	const license = text(root.license, 'design.license', 40);
	if (!/^CC0-1\.0$/.test(license)) fail('design.license', 'expected CC0-1.0');

	const icons = parseIcons(root.icons);
	const knownSlugs = new Set<string>();
	for (const group of Object.values(icons.map)) {
		for (const slug of Object.values(group)) knownSlugs.add(slug);
	}
	const seasons = ['ilkbahar', 'yaz', 'sonbahar', 'kis'] as const;

	const themesRaw = record(root.themes, 'design.themes');
	if (themesRaw.default !== 'nocturne_vitrine') {
		fail('design.themes.default', 'expected nocturne_vitrine');
	}
	if (themesRaw.toggle_available !== 'daylight_imhof') {
		fail('design.themes.toggle_available', 'expected daylight_imhof');
	}
	const themes = {
		default: 'nocturne_vitrine' as const,
		toggle_available: 'daylight_imhof' as const,
		nocturne_vitrine: parseTheme(
			themesRaw.nocturne_vitrine,
			'design.themes.nocturne_vitrine',
			'dark',
			knownSlugs,
			seasons
		),
		daylight_imhof: parseTheme(
			themesRaw.daylight_imhof,
			'design.themes.daylight_imhof',
			'light',
			knownSlugs,
			seasons
		)
	};

	const opticsRaw = record(root.water_depth_optics, 'design.water_depth_optics');
	const opticsEntries = Object.entries(opticsRaw);
	if (opticsEntries.length < 3 || opticsEntries.length > 16) {
		fail('design.water_depth_optics', 'expected bounded non-empty water optics map');
	}
	const water_depth_optics: DesignSystem['water_depth_optics'] = {};
	for (const [key, value] of opticsEntries) {
		if (!/^[a-z][a-z0-9_]*$/.test(key)) fail(`design.water_depth_optics.${key}`, 'invalid key');
		const entry = record(value, `design.water_depth_optics.${key}`);
		requireKeys(entry, ['label_tr', 'surface', 'shallow', 'mid', 'deep', 'abyssal'], `design.water_depth_optics.${key}`);
		water_depth_optics[key] = {
			label_tr: text(entry.label_tr, `design.water_depth_optics.${key}.label_tr`, 120),
			surface: hexColor(entry.surface, `design.water_depth_optics.${key}.surface`),
			shallow: hexColor(entry.shallow, `design.water_depth_optics.${key}.shallow`),
			mid: hexColor(entry.mid, `design.water_depth_optics.${key}.mid`),
			deep: hexColor(entry.deep, `design.water_depth_optics.${key}.deep`),
			abyssal: hexColor(entry.abyssal, `design.water_depth_optics.${key}.abyssal`)
		};
	}

	const auditRaw = record(root.wcag_aa_audit, 'design.wcag_aa_audit');
	const allPassed = auditRaw.all_passed;
	if (allPassed !== true) fail('design.wcag_aa_audit.all_passed', 'must be true for v3 delivery');
	const ratiosRaw = record(auditRaw.verified_ratios, 'design.wcag_aa_audit.verified_ratios');
	const ratios: Record<string, number> = {};
	for (const [key, value] of Object.entries(ratiosRaw)) {
		const ratio = positiveNumber(value, `design.wcag_aa_audit.verified_ratios.${key}`);
		if (ratio < 1) fail(`design.wcag_aa_audit.verified_ratios.${key}`, 'invalid contrast ratio');
		ratios[key] = ratio;
	}
	if (Object.keys(ratios).length === 0) fail('design.wcag_aa_audit.verified_ratios', 'must not be empty');

	const typoRaw = record(root.typography, 'design.typography');
	if (typoRaw.source_policy !== 'bundled_ofl_woff2_only_zero_remote_fonts') {
		fail('design.typography.source_policy', 'must use bundled OFL local fonts only');
	}
	if (typoRaw.numeric_feature_settings !== 'tabular-nums lining-nums') {
		fail('design.typography.numeric_feature_settings', 'expected tabular-nums lining-nums');
	}
	const familiesRaw = typoRaw.families;
	if (!Array.isArray(familiesRaw) || familiesRaw.length === 0 || familiesRaw.length > 8) {
		fail('design.typography.families', 'expected bounded non-empty family list');
	}
	const families = familiesRaw.map((rawFamily, i) => {
		const path = `design.typography.families[${i}]`;
		const family = record(rawFamily, path);
		const filesRaw = family.files;
		if (!Array.isArray(filesRaw) || filesRaw.length > 16) {
			fail(`${path}.files`, 'expected bounded file list');
		}
		const files = filesRaw.map((rawFile, j) => {
			const fp = `${path}.files[${j}]`;
			const file = record(rawFile, fp);
			const rel = text(file.file, `${fp}.file`, 160);
			if (!/^[a-z0-9/_-]+\.woff2$/i.test(rel) || rel.includes('..') || rel.startsWith('/')) {
				fail(`${fp}.file`, 'expected local relative .woff2 asset');
			}
			if (file.sha256 !== undefined) {
				const sha = text(file.sha256, `${fp}.sha256`, 64).toLowerCase();
				if (!/^[0-9a-f]{64}$/.test(sha)) fail(`${fp}.sha256`, 'expected 64 hex characters');
			}
			if (file.weight !== undefined && file.weight !== null) finiteNumber(file.weight, `${fp}.weight`);
			return {
				file: rel,
				...(typeof file.sha256 === 'string' ? { sha256: file.sha256.toLowerCase() } : {}),
				...(file.weight === null || typeof file.weight === 'number' ? { weight: file.weight } : {}),
				...(typeof file.style === 'string' ? { style: text(file.style, `${fp}.style`, 20) } : {})
			};
		});
		if (files.length === 0) fail(`${path}.files`, 'must not be empty');
		const roles = family.roles;
		if (!Array.isArray(roles) || roles.length === 0) fail(`${path}.roles`, 'must not be empty');
		return {
			family: text(family.family, `${path}.family`, 80),
			slug: text(family.slug, `${path}.slug`, 80),
			roles: roles.map((role, k) => text(role, `${path}.roles[${k}]`, 40)),
			license: text(family.license, `${path}.license`, 40),
			files
		};
	});
	const scaleRaw = record(typoRaw.scale, 'design.typography.scale');
	const scale: DesignSystem['typography']['scale'] = {};
	for (const key of [
		'hero_display',
		'section_h2',
		'card_h3',
		'body',
		'ui_control',
		'metric_mono',
		'metadata_mono',
		'caps_eyebrow'
	]) {
		const entry = record(scaleRaw[key], `design.typography.scale.${key}`);
		scale[key] = {
			family: text(entry.family, `design.typography.scale.${key}.family`, 60),
			size: cssLengthOrText(entry.size, `design.typography.scale.${key}.size`),
			weight: positiveNumber(entry.weight, `design.typography.scale.${key}.weight`),
			line_height: positiveNumber(entry.line_height, `design.typography.scale.${key}.line_height`),
			...(entry.tracking !== undefined
				? { tracking: text(entry.tracking, `design.typography.scale.${key}.tracking`, 30) }
				: {}),
			...(entry.transform !== undefined
				? { transform: text(entry.transform, `design.typography.scale.${key}.transform`, 30) }
				: {}),
			...(entry.min_px !== undefined
				? { min_px: positiveNumber(entry.min_px, `design.typography.scale.${key}.min_px`) }
				: {})
		};
	}

	const componentsRaw = record(root.components, 'design.components');
	if (componentsRaw.min_touch_target_px !== 44) {
		fail('design.components.min_touch_target_px', 'expected 44px');
	}
	const componentKeys = [
		'focus_ring',
		'button_primary',
		'button_secondary',
		'card_specimen',
		'pill_badge',
		'filter_chip',
		'evidence_drawer_desktop',
		'bottom_sheet_mobile'
	] as const;
	const components: DesignSystem['components'] = {
		min_touch_target_px: 44,
		focus_ring: {},
		button_primary: {},
		button_secondary: {},
		card_specimen: {},
		pill_badge: {},
		filter_chip: {},
		evidence_drawer_desktop: {},
		bottom_sheet_mobile: {}
	};
	for (const key of componentKeys) {
		const entry = record(componentsRaw[key], `design.components.${key}`);
		components[key] = entry;
	}
	const pill = components.pill_badge;
	if (pill.never_color_only !== true) fail('design.components.pill_badge.never_color_only', 'must be true');
	const drawer = components.evidence_drawer_desktop;
	if (drawer.avoid_runtime_backdrop_blur !== true) {
		fail('design.components.evidence_drawer_desktop.avoid_runtime_backdrop_blur', 'must be true');
	}

	const motionRaw = record(root.motion, 'design.motion');
	if (motionRaw.reduced_motion_duration_ms !== 0) {
		fail('design.motion.reduced_motion_duration_ms', 'expected 0ms instant opacity swap');
	}
	const motionPolicy = text(motionRaw.reduced_motion_policy, 'design.motion.reduced_motion_policy', 160);
	if (!/reduced_motion/.test(motionPolicy)) fail('design.motion.reduced_motion_policy', 'missing reduced motion rule');

	return {
		schema: 1,
		version,
		license,
		...(typeof root.task_id === 'string' ? { task_id: root.task_id } : {}),
		...(isRecord(root.approved_concept) ? { approved_concept: root.approved_concept } : {}),
		themes,
		water_depth_optics,
		wcag_aa_audit: {
			standard: text(auditRaw.standard, 'design.wcag_aa_audit.standard', 120),
			min_body_ratio_required: positiveNumber(
				auditRaw.min_body_ratio_required,
				'design.wcag_aa_audit.min_body_ratio_required'
			),
			min_ui_ratio_required: positiveNumber(
				auditRaw.min_ui_ratio_required,
				'design.wcag_aa_audit.min_ui_ratio_required'
			),
			all_passed: true,
			verified_ratios: ratios
		},
		typography: {
			source_policy: typoRaw.source_policy,
			numeric_feature_settings: typoRaw.numeric_feature_settings,
			families,
			scale
		},
		components,
		motion: motionRaw,
		icons
	};
}

/** Theme-specific CSS custom properties derived from the parsed design system. */
export function designThemeVariables(
	system: DesignSystem,
	themeName: DesignThemeName
): Record<string, string> {
	const t = system.themes[themeName];
	const light = themeName === 'daylight_imhof';
	const bio = t.accents.bioluminescent ?? t.accents.teal;
	const gold = t.accents.gold ?? t.accents.amber;
	const slate = t.accents.slate_context;
	const contradiction = t.badges.contradiction;
	return {
		'--nv-bg': t.surfaces.ground,
		'--nv-surface': t.surfaces.surface,
		'--nv-surface-2': t.surfaces.surface_elevated,
		'--nv-petrol': t.surfaces.petrol,
		'--nv-petrol-2': t.surfaces.surface_elevated,
		'--nv-glass-solid': t.surfaces.drawer_solid,
		'--nv-glass': t.surfaces.drawer_glass_rgba,
		'--nv-teal': t.accents.teal,
		'--nv-bio': bio,
		// On the light preset gold is dark ink; the amber accent stays the
		// border/warning token so every text pair clears WCAG AA.
		'--nv-gold': light ? t.text.primary : gold,
		'--nv-amber': t.accents.amber,
		'--nv-slate': slate,
		'--nv-text': t.text.primary,
		'--nv-text-2': t.text.body,
		'--nv-text-muted': t.text.muted,
		'--nv-text-on-accent': t.text.on_accent,
		'--nv-border': t.borders.subtle,
		'--nv-border-strong': t.borders.strong,
		'--nv-border-amber': t.borders.amber,
		'--nv-focus': t.accents.focus_ring,
		'--nv-focus-contrast': t.surfaces.ground,
		'--nv-link': light ? t.accents.teal : bio,
		'--nv-link-hover': light ? t.accents.amber : gold,
		'--nv-positive': light ? t.accents.teal : bio,
		'--nv-warning': light ? t.text.primary : gold,
		'--nv-danger-bg': contradiction.bg,
		'--nv-danger-bg-2': contradiction.bg,
		'--nv-danger-text': contradiction.fg,
		// Semantic badge text pairs with badge fg for WCAG AA; border stays
		// the separate border token.
		'--nv-danger-accent': contradiction.fg,
		'--nv-danger-border': contradiction.border,
		'--nv-badge-observed-fg': t.badges.observed_evidence.fg,
		'--nv-badge-observed-bg': t.badges.observed_evidence.bg,
		'--nv-badge-observed-border': t.badges.observed_evidence.border,
		'--nv-badge-contradiction-fg': contradiction.fg,
		'--nv-badge-contradiction-bg': contradiction.bg,
		'--nv-badge-contradiction-border': contradiction.border,
		'--nv-badge-simulated-fg': t.badges.simulated_context.fg,
		'--nv-badge-simulated-bg': t.badges.simulated_context.bg,
		'--nv-badge-simulated-border': t.badges.simulated_context.border,
		'--nv-stage-bg': t.surfaces.ground
	};
}

/** Apply one theme's data attribute and CSS variables to a root element. */
export function applyDesignTheme(
	system: DesignSystem,
	themeName: DesignThemeName,
	root: HTMLElement
): void {
	root.dataset.theme = themeName;
	root.dataset.designSystem = system.version;
	for (const [key, value] of Object.entries(designThemeVariables(system, themeName))) {
		root.style.setProperty(key, value);
	}
}

/** Fetch and strictly parse the static design system (size-capped). */
export async function loadDesignSystem(
	fetchImpl: typeof fetch = fetch,
	url = DESIGN_SYSTEM_URL
): Promise<DesignSystem> {
	const response = await fetchImpl(url, { headers: { accept: 'application/json' } });
	if (!response.ok) {
		const error = new Error(`${url} → HTTP ${response.status}`) as Error & { status?: number };
		error.status = response.status;
		throw error;
	}
	const body = await response.text();
	if (body.length > DESIGN_SYSTEM_MAX_JSON_BYTES) {
		throw new DesignSystemParseError(`${url}: response exceeds ${DESIGN_SYSTEM_MAX_JSON_BYTES} bytes`);
	}
	let raw: unknown;
	try {
		raw = JSON.parse(body);
	} catch {
		throw new DesignSystemParseError(`${url}: invalid JSON`);
	}
	return parseDesignSystem(raw);
}

// Design System v4 (Liquid Glass dual-theme) lives in its own pure module and
// is re-exported here as the public boundary alongside the retained v3 parser.
export * from './designSystemV4.ts';
