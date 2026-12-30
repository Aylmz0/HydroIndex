/**
 * Zero-dependency tests for G2-5 pure UX mappings (ux.ts).
 * Run with Node 24's native TypeScript test runner:
 *   node --test src/lib/ux.test.ts
 */
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import test from 'node:test';
import {
	HABITAT_FILTERS,
	archetypeLabel,
	buildCompareQuery,
	buildPropQuery,
	depthSummaryLabel,
	filterGuideEntities,
	formatCountTr,
	parseIdList,
	pointReadout,
	queryParam
} from './ux.ts';

const entities = [
	{ key: 'env:ph', kind: 'environment', zone: 'surface', name_tr: 'pH Şamandırası' },
	{ key: 'feature:island', kind: 'feature', zone: 'shore_air', name_tr: 'Ada / Kuş kolonisi' },
	{ key: 'feature:reed_bed', kind: 'feature', zone: 'littoral', name_tr: 'Sazlık habitatı' },
	{ key: 'feature:microbialite', kind: 'feature', zone: 'benthic', name_tr: 'Mikrobiyalit kuleleri' },
	{ key: 'trait:endemic_fish', kind: 'trait', zone: 'surface', name_tr: 'Endemik balık' },
	{ key: 'taxon:gbif:1', kind: 'taxon', zone: 'pelagic', name_tr: 'Takson' },
	{ key: 'taxon:gbif:2', kind: 'taxon', zone: 'unproven', name_tr: 'Belirsiz takson' }
];

test('filter chips cover Gate 1 layer set in order', () => {
	assert.deepEqual(
		HABITAT_FILTERS.map((f) => f.id),
		['all', 'K0', 'K1', 'K2', 'K3', 'measurements', 'unproven']
	);
});

test('K0 includes shore_air/littoral/surface and K3 includes benthic/basin', () => {
	assert.deepEqual(
		filterGuideEntities(entities, 'K0').map((e) => e.key),
		['env:ph', 'feature:island', 'feature:reed_bed', 'trait:endemic_fish']
	);
	assert.deepEqual(
		filterGuideEntities(entities, 'K3').map((e) => e.key),
		['feature:microbialite']
	);
});

test('measurements filter returns only environment buoys', () => {
	assert.deepEqual(
		filterGuideEntities(entities, 'measurements').map((e) => e.key),
		['env:ph']
	);
});

test('pelagic zone is visible in both K1 and K2; unproven stays separate', () => {
	assert.deepEqual(filterGuideEntities(entities, 'K1').map((e) => e.key), ['taxon:gbif:1']);
	assert.deepEqual(filterGuideEntities(entities, 'K2').map((e) => e.key), ['taxon:gbif:1']);
	assert.deepEqual(filterGuideEntities(entities, 'unproven').map((e) => e.key), ['taxon:gbif:2']);
});

test('empty filter result stays empty instead of inventing taxa', () => {
	const onlyEnv = entities.filter((e) => e.kind === 'environment');
	assert.deepEqual(filterGuideEntities(onlyEnv, 'K3'), []);
	assert.deepEqual(filterGuideEntities([], 'all'), []);
});

test('archetype labels never leak raw snake_case tokens', () => {
	assert.equal(archetypeLabel('soda_lake'), 'Sodalı göl');
	assert.equal(archetypeLabel('wetland'), 'Sulak alan');
	assert.equal(archetypeLabel(null, 'lake'), 'Göl');
	assert.equal(archetypeLabel('unknown_token'), 'Su kütlesi');
});

test('depth summary only treats corroborated values as metrics', () => {
	assert.equal(depthSummaryLabel(13.5, true), '13,5 m · kanıtlı');
	assert.equal(depthSummaryLabel(0.3, false), 'Derinlik kaydı yok');
	assert.equal(depthSummaryLabel(null, false), 'Derinlik kaydı yok');
});

test('counts format with Turkish thousands separator and em dash when missing', () => {
	assert.equal(formatCountTr(2942), '2.942');
	assert.equal(formatCountTr(null), '—');
});

test('id list parsing is bounded, unique and drops invalid tokens', () => {
	assert.deepEqual(parseIdList('1,40,4,35,19,34,1,0,-2,x'), [1, 40, 4, 35, 19, 34]);
	assert.deepEqual(parseIdList(''), []);
	assert.deepEqual(parseIdList(null), []);
	assert.deepEqual(parseIdList(' 7 , 7 ,8 '), [7, 8]);
});

test('compare and lake query builders emit canonical bookmarkable URLs', () => {
	assert.equal(buildCompareQuery([1, 40], 'temperature'), '?ids=1%2C40&prop=temperature');
	assert.equal(buildCompareQuery([], null), '');
	assert.equal(buildCompareQuery([1, 1, 0], 'ph'), '?ids=1&prop=ph');
	assert.equal(buildPropQuery('dissolved_oxygen'), '?prop=dissolved_oxygen');
	assert.equal(buildPropQuery(null), '');
});

test('query parameters round-trip through the location search string', () => {
	assert.equal(queryParam('?ids=1,40&prop=ph', 'ids'), '1,40');
	assert.equal(queryParam('?ids=1,40&prop=ph', 'prop'), 'ph');
	assert.equal(queryParam('', 'prop'), null);
});

test('point readout carries exact value, unit, position and conflict status', () => {
	assert.equal(pointReadout('Sıcaklık', 12.44, '°C', '2019'), 'Sıcaklık: 12,44 °C · 2019');
	assert.equal(
		pointReadout('Çözünmüş Oksijen', 7, 'mg/L', '12,5 m derinlik', { conflict: true }),
		'Çözünmüş Oksijen: 7 mg/L · 12,5 m derinlik · çelişkili kaynak'
	);
	assert.equal(pointReadout('pH', null, null, '2020'), 'pH: kayıtta yok · 2020');
	assert.equal(
		pointReadout('pH', 8.1, '', '2020', { outlier: true }),
		'pH: 8,1 · 2020 · uç değer'
	);
});

test('LakeViz.svelte is gone after the Gate 4 consolidation', () => {
	assert.equal(existsSync(new URL('./LakeViz.svelte', import.meta.url)), false);
});
