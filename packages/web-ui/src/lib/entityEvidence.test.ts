/**
 * Contract tests for the non-env habitat evidence mapping (#57 review).
 * Run with Node 24's native TypeScript test runner:
 *   node --test src/lib/entityEvidence.test.ts
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {
	ENTITY_EVIDENCE_ROW_CAP,
	mapNonEnvEvidence
// @ts-ignore -- Node 24's native TS runner resolves the explicit .ts extension.
} from './entityEvidence.ts';

const featureRow = (paperId: string, page: number, featureId: string) => ({
	feature_id: featureId,
	feature_key: 'island',
	water_body_id: '1',
	paper_id: paperId,
	page_no: page,
	quote_span: `ada alıntısı ${featureId}`,
	extraction_method: 'habitat-traits-v1',
	review_status: 'human_verified'
});

test('feature evidence maps presence_rows into EvidenceRow keeping chain + fallback link', () => {
	const rows = mapNonEnvEvidence({
		entity_key: 'feature:island',
		kind: 'feature',
		presence_rows: [featureRow('111123', 1, 'f1'), featureRow('122094', 7, 'f2')],
		other_mention_rows: [],
		weak_links: [],
		remaining_count: 39
	});
	assert.equal(rows.length, 2);
	assert.equal(rows[0].paper_id, 111123);
	assert.equal(rows[0].page_no, 1);
	assert.equal(rows[0].quote_span, 'ada alıntısı f1');
	assert.equal(rows[0].extraction_method, 'habitat-traits-v1');
	assert.equal(rows[0].evidence_link, undefined);
	assert.equal(rows[0].source_label, 'DergiPark');
	assert.equal(rows[1].paper_id, 122094);
	assert.equal(rows[1].page_no, 7);
});

test('trait evidence maps presence_rows and preserves rows up to the 4-row cap', () => {
	const rows = mapNonEnvEvidence(
		{
			entity_key: 'trait:soda_lake',
			kind: 'trait',
			presence_rows: [
				{ trait_id: 't1', trait_key: 'soda_lake', paper_id: '1', page_no: 2, quote_span: 'sodalı göl', extraction_method: 'habitat-traits-v1' },
				{ trait_id: 't2', trait_key: 'soda_lake', paper_id: '2', page_no: 3, quote_span: 'alkali', extraction_method: 'habitat-traits-v1' },
				{ trait_id: 't3', trait_key: 'soda_lake', paper_id: '3', page_no: 4, quote_span: 'pH 9.8', extraction_method: 'habitat-traits-v1' },
				{ trait_id: 't4', trait_key: 'soda_lake', paper_id: '4', page_no: 5, quote_span: 'tuzlu', extraction_method: 'habitat-traits-v1' },
				{ trait_id: 't5', trait_key: 'soda_lake', paper_id: '5', page_no: 6, quote_span: 'fazla', extraction_method: 'habitat-traits-v1' }
			]
		},
		4
	);
	assert.equal(ENTITY_EVIDENCE_ROW_CAP, 4);
	assert.equal(rows.length, 4);
	assert.deepEqual(
		rows.map((r) => r.quote_span),
		['sodalı göl', 'alkali', 'pH 9.8', 'tuzlu']
	);
	assert.ok(rows.every((r) => r.source_label === 'DergiPark'));
});

test('taxon evidence combines mentions and GBIF occurrences, preserving source labels + links', () => {
	const rows = mapNonEnvEvidence({
		entity_key: 'taxon:gbif:2481171',
		kind: 'taxon',
		presence_rows: [
			{
				mention_id: 'm1',
				paper_id: 11,
				page_no: 4,
				quote_span: 'DergiPark alıntısı',
				extraction_method: 'taxon-mentions-v1',
				evidence_link: '/makaleler/11#sayfa-4',
				source: 'DergiPark',
				source_label: 'DergiPark',
				bibliography: {
					title: 'Makale',
					year: 2015,
					doi: '10.1/x',
					doi_url: 'https://doi.org/10.1/x',
					pdf_url: 'https://dergipark.org.tr/tr/download/article-file/111',
					dergipark_url: 'https://dergipark.org.tr/tr/pub/j/article/11'
				}
			},
			{
				mention_id: 'm2',
				paper_id: 12,
				page_no: 8,
				quote_span: 'Yokluk kaydı',
				mention_type: 'absence',
				extraction_method: 'taxon-mentions-v1',
				source: 'DergiPark',
				source_label: 'DergiPark'
			}
		],
		other_mention_rows: [
			{ mention_id: 'm3', paper_id: 13, page_no: 2, quote_span: 'Diğer bahis', extraction_method: 'taxon-mentions-v1', source: 'DergiPark', source_label: 'DergiPark' }
		],
		weak_links: [
			{ mention_id: 'm4', paper_id: 14, page_no: 9, quote_span: 'Zayıf bağ', extraction_method: 'taxon-mentions-v1', source: 'DergiPark', source_label: 'DergiPark' }
		],
		occurrence_rows: [
			{
				occurrence_id: 'o1',
				scientific_name: 'Rutilus rutilus',
				event_date: '2010-05-17T09:32',
				license_id: 'CC-BY-4.0',
				source_record_url: 'https://www.gbif.org/occurrence/123',
				source: 'GBIF',
				source_label: 'GBIF'
			}
		]
	});
	assert.equal(rows.length, 4);
	assert.deepEqual(
		rows.map((r) => r.source_label),
		['DergiPark', 'DergiPark', 'DergiPark', 'DergiPark']
	);
	// Legacy /makaleler links are not carried into the DOM path; bibliography
	// links fill pdf_url/dergipark_url for DergiPark rows.
	assert.equal(rows[0].evidence_link, undefined);
	assert.equal(rows[1].evidence_link, undefined);
	assert.equal(
		rows[0].dergipark_url,
		'https://dergipark.org.tr/tr/pub/j/article/11'
	);
	assert.equal(
		rows[0].pdf_url,
		'https://dergipark.org.tr/tr/download/article-file/111'
	);
	assert.equal(rows[0].title, 'Makale');
	assert.equal(rows[0].year_label, '2015');
	assert.equal(rows[0].doi, '10.1/x');
});

test('GBIF-only occurrence payload maps occurrences without inventing article fields', () => {
	const rows = mapNonEnvEvidence({
		entity_key: 'taxon:gbif:2481171',
		kind: 'taxon',
		presence_rows: [],
		other_mention_rows: [],
		weak_links: [],
		occurrence_rows: [1, 2, 3, 4].map((n) => ({
			occurrence_id: `o${n}`,
			scientific_name: `Tür ${n}`,
			event_date: '2010-05-17T09:32',
			license_id: 'CC-BY-4.0',
			source_record_url: `https://www.gbif.org/occurrence/${n}`,
			source: 'GBIF',
			source_label: 'GBIF'
		}))
	});
	assert.equal(rows.length, 4);
	assert.ok(rows.every((r) => r.source_label === 'GBIF'));
	assert.ok(rows.every((r) => r.paper_id === undefined && r.page_no === undefined && r.quote_span === undefined));
	assert.equal(rows[0].evidence_link, 'https://www.gbif.org/occurrence/1');
	assert.equal(rows[0].dergipark_url, undefined);
	assert.equal(rows[0].value_label, 'GBIF gözlem · Tür 1 · 2010-05-17T09:32 · CC-BY-4.0');
});

test('empty payload yields zero rows (drawer stays truthful, never fabricates)', () => {
	assert.deepEqual(mapNonEnvEvidence({ presence_rows: [], other_mention_rows: [], weak_links: [], occurrence_rows: [] }), []);
	assert.deepEqual(mapNonEnvEvidence({}), []);
});
