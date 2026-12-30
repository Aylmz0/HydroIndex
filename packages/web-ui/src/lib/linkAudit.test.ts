/**
 * Issue #125 link/URL allowlist audit tests.
 *
 * Audits all 52 static twin bundles, every mapped provenance/observation
 * evidence row, the /api/v1/articles/links lazy resolver cache/bounds, and
 * source files for raw unsafe href/src emissions.
 */
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import test from 'node:test';
import {
	clearArticleLinksCache,
	cachedArticleLinks,
	resolveArticleLinks
} from './data.ts';
import {
	evidenceArticleHref,
	evidencePdfHref,
	isSafeEvidenceHref
} from './evidence.ts';
import {
	observationToTwinEvidence,
	provenanceToEvidenceRow
} from './twinEvidence.ts';
import { parseTwinBundle, parseTwinCatalog } from './twinSchema.ts';

const staticDir = new URL('../../static/', import.meta.url);
const readJson = (relative: string): unknown =>
	JSON.parse(readFileSync(new URL(relative, staticDir), 'utf8'));

test('all 52 twin bundles render only allowlisted evidence links (no file:/// or raw artifacts)', () => {
	const manifest = parseTwinCatalog(readJson('twin/manifest.json'));
	assert.equal(manifest.lakes.length, 52);
	let observationRows = 0;
	let provenanceRows = 0;
	for (const lake of manifest.lakes) {
		const bundle = parseTwinBundle(readJson(`twin/${lake.file}`));
		for (const entry of bundle.provenance) {
			const row = provenanceToEvidenceRow(entry);
			provenanceRows += 1;
			assert.ok(row.provenance_note?.includes(entry.source_url), `${lake.file} raw source in note`);
			if (/^https?:\/\//.test(entry.source_url)) {
				assert.equal(isSafeEvidenceHref(row.evidence_link), true, `${lake.file} ${row.evidence_link}`);
				assert.match(row.evidence_link ?? '', /^https:\/\//, `${lake.file} clean docs URL`);
				assert.doesNotMatch(row.evidence_link ?? '', /\.(tif|zip|shp)(\?|$)/i);
				assert.doesNotMatch(
					row.evidence_link ?? '',
					/amazonaws\.com|hydrosheds\.org\/file|overpass-api\.de|nominatim\.openstreetmap\.org/i
				);
				assert.equal(row.source_link_label, 'Veri kümesi kaynağı');
				const docPatterns = [
					/Overpass/i,
					/Nominatim/i,
					/HydroLAKES/i,
					/WorldCover/i,
					/Copernicus\s+DEM/i,
					/GLOBathy/i,
					/EMODnet/i,
					/OpenStreetMap/i
				];
				assert.ok(
					docPatterns.some((pattern) => pattern.test(entry.dataset)),
					`${lake.file} unmapped provenance dataset ${entry.dataset}`
				);
			} else {
				assert.equal(row.evidence_link, undefined, `${lake.file} ${entry.source_url}`);
				assert.equal(row.source_link_label, undefined);
			}
		}
		for (const entry of bundle.provenance_categories.observation) {
			if (entry.record_type === 'layer_summary') continue;
			const row = observationToTwinEvidence(entry);
			observationRows += 1;
			assert.equal(row.evidence_link, undefined, `${lake.file} legacy evidence_link removed`);
			assert.equal(evidencePdfHref(row), null, `${lake.file} no synthesized /pdf`);
			assert.equal(evidenceArticleHref(row), null, `${lake.file} no synthesized /makaleler`);
		}
	}
	assert.ok(observationRows > 300, `expected observation rows, got ${observationRows}`);
	assert.ok(provenanceRows > 400, `expected provenance rows, got ${provenanceRows}`);
});

test('source files emit no raw unsafe URL attributes', () => {
	const srcDir = new URL('../', import.meta.url);
	const files: URL[] = [];
	const walk = (dir: URL): void => {
		for (const entry of readdirSync(dir, { withFileTypes: true })) {
			if (entry.isDirectory()) {
				if (entry.name === 'node_modules' || entry.name === 'dist') continue;
				walk(new URL(`${entry.name}/`, dir));
			} else if (/\.(svelte|ts)$/.test(entry.name) && !/\.test\.ts$/.test(entry.name)) {
				files.push(new URL(entry.name, dir));
			}
		}
	};
	walk(srcDir);
	assert.ok(files.length > 20);
	const forbidden = [
		/file:\/\/\//,
		/href=\{[^}]*source_url/,
		/href=\{[^}]*provenance_note/,
		/src=\{[^}]*source_url/,
		/href=\{`\/api\//
	];
	for (const file of files) {
		const text = readFileSync(file, 'utf8');
		for (const pattern of forbidden) {
			assert.doesNotMatch(text, pattern, `${file.pathname} matched ${pattern}`);
		}
	}
});

test('lazy /api/v1/articles/links resolver batches <=100 IDs and caches results', async () => {
	const originalFetch = globalThis.fetch;
	const calls: string[] = [];
	try {
		clearArticleLinksCache();
		globalThis.fetch = (async (input: string | URL | Request) => {
			const url = typeof input === 'string' ? input : input.toString();
			calls.push(url);
			const parsed = new URL(url, 'https://example.invalid');
			const ids = (parsed.searchParams.get('ids') ?? '').split(',').filter(Boolean);
			assert.ok(ids.length > 0 && ids.length <= 100, `batch=${ids.length}`);
			const body: Record<string, unknown> = {};
			for (const id of ids) {
				if (id === '1') {
					body[id] = {
						pdf_url: 'https://dergipark.org.tr/tr/download/article-file/181178',
						dergipark_url: 'https://dergipark.org.tr/tr/pub/limnofish/article/205774',
						doi_url: 'https://doi.org/10.1000/x'
					};
				} else if (id === '2') {
					body[id] = {
						pdf_url: null,
						dergipark_url: 'https://dergipark.org.tr/tr/pub/limnofish/article/16260',
						doi_url: null
					};
				}
			}
			return new Response(JSON.stringify(body), {
				status: 200,
				headers: { 'content-type': 'application/json' }
			});
		}) as typeof fetch;

		const first = await resolveArticleLinks([1, 2, 999]);
		assert.equal(first.get(1)?.dergipark_url, 'https://dergipark.org.tr/tr/pub/limnofish/article/205774');
		assert.equal(first.get(2)?.pdf_url, null);
		assert.equal(first.get(999), null);
		assert.equal(cachedArticleLinks(1)?.pdf_url, 'https://dergipark.org.tr/tr/download/article-file/181178');
		assert.equal(calls.length, 1);

		await resolveArticleLinks([1, 2, 999]);
		assert.equal(calls.length, 1, 'second lookup served from in-memory cache');

		const many = Array.from({ length: 150 }, (_, i) => i + 1);
		await resolveArticleLinks(many);
		assert.equal(calls.length, 3, '150 IDs split into two <=100 bounded batches');
	} finally {
		globalThis.fetch = originalFetch;
		clearArticleLinksCache();
	}
});
