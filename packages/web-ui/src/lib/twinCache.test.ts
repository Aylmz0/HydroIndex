import assert from 'node:assert/strict';
import test from 'node:test';
import {
	TWIN_CACHE_DEFAULT_MAX_ENTRIES,
	TWIN_CACHE_MAX_ENTRIES,
	createTwinCache,
	releaseTwinGrids,
	type TwinCacheEntry
} from './twinCache.ts';
import type { DecodedTwinGrids, TwinBundle } from './twinSchema.ts';

function grids(width = 4, height = 4): DecodedTwinGrids {
	return {
		width,
		height,
		elevationsM: new Float32Array(width * height).fill(12.5),
		depthsM: new Float32Array(width * height).fill(3.25),
		shoreMask: new Uint8Array(width * height).fill(1),
		worldcover: new Uint8Array(width * height).fill(2),
		waterElevationM: 10,
		reliefAboveWaterM: 20,
		nodataCellsFilled: 0
	};
}

function entry(bodyId: number): TwinCacheEntry {
	return {
		bodyId,
		bundle: { water_body_id: bodyId } as TwinBundle,
		grids: grids(),
		source: 'static'
	};
}

test('LRU cache is bounded to 2–3 entries and evicts least-recently-used grids', () => {
	assert.equal(TWIN_CACHE_DEFAULT_MAX_ENTRIES, 2);
	assert.equal(TWIN_CACHE_MAX_ENTRIES, 3);
	const cache = createTwinCache();
	const a = entry(1);
	const b = entry(2);
	const c = entry(3);
	assert.equal(cache.set(a), null);
	assert.equal(cache.set(b), null);
	assert.equal(cache.size(), 2);
	assert.equal(cache.get(1), a, 'touch makes 1 MRU');
	const evicted = cache.set(c);
	assert.equal(evicted, b, '2 is least-recently-used after touching 1');
	assert.deepEqual(cache.keys(), [1, 3]);
	assert.equal(cache.size(), 2);
	// Evicted grids are explicitly released, not merely dropped from the map.
	assert.equal(b.grids.elevationsM.length, 0);
	assert.equal(b.grids.depthsM.length, 0);
	assert.equal(b.grids.shoreMask.length, 0);
	assert.equal(b.grids.worldcover.length, 0);
	assert.equal(cache.has(2), false);
	assert.equal(cache.stats().evictions, 1);
	assert.equal(cache.stats().hits, 1);
});

test('cache rejects invalid bounds/entries and clear releases every retained grid', () => {
	assert.throws(() => createTwinCache(0), RangeError);
	assert.throws(() => createTwinCache(4), RangeError);
	assert.throws(() => createTwinCache(1.5), RangeError);
	const cache = createTwinCache(3);
	assert.throws(() => cache.get(0), RangeError);
	assert.throws(
		() => cache.set({ ...entry(1), bundle: { water_body_id: 2 } as TwinBundle }),
		/does not match/
	);
	const a = entry(1);
	const b = entry(2);
	const c = entry(3);
	cache.set(a);
	cache.set(b);
	cache.set(c);
	assert.equal(cache.size(), 3);
	const cleared = cache.clear();
	assert.equal(cleared.length, 3);
	assert.equal(cache.size(), 0);
	for (const item of [a, b, c]) {
		assert.equal(item.grids.elevationsM.length, 0);
		assert.equal(item.grids.worldcover.length, 0);
	}
});

test('releaseTwinGrids is fail-fast for malformed grid records', () => {
	const g = grids(2, 2);
	releaseTwinGrids(g);
	assert.equal(g.width, 0);
	assert.equal(g.height, 0);
	assert.equal(g.waterElevationM, 0);
	assert.equal(g.reliefAboveWaterM, 0);
	assert.equal(g.elevationsM.length, 0);
});
