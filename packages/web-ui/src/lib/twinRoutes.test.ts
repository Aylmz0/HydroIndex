/**
 * Node tests for the shared twin-default route helper (issue #113).
 * Run with Node's native TypeScript test runner:
 *   node --test src/lib/twinRoutes.test.ts
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import {
	countTwinsByArchetype,
	loadDefaultTwinCatalog,
	loadTwinIdSet,
	parseTwinArchetypeFilter,
	resetTwinManifestCache,
	waterBodyDefaultHref
} from './twinRoutes.ts';
import { parseTwinCatalog, type TwinCatalog } from './twinSchema.ts';

const manifestRaw = JSON.parse(
	readFileSync(new URL('../../static/twin/manifest.json', import.meta.url), 'utf8')
) as unknown;
const manifest: TwinCatalog = parseTwinCatalog(manifestRaw);

function jsonResponse(body: unknown, status = 200): Response {
	return new Response(JSON.stringify(body), {
		status,
		headers: { 'content-type': 'application/json' }
	});
}

test('waterBodyDefaultHref routes twins to /ikiz and non-twins to /sular', () => {
	const twins = new Set([1, 42, 34]);
	assert.equal(waterBodyDefaultHref(1, twins), '/ikiz/1');
	assert.equal(waterBodyDefaultHref(42, twins), '/ikiz/42');
	assert.equal(waterBodyDefaultHref(40, twins), '/sular/40');
	assert.equal(waterBodyDefaultHref(19, twins), '/sular/19');
	assert.equal(waterBodyDefaultHref(1, new Set()), '/sular/1');
	assert.equal(waterBodyDefaultHref(1, null), '/sular/1');
	assert.equal(waterBodyDefaultHref(1, undefined), '/sular/1');
});

test('real 52-twin manifest maps flagship ids to /ikiz and absent bodies to /sular', async () => {
	resetTwinManifestCache();
	const ids = await loadTwinIdSet(async () => jsonResponse(manifestRaw));
	assert.equal(ids.size, 52);
	for (const id of [1, 42, 4, 35, 67, 34]) {
		assert.equal(waterBodyDefaultHref(id, ids), `/ikiz/${id}`);
	}
	// Sultan Sazlığı (40) and Kızılırmak (19) are absent from the 52-body manifest.
	assert.equal(waterBodyDefaultHref(40, ids), '/sular/40');
	assert.equal(waterBodyDefaultHref(19, ids), '/sular/19');
	resetTwinManifestCache();
});

test('manifest fetch is cached and shared across concurrent callers', async () => {
	resetTwinManifestCache();
	let calls = 0;
	const fetchImpl = (async () => {
		calls += 1;
		await new Promise((resolve) => setTimeout(resolve, 10));
		return jsonResponse(manifestRaw);
	}) as typeof fetch;
	const [a, b] = await Promise.all([loadDefaultTwinCatalog(fetchImpl), loadTwinIdSet(fetchImpl)]);
	assert.equal(calls, 1);
	assert.equal(a?.lakes.length, 52);
	assert.equal(b.size, 52);
	const c = await loadTwinIdSet(fetchImpl);
	assert.equal(calls, 1);
	assert.equal(c.size, 52);
	resetTwinManifestCache();
});

test('manifest fetch failure degrades to empty set and clears cache for retry', async () => {
	resetTwinManifestCache();
	let calls = 0;
	const failingFetch = (async () => {
		calls += 1;
		return jsonResponse({ detail: 'unavailable' }, 503);
	}) as typeof fetch;
	const failedIds = await loadTwinIdSet(failingFetch);
	assert.equal(failedIds.size, 0);
	assert.equal(waterBodyDefaultHref(1, failedIds), '/sular/1');
	assert.equal(calls, 1);

	let retryCalls = 0;
	const okFetch = (async () => {
		retryCalls += 1;
		return jsonResponse(manifestRaw);
	}) as typeof fetch;
	const retriedIds = await loadTwinIdSet(okFetch);
	assert.equal(retryCalls, 1);
	assert.equal(retriedIds.size, 52);
	assert.equal(waterBodyDefaultHref(1, retriedIds), '/ikiz/1');
	resetTwinManifestCache();
});

test('malformed manifest and network rejection fail closed to /sular', async () => {
	resetTwinManifestCache();
	const malformed = await loadTwinIdSet((async () =>
		jsonResponse({ schema: 'wrong' })) as typeof fetch);
	assert.equal(malformed.size, 0);
	assert.equal(waterBodyDefaultHref(42, malformed), '/sular/42');

	const rejecting = await loadTwinIdSet((async () => {
		throw new Error('offline');
	}) as typeof fetch);
	assert.equal(rejecting.size, 0);
	assert.equal(waterBodyDefaultHref(1, rejecting), '/sular/1');
	resetTwinManifestCache();
});

test('archetype summary counts match the real 52-twin manifest', () => {
	assert.deepEqual(countTwinsByArchetype(manifest), {
		lake: 30,
		reservoir: 11,
		wetland: 4,
		river: 3,
		sea: 4
	});
});

test('archetype query filter accepts only the five known archetypes', () => {
	for (const archetype of ['lake', 'reservoir', 'wetland', 'river', 'sea'] as const) {
		assert.equal(parseTwinArchetypeFilter(archetype), archetype);
	}
	assert.equal(parseTwinArchetypeFilter(''), null);
	assert.equal(parseTwinArchetypeFilter(null), null);
	assert.equal(parseTwinArchetypeFilter(undefined), null);
	assert.equal(parseTwinArchetypeFilter('soda_lake'), null);
	assert.equal(parseTwinArchetypeFilter('LAKE'), null);
	assert.equal(parseTwinArchetypeFilter('all'), null);
});
