/**
 * Production data layer (issue #47).
 *
 * Every lake page fetches the real same-origin `/api/v1/*` contracts
 * (FastAPI serves dist/ + API together when HYDROINDEX_SERVE_UI=1):
 * detail (+ backend-derived corroborated `max_depth_m` and its evidence
 * row), habitat entities, a bounded first page of observations, and
 * papers. Nothing is invented: absent DOI/year/depth render as
 * "kayıtta yok". Habitat entity lists are deduplicated by key and capped
 * (server already bounds at 150; hotspots take at most 5) so placards can
 * never overflow. Entity evidence is fetched lazily on placard open from
 * `.../habitat/entities/{key}/evidence` (or falls back to lake-level
 * observation rows for lakes without entities).
 */

import { assertValidCatalog, type Catalog } from './catalog.ts';
import {
	mapEntityEvidencePayload,
	type EntityEvidenceBundle,
	type EntityEvidencePayload,
	type EvidenceRow
} from './entityEvidence.ts';
import { SANE_RANGES } from './evidence.ts';
import { formatDecimal, formatInteger } from './i18n/format.ts';
import {
	formatMessage,
	tIn,
	type DictionaryKey,
	type Locale
} from './i18n/dictionary.ts';

export type { EvidenceRow, EntityEvidenceBundle } from './entityEvidence.ts';

export interface Metric {
	label: string;
	value: string;
}

export interface Hotspot {
	id: string;
	entityKey: string | null;
	x: number;
	y: number;
	zoneBadge: string;
	title: string;
	latin: string;
	plate: string;
	plateAlt: string;
	metrics: Metric[];
	fieldNote: string;
	evidence: EvidenceRow[];
	badgeLabel: string;
	isPlaceholder: boolean;
	evidenceCount?: number;
}

export interface WaterBody {
	id: number;
	name_tr: string;
	name_en?: string | null;
	type: string;
	basin?: string | null;
	lat?: number | null;
	lon?: number | null;
	area_km2?: number | null;
}

export interface Aggregate {
	property_key: string;
	unit_si: string;
	n: number;
	n_values: number;
	n_papers: number;
	min_value: number | null;
	max_value: number | null;
}

export interface Observation {
	id: number;
	paper_id: number;
	property_key: string;
	value_si?: number | null;
	unit_si?: string | null;
	time_start?: string | null;
	page_no?: number | null;
	quote_span?: string | null;
	extraction_method?: string | null;
	confidence?: number | null;
	title?: string | null;
	evidence_link?: string;
	pdf_url?: string | null;
	dergipark_url?: string | null;
	pdf_present?: boolean | null;
}

/** Optional separated panel passed to a rows drawer (never mixed into main values). */
export interface EvidenceSection {
	label: string;
	note?: string;
	rows: EvidenceRow[];
}

/** Drawer request (G2-6): measurement chain, rows list, entity evidence or conflict groups. */
export type DrawerRequest =
	| { kind: 'measurement'; id: number; title: string }
	| {
			kind: 'rows';
			title: string;
			rows: EvidenceRow[];
			note?: string;
			sections?: EvidenceSection[];
			conflict?: boolean;
			/** Optional 48x48 atlas sprite header for entity evidence requests. */
			sprite?: { bgPos: string; name: string; badge?: string };
	  }
	| {
			kind: 'entity';
			bodyId: number;
			entityKey: string;
			title: string;
			entityKind?: string;
			entityZone?: string;
			note?: string;
	  }
	| {
			kind: 'conflicts';
			title: string;
			groups: ConflictGroup[];
			totalCount: number;
			returnedCount: number;
			truncated: boolean;
			note?: string;
	  };

export interface TemporalPoint {
	id: number;
	paper_id: number;
	property_key: string;
	value_si: number;
	unit_si?: string | null;
	year: number;
	page_no?: number | null;
	quote_span?: string | null;
	extraction_method?: string | null;
	confidence?: number | null;
	title?: string | null;
	evidence_link?: string;
	pdf_url?: string | null;
	dergipark_url?: string | null;
	pdf_present?: boolean | null;
	is_conflict?: boolean;
	group_n_distinct_values?: number | null;
}

export interface TemporalResponse {
	groups?: { property_key: string; unit_si: string; points: TemporalPoint[] }[];
	threshold_bands?: { property_key: string; unit_si: string; lower: number | null; upper: number | null; kind: string; note: string }[];
	undated_count?: number;
	total_count?: number;
	truncated?: boolean;
}

export interface DepthPoint extends TemporalPoint {
	depth_m: number;
	depth_band?: string;
	depth_band_label?: string;
	depth_page_no?: number | null;
	depth_quote_span?: string | null;
	depth_extraction_method?: string | null;
	time_start?: string | null;
}

export interface DepthProfileResponse {
	points?: DepthPoint[];
	total_count?: number;
	excluded_over_1000m_count?: number;
	stratum_note?: string;
	link_note?: string;
}

export interface ProvenanceResponse {
	measurement?: Observation & { relation?: string; time_end?: string | null; measurement_kind?: string | null };
	article?: {
		paper_id?: number;
		title?: string | null;
		year?: number | null;
		doi?: string | null;
		doi_url?: string | null;
		journal?: string | null;
		pdf_url?: string | null;
		dergipark_url?: string | null;
	};
	depth_evidence?: {
		value_si?: number;
		unit_si?: string;
		page_no?: number;
		quote_span?: string;
		pdf_url?: string | null;
		dergipark_url?: string | null;
	} | null;
	peers?: (Observation & { relation?: string })[];
	peer_count?: number;
	peers_truncated?: boolean;
	data_snapshot_hash?: string;
}

