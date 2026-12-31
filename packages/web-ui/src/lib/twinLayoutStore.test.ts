import assert from 'node:assert/strict';
import test from 'node:test';
import {
	TWIN_LAYOUT_STORAGE_KEY,
	TWIN_PANEL_OFFSET_LIMIT_PX,
	TWIN_PANEL_VIEWPORT_MARGIN_PX,
	buildTwinWorkspaceUrl,
	clampPanelOffsetForViewport,
	clampPanelOffsetValue,
	createDefaultTwinLayout,
	loadTwinLayout,
	parseTwinLayout,
	parseTwinLayoutValue,
	parseTwinWorkspaceView,
	readTwinWorkspaceViewFromSearch,
	resetTwinLayout,
	resolveTwinSides,
	saveTwinLayout,
	serializeTwinLayout,
	setBriefingHudVisible,
	setPanelOffset,
	setWingCollapsed,
	swapTwinPanels,
	toggleBriefingHudVisible,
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

test('defaults match restored live panels + drag semantics', () => {
	const state = createDefaultTwinLayout();
	assert.equal(state.version, 5);
	assert.equal(state.briefingCollapsed, false);
	assert.equal(state.atelierCollapsed, false);
	assert.equal(state.swapped, false);
	assert.equal(state.briefingHudVisible, true);
	assert.deepEqual(state.panelOffsets, {
		briefing: { x: 0, y: 0 },
		atelier: { x: 0, y: 0 }
	});
});

test('panel offset persists integer pixels and clamps to the hard bound', () => {
	assert.deepEqual(clampPanelOffsetValue({ x: 10.4, y: -12.6 }), { x: 10, y: -13 });
	assert.deepEqual(clampPanelOffsetValue({ x: 99999, y: -99999 }), {
		x: TWIN_PANEL_OFFSET_LIMIT_PX,
		y: -TWIN_PANEL_OFFSET_LIMIT_PX
	});
	assert.deepEqual(clampPanelOffsetValue({ x: Number.NaN, y: Number.POSITIVE_INFINITY }), {
		x: 0,
		y: 0
	});
});

test('viewport clamp keeps a dragged panel fully inside the viewport margin', () => {
	const viewport = { width: 1440, height: 900 };
	const base = { left: 24, top: 148, width: 396, height: 600 };
	// Right/bottom overflow is pulled back to the viewport edge.
	const max = clampPanelOffsetForViewport({ x: 5000, y: 5000 }, base, viewport);
	assert.equal(max.x, 1440 - TWIN_PANEL_VIEWPORT_MARGIN_PX - 24 - 396);
	assert.equal(max.y, 900 - TWIN_PANEL_VIEWPORT_MARGIN_PX - 148 - 600);
	// Left/top overflow is pulled back to the margin.
	const min = clampPanelOffsetForViewport({ x: -5000, y: -5000 }, base, viewport);
	assert.equal(min.x, TWIN_PANEL_VIEWPORT_MARGIN_PX - 24);
	assert.equal(min.y, TWIN_PANEL_VIEWPORT_MARGIN_PX - 148);
	// In-bounds offsets survive untouched.
	assert.deepEqual(clampPanelOffsetForViewport({ x: 40, y: 30 }, base, viewport), {
		x: 40,
		y: 30
	});
});

test('viewport clamp pins an oversized panel to the top/left margin', () => {
	const clamped = clampPanelOffsetForViewport(
		{ x: 0, y: 0 },
		{ left: 24, top: 148, width: 1600, height: 1200 },
		{ width: 1440, height: 900 }
	);
	assert.equal(clamped.x, TWIN_PANEL_VIEWPORT_MARGIN_PX - 24);
	assert.equal(clamped.y, TWIN_PANEL_VIEWPORT_MARGIN_PX - 148);
});

test('parse validates schema and clamps persisted offsets', () => {
	const raw = JSON.stringify({
		...createDefaultTwinLayout(),
		swapped: true,
		panelOffsets: {
			briefing: { x: 99999, y: -12.4 },
			atelier: { x: 10, y: 20 }
		}
	});
	const parsed = parseTwinLayout(raw);
	assert.equal(parsed.swapped, true);
	assert.deepEqual(parsed.panelOffsets, {
		briefing: { x: TWIN_PANEL_OFFSET_LIMIT_PX, y: -12 },
		atelier: { x: 10, y: 20 }
	});
});

test('parse rejects malformed JSON, wrong version, invalid booleans and offsets', () => {
	assert.throws(() => parseTwinLayout('{'), TwinLayoutParseError);
	assert.throws(
		() => parseTwinLayoutValue({ ...createDefaultTwinLayout(), version: 4 }),
		TwinLayoutParseError
	);
	assert.throws(
		() => parseTwinLayoutValue({ ...createDefaultTwinLayout(), briefingHudVisible: 'yes' }),
		TwinLayoutParseError
	);
	assert.throws(
		() => parseTwinLayoutValue({ ...createDefaultTwinLayout(), panelOffsets: undefined }),
		TwinLayoutParseError
	);
	assert.throws(
		() =>
			parseTwinLayoutValue({
				...createDefaultTwinLayout(),
				panelOffsets: {
					briefing: { x: 'left', y: 0 },
					atelier: { x: 0, y: 0 }
				}
			}),
		TwinLayoutParseError
	);
	assert.throws(
		() =>
			parseTwinLayoutValue({
				...createDefaultTwinLayout(),
				panelOffsets: {
					briefing: { x: 0, y: Number.NaN },
					atelier: { x: 0, y: 0 }
				}
			}),
		TwinLayoutParseError
	);
});

test('storage load recovers explicitly from malformed payloads and failures', () => {
	const storage = fakeStorage({ [TWIN_LAYOUT_STORAGE_KEY]: '{bad' });
	const recovered = loadTwinLayout(storage);
	assert.equal(recovered.source, 'recovered');
	assert.deepEqual(recovered.state.panelOffsets.briefing, { x: 0, y: 0 });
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
	const state = setPanelOffset(createDefaultTwinLayout(), 'atelier', { x: 33, y: -14 });
	saveTwinLayout(storage, state);
	assert.equal(storage.writes.length, 1);
	assert.equal(storage.writes[0][0], 'hydroindex.twin.layout.v5');
	const loaded = loadTwinLayout(storage);
	assert.equal(loaded.source, 'stored');
	assert.deepEqual(loaded.state.panelOffsets.atelier, { x: 33, y: -14 });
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

test('collapse, HUD, swap, offsets and reset mutators are pure and bounded', () => {
	const base = createDefaultTwinLayout();
	const collapsedLeft = toggleWingCollapsed(base, 'briefing');
	assert.equal(collapsedLeft.briefingCollapsed, true);
	assert.equal(base.briefingCollapsed, false);
	assert.equal(toggleWingCollapsed(collapsedLeft, 'briefing').briefingCollapsed, false);
	assert.equal(setWingCollapsed(base, 'atelier', true).atelierCollapsed, true);

	const swapped = swapTwinPanels(base);
	assert.equal(swapped.swapped, true);
	assert.deepEqual(resolveTwinSides(swapped), { left: 'atelier', right: 'briefing' });

	const hiddenHud = toggleBriefingHudVisible(base);
	assert.equal(hiddenHud.briefingHudVisible, false);
	assert.equal(setBriefingHudVisible(base, false).briefingHudVisible, false);

	const moved = setPanelOffset(base, 'briefing', { x: 44, y: 22 });
	assert.deepEqual(moved.panelOffsets.briefing, { x: 44, y: 22 });
	assert.deepEqual(base.panelOffsets.briefing, { x: 0, y: 0 });
	assert.deepEqual(resetTwinLayout(), createDefaultTwinLayout());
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
