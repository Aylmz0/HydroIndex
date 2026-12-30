/**
 * Pure helper tests for G2-6 evidence-chain displays (conflict counters,
 * source labels, links, quote highlight, outlier disclosure).
 * Run with Node 24's native TypeScript test runner.
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import {
	evidenceArticleHref,
	evidenceArticleLinkLabel,
	evidencePdfHref,
	evidenceSourceLabel,
	groupEvidenceRowsByProperty,
	highlightParts,
	isCompatibleRow,
	isOutlierValue,
	isSafeEvidenceHref,
	parseEvidenceHref,
	summarizeConflictRows,
	withConflictStatus
} from './evidence.ts';
import { mapEntityEvidencePayload } from './entityEvidence.ts';

test('conflict summary reports N kaynak · M uyumlu · K çelişkili without averaging', () => {
	assert.deepEqual(summarizeConflictRows([]), { total: 0, compatible: 0, conflict: 0 });
	assert.deepEqual(
		summarizeConflictRows([{ value_si: 10 }, { value_si: 10 }, { value_si: 12 }]),
		{ total: 3, compatible: 2, conflict: 1 }
	);
	// Tie between distinct values has no agreement: every row is conflicting.
	assert.deepEqual(summarizeConflictRows([{ value_si: 10 }, { value_si: 12 }]), {
		total: 2,
		compatible: 0,
		conflict: 2
	});
	assert.deepEqual(summarizeConflictRows([{ value_si: 7 }]), { total: 1, compatible: 1, conflict: 0 });
});

test('compatible/conflict status distinguishes markers and keeps equal values separate', () => {
	const rows = [{ value_si: 1 }, { value_si: 1 }, { value_si: 2 }];
	assert.equal(isCompatibleRow(rows[0], rows), true);
	assert.equal(isCompatibleRow(rows[2], rows), false);
	assert.deepEqual(
		withConflictStatus(rows).map((r) => r.status),
		['compatible', 'compatible', 'conflict']
	);
	const tie = withConflictStatus([{ value_si: 1 }, { value_si: 2 }]);
	assert.deepEqual(
		tie.map((r) => r.status),
		['conflict', 'conflict']
	);
});

test('conductivity and salinity rows are separate property groups, never conflicting with each other', () => {
	const rows = [
		{ property_key: 'conductivity', unit_si: 'mS/cm', value_si: 1200, value_label: 'İletkenlik: 1200 mS/cm' },
		{ property_key: 'salinity', unit_si: '‰', value_si: 2.1, value_label: 'Tuzluluk: 2.1 ‰' }
	];
	assert.deepEqual(summarizeConflictRows(rows), { total: 2, compatible: 2, conflict: 0 });
	assert.equal(isCompatibleRow(rows[0], rows), true);
	assert.equal(isCompatibleRow(rows[1], rows), true);
	assert.deepEqual(
		withConflictStatus(rows).map((item) => item.status),
		['compatible', 'compatible']
	);

	const groups = groupEvidenceRowsByProperty(rows);
	assert.equal(groups.length, 2);
	assert.deepEqual(
		groups.map((group) => ({
			propertyKey: group.propertyKey,
			unitSi: group.unitSi,
			total: group.summary.total,
			compatible: group.summary.compatible,
			conflict: group.summary.conflict
		})),
		[
			{ propertyKey: 'conductivity', unitSi: 'mS/cm', total: 1, compatible: 1, conflict: 0 },
			{ propertyKey: 'salinity', unitSi: '‰', total: 1, compatible: 1, conflict: 0 }
		]
	);
	assert.ok(groups.every((group) => group.statusRows.every((item) => item.status === 'compatible')));
});

test('same-property conflicting values still conflict; rows with different units stay separate', () => {
	const conflicting = [
		{ property_key: 'conductivity', unit_si: 'mS/cm', value_si: 1200 },
		{ property_key: 'conductivity', unit_si: 'mS/cm', value_si: 1200 },
		{ property_key: 'conductivity', unit_si: 'mS/cm', value_si: 1500 }
	];
	assert.deepEqual(summarizeConflictRows(conflicting), { total: 3, compatible: 2, conflict: 1 });
	assert.deepEqual(
		withConflictStatus(conflicting).map((item) => item.status),
		['compatible', 'compatible', 'conflict']
	);

	const unitMismatch = [
		{ property_key: 'conductivity', unit_si: 'mS/cm', value_si: 1200 },
		{ property_key: 'conductivity', unit_si: 'µS/cm', value_si: 1200 }
	];
	assert.deepEqual(summarizeConflictRows(unitMismatch), { total: 2, compatible: 2, conflict: 0 });
	assert.deepEqual(
		withConflictStatus(unitMismatch).map((item) => item.status),
		['compatible', 'compatible']
	);
	assert.equal(groupEvidenceRowsByProperty(unitMismatch).length, 2);

	const groups = groupEvidenceRowsByProperty([
		...conflicting,
		{ property_key: 'salinity', unit_si: '‰', value_si: 2.1 }
	]);
	assert.equal(groups.length, 2);
	assert.deepEqual(groups[0].summary, { total: 3, compatible: 2, conflict: 1 });
	assert.deepEqual(groups[1].summary, { total: 1, compatible: 1, conflict: 0 });
});

test('source labels and PDF/evidence links resolve to DergiPark, never legacy fallback', () => {
	assert.equal(evidenceSourceLabel({ paper_id: 5, source_label: 'DergiPark' }), 'DergiPark');
	assert.equal(evidenceSourceLabel({ source_label: 'GBIF' }), 'GBIF');
	assert.equal(evidenceSourceLabel({ paper_id: 5 }), 'DergiPark');
	// No synthesized /pdf/{id}: rows without public links stay unlinked.
	assert.equal(evidencePdfHref({ paper_id: 5, page_no: 3 }), null);
	assert.equal(evidencePdfHref({ paper_id: 5, page_no: 3, pdf_present: false }), null);
	assert.equal(evidencePdfHref({ paper_id: 5 }), null);
	// DergiPark PDF link with #page=N when page_no > 0.
	assert.equal(
		evidencePdfHref({
			paper_id: 5,
			page_no: 3,
			pdf_url: 'https://dergipark.org.tr/tr/download/article-file/181178#page=3'
		}),
		'https://dergipark.org.tr/tr/download/article-file/181178#page=3'
	);
	assert.equal(
		evidencePdfHref({
			paper_id: 5,
			page_no: 7,
			pdf_url: 'https://dergipark.org.tr/tr/download/article-file/181178'
		}),
		'https://dergipark.org.tr/tr/download/article-file/181178#page=7'
	);
	// Falls back to DergiPark article page when pdf_url is absent.
	assert.equal(
		evidencePdfHref({
			paper_id: 5,
			page_no: 3,
			dergipark_url: 'https://dergipark.org.tr/tr/pub/j/article/42'
		}),
		'https://dergipark.org.tr/tr/pub/j/article/42'
	);
	// Local viewer link is preserved when the backend explicitly supplies it.
	assert.equal(
		evidencePdfHref({ paper_id: 5, page_no: 3, pdf_url: '/pdf/5#page=3' }),
		'/pdf/5#page=3'
	);
	// Article evidence resolves DergiPark article URL; legacy /makaleler ignored.
	assert.equal(evidenceArticleHref({ paper_id: 5, measurement_id: 9 }), null);
	assert.equal(
		evidenceArticleHref({
			paper_id: 5,
			evidence_link: '/makaleler/5#sayfa-4',
			dergipark_url: 'https://dergipark.org.tr/tr/pub/j/article/42'
		}),
		'https://dergipark.org.tr/tr/pub/j/article/42'
	);
	assert.equal(
		evidenceArticleHref({ paper_id: 5, evidence_link: '/makaleler/5#sayfa-4' }),
		null
	);
	assert.equal(
		evidenceArticleHref({
			evidence_link: 'https://www.gbif.org/occurrence/1'
		}),
		'https://www.gbif.org/occurrence/1'
	);
	assert.equal(evidenceArticleHref({}), null);
	assert.equal(
		evidenceArticleLinkLabel({ paper_id: 5, source_label: 'DergiPark' }),
		'Kanıtı incele'
	);
	assert.equal(
		evidenceArticleLinkLabel({ source_label: 'GBIF' }),
		'GBIF kaydını incele'
	);
	assert.equal(
		evidenceArticleLinkLabel({ source_link_label: 'Veri kümesi kaynağı' }),
		'Veri kümesi kaynağı'
	);
});

test('strict evidence URL allowlist blocks unsafe schemes and raw API links', () => {
	for (const bad of [
		'file:///etc/passwd',
		'file:///C:/Users/x/a.pdf',
		'sqlite://HydroIndex.sqlite#measurements',
		'modeled://modeled_parabolic/1',
		'hydroindex-artifact://data/gold/habitat/features.jsonl',
		'javascript:alert(1)',
		'data:text/html,<script>alert(1)</script>',
		'//evil.example/x',
		'/api/v1/water-bodies/1',
		'/makaleler/5',
		'https://user:pass@example.org/a',
		'not a url',
		''
	]) {
		assert.equal(isSafeEvidenceHref(bad), false, bad);
		assert.equal(parseEvidenceHref(bad), null, bad);
	}
	for (const good of [
		'https://dergipark.org.tr/tr/pub/j/article/42',
		'http://example.org/paper.pdf#page=2',
		'/pdf/5#page=3',
		'/sular/1'
	]) {
		assert.equal(isSafeEvidenceHref(good), true, good);
		assert.equal(parseEvidenceHref(good), good);
	}
	assert.equal(
		evidencePdfHref({ paper_id: 5, pdf_url: 'file:///etc/passwd', page_no: 2 }),
		null
	);
});

test('quote highlighting marks the value span when present and stays plain otherwise', () => {
	assert.deepEqual(highlightParts('sıcaklık 21,5 °C ölçüldü', '21.5'), null);
	assert.deepEqual(highlightParts('sıcaklık 21.5 °C ölçüldü', '21.5'), [
		'sıcaklık ',
		'21.5',
		' °C ölçüldü'
	]);
	assert.equal(highlightParts('alıntı', ''), null);
});

test('outlier disclosure flags only values outside sane property ranges', () => {
	assert.equal(isOutlierValue('temperature', 2018), true);
	assert.equal(isOutlierValue('temperature', 100), true);
	assert.equal(isOutlierValue('temperature', 21.5), false);
	assert.equal(isOutlierValue('ph', 187282.5), true);
	assert.equal(isOutlierValue('ph', 8.2), false);
	assert.equal(isOutlierValue('unknown', 1e9), false);
	assert.equal(isOutlierValue('temperature', null), false);
});

test('entity evidence mapping keeps absence/lab and weak same_paper in separate groups', () => {
	const bundle = mapEntityEvidencePayload({
		entity_key: 'taxon:gbif:1',
		kind: 'taxon',
		presence_rows: [
			{
				paper_id: '11',
				page_no: 4,
				quote_span: 'görüldü',
				extraction_method: 'taxon-mentions-v1',
				pdf_url: '/pdf/11#page=4',
				pdf_present: true
			}
		],
		other_mention_rows: [
			{ paper_id: '12', page_no: 8, quote_span: 'yokluk', mention_type: 'absence' }
		],
		weak_links: [{ paper_id: '13', page_no: 2, quote_span: 'zayıf bağ', link_scope: 'same_paper' }],
		occurrence_rows: [
			{
				occurrence_id: 'o1',
				scientific_name: 'Tür',
				source_record_url: 'https://www.gbif.org/occurrence/1',
				source_label: 'GBIF'
			}
		]
	});
	assert.equal(bundle.presence.length, 1);
	assert.equal(bundle.otherMentions.length, 1);
	assert.equal(bundle.otherMentions[0].mention_type, 'absence');
	assert.equal(bundle.weakLinks.length, 1);
	assert.equal(bundle.weakLinks[0].link_scope, 'same_paper');
	assert.equal(bundle.occurrences.length, 1);
	assert.equal(bundle.occurrences[0].source_label, 'GBIF');
	assert.equal(bundle.presence[0].pdf_url, '/pdf/11#page=4');
	assert.equal(bundle.presence[0].source_label, 'DergiPark');
});