export interface OverviewResponse {
	counts?: Record<string, number>;
	yearly_observation_counts?: { year: number; count: number }[];
	by_property?: { property_key: string; n: number; n_papers: number }[];
	featured?: (WaterBody & { observation_count?: number; paper_count?: number; last_year?: number | null })[];
	data_snapshot_hash?: string;
}

export interface HomeSummaryResponse {
	counts?: {
		water_bodies?: number;
		articles?: number;
		observations?: number;
		regulatory_limits?: number;
	};
	by_type?: { type: string; count: number }[];
	data_snapshot_hash?: string;
}

export interface CoverageResponse {
	properties?: string[];
	bodies?: (WaterBody & { observation_count?: number })[];
	cells?: { water_body_id: number; property_key: string; n: number; n_papers: number; contradiction_groups: number; first_year?: number | null; last_year?: number | null }[];
	data_snapshot_hash?: string;
}

export interface AtlasCompareResponse {
	property_key?: string;
	bodies?: {
		id: number;
		name_tr: string;
		facets: { unit_si: string; n: number; n_papers: number; n_distinct_values: number; min_value: number | null; max_value: number | null; first_year?: number | null; last_year?: number | null; contradiction_groups: number }[];
		yearly_counts: { year: number; count: number }[];
	}[];
}

export interface Paper {
	paper_id: number;
	title?: string | null;
	year?: number | null;
	doi?: string | null;
	doi_url?: string | null;
	journal?: string | null;
	pdf_url?: string | null;
	dergipark_url?: string | null;
}

export interface HabitatEntity {
	key: string;
	kind: string;
	zone: string;
	name_tr: string;
	scientific_name?: string | null;
	badge_label?: string | null;
	evidence_count?: number | null;
	is_placeholder?: boolean;
	sparse?: boolean;
	evidence_link?: string | null;
	visible_rows?: number;
	evidence_count_sum?: number;
}

export interface LakeData {
	body: WaterBody;
	maxDepthM: number | null;
	maxDepthCorroborated: boolean;
	maxDepthEvidenceCount: number | null;
	depthRegime: 'scaled_corroborated' | 'nominal_absent' | null;
	maxDepthEvidence: EvidenceRow | null;
	aggregates: Aggregate[];
	observations: Observation[];
	papers: Paper[];
	entities: HabitatEntity[];
	snapshotHash: string;
	observationCount: number;
	paperCount: number;
	sceneArchetype: string | null;
	overflowCount: number;
	canonicalEntityCount: number;
}

export interface ConflictGroup {
	property_key: string;
	unit_si?: string | null;
	time_start?: string | null;
	n_distinct_values: number;
	n_rows: number;
	values: (Observation & { evidence_link?: string })[];
}

export interface ConflictsResponse {
	total_count?: number;
	returned_count?: number;
	truncated?: boolean;
	data_snapshot_hash?: string;
	conflicts?: ConflictGroup[];
}

export interface RepresentativeBody {
	id: number;
	name_tr: string;
	name_en?: string | null;
	type: string;
	basin?: string | null;
	lat?: number | null;
	lon?: number | null;
	area_km2?: number | null;
	observationCount: number;
	maxDepthM: number | null;
	maxDepthCorroborated: boolean;
	sceneArchetype: string | null;
	canonicalEntityCount: number;
	overflowCount: number;
}

/** Closed DB type vocabulary → localized museum labels (never raw tokens). */
const TYPE_KEYS: Record<string, DictionaryKey> = {
	lake: 'types.lake',
	reservoir: 'types.reservoir',
	lagoon: 'types.lagoon',
	wetland: 'types.wetland',
	river: 'types.river',
	sea: 'types.sea'
};

export const TYPE_LABELS_TR: Record<string, string> = Object.fromEntries(
	Object.keys(TYPE_KEYS).map((token) => [token, tIn('tr', TYPE_KEYS[token])])
);

export function basinName(basin: string | null | undefined, locale: Locale = 'tr'): string {
	const raw = String(basin ?? '').trim();
	if (!raw) return '';
	if (locale === 'tr') return raw;
	return raw
		.replace(/Kapalı\s+Havzası$/i, 'Endorheic Catchment')
		.replace(/Havzası$/i, 'Catchment')
		.replace(/Havza$/i, 'Catchment');
}

export function waterBodyName(
	body: { name_tr?: string | null; name_en?: string | null },
	locale: Locale = 'tr'
): string {
	if (locale === 'en' && body.name_en && body.name_en.trim()) return body.name_en;
	return body.name_tr ?? '';
}

const HABITAT_ENTITY_KEYS: Record<string, DictionaryKey> = {
	'env:ph': 'habitatEntity.env.ph',
	'env:temperature': 'habitatEntity.env.temperature',
	'env:dissolved_oxygen': 'habitatEntity.env.dissolved_oxygen',
	'env:conductivity_salinity': 'habitatEntity.env.conductivity_salinity',
	'feature:island': 'habitatEntity.feature.island',
	'feature:microbialite': 'habitatEntity.feature.microbialite',
	'feature:reed_bed': 'habitatEntity.feature.reed_bed',
	'feature:river_mouth': 'habitatEntity.feature.river_mouth',
	'trait:endemic_fish': 'habitatEntity.trait.endemic_fish',
	'trait:microbialite_field': 'habitatEntity.trait.microbialite_field',
	'trait:no_winter_freeze': 'habitatEntity.trait.no_winter_freeze',
	'trait:soda_lake': 'habitatEntity.trait.soda_lake'
};

