import assert from 'node:assert/strict';
import test from 'node:test';
import {
	TWIN_LAYOUT_STORAGE_KEY,
	TWIN_WIDTH_MAX_PX,
	TWIN_WIDTH_MIN_PX,
	TWIN_WIDTH_STEP_PX,
	buildTwinWorkspaceUrl,
	clampTwinWidth,
	createDefaultTwinLayout,
	loadTwinLayout,
	moveTwinSection,
	parseTwinLayout,
	parseTwinLayoutValue,
	parseTwinWorkspaceView,
	readTwinWorkspaceViewFromSearch,
	resetTwinLayout,
	resolveTwinColumnWidths,
	resolveTwinSides,
	saveTwinLayout,
	serializeTwinLayout,
	setWingCollapsed,
	setWingWidth,
	stepWingWidth,
	swapTwinPanels,
	toggleBriefingHudVisible,
	toggleSectionCollapsed,
	toggleWingCollapsed,
	TwinLayoutParseError,
	TwinLayoutStorageError,
	type TwinLayoutState,
	type TwinLayoutStorage
} from './twinLayoutStore.ts';

function fakeStorage(initial: Record<string, string> = {}): TwinLayoutStorage & {
	data: Map<string, string>;
	writes: Array<[string, string]>;
} {
	const data = new Map<string, string>(Object.entries(initial));
	const writes: Array<[string, string]> = [];
	return {
		data,
		writes,
		getItem(key) {
			return data.has(key) ? (data.get(key) ?? null) : null;
		},
		setItem(key, value) {
			data.set(key, value);
			writes.push([key, value]);
		}
	};
}

test('defaults match Studio v5 contract', () => {
	const state = createDefaultTwinLayout();
	assert.equal(state.version, 5);
	assert.equal(state.briefingCollapsed, false);
	assert.equal(state.atelierCollapsed, false);
	assert.equal(state.swapped, false);
	assert.equal(state.briefingWidthPx, 316);
	assert.equal(state.atelierWidthPx, 304);
	assert.equal(state.briefingHudVisible, true);
	assert.deepEqual(state.briefingSectionOrder, ['telemetry', 'controls', 'season']);
	assert.deepEqual(state.atelierSectionOrder, ['entities', 'layers']);
	assert.deepEqual(state.collapsedSections, []);
});

test('width clamp is bounded [260, 420] and rounds integers', () => {
	assert.equal(clampTwinWidth(1), TWIN_WIDTH_MIN_PX);
	assert.equal(clampTwinWidth(999), TWIN_WIDTH_MAX_PX);
	assert.equal(clampTwinWidth(316.6), 317);
	assert.equal(clampTwinWidth(Number.NaN, 304), 304);
	assert.equal(clampTwinWidth(Number.POSITIVE_INFINITY, 316), 316);
	assert.equal(TWIN_WIDTH_MIN_PX, 260);
	assert.equal(TWIN_WIDTH_MAX_PX, 420);
});

test('parse validates schema and clamps persisted widths', () => {
	const raw = JSON.stringify({
		...createDefaultTwinLayout(),
		briefingWidthPx: 999,
		atelierWidthPx: 10,
		swapped: true,
		collapsedSections: ['b:controls']
	});
	const parsed = parseTwinLayout(raw);
	assert.equal(parsed.briefingWidthPx, 420);
	assert.equal(parsed.atelierWidthPx, 260);
	assert.equal(parsed.swapped, true);
	assert.deepEqual(parsed.collapsedSections, ['b:controls']);
});

test('parse rejects malformed JSON, wrong version, unknown sections and duplicates', () => {
	assert.throws(() => parseTwinLayout('{'), TwinLayoutParseError);
	assert.throws(
		() => parseTwinLayoutValue({ ...createDefaultTwinLayout(), version: 4 }),
		TwinLayoutParseError
	);
	assert.throws(
		() =>
			parseTwinLayoutValue({
				...createDefaultTwinLayout(),
				briefingSectionOrder: ['telemetry', 'telemetry', 'season']
			}),
		TwinLayoutParseError
	);
	assert.throws(
		() =>
			parseTwinLayoutValue({
				...createDefaultTwinLayout(),
				atelierSectionOrder: ['entities']
			}),
		TwinLayoutParseError
	);
	assert.throws(
		() =>
			parseTwinLayoutValue({
				...createDefaultTwinLayout(),
				collapsedSections: ['z:bad']
			}),
		TwinLayoutParseError
	);
	assert.throws(
		() =>
			parseTwinLayoutValue({
				...createDefaultTwinLayout(),
				collapsedSections: ['a:layers', 'a:layers']
			}),
		TwinLayoutParseError
	);
	assert.throws(
		() => parseTwinLayoutValue({ ...createDefaultTwinLayout(), briefingHudVisible: 'yes' }),
		TwinLayoutParseError
	);
});

