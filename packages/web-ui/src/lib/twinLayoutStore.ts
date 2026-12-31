/**
 * Pure persistence and workspace-layout state for the Twins workspace
 * (issue #6, E4 rework 2).
 *
 * The store owns one strict, versioned schema (`hydroindex.twin.layout.v5`):
 *  - every persisted JSON payload is parsed and validated at the storage
 *    boundary (fail-closed to defaults with an explicit recovery result),
 *  - panel visibility (Gizle / edge-arrow reopen), HUD visibility and swap
 *    state are bounded booleans,
 *  - whole-panel drag offsets are persisted per panel and bounded both in the
 *    store and against the live viewport,
 *  - all mutators are pure and return a fresh state for Svelte 5 `$state`.
 *
 * No DOM or Svelte imports: Node's native TypeScript test runner can lock the
 * logic directly. The browser shell only injects `localStorage`.
 */

export const TWIN_LAYOUT_STORAGE_KEY = 'hydroindex.twin.layout.v5';
export const TWIN_LAYOUT_VERSION = 5;
export const TWIN_PANEL_OFFSET_LIMIT_PX = 4096;
export const TWIN_PANEL_VIEWPORT_MARGIN_PX = 8;

export const TWIN_WORKSPACE_VIEWS = ['twin', 'life', 'timeline', 'sources'] as const;
export type TwinWorkspaceView = (typeof TWIN_WORKSPACE_VIEWS)[number];

export type TwinWing = 'briefing' | 'atelier';

export interface TwinPanelOffset {
	x: number;
	y: number;
}

export type TwinPanelOffsets = Record<TwinWing, TwinPanelOffset>;

export interface TwinLayoutState {
	version: 5;
	briefingCollapsed: boolean;
	atelierCollapsed: boolean;
	swapped: boolean;
	briefingHudVisible: boolean;
	panelOffsets: TwinPanelOffsets;
}

export const TWIN_LAYOUT_DEFAULTS: Readonly<TwinLayoutState> = Object.freeze({
	version: TWIN_LAYOUT_VERSION,
	briefingCollapsed: false,
	atelierCollapsed: false,
	swapped: false,
	briefingHudVisible: true,
	panelOffsets: Object.freeze({
		briefing: Object.freeze({ x: 0, y: 0 }),
		atelier: Object.freeze({ x: 0, y: 0 })
	}) as unknown as TwinPanelOffsets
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

/** Fresh mutable defaults (never share frozen objects with `$state`). */
export function createDefaultTwinLayout(): TwinLayoutState {
	return {
		version: TWIN_LAYOUT_VERSION,
		briefingCollapsed: false,
		atelierCollapsed: false,
		swapped: false,
		briefingHudVisible: true,
		panelOffsets: {
			briefing: { x: 0, y: 0 },
			atelier: { x: 0, y: 0 }
		}
	};
}

function clampNumber(value: number, min: number, max: number): number {
	if (max < min) return min;
	return Math.max(min, Math.min(max, value));
}

/** Clamp one panel offset to the safe persisted bound and integer pixels. */
export function clampPanelOffsetValue(offset: TwinPanelOffset): TwinPanelOffset {
	const x = Number.isFinite(offset.x) ? Math.round(offset.x) : 0;
	const y = Number.isFinite(offset.y) ? Math.round(offset.y) : 0;
	return {
		x: clampNumber(x, -TWIN_PANEL_OFFSET_LIMIT_PX, TWIN_PANEL_OFFSET_LIMIT_PX),
		y: clampNumber(y, -TWIN_PANEL_OFFSET_LIMIT_PX, TWIN_PANEL_OFFSET_LIMIT_PX)
	};
}

export interface PanelBaseRect {
	left: number;
	top: number;
	width: number;
	height: number;
}

export interface ViewportSize {
	width: number;
	height: number;
}

/**
 * Clamp a whole-panel drag offset so the translated panel stays inside the
 * viewport (with a small margin). `base` is the panel rect before translation.
 */
export function clampPanelOffsetForViewport(
	offset: TwinPanelOffset,
	base: PanelBaseRect,
	viewport: ViewportSize,
	margin: number = TWIN_PANEL_VIEWPORT_MARGIN_PX
): TwinPanelOffset {
	const safeMargin = Number.isFinite(margin) ? Math.max(0, margin) : TWIN_PANEL_VIEWPORT_MARGIN_PX;
	const width = Math.max(0, base.width);
	const height = Math.max(0, base.height);
	const viewportWidth = Math.max(0, viewport.width);
	const viewportHeight = Math.max(0, viewport.height);
	const minX = safeMargin - base.left;
	const maxX = viewportWidth - safeMargin - base.left - width;
	const minY = safeMargin - base.top;
	const maxY = viewportHeight - safeMargin - base.top - height;
	const x = maxX < minX ? minX : clampNumber(offset.x, minX, maxX);
	const y = maxY < minY ? minY : clampNumber(offset.y, minY, maxY);
	return clampPanelOffsetValue({ x, y });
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

function requireOffset(value: unknown, field: string): TwinPanelOffset {
	if (!isRecord(value)) throw new TwinLayoutParseError(`${field} must be an object`);
	if (typeof value.x !== 'number' || !Number.isFinite(value.x)) {
		throw new TwinLayoutParseError(`${field}.x must be a finite number`);
	}
	if (typeof value.y !== 'number' || !Number.isFinite(value.y)) {
		throw new TwinLayoutParseError(`${field}.y must be a finite number`);
	}
	return clampPanelOffsetValue({ x: value.x, y: value.y });
}

function parsePanelOffsets(value: unknown): TwinPanelOffsets {
	if (!isRecord(value)) throw new TwinLayoutParseError('panelOffsets must be an object');
	return {
		briefing: requireOffset(value.briefing, 'panelOffsets.briefing'),
		atelier: requireOffset(value.atelier, 'panelOffsets.atelier')
	};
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
		briefingHudVisible: requireBoolean(value.briefingHudVisible, 'briefingHudVisible'),
		panelOffsets: parsePanelOffsets(value.panelOffsets)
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
		briefingHudVisible: Boolean(state.briefingHudVisible),
		panelOffsets: {
			briefing: clampPanelOffsetValue(state.panelOffsets.briefing),
			atelier: clampPanelOffsetValue(state.panelOffsets.atelier)
		}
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

export function setPanelOffset(
	state: TwinLayoutState,
	wing: TwinWing,
	offset: TwinPanelOffset
): TwinLayoutState {
	const next = clampPanelOffsetValue(offset);
	return {
		...state,
		panelOffsets: {
			...state.panelOffsets,
			[wing]: next
		}
	};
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

/** Resolve which wing kind is rendered on the left/right edge. */
export function resolveTwinSides(state: TwinLayoutState): { left: TwinWing; right: TwinWing } {
	return state.swapped
		? { left: 'atelier', right: 'briefing' }
		: { left: 'briefing', right: 'atelier' };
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