export function habitatEntityName(
	entity: { key: string; name_tr?: string | null },
	locale: Locale = 'tr'
): string {
	if (locale === 'en') {
		const key = HABITAT_ENTITY_KEYS[entity.key];
		if (key) return tIn(locale, key);
	}
	return entity.name_tr ?? entity.key;
}

export function typeLabel(token: string | null | undefined, locale: Locale = 'tr'): string {
	if (!token) return tIn(locale, 'types.unknown');
	const key = TYPE_KEYS[token];
	return key ? tIn(locale, key) : tIn(locale, 'types.unknown');
}

const PROPERTY_KEYS: Record<string, DictionaryKey> = {
	ph: 'properties.ph',
	temperature: 'properties.temperature',
	dissolved_oxygen: 'properties.dissolved_oxygen',
	conductivity: 'properties.conductivity',
	salinity: 'properties.salinity',
	depth: 'properties.depth',
	chlorophyll_a: 'properties.chlorophyll_a',
	secchi_depth: 'properties.secchi_depth',
	nitrogen: 'properties.nitrogen',
	phosphorus: 'properties.phosphorus',
	turbidity: 'properties.turbidity',
	flow: 'properties.flow',
	alkalinity: 'properties.alkalinity',
	hardness: 'properties.hardness',
	area: 'properties.area',
	volume: 'properties.volume',
	length: 'properties.length',
	precipitation: 'properties.precipitation',
	concentration: 'properties.concentration'
};

export const PROPERTY_LABELS_TR: Record<string, string> = Object.fromEntries(
	Object.keys(PROPERTY_KEYS).map((token) => [token, tIn('tr', PROPERTY_KEYS[token])])
);

/** Curated trend/compare properties (issue #50); no water-level key exists in the corpus vocabulary. */
export const TREND_PROPERTIES = [
	'temperature',
	'ph',
	'dissolved_oxygen',
	'salinity',
	'conductivity',
	'chlorophyll_a',
	'nitrogen',
	'phosphorus',
	'turbidity',
	'flow'
] as const;

export function propertyLabel(token: string | null | undefined, locale: Locale = 'tr'): string {
	if (!token) return tIn(locale, 'properties.unknown');
	const key = PROPERTY_KEYS[token];
	return key ? tIn(locale, key) : token;
}

function fmt(n: number, locale: Locale = 'tr'): string {
	if (Number.isInteger(n)) return formatInteger(n, locale);
	return formatDecimal(Math.round(n * 100) / 100, locale, { maximumFractionDigits: 2 });
}

/**
 * Shared in-flight + short-TTL GET dedup cache (issue #145).
 *
 * Multiple mounted components (home cards, Van evidence row, nav picker)
 * request the same bounded API URL during first paint. Caching the pending
 * promise prevents duplicate requests while they are in flight, and a short
 * TTL keeps sequential chatty callers from re-fetching the same fresh JSON.
 * Requests carrying an AbortSignal bypass the shared cache so per-caller
 * cancellation semantics stay intact. Failures are evicted immediately so
 * honest retry behaviour is preserved.
 */
const GET_CACHE_TTL_MS = 5000;
const getJsonCache = new Map<string, { promise: Promise<unknown>; expiresAt: number }>();

/** Test hook: clear the shared GET dedup cache. */
export function clearGetJsonCache(): void {
	getJsonCache.clear();
}

async function fetchJsonUncached<T>(
	url: string,
	timeoutMs: number,
	signal?: AbortSignal
): Promise<T> {
	const ctrl = new AbortController();
	const timer = setTimeout(() => ctrl.abort(), timeoutMs);
	const forwardAbort = (): void => ctrl.abort();
	if (signal) {
		if (signal.aborted) ctrl.abort();
		else signal.addEventListener('abort', forwardAbort, { once: true });
	}
	try {
		const res = await fetch(url, { signal: ctrl.signal, headers: { accept: 'application/json' } });
		if (!res.ok) throw new Error(`${url} → ${res.status}`);
		return (await res.json()) as T;
	} finally {
		clearTimeout(timer);
		signal?.removeEventListener('abort', forwardAbort);
	}
}

async function fetchJson<T>(url: string, timeoutMs = 8000, signal?: AbortSignal): Promise<T> {
	if (signal) return fetchJsonUncached<T>(url, timeoutMs, signal);
	const now = Date.now();
	const cached = getJsonCache.get(url);
	if (cached && cached.expiresAt > now) return cached.promise as Promise<T>;
	if (cached) getJsonCache.delete(url);
	let promise: Promise<T>;
	promise = fetchJsonUncached<T>(url, timeoutMs).catch((error: unknown) => {
		if (getJsonCache.get(url)?.promise === promise) getJsonCache.delete(url);
		throw error;
	});
	getJsonCache.set(url, { promise, expiresAt: now + GET_CACHE_TTL_MS });
	return promise;
}

export interface ArticleLinks {
	pdf_url: string | null;
	dergipark_url: string | null;
	doi_url: string | null;
}

const ARTICLE_LINKS_BATCH_CAP = 100;
const ARTICLE_LINKS_LOOKUP_CAP = 500;
const articleLinksCache = new Map<number, ArticleLinks | null>();

/** Test hook: clear the in-memory /api/v1/articles/links cache. */
export function clearArticleLinksCache(): void {
	articleLinksCache.clear();
}

function normalizeArticleLink(raw: unknown): ArticleLinks | null {
	if (!raw || typeof raw !== 'object') return null;
	const item = raw as Record<string, unknown>;
	const field = (key: string): string | null =>
		typeof item[key] === 'string' && item[key].trim() ? (item[key] as string).trim() : null;
	return {
		pdf_url: field('pdf_url'),
		dergipark_url: field('dergipark_url'),
		doi_url: field('doi_url')
	};
}