test('storage load recovers explicitly from malformed payloads and failures', () => {
	const storage = fakeStorage({ [TWIN_LAYOUT_STORAGE_KEY]: '{bad' });
	const recovered = loadTwinLayout(storage);
	assert.equal(recovered.source, 'recovered');
	assert.equal(recovered.state.briefingWidthPx, 316);
	assert.ok(recovered.error && recovered.error.length > 0);

	const brokenRead: TwinLayoutStorage = {
		getItem() {
			throw new Error('denied');
		},
		setItem() {}
	};
	const failed = loadTwinLayout(brokenRead);
	assert.equal(failed.source, 'recovered');
	assert.match(failed.error ?? '', /denied/);

	const fresh = loadTwinLayout(fakeStorage());
	assert.equal(fresh.source, 'default');
});

test('storage save serializes strict state under the v5 key and throws on write failure', () => {
	const storage = fakeStorage();
	const state = { ...createDefaultTwinLayout(), atelierWidthPx: 333 };
	saveTwinLayout(storage, state);
	assert.equal(storage.writes.length, 1);
	assert.equal(storage.writes[0][0], 'hydroindex.twin.layout.v5');
	const loaded = loadTwinLayout(storage);
	assert.equal(loaded.source, 'stored');
	assert.equal(loaded.state.atelierWidthPx, 333);
	assert.equal(serializeTwinLayout(loaded.state), storage.writes[0][1]);

	const failing: TwinLayoutStorage = {
		getItem() {
			return null;
		},
		setItem() {
			throw new Error('quota');
		}
	};
	assert.throws(() => saveTwinLayout(failing, state), TwinLayoutStorageError);
});

test('collapse, swap, HUD and reset mutators are pure and bounded', () => {
	const base = createDefaultTwinLayout();
	const collapsedLeft = toggleWingCollapsed(base, 'briefing');
	assert.equal(collapsedLeft.briefingCollapsed, true);
	assert.equal(base.briefingCollapsed, false);
	assert.equal(toggleWingCollapsed(collapsedLeft, 'briefing').briefingCollapsed, false);
	assert.equal(setWingCollapsed(base, 'atelier', true).atelierCollapsed, true);

	const swapped = swapTwinPanels(base);
	assert.equal(swapped.swapped, true);
	assert.deepEqual(resolveTwinSides(swapped), { left: 'atelier', right: 'briefing' });
	assert.deepEqual(resolveTwinColumnWidths(swapped), { leftWidthPx: 304, rightWidthPx: 316 });

	const hiddenHud = toggleBriefingHudVisible(base);
	assert.equal(hiddenHud.briefingHudVisible, false);
	assert.deepEqual(resetTwinLayout(), createDefaultTwinLayout());
});

test('resize steps use 16px increments and clamp both wings', () => {
	let state: TwinLayoutState = createDefaultTwinLayout();
	state = stepWingWidth(state, 'briefing', TWIN_WIDTH_STEP_PX);
	assert.equal(state.briefingWidthPx, 332);
	state = stepWingWidth(state, 'briefing', -999);
	assert.equal(state.briefingWidthPx, 260);
	state = setWingWidth(state, 'atelier', 1000);
	assert.equal(state.atelierWidthPx, 420);
	state = stepWingWidth(state, 'atelier', 16);
	assert.equal(state.atelierWidthPx, 420);
});

test('section order and collapsed sections are bounded permutations', () => {
	let state: TwinLayoutState = createDefaultTwinLayout();
	state = toggleSectionCollapsed(state, 'b:controls');
	assert.deepEqual(state.collapsedSections, ['b:controls']);
	state = toggleSectionCollapsed(state, 'b:controls');
	assert.deepEqual(state.collapsedSections, []);
	const untouched = toggleSectionCollapsed(state, 'b:nope');
	assert.deepEqual(untouched.collapsedSections, []);

	state = moveTwinSection(state, 'briefing', 0, 1);
	assert.deepEqual(state.briefingSectionOrder, ['controls', 'telemetry', 'season']);
	state = moveTwinSection(state, 'briefing', 0, -1);
	assert.deepEqual(state.briefingSectionOrder, ['controls', 'telemetry', 'season']);
	state = moveTwinSection(state, 'atelier', 0, 1);
	assert.deepEqual(state.atelierSectionOrder, ['layers', 'entities']);
	state = moveTwinSection(state, 'atelier', 1, 1);
	assert.deepEqual(state.atelierSectionOrder, ['layers', 'entities']);
});

test('workspace query parsing fails closed and preserves mevsim when writing', () => {
	assert.equal(parseTwinWorkspaceView('life'), 'life');
	assert.equal(parseTwinWorkspaceView('TIMELINE'), 'timeline');
	assert.equal(parseTwinWorkspaceView('sources'), 'sources');
	assert.equal(parseTwinWorkspaceView('bogus'), 'twin');
	assert.equal(parseTwinWorkspaceView(null), 'twin');
	assert.equal(readTwinWorkspaceViewFromSearch('?mevsim=kis&gorunum=life'), 'life');
	assert.equal(readTwinWorkspaceViewFromSearch('?gorunum=unknown'), 'twin');
	assert.equal(
		buildTwinWorkspaceUrl('/ikiz/1?mevsim=kis', 'sources'),
		'/ikiz/1?mevsim=kis&gorunum=sources'
	);
	assert.equal(
		buildTwinWorkspaceUrl('/ikiz/1?gorunum=life&mevsim=yaz', 'twin'),
		'/ikiz/1?gorunum=twin&mevsim=yaz'
	);
});
