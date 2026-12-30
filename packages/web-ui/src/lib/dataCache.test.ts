import assert from 'node:assert/strict';
import test from 'node:test';
import {
	clearGetJsonCache,
	fetchHomeSummary,
	fetchLake,
	fetchRepresentativeBody
} from './data.ts';

function jsonResponse(payload: unknown): Response {
	return new Response(JSON.stringify(payload), {
		status: 200,
		headers: { 'content-type': 'application/json' }
	});
}

const detailPayload = {
	data_snapshot_hash: 'snap-1',
	water_body: { id: 1, name_tr: 'Van Gölü', type: 'lake', basin: 'Van' },
	max_depth_m: 451,
	max_depth_corroborated: true,
	max_depth_evidence_count: 2,
	depth_regime: 'scaled_corroborated',
	max_depth_evidence: {
		measurement_id: 10,
		paper_id: 3,
		page_no: 4,
		quote_span: '451 m',
		extraction_method: 'table',
		confidence: 0.9
	},
	aggregates: [],
	counts: { observations: 12 }
};

const habitatPayload = {
	entities: [],
	data_snapshot_hash: 'snap-1',
	scene_archetype: 'soda_lake',
	overflow_count: 0,
	canonical_entity_count: 0
};

test('in-flight GET dedup shares detail/habitat between home card and Van evidence', async () => {
	clearGetJsonCache();
	const calls: string[] = [];
	const originalFetch = globalThis.fetch;
	globalThis.fetch = (async (input: RequestInfo | URL) => {
		const url = String(input);
		calls.push(url);
		if (/\/api\/v1\/water-bodies\/1\/habitat$/.test(url)) return jsonResponse(habitatPayload);
		if (/\/api\/v1\/water-bodies\/1\/observations/.test(url)) return jsonResponse({ items: [], total_count: 0 });
		if (/\/api\/v1\/water-bodies\/1\/papers/.test(url)) return jsonResponse({ items: [], total_count: 0 });
		if (/\/api\/v1\/water-bodies\/1$/.test(url)) return jsonResponse(detailPayload);
		throw new Error(`unexpected ${url}`);
	}) as typeof fetch;
	try {
		const [lake, card] = await Promise.all([fetchLake(1), fetchRepresentativeBody(1)]);
		assert.equal(lake.body.name_tr, 'Van Gölü');
		assert.equal(card.name_tr, 'Van Gölü');
		assert.equal(calls.filter((u) => /\/api\/v1\/water-bodies\/1$/.test(u)).length, 1);
		assert.equal(calls.filter((u) => /\/habitat$/.test(u)).length, 1);
		assert.equal(calls.filter((u) => /\/observations/.test(u)).length, 1);
		assert.equal(calls.filter((u) => /\/papers/.test(u)).length, 1);
	} finally {
		globalThis.fetch = originalFetch;
	}
});

test('short-TTL cache dedups sequential GETs and evicts failures for retry', async () => {
	clearGetJsonCache();
	let calls = 0;
	let fail = false;
	const originalFetch = globalThis.fetch;
	globalThis.fetch = (async () => {
		calls += 1;
		if (fail) return new Response('nope', { status: 500 });
		return jsonResponse({ counts: { observations: 3 }, data_snapshot_hash: 'snap-1' });
	}) as typeof fetch;
	try {
		const first = await fetchHomeSummary();
		const second = await fetchHomeSummary();
		assert.equal(calls, 1);
		assert.equal(first.counts?.observations, 3);
		assert.equal(second.counts?.observations, 3);
		// A failed request must not stay cached.
		clearGetJsonCache();
		fail = true;
		await assert.rejects(() => fetchHomeSummary(), /→ 500/);
		fail = false;
		const retried = await fetchHomeSummary();
		assert.equal(calls, 3);
		assert.equal(retried.data_snapshot_hash, 'snap-1');
	} finally {
		globalThis.fetch = originalFetch;
	}
});
