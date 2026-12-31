/**
 * Single runtime loader/store for the approved `design-system-v4.json`
 * Liquid Glass tokens and the dual-theme switch: Sunlit Aqua (default light)
 * and Deep Sapphire (dark toggle). Loading once at the layout boundary keeps
 * every flagship surface on one strictly parsed token source.
 */
import { writable, get } from 'svelte/store';
import { tIn } from './i18n/dictionary.ts';
import {
	DESIGN_SYSTEM_V4_URL,
	applyLiquidGlassTheme,
	loadLiquidGlassDesignSystem,
	normalizeLiquidGlassTheme,
	type LiquidGlassDesignSystem,
	type LiquidGlassThemeName
} from './designSystemV4';

export const THEME_STORAGE_KEY = 'hydroindex.design.theme';
export const DEFAULT_DESIGN_THEME: LiquidGlassThemeName = 'sunlit-aqua';

export interface DesignSystemState {
	system: LiquidGlassDesignSystem | null;
	theme: LiquidGlassThemeName;
	loaded: boolean;
	error: string;
}

export const designSystemState = writable<DesignSystemState>({
	system: null,
	theme: DEFAULT_DESIGN_THEME,
	loaded: false,
	error: ''
});

let loadPromise: Promise<void> | null = null;

/** Strict enum parsing for persisted values (`sunlit-aqua`/`light`, `deep-sapphire`/`dark`). */
export function parseStoredTheme(value: string | null | undefined): LiquidGlassThemeName {
	if (value == null) return DEFAULT_DESIGN_THEME;
	const normalized = value.trim().toLowerCase();
	if (normalized === 'light' || normalized === 'sunlit-aqua') return 'sunlit-aqua';
	if (normalized === 'dark' || normalized === 'deep-sapphire') return 'deep-sapphire';
	return DEFAULT_DESIGN_THEME;
}

function storedTheme(): LiquidGlassThemeName {
	if (typeof window === 'undefined') return DEFAULT_DESIGN_THEME;
	try {
		return parseStoredTheme(window.localStorage.getItem(THEME_STORAGE_KEY));
	} catch {
		return DEFAULT_DESIGN_THEME;
	}
}

function applyToDocument(system: LiquidGlassDesignSystem, theme: LiquidGlassThemeName): void {
	if (typeof document === 'undefined') return;
	applyLiquidGlassTheme(system, theme, document.documentElement);
}

/**
 * Load `design-system-v4.json` once, apply stored/default theme variables, and
 * expose the parsed system through `designSystemState`. A failed fetch keeps
 * the byte-preserved Liquid Glass CSS defaults instead of throwing into the
 * render path.
 */
export function initDesignSystem(fetchImpl: typeof fetch = fetch): Promise<void> {
	if (loadPromise) return loadPromise;
	const theme = storedTheme();
	designSystemState.update((state) => ({ ...state, theme }));
	if (typeof document !== 'undefined') document.documentElement.dataset.theme = theme;
	loadPromise = loadLiquidGlassDesignSystem(fetchImpl, DESIGN_SYSTEM_V4_URL)
		.then((system) => {
			const current = normalizeLiquidGlassTheme(get(designSystemState).theme, DEFAULT_DESIGN_THEME);
			applyToDocument(system, current);
			designSystemState.set({ system, theme: current, loaded: true, error: '' });
		})
		.catch((error: unknown) => {
			designSystemState.update((state) => ({
				...state,
				loaded: false,
				error: error instanceof Error ? error.message : tIn('tr', 'twins.loadError')
			}));
		});
	return loadPromise;
}

/** Switch the active UI theme (data-only; zero extra asset bytes). */
export function setDesignTheme(theme: LiquidGlassThemeName): void {
	const canonical = normalizeLiquidGlassTheme(theme);
	const state = get(designSystemState);
	if (state.system) applyToDocument(state.system, canonical);
	else if (typeof document !== 'undefined') document.documentElement.dataset.theme = canonical;
	if (typeof window !== 'undefined') {
		try {
			window.localStorage.setItem(THEME_STORAGE_KEY, canonical);
		} catch {
			/* storage unavailable: theme still applies for this session */
		}
	}
	designSystemState.update((current) => ({ ...current, theme: canonical }));
}

/** Reset loader state for unit tests. */
export function resetDesignSystemForTests(): void {
	loadPromise = null;
	designSystemState.set({ system: null, theme: DEFAULT_DESIGN_THEME, loaded: false, error: '' });
}