/** Synchronous cache read used when rendering rows that only carry `paper_id`. */
export function cachedArticleLinks(paperId: number | null | undefined): ArticleLinks | null {
	if (paperId == null || !Number.isInteger(paperId)) return null;
	return articleLinksCache.get(paperId) ?? null;
}

/**
 * Lazily batch-resolve DergiPark links for static/twin evidence rows.
 *
 * Requests are chunked to the backend bound of 100 IDs and cached in memory.
 * Unknown IDs cache as null; failures return currently cached data without
 * throwing so drawer rendering stays honest and never invents links.
 */
export async function resolveArticleLinks(paperIds: number[]): Promise<Map<number, ArticleLinks | null>> {
	const unique = [
		...new Set(
			paperIds
				.map((value) => Number(value))
				.filter((value) => Number.isInteger(value) && value > 0)
		)
	].slice(0, ARTICLE_LINKS_LOOKUP_CAP);
	const missing = unique.filter((id) => !articleLinksCache.has(id));
	for (let start = 0; start < missing.length; start += ARTICLE_LINKS_BATCH_CAP) {
		const ids = missing.slice(start, start + ARTICLE_LINKS_BATCH_CAP);
		try {
			const data = await fetchJson<Record<string, unknown>>(
				`/api/v1/articles/links?ids=${ids.join(',')}`,
				6000
			);
			for (const id of ids) {
				articleLinksCache.set(id, normalizeArticleLink(data[String(id)]));
			}
		} catch {
			for (const id of ids) articleLinksCache.set(id, null);
		}
	}
	const result = new Map<number, ArticleLinks | null>();
	for (const id of unique) result.set(id, articleLinksCache.get(id) ?? null);
	return result;
}

interface DetailResponse {
	data_snapshot_hash?: string;
	water_body: WaterBody;
	max_depth_m: number | null;
	max_depth_corroborated?: boolean;
	max_depth_evidence_count?: number | null;
	depth_regime?: string | null;
	max_depth_evidence:
		| (EvidenceRow & { id?: number; value_si?: number; unit_si?: string })
		| null;
	aggregates?: Aggregate[];
	counts?: { observations?: number };
}

interface HabitatResponse {
	entities?: HabitatEntity[];
	data_snapshot_hash?: string;
	scene_archetype?: string | null;
	overflow_count?: number;
	canonical_entity_count?: number;
}

interface ObservationsResponse {
	items?: Observation[];
	total_count?: number;
}

interface PapersResponse {
	items?: Paper[];
	total_count?: number;
}

export async function fetchLake(bodyId: number): Promise<LakeData> {
	const [detail, habitat, observations, papers] = await Promise.all([
		fetchJson<DetailResponse>(`/api/v1/water-bodies/${bodyId}`),
		fetchJson<HabitatResponse>(`/api/v1/water-bodies/${bodyId}/habitat`).catch(() => ({ entities: [] }) as HabitatResponse),
		fetchJson<ObservationsResponse>(`/api/v1/water-bodies/${bodyId}/observations?limit=60`).catch(
			() => ({ items: [] }) as ObservationsResponse
		),
		fetchJson<PapersResponse>(`/api/v1/water-bodies/${bodyId}/papers?limit=8`).catch(
			() => ({ items: [] }) as PapersResponse
		)
	]);
	const maxEv = detail.max_depth_evidence;
	return {
		body: detail.water_body,
		maxDepthM: detail.max_depth_m,
		maxDepthCorroborated: Boolean(detail.max_depth_corroborated),
		maxDepthEvidenceCount:
			typeof detail.max_depth_evidence_count === 'number' ? detail.max_depth_evidence_count : null,
		depthRegime:
			detail.depth_regime === 'scaled_corroborated' || detail.depth_regime === 'nominal_absent'
				? detail.depth_regime
				: null,
		maxDepthEvidence: maxEv
			? {
					measurement_id: maxEv.measurement_id ?? maxEv.id,
					paper_id: maxEv.paper_id,
					page_no: maxEv.page_no,
					quote_span: maxEv.quote_span,
					extraction_method: maxEv.extraction_method,
					confidence: maxEv.confidence,
					evidence_link: maxEv.evidence_link,
					pdf_url: maxEv.pdf_url ?? null,
					dergipark_url: maxEv.dergipark_url ?? null,
					pdf_present: maxEv.pdf_present,
					value_label:
						maxEv.value_si != null ? `${fmt(maxEv.value_si)} ${maxEv.unit_si ?? 'm'}` : undefined
				}
			: null,
		aggregates: detail.aggregates ?? [],
		observations: observations.items ?? [],
		papers: papers.items ?? [],
		entities: habitat.entities ?? [],
		snapshotHash: detail.data_snapshot_hash ?? habitat.data_snapshot_hash ?? '',
		observationCount: detail.counts?.observations ?? observations.total_count ?? 0,
		paperCount: papers.total_count ?? papers.items?.length ?? 0,
		sceneArchetype: habitat.scene_archetype ?? null,
		overflowCount: typeof habitat.overflow_count === 'number' ? habitat.overflow_count : 0,
		canonicalEntityCount:
			typeof habitat.canonical_entity_count === 'number'
				? habitat.canonical_entity_count
				: (habitat.entities ?? []).length
	};
}


interface WaterBodiesListResponse {
	items?: (WaterBody & {
		observation_count?: number;
		dated_observation_count?: number;
		last_observation_year?: number | null;
	})[];
	total_count?: number;
	truncated?: boolean;
	next_cursor?: number | null;
}

