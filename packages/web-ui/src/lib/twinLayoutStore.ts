/**
 * Pure persistence and workspace-layout state for the Twins v5 workspace
 * (issue #6, E4).
 *
 * The store owns one strict, versioned schema (`hydroindex.twin.layout.v5`):
 *  - every persisted JSON payload is parsed and validated at the storage
 *    boundary (fail-closed to defaults with an explicit recovery result),
 *  - widths are clamped in one pure function to [260, 420] px,
 *  - section orders are bounded permutations and collapsed keys are closed,
 *  - all mutators are pure and return a fresh state for Svelte 5 `$state`.
 *
 * No DOM or Svelte imports: Node's native TypeScript test runner can lock the
 * logic directly. The browser shell only injects `localStorage`.
 */

export const TWIN_LAYOUT_STORAGE_KEY = 'hydroindex.twin.layout.v5';
export const TWIN_LAYOUT_VERSION = 5;
export const TWIN_WIDTH_MIN_PX = 260;
export const TWIN_WIDTH_MAX_PX = 420;
export const TWIN_WIDTH_STEP_PX = 16;

export const TWIN_BRIEFING_SECTIONS = ['telemetry', 'controls', 'season'] as const;
export type TwinBriefingSection = (typeof TWIN_BRIEFING_SECTIONS)[number];

export const TWIN_ATELIER_SECTIONS = ['entities', 'layers'] as const;
export type TwinAtelierSection = (typeof TWIN_ATELIER_SECTIONS)[number];

export const TWIN_WORKSPACE_VIEWS = ['twin', 'life', 'timeline', 'sources'] as const;
export type TwinWorkspaceView = (typeof TWIN_WORKSPACE_VIEWS)[number];

export type TwinWing = 'briefing' | 'atelier';

export interface TwinLayoutState {
	version: 5;
	briefingCollapsed: boolean;
	atelierCollapsed: boolean;
	swapped: boolean;
	briefingWidthPx: number;
	atelierWidthPx: number;
	briefingHudVisible: boolean;
	briefingSectionOrder: TwinBriefingSection[];
	atelierSectionOrder: TwinAtelierSection[];
	collapsedSections: string[];
}

export const TWIN_LAYOUT_DEFAULTS: Readonly<TwinLayoutState> = Object.freeze({
	version: TWIN_LAYOUT_VERSION,
	briefingCollapsed: false,
	atelierCollapsed: false,
	swapped: false,
	briefingWidthPx: 316,
	atelierWidthPx: 304,
	briefingHudVisible: true,
	briefingSectionOrder: Object.freeze([...TWIN_BRIEFING_SECTIONS]) as unknown as TwinBriefingSection[],
	atelierSectionOrder: Object.freeze([...TWIN_ATELIER_SECTIONS]) as unknown as TwinAtelierSection[],
	collapsedSections: Object.freeze([]) as unknown as string[]
});

export class TwinLayoutParseError extends Error {
	constructor(message: string) {
		super(message);
		this.name = 'TwinLayoutParseError';
	}
}

export class TwinLayoutStorageError extends Error {
	readonly operation: 'read' | 'write';
	constructor(operation: 'read' | 'write', cause: unknown) {
		super(
			`twin layout storage ${operation} failed: ${
				cause instanceof Error ? cause.message : String(cause)
			}`
		);
		this.name = 'TwinLayoutStorageError';
		this.operation = operation;
		this.cause = cause;
	}
}

export interface TwinLayoutStorage {
	getItem(key: string): string | null;
	setItem(key: string, value: string): void;
}

export interface TwinLayoutLoadResult {
	state: TwinLayoutState;
	source: 'default' | 'stored' | 'recovered';
	error?: string;
}

/** Fresh mutable defaults (never share frozen arrays with `$state`). */
export function createDefaultTwinLayout(): TwinLayoutState {
	return {
		version: TWIN_LAYOUT_VERSION,
		briefingCollapsed: false,
		atelierCollapsed: false,
		swapped: false,
		briefingWidthPx: 316,
		atelierWidthPx: 304,
		briefingHudVisible: true,
		briefingSectionOrder: [...TWIN_BRIEFING_SECTIONS],
		atelierSectionOrder: [...TWIN_ATELIER_SECTIONS],
		collapsedSections: []
	};
}

