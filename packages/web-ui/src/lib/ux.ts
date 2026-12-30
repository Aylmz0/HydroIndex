/**
 * Pure mapping helpers for the G2-5 UX/IA refresh (Home Discover, KPI strip,
 * LakeCharts, HabitatGuide). No DOM or fetch access: Node 24 tests import this
 * module directly, and Svelte components share the same mapping.
 */

export interface GuideEntityLike {
	key: string;
	kind: string;
	zone: string;
	name_tr: string;
	scientific_name?: string | null;
	badge_label?: string | null;
	evidence_count?: number | null;
	sparse?: boolean;
}

export type HabitatLayerFilter =
	| 'all'
	| 'K0'
	| 'K1'
	| 'K2'
	| 'K3'
	| 'measurements'
	| 'unproven';

export const HABITAT_FILTERS: readonly { id: HabitatLayerFilter; label: string }[] = [
	{ id: 'all', label: 'Tümü' },
	{ id: 'K0', label: 'K0 Kıyı & Yüzey' },
	{ id: 'K1', label: 'K1 Üst Su' },
	{ id: 'K2', label: 'K2 Orta Su' },
	{ id: 'K3', label: 'K3 Dip' },
	{ id: 'measurements', label: 'Kanıtlı Ölçümler' },
	{ id: 'unproven', label: 'Bölgesi kanıtlanmamış' }
];

const K0_ZONES = new Set(['shore_air', 'littoral', 'surface']);
const K3_ZONES = new Set(['benthic', 'basin']);

/** Map a real API entity into the Gate 1 §3.2 habitat filter buckets. */
export function matchesHabitatFilter(entity: GuideEntityLike, filter: HabitatLayerFilter): boolean {
	if (filter === 'all') return true;
	const zone = entity.zone || 'unproven';
	if (filter === 'measurements') return entity.kind === 'environment';
	if (filter === 'K0') return K0_ZONES.has(zone);
	if (filter === 'K1' || filter === 'K2') return zone === 'pelagic';
	if (filter === 'K3') return K3_ZONES.has(zone);
	if (filter === 'unproven') return zone === 'unproven' || (!K0_ZONES.has(zone) && !K3_ZONES.has(zone) && zone !== 'pelagic');
	return false;
}

/** Filter real habitat entities by layer; empty result stays empty (no invented taxa). */
export function filterGuideEntities<T extends GuideEntityLike>(
	entities: readonly T[],
	filter: HabitatLayerFilter
): T[] {
	return entities.filter((entity) => matchesHabitatFilter(entity, filter));
}

/** Turkish display label for API `scene_archetype` values (never raw tokens). */
export const ARCHETYPE_LABELS_TR: Record<string, string> = {
	lake: 'Göl',
	soda_lake: 'Sodalı göl',
	reservoir: 'Baraj',
	wetland: 'Sulak alan',
	river: 'Akarsu',
	sea: 'Deniz'
};

export function archetypeLabel(archetype: string | null | undefined, fallbackType?: string | null): string {
	const token = archetype || fallbackType || '';
	return ARCHETYPE_LABELS_TR[token] ?? 'Su kütlesi';
}

/** Short truthful depth label for home cards: only corroborated values are metrics. */
export function depthSummaryLabel(
	maxDepthM: number | null | undefined,
	corroborated: boolean | null | undefined
): string {
	if (maxDepthM == null || !corroborated) return 'Derinlik kaydı yok';
	const rounded = Math.round(maxDepthM * 10) / 10;
	return `${String(rounded).replace('.', ',')} m · kanıtlı`;
}

/** Human count formatting for Turkish UI (dot thousands separator). */
export function formatCountTr(value: number | null | undefined): string {
	if (value == null || !Number.isFinite(value)) return '—';
	return Math.trunc(value).toLocaleString('tr-TR');
}

/**
 * Parse a bounded, de-duplicated id list from a URL query value
 * (`?ids=1,40,4`). Invalid tokens are dropped; order is preserved and at
 * most `max` ids survive (the compare view accepts 2–6).
 */
export function parseIdList(raw: string | null | undefined, max = 6): number[] {
	if (!raw) return [];
	const seen = new Set<number>();
	const out: number[] = [];
	for (const token of raw.split(',')) {
		const id = Number(token.trim());
		if (!Number.isInteger(id) || id <= 0 || seen.has(id)) continue;
		seen.add(id);
		out.push(id);
		if (out.length >= max) break;
	}
	return out;
}

/** Canonical `/karsilastir` query for the current selection (`?ids=…&prop=…`). */
export function buildCompareQuery(ids: readonly number[], prop: string | null | undefined): string {
	const params = new URLSearchParams();
	const unique = [...new Set(ids.filter((id) => Number.isInteger(id) && id > 0))].slice(0, 6);
	if (unique.length) params.set('ids', unique.join(','));
	if (prop) params.set('prop', prop);
	const query = params.toString();
	return query ? `?${query}` : '';
}

/** Canonical `/sular/[id]` query for the active chart property (`?prop=…`). */
export function buildPropQuery(prop: string | null | undefined): string {
	return prop ? `?prop=${encodeURIComponent(prop)}` : '';
}

/** Read one query parameter from a location search string (`''` when absent). */
export function queryParam(search: string, key: string): string | null {
	try {
		return new URLSearchParams(search).get(key);
	} catch {
		return null;
	}
}

/**
 * Readout shown before a chart point is clicked (hover/focus): exact value,
 * unit, year/depth, and the conflict/outlier marker status. Values are never
 * averaged; the status words mirror the marker legend.
 */
export function pointReadout(
	property: string,
	value: number | null | undefined,
	unit: string | null | undefined,
	position: string,
	flags: { conflict?: boolean; outlier?: boolean } = {}
): string {
	const formatted =
		value == null
			? 'kayıtta yok'
			: `${String(Math.round(value * 100) / 100).replace('.', ',')}${unit ? ` ${unit}` : ''}`;
	const status = [flags.conflict ? 'çelişkili kaynak' : '', flags.outlier ? 'uç değer' : '']
		.filter(Boolean)
		.join(' · ');
	return `${property}: ${formatted}${position ? ` · ${position}` : ''}${status ? ` · ${status}` : ''}`;
}