/** Bounded water-body search/list for GlobalNav picker and home filters. */
export async function fetchWaterBodies(
	query = '',
	limit = 8,
	type = ''
): Promise<WaterBodiesListResponse> {
	const bounded = Math.min(50, Math.max(1, Math.trunc(limit)));
	const params = new URLSearchParams({ limit: String(bounded) });
	if (query.trim()) params.set('q', query.trim());
	if (type) params.set('type', type);
	return fetchJson<WaterBodiesListResponse>(`/api/v1/water-bodies?${params.toString()}`);
}

/** Bounded representative card data: detail + habitat endpoints only. */
export async function fetchRepresentativeBody(id: number): Promise<RepresentativeBody> {
	const [detail, habitat] = await Promise.all([
		fetchJson<DetailResponse>(`/api/v1/water-bodies/${id}`),
		fetchJson<HabitatResponse>(`/api/v1/water-bodies/${id}/habitat`).catch(
			() => ({}) as HabitatResponse
		)
	]);
	const entities = habitat.entities ?? [];
	return {
		id: detail.water_body.id,
		name_tr: detail.water_body.name_tr,
		name_en: detail.water_body.name_en ?? null,
		type: detail.water_body.type,
		basin: detail.water_body.basin,
		lat: detail.water_body.lat,
		lon: detail.water_body.lon,
		area_km2: detail.water_body.area_km2,
		observationCount: detail.counts?.observations ?? 0,
		maxDepthM: detail.max_depth_m,
		maxDepthCorroborated: Boolean(detail.max_depth_corroborated),
		sceneArchetype: habitat.scene_archetype ?? null,
		canonicalEntityCount:
			typeof habitat.canonical_entity_count === 'number'
				? habitat.canonical_entity_count
				: entities.length,
		overflowCount: typeof habitat.overflow_count === 'number' ? habitat.overflow_count : 0
	};
}

export async function fetchConflicts(bodyId: number, limit = 50): Promise<ConflictsResponse> {
	const params = new URLSearchParams({ limit: String(Math.min(200, Math.max(1, limit))) });
	return fetchJson<ConflictsResponse>(
		`/api/v1/water-bodies/${bodyId}/conflicts?${params.toString()}`
	);
}

/** Bounded observation evidence rows for a body (KPI leads, not tables). */
export async function fetchBodyObservationRows(bodyId: number, limit = 20, locale: Locale = 'tr'): Promise<EvidenceRow[]> {
	try {
		const data = await fetchJson<{ items?: Observation[] }>(
			`/api/v1/water-bodies/${bodyId}/observations?limit=${Math.min(100, Math.max(1, limit))}`
		);
		return (data.items ?? []).map((item) => observationToEvidence(item, locale));
	} catch {
		return [];
	}
}

/** Flatten conflict groups into separate evidence rows; values are never merged. */
export function conflictsToEvidence(response: ConflictsResponse | null, locale: Locale = 'tr'): EvidenceRow[] {
	const rows: EvidenceRow[] = [];
	for (const group of response?.conflicts ?? []) {
		for (const item of group.values ?? []) {
			const row = observationToEvidence(item, locale);
			if (group.n_distinct_values > 1) {
				row.value_label = `${row.value_label ?? propertyLabel(item.property_key, locale)}${
					group.time_start ? ` · ${group.time_start}` : ''
				}${tIn(locale, 'evidence.conflictSuffix')}`;
			}
			rows.push(row);
		}
	}
	return rows;
}

interface EntityEvidenceItem extends Observation {
	source?: string | null;
	source_label?: string | null;
	pdf_url?: string | null;
	dergipark_url?: string | null;
	pdf_present?: boolean | null;
	year_label?: string | null;
	highlight?: string | null;
	mention_type?: string | null;
	link_scope?: string | null;
	bibliography?: {
		doi?: string | null;
		doi_url?: string | null;
		title?: string | null;
		year?: number | null;
		pdf_url?: string | null;
		dergipark_url?: string | null;
	} | null;
}

type EntityEvidenceResponse = Omit<EntityEvidencePayload, 'items'> & {
	items?: EntityEvidenceItem[];
};

/** Error carrying the HTTP status so drawers can separate 404 (no rows) from real failures. */
export class EvidenceFetchError extends Error {
	status: number;
	constructor(url: string, status: number) {
		super(`${url} → ${status}`);
		this.name = 'EvidenceFetchError';
		this.status = status;
	}
}

/** Fetch the G2-1/G2-2 catalog (slots, zones, depth axis, entities). */
export async function fetchCatalog(bodyId: number): Promise<Catalog> {
	const raw = await fetchJson<unknown>(`/api/v1/water-bodies/${bodyId}/catalog?version=1`);
	assertValidCatalog(raw);
	return raw;
}

