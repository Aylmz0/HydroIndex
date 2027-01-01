/**
 * Pure mapping helpers for the G2-5 UX/IA refresh (Home Discover, KPI strip,
 * LakeCharts, HabitatGuide). No DOM or fetch access: Node 24 tests import this
 * module directly, and Svelte components share the same mapping.
 */

import { formatDecimal, formatInteger, tIn, type DictionaryKey, type Locale } from './i18n/index.ts';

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

const HABITAT_FILTER_KEYS: Record<HabitatLayerFilter, DictionaryKey> = {
	all: 'habitat.all',
	K0: 'habitat.K0',
	K1: 'habitat.K1',
	K2: 'habitat.K2',
	K3: 'habitat.K3',
	measurements: 'habitat.measurements',
	unproven: 'habitat.unproven'
};

export const HABITAT_FILTERS: readonly { id: HabitatLayerFilter; label: string }[] = (
	Object.keys(HABITAT_FILTER_KEYS) as HabitatLayerFilter[]
).map((id) => ({ id, label: tIn('tr', HABITAT_FILTER_KEYS[id]) }));

export function habitatFilterLabel(id: HabitatLayerFilter, locale: Locale = 'tr'): string {
	return tIn(locale, HABITAT_FILTER_KEYS[id]);
}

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

const ARCHETYPE_KEYS: Record<string, DictionaryKey> = {
	lake: 'archetypes.lake',
	soda_lake: 'archetypes.soda_lake',
	reservoir: 'archetypes.reservoir',
	wetland: 'archetypes.wetland',
	river: 'archetypes.river',
	sea: 'archetypes.sea'
};

/** Display label for API `scene_archetype` values (never raw tokens). */
export const ARCHETYPE_LABELS_TR: Record<string, string> = Object.fromEntries(
	Object.entries(ARCHETYPE_KEYS).map(([token, key]) => [token, tIn('tr', key)])
);

export function archetypeLabel(
	archetype: string | null | undefined,
	fallbackType?: string | null,
	locale: Locale = 'tr'
): string {
	const token = archetype || fallbackType || '';
	const key = ARCHETYPE_KEYS[token];
	return tIn(locale, key ?? 'ux.waterBody');
}

/** Short truthful depth label for home cards: only corroborated values are metrics. */
export function depthSummaryLabel(
	maxDepthM: number | null | undefined,
	corroborated: boolean | null | undefined,
	locale: Locale = 'tr'
): string {
	if (maxDepthM == null || !corroborated) return tIn(locale, 'home.evidenceDepthMissing');
	const depth = formatDecimal(Math.round(maxDepthM * 10) / 10, locale, { maximumFractionDigits: 1 });
	return `${depth} m${tIn(locale, 'ux.depthEvidenced')}`;
}

/** Human count formatting for Turkish UI (dot thousands separator). */
export function formatCountTr(value: number | null | undefined): string {
	return formatCount(value, 'tr');
}

/** Locale-aware integer count formatting (em dash when missing). */
export function formatCount(value: number | null | undefined, locale: Locale = 'tr'): string {
	if (value == null || !Number.isFinite(value)) return '—';
	return formatInteger(Math.trunc(value), locale);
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
	flags: { conflict?: boolean; outlier?: boolean } = {},
	locale: Locale = 'tr'
): string {
	const formatted =
		value == null
			? tIn(locale, 'common.missingValue')
			: `${formatDecimal(Math.round(value * 100) / 100, locale, { maximumFractionDigits: 2 })}${unit ? ` ${unit}` : ''}`;
	const status = [
		flags.conflict ? tIn(locale, 'common.conflictSources') : '',
		flags.outlier ? tIn(locale, 'charts.statusOutlier') : ''
	]
		.filter(Boolean)
		.join(' · ');
	return `${property}: ${formatted}${position ? ` · ${position}` : ''}${status ? ` · ${status}` : ''}`;
}