/** Clamp any width value into [260, 420] px with integer rounding. */
export function clampTwinWidth(value: unknown, fallback: number = 304): number {
	const numeric = typeof value === 'number' ? value : Number(value);
	if (!Number.isFinite(numeric)) {
		const safeFallback = Number.isFinite(fallback) ? fallback : 304;
		return Math.max(TWIN_WIDTH_MIN_PX, Math.min(TWIN_WIDTH_MAX_PX, Math.round(safeFallback)));
	}
	return Math.max(TWIN_WIDTH_MIN_PX, Math.min(TWIN_WIDTH_MAX_PX, Math.round(numeric)));
}

function isRecord(value: unknown): value is Record<string, unknown> {
	return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function requireBoolean(value: unknown, field: string): boolean {
	if (typeof value !== 'boolean') {
		throw new TwinLayoutParseError(`${field} must be boolean`);
	}
	return value;
}

function requireWidth(value: unknown, field: string): number {
	if (typeof value !== 'number' || !Number.isFinite(value)) {
		throw new TwinLayoutParseError(`${field} must be a finite number`);
	}
	return clampTwinWidth(value);
}

function parsePermutation<T extends string>(
	value: unknown,
	allowed: readonly T[],
	field: string
): T[] {
	if (!Array.isArray(value)) throw new TwinLayoutParseError(`${field} must be an array`);
	if (value.length !== allowed.length) {
		throw new TwinLayoutParseError(`${field} must contain exactly ${allowed.length} entries`);
	}
	const seen = new Set<string>();
	const parsed: T[] = [];
	for (const entry of value) {
		if (typeof entry !== 'string' || !(allowed as readonly string[]).includes(entry)) {
			throw new TwinLayoutParseError(`${field} contains unknown section`);
		}
		if (seen.has(entry)) throw new TwinLayoutParseError(`${field} contains duplicate section`);
		seen.add(entry);
		parsed.push(entry as T);
	}
	return parsed;
}

function isValidCollapsedKey(value: string): boolean {
	if (value.startsWith('b:')) {
		return (TWIN_BRIEFING_SECTIONS as readonly string[]).includes(value.slice(2));
	}
	if (value.startsWith('a:')) {
		return (TWIN_ATELIER_SECTIONS as readonly string[]).includes(value.slice(2));
	}
	return false;
}

function parseCollapsedSections(value: unknown): string[] {
	if (!Array.isArray(value)) {
		throw new TwinLayoutParseError('collapsedSections must be an array');
	}
	const out: string[] = [];
	const seen = new Set<string>();
	for (const entry of value) {
		if (typeof entry !== 'string' || !isValidCollapsedKey(entry)) {
			throw new TwinLayoutParseError('collapsedSections contains unknown section key');
		}
		if (seen.has(entry)) {
			throw new TwinLayoutParseError('collapsedSections contains duplicate key');
		}
		seen.add(entry);
		out.push(entry);
	}
	const maxKeys = TWIN_BRIEFING_SECTIONS.length + TWIN_ATELIER_SECTIONS.length;
	if (out.length > maxKeys) {
		throw new TwinLayoutParseError('collapsedSections exceeds section bound');
	}
	return out;
}

/** Strictly parse a persisted layout value into a fresh `TwinLayoutState`. */
export function parseTwinLayoutValue(value: unknown): TwinLayoutState {
	if (!isRecord(value)) throw new TwinLayoutParseError('layout must be an object');
	if (value.version !== TWIN_LAYOUT_VERSION) {
		throw new TwinLayoutParseError(`layout version must be ${TWIN_LAYOUT_VERSION}`);
	}
	return {
		version: TWIN_LAYOUT_VERSION,
		briefingCollapsed: requireBoolean(value.briefingCollapsed, 'briefingCollapsed'),
		atelierCollapsed: requireBoolean(value.atelierCollapsed, 'atelierCollapsed'),
		swapped: requireBoolean(value.swapped, 'swapped'),
		briefingWidthPx: requireWidth(value.briefingWidthPx, 'briefingWidthPx'),
		atelierWidthPx: requireWidth(value.atelierWidthPx, 'atelierWidthPx'),
		briefingHudVisible: requireBoolean(value.briefingHudVisible, 'briefingHudVisible'),
		briefingSectionOrder: parsePermutation(
			value.briefingSectionOrder,
			TWIN_BRIEFING_SECTIONS,
			'briefingSectionOrder'
		),
		atelierSectionOrder: parsePermutation(
			value.atelierSectionOrder,
			TWIN_ATELIER_SECTIONS,
			'atelierSectionOrder'
		),
		collapsedSections: parseCollapsedSections(value.collapsedSections)
	};
}

/** Parse a raw JSON string; empty storage means fresh defaults. */
export function parseTwinLayout(raw: string | null | undefined): TwinLayoutState {
	if (raw == null || raw.trim() === '') return createDefaultTwinLayout();
	let value: unknown;
	try {
		value = JSON.parse(raw);
	} catch (error) {
		throw new TwinLayoutParseError(
			`layout JSON invalid: ${error instanceof Error ? error.message : String(error)}`
		);
	}
	return parseTwinLayoutValue(value);
}

export function serializeTwinLayout(state: TwinLayoutState): string {
	const clean: TwinLayoutState = {
		version: TWIN_LAYOUT_VERSION,
		briefingCollapsed: Boolean(state.briefingCollapsed),
		atelierCollapsed: Boolean(state.atelierCollapsed),
		swapped: Boolean(state.swapped),
		briefingWidthPx: clampTwinWidth(state.briefingWidthPx, 316),
		atelierWidthPx: clampTwinWidth(state.atelierWidthPx, 304),
		briefingHudVisible: Boolean(state.briefingHudVisible),
		briefingSectionOrder: parsePermutation(
			state.briefingSectionOrder,
			TWIN_BRIEFING_SECTIONS,
			'briefingSectionOrder'
		),
		atelierSectionOrder: parsePermutation(
			state.atelierSectionOrder,
			TWIN_ATELIER_SECTIONS,
			'atelierSectionOrder'
		),
		collapsedSections: parseCollapsedSections(state.collapsedSections)
	};
	return JSON.stringify(clean);
}

/**
 * Load from an injected storage. Malformed payloads or storage failures are
 * never swallowed: they return fresh defaults with `source: 'recovered'` and
 * the concrete error message for the shell to surface.
 */
export function loadTwinLayout(storage?: TwinLayoutStorage | null): TwinLayoutLoadResult {
	if (!storage) return { state: createDefaultTwinLayout(), source: 'default' };
	let raw: string | null;
	try {
		raw = storage.getItem(TWIN_LAYOUT_STORAGE_KEY);
	} catch (error) {
		return {
			state: createDefaultTwinLayout(),
			source: 'recovered',
			error: error instanceof Error ? error.message : String(error)
		};
	}
	if (raw == null || raw.trim() === '') {
		return { state: createDefaultTwinLayout(), source: 'default' };
	}
	try {
		return { state: parseTwinLayout(raw), source: 'stored' };
	} catch (error) {
		return {
			state: createDefaultTwinLayout(),
			source: 'recovered',
			error: error instanceof Error ? error.message : String(error)
		};
	}
}

/** Persist one layout; storage failure throws a typed error (never silent). */
export function saveTwinLayout(
	storage: TwinLayoutStorage | null | undefined,
	state: TwinLayoutState
): void {
	if (!storage) return;
	const payload = serializeTwinLayout(state);
	try {
		storage.setItem(TWIN_LAYOUT_STORAGE_KEY, payload);
	} catch (error) {
		throw new TwinLayoutStorageError('write', error);
	}
}

export function setWingCollapsed(
	state: TwinLayoutState,
	wing: TwinWing,
	collapsed: boolean
): TwinLayoutState {
	return wing === 'briefing'
		? { ...state, briefingCollapsed: collapsed }
		: { ...state, atelierCollapsed: collapsed };
}

export function toggleWingCollapsed(state: TwinLayoutState, wing: TwinWing): TwinLayoutState {
	return wing === 'briefing'
		? { ...state, briefingCollapsed: !state.briefingCollapsed }
		: { ...state, atelierCollapsed: !state.atelierCollapsed };
}

export function setWingWidth(
	state: TwinLayoutState,
	wing: TwinWing,
	widthPx: number
): TwinLayoutState {
	return wing === 'briefing'
		? {
				...state,
				briefingWidthPx: clampTwinWidth(widthPx, state.briefingWidthPx)
			}
		: {
				...state,
				atelierWidthPx: clampTwinWidth(widthPx, state.atelierWidthPx)
			};
}

export function stepWingWidth(
	state: TwinLayoutState,
	wing: TwinWing,
	deltaPx: number
): TwinLayoutState {
	if (!Number.isFinite(deltaPx)) return state;
	const current = wing === 'briefing' ? state.briefingWidthPx : state.atelierWidthPx;
	return setWingWidth(state, wing, current + deltaPx);
}

export function swapTwinPanels(state: TwinLayoutState): TwinLayoutState {
	return { ...state, swapped: !state.swapped };
}

export function resetTwinLayout(): TwinLayoutState {
	return createDefaultTwinLayout();
}

export function toggleBriefingHudVisible(state: TwinLayoutState): TwinLayoutState {
	return { ...state, briefingHudVisible: !state.briefingHudVisible };
}

export function setBriefingHudVisible(state: TwinLayoutState, visible: boolean): TwinLayoutState {
	return { ...state, briefingHudVisible: visible };
}

export function toggleSectionCollapsed(state: TwinLayoutState, key: string): TwinLayoutState {
	if (!isValidCollapsedKey(key)) return state;
	const collapsed = state.collapsedSections.includes(key)
		? state.collapsedSections.filter((entry) => entry !== key)
		: [...state.collapsedSections, key];
	return { ...state, collapsedSections: collapsed };
}

export function moveTwinSection(
	state: TwinLayoutState,
	wing: TwinWing,
	index: number,
	direction: -1 | 1
): TwinLayoutState {
	if (!Number.isInteger(index)) return state;
	if (wing === 'briefing') {
		const next = [...state.briefingSectionOrder];
		const target = index + direction;
		if (index < 0 || index >= next.length || target < 0 || target >= next.length) return state;
		[next[index], next[target]] = [next[target], next[index]];
		return { ...state, briefingSectionOrder: next };
	}
	const next = [...state.atelierSectionOrder];
	const target = index + direction;
	if (index < 0 || index >= next.length || target < 0 || target >= next.length) return state;
	[next[index], next[target]] = [next[target], next[index]];
	return { ...state, atelierSectionOrder: next };
}

/** Resolve which wing kind is rendered on the left/right edge. */
export function resolveTwinSides(state: TwinLayoutState): { left: TwinWing; right: TwinWing } {
	return state.swapped
		? { left: 'atelier', right: 'briefing' }
		: { left: 'briefing', right: 'atelier' };
}

export function resolveTwinColumnWidths(state: TwinLayoutState): {
	leftWidthPx: number;
	rightWidthPx: number;
} {
	const sides = resolveTwinSides(state);
	const widthFor = (wing: TwinWing): number =>
		wing === 'briefing' ? state.briefingWidthPx : state.atelierWidthPx;
	return { leftWidthPx: widthFor(sides.left), rightWidthPx: widthFor(sides.right) };
}

/** Fail-closed parse of `?gorunum=` (unknown values resolve to `twin`). */
export function parseTwinWorkspaceView(value: unknown): TwinWorkspaceView {
	if (typeof value === 'string') {
		const normalized = value.trim().toLowerCase();
		for (const view of TWIN_WORKSPACE_VIEWS) {
			if (view === normalized) return view;
		}
	}
	return 'twin';
}

export function readTwinWorkspaceViewFromSearch(search: string): TwinWorkspaceView {
	const params = new URLSearchParams(search.startsWith('?') ? search.slice(1) : search);
	return parseTwinWorkspaceView(params.get('gorunum'));
}

/** Build a relative URL preserving every existing query param (e.g. `mevsim`). */
export function buildTwinWorkspaceUrl(currentHref: string, view: TwinWorkspaceView): string {
	const url = new URL(currentHref, 'https://hydroindex.local');
	url.searchParams.set('gorunum', parseTwinWorkspaceView(view));
	return `${url.pathname}${url.search}${url.hash}`;
}