function mapEnvEvidenceItem(i: EntityEvidenceItem, locale: Locale = 'tr'): EvidenceRow {
	const valueText =
		i.value_si != null
			? `${propertyLabel(i.property_key, locale)}: ${fmt(i.value_si, locale)} ${i.unit_si ?? ''}`.trim()
			: undefined;
	return {
		paper_id: i.paper_id,
		measurement_id: i.id,
		title: i.title ?? i.bibliography?.title ?? undefined,
		page_no: i.page_no ?? undefined,
		quote_span: i.quote_span ?? undefined,
		extraction_method: i.extraction_method ?? undefined,
		confidence: i.confidence ?? undefined,
		doi: i.bibliography?.doi ?? null,
		doi_url: i.bibliography?.doi_url ?? null,
		evidence_link: i.evidence_link,
		value_label: valueText,
		value_si: i.value_si ?? null,
		unit_si: i.unit_si ?? null,
		property_key: i.property_key ?? null,
		highlight: i.highlight ?? (i.value_si != null ? fmt(i.value_si, locale) : undefined),
		source: i.source ?? 'DergiPark',
		source_label: i.source_label ?? 'DergiPark',
		year_label:
			i.year_label ??
			(i.time_start ? formatMessage('evidence.yearLabel', locale, { year: i.time_start }) : undefined) ??
			(i.bibliography?.year != null ? String(i.bibliography.year) : undefined),
		pdf_url: i.pdf_url ?? i.bibliography?.pdf_url ?? null,
		dergipark_url: i.dergipark_url ?? i.bibliography?.dergipark_url ?? null,
		pdf_present: typeof i.pdf_present === 'boolean' ? i.pdf_present : i.pdf_url == null ? false : true
	};
}

/**
 * Fetch separated entity evidence (values, absence/lab, weak links, GBIF mentions).
 * Throws EvidenceFetchError on HTTP failures so the drawer can show truthful errors.
 */
export async function fetchEntityEvidenceBundle(
	bodyId: number,
	entityKey: string,
	limit = 12,
	locale: Locale = 'tr'
): Promise<EntityEvidenceBundle> {
	const url = `/api/v1/water-bodies/${bodyId}/habitat/entities/${encodeURIComponent(entityKey)}/evidence?limit=${Math.min(50, Math.max(1, limit))}`;
	let data: EntityEvidenceResponse;
	try {
		const res = await fetch(url, { headers: { accept: 'application/json' } });
		if (!res.ok) throw new EvidenceFetchError(url, res.status);
		data = (await res.json()) as EntityEvidenceResponse;
	} catch (error) {
		if (error instanceof EvidenceFetchError) throw error;
		if (error instanceof Error && /→ (\d{3})$/.test(error.message)) {
			const status = Number(error.message.match(/→ (\d{3})$/)?.[1] ?? 500);
			throw new EvidenceFetchError(url, status);
		}
		throw error;
	}
	if (Array.isArray(data.items)) {
		const mappedItems = data.items.slice(0, Math.max(0, Math.min(50, Math.trunc(limit)))).map((item) => mapEnvEvidenceItem(item, locale));
		const sourceLabels = [...new Set(mappedItems.map((r) => r.source_label).filter((v): v is string => Boolean(v)))];
		return {
			entityKey: data.entity_key ?? entityKey,
			kind: data.kind ?? 'environment',
			isEnv: true,
			items: mappedItems,
			presence: [],
			otherMentions: [],
			weakLinks: [],
			occurrences: [],
			sourceLabels: sourceLabels.length ? sourceLabels : ['DergiPark'],
			sourceCount: typeof data.source_count === 'number' ? data.source_count : null,
			agreedCount: typeof data.agreed_count === 'number' ? data.agreed_count : null,
			conflictCount: typeof data.conflict_count === 'number' ? data.conflict_count : null,
			remainingCount:
				typeof (data as { remaining_count?: unknown }).remaining_count === 'number'
					? Number((data as { remaining_count?: unknown }).remaining_count)
					: null,
			truncated: Boolean(data.truncated),
			snapshotHash: typeof data.data_snapshot_hash === 'string' ? data.data_snapshot_hash : null
		};
	}
	return mapEntityEvidencePayload(data as EntityEvidencePayload, limit, locale);
}

export async function fetchEntityEvidence(bodyId: number, entityKey: string, locale: Locale = 'tr'): Promise<EvidenceRow[]> {
	const bundle = await fetchEntityEvidenceBundle(bodyId, entityKey, 4, locale);
	if (bundle.isEnv) return bundle.items;
	return [
		...bundle.presence,
		...bundle.otherMentions,
		...bundle.weakLinks,
		...bundle.occurrences
	];
}

const ZONE_POS: Record<string, { x: number; y: number }> = {
	shore_air: { x: 20, y: 30 },
	littoral: { x: 30, y: 44 },
	surface: { x: 46, y: 52 },
	pelagic: { x: 62, y: 64 },
	benthic: { x: 74, y: 80 },
	basin: { x: 78, y: 88 },
	unproven: { x: 52, y: 48 }
};

const PLATES = [
	'/cards/card-riparian-amphibians-birds.webp',
	'/cards/card-fish-zooplankton-benthos.webp',
	'/cards/card-phytoplankton-macrophytes.webp',
	'/cards/card-basin-geomorphology-pressures.webp'
];

/** Sane aggregate range for a property, or null when missing/polluted. */
function saneRange(lake: LakeData, property: string, locale: Locale = 'tr'): string {
	const range = SANE_RANGES[property];
	const agg = lake.aggregates.find((a) => a.property_key === property);
	if (!agg || agg.min_value == null || agg.max_value == null) return tIn(locale, 'common.missingValue');
	if (range && (agg.min_value < range[0] || agg.max_value > range[1])) return tIn(locale, 'common.missingValue');
	const unit = property === 'temperature' ? ' °C' : property === 'dissolved_oxygen' ? ' mg/L' : '';
	return agg.min_value === agg.max_value ? `${fmt(agg.min_value, locale)}${unit}` : `${fmt(agg.min_value, locale)}–${fmt(agg.max_value, locale)}${unit}`;
}

function envProperty(entityKey: string): string | null {
	if (entityKey === 'env:ph') return 'ph';
	if (entityKey === 'env:temperature') return 'temperature';
	if (entityKey === 'env:dissolved_oxygen') return 'dissolved_oxygen';
	return null;
}

/**
 * Diorama hotspots from real habitat entities: deduplicated by key,
 * zone-positioned, capped at 5. Falls back to one evidence hotspot built
 * from the lake's deepest-depth evidence (or first observation) so a
 * placard always opens on real data.
 */
const ZONE_BADGE_KEYS: Record<string, DictionaryKey> = {
	shore_air: 'hotspot.zoneShoreAir',
	littoral: 'hotspot.zoneLittoral',
	surface: 'hotspot.zoneSurface',
	pelagic: 'hotspot.zonePelagic',
	benthic: 'hotspot.zoneBenthic',
	basin: 'hotspot.zoneBasin',
	unproven: 'hotspot.zoneEvidence'
};

function localizeZoneBadge(zone: string, locale: Locale): string {
	return tIn(locale, ZONE_BADGE_KEYS[zone] ?? 'hotspot.zoneEvidence');
}

export function buildHotspots(lake: LakeData, locale: Locale = 'tr'): Hotspot[] {
	const seen = new Set<string>();
	const unique: HabitatEntity[] = [];
	for (const e of lake.entities) {
		if (seen.has(e.key)) continue;
		seen.add(e.key);
		unique.push(e);
	}
	const picked = unique.slice(0, 5);
	if (picked.length > 0) {
		return picked.map((e, i) => {
			const pos = ZONE_POS[e.zone] ?? ZONE_POS.unproven;
			const prop = envProperty(e.key);
			const metrics: Metric[] = [];
			if (prop) metrics.push({ label: propertyLabel(prop, locale), value: saneRange(lake, prop, locale) });
			metrics.push({
				label: tIn(locale, 'hotspot.deepest'),
				value: lake.maxDepthM != null ? `${fmt(lake.maxDepthM, locale)} m` : tIn(locale, 'common.missingValue')
			});
			if (e.evidence_count != null)
				metrics.push({ label: tIn(locale, 'hotspot.evidenceRows'), value: formatInteger(e.evidence_count, locale) });
			return {
				id: `hs-${i}-${e.key.replace(/[^a-z0-9]+/gi, '-')}`,
				entityKey: e.key,
				x: Math.min(88, pos.x + (i % 3) * 3),
				y: Math.min(90, pos.y + (i % 2) * 4),
				zoneBadge: localizeZoneBadge(e.zone, locale),
				title: habitatEntityName(e, locale),
				latin: e.scientific_name ?? '',
				plate: PLATES[i % PLATES.length],
				plateAlt: `${e.name_tr} specimen plate`,
				metrics,
				fieldNote: formatMessage('hotspot.fieldNote', locale, { lake: lake.body.name_tr, kind: e.kind, zone: e.zone }),
				evidence: [],
				badgeLabel: e.badge_label ?? '',
				isPlaceholder: Boolean(e.is_placeholder),
				evidenceCount: e.evidence_count ?? undefined
			};
		});
	}
	const obs = lake.observations[0];
	const ev: EvidenceRow[] = [];
	if (lake.maxDepthEvidence) ev.push(lake.maxDepthEvidence);
	else if (obs)
		ev.push({
			paper_id: obs.paper_id,
			title: obs.title ?? undefined,
			page_no: obs.page_no ?? undefined,
			quote_span: obs.quote_span ?? undefined,
			extraction_method: obs.extraction_method ?? undefined,
			confidence: obs.confidence ?? undefined,
			evidence_link: obs.evidence_link,
			value_label:
				obs.value_si != null
					? `${propertyLabel(obs.property_key, locale)}: ${fmt(obs.value_si, locale)} ${obs.unit_si ?? ''}`.trim()
					: undefined
		});
	return [
		{
			id: 'hs-kanit',
			entityKey: null,
			x: 52,
			y: 52,
			zoneBadge: tIn(locale, 'hotspot.zoneEvidence'),
			title: obs ? propertyLabel(obs.property_key, locale) : tIn(locale, 'hotspot.evidenceMeasurement'),
			latin: obs?.property_key ?? '',
			plate: PLATES[0],
			plateAlt: tIn(locale, 'hotspot.plateAlt'),
			metrics: [
				{ label: tIn(locale, 'hotspot.deepest'), value: lake.maxDepthM != null ? `${fmt(lake.maxDepthM, locale)} m` : tIn(locale, 'common.missingValue') },
				{ label: tIn(locale, 'hotspot.phRange'), value: saneRange(lake, 'ph', locale) },
				{ label: tIn(locale, 'hotspot.observation'), value: formatInteger(lake.observationCount, locale) }
			],
			fieldNote: formatMessage('hotspot.fallbackNote', locale, { lake: lake.body.name_tr }),
			evidence: ev,
			badgeLabel: '',
			isPlaceholder: false
		}
	];
}

export async function fetchTemporal(
	bodyId: number,
	property: string,
	fromYear?: number | null,
	toYear?: number | null,
	signal?: AbortSignal
): Promise<TemporalResponse> {
	const params = new URLSearchParams({ property, limit: '500' });
	if (fromYear != null) params.set('from_year', String(fromYear));
	if (toYear != null) params.set('to_year', String(toYear));
	return fetchJson<TemporalResponse>(
		`/api/v1/water-bodies/${bodyId}/temporal?${params.toString()}`,
		8000,
		signal
	);
}

export async function fetchDepthProfile(
	bodyId: number,
	property: string,
	signal?: AbortSignal
): Promise<DepthProfileResponse> {
	return fetchJson<DepthProfileResponse>(
		`/api/v1/water-bodies/${bodyId}/depth-profile?property=${encodeURIComponent(property)}&limit=500`,
		8000,
		signal
	);
}

export async function fetchProvenance(measurementId: number): Promise<ProvenanceResponse> {
	return fetchJson<ProvenanceResponse>(`/api/v1/measurements/${measurementId}/provenance`);
}

export async function fetchOverview(): Promise<OverviewResponse> {
	return fetchJson<OverviewResponse>('/api/v1/atlas/overview', 15000);
}

/** Bounded home summary counts for the `/` Keşfet hero. */
export async function fetchHomeSummary(): Promise<HomeSummaryResponse> {
	return fetchJson<HomeSummaryResponse>('/api/v1/home/summary', 10000);
}

export async function fetchCoverage(limit = 24): Promise<CoverageResponse> {
	return fetchJson<CoverageResponse>(`/api/v1/atlas/coverage?limit=${limit}`, 15000);
}

export async function fetchAtlasCompare(bodies: number[], property: string): Promise<AtlasCompareResponse> {
	return fetchJson<AtlasCompareResponse>(
		`/api/v1/atlas/compare?bodies=${bodies.join(',')}&property=${encodeURIComponent(property)}`,
		15000
	);
}

/** Evidence rows for a body+property, for drawer lists (KPI/compare clicks). */
export async function fetchObservationRows(bodyId: number, property: string, limit = 20, locale: Locale = 'tr'): Promise<EvidenceRow[]> {
	try {
		const data = await fetchJson<{ items?: Observation[] }>(
			`/api/v1/water-bodies/${bodyId}/observations?property=${encodeURIComponent(property)}&limit=${limit}`
		);
		return (data.items ?? []).map((item) => observationToEvidence(item, locale));
	} catch {
		return [];
	}
}

/** Evidence rows across the atlas (bounded) for KPI / catalogue drawers. */
export async function fetchGlobalEvidence(limit = 20, property = '', locale: Locale = 'tr'): Promise<EvidenceRow[]> {
	try {
		const params = new URLSearchParams({ limit: String(limit) });
		if (property) params.set('property', property);
		const data = await fetchJson<{ items?: Observation[] }>(`/api/v1/observations?${params.toString()}`);
		return (data.items ?? []).map((item) => observationToEvidence(item, locale));
	} catch {
		return [];
	}
}

export function observationToEvidence(i: Observation, locale: Locale = 'tr'): EvidenceRow {
	return {
		paper_id: i.paper_id,
		measurement_id: i.id,
		title: i.title ?? undefined,
		page_no: i.page_no ?? undefined,
		quote_span: i.quote_span ?? undefined,
		extraction_method: i.extraction_method ?? undefined,
		confidence: i.confidence ?? undefined,
		evidence_link: i.evidence_link,
		pdf_url: i.pdf_url ?? null,
		dergipark_url: i.dergipark_url ?? null,
		pdf_present: i.pdf_present ?? undefined,
		value_label:
			i.value_si != null
				? `${propertyLabel(i.property_key, locale)}: ${fmt(i.value_si, locale)} ${i.unit_si ?? ''}`.trim()
				: undefined,
		value_si: i.value_si ?? null,
		unit_si: i.unit_si ?? null,
		property_key: i.property_key ?? null,
		highlight: i.value_si != null ? fmt(i.value_si, locale) : undefined,
		source: 'DergiPark',
		source_label: 'DergiPark',
		year_label: i.time_start ? formatMessage('evidence.yearLabel', locale, { year: i.time_start }) : undefined
	};
}

/** Convert a temporal chart point into an evidence row (concrete chain fields only). */
export function temporalPointToEvidence(p: TemporalPoint, locale: Locale = 'tr'): EvidenceRow {
	return {
		paper_id: p.paper_id,
		measurement_id: p.id,
		title: p.title ?? undefined,
		page_no: p.page_no ?? undefined,
		quote_span: p.quote_span ?? undefined,
		extraction_method: p.extraction_method ?? undefined,
		confidence: p.confidence ?? undefined,
		evidence_link: p.evidence_link,
		pdf_url: p.pdf_url ?? null,
		dergipark_url: p.dergipark_url ?? null,
		pdf_present: p.pdf_present ?? undefined,
		value_label: `${propertyLabel(p.property_key, locale)}: ${fmt(p.value_si, locale)} ${p.unit_si ?? ''}`.trim(),
		value_si: p.value_si,
		unit_si: p.unit_si ?? null,
		property_key: p.property_key ?? null,
		highlight: fmt(p.value_si, locale),
		source: 'DergiPark',
		source_label: 'DergiPark',
		year_label: formatMessage('evidence.yearLabel', locale, { year: p.year })
	};
}

/** Convert a depth-profile point into an evidence row (keeps proven depth link separate). */
export function depthPointToEvidence(p: DepthPoint, locale: Locale = 'tr'): EvidenceRow {
	return {
		...temporalPointToEvidence(p, locale),
		year_label: p.time_start ? formatMessage('evidence.yearLabel', locale, { year: p.time_start }) : undefined,
		value_label: `${propertyLabel(p.property_key, locale)}: ${fmt(p.value_si, locale)} ${p.unit_si ?? ''} @ ${fmt(p.depth_m, locale)} m`.trim()
	};
}

/** DOI lookup from the lake's fetched paper list (never invented). */
export function paperDoi(lake: LakeData, paperId?: number): { doi?: string | null; doi_url?: string | null; year?: number | null } {
	const p = lake.papers.find((x) => x.paper_id === paperId);
	return p ? { doi: p.doi, doi_url: p.doi_url, year: p.year } : {};
}
