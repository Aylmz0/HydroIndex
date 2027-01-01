/**
 * Pure evidence-chain helpers for G2-6 (drawer, KPI, charts, habitat guide).
 *
 * Everything here is deterministic and DOM-free so Node 24's native TS runner
 * can test conflict counters, source labels, PDF/evidence links, quote
 * highlighting and outlier disclosure without a browser. Values are never
 * averaged or merged; compatible/conflict counts are derived from equal
 * canonical values only.
 */

import type { EvidenceRow } from './entityEvidence.ts';
import { tIn, type Locale } from './i18n/dictionary.ts';

/** Sane measurement ranges (unit-conversion garbage outside is disclosed, never hidden). */
export const SANE_RANGES: Record<string, [number, number]> = {
	ph: [0, 14],
	temperature: [-2, 45],
	dissolved_oxygen: [0, 25],
	depth: [0, 1000]
};

export function isOutlierValue(property: string | null | undefined, value: number | null | undefined): boolean {
	if (!property || value == null || !Number.isFinite(value)) return false;
	const range = SANE_RANGES[property];
	if (!range) return false;
	return value < range[0] || value > range[1];
}

export interface ConflictSummary {
	total: number;
	compatible: number;
	conflict: number;
}

type ValueLike = {
	value_si?: number | null;
	value?: unknown;
	value_label?: string;
	property_key?: string | null;
	unit_si?: string | null;
};

/**
 * Canonical conflict key: rows are comparable only within the same
 * property_key + unit_si. Conductivity (mS/cm) and salinity (‰) inside
 * `env:conductivity_salinity` must never be flagged as conflicting values.
 */
function scopeKey(row: ValueLike): string {
	return `${row.property_key ?? ''}\u0000${row.unit_si ?? ''}`;
}

function canonicalKey(row: ValueLike, index: number): string {
	const scope = scopeKey(row);
	if (row.value_si != null && Number.isFinite(Number(row.value_si))) {
		return `${scope}\u0000n:${Number(row.value_si).toFixed(6)}`;
	}
	if (typeof row.value === 'number' && Number.isFinite(row.value)) {
		return `${scope}\u0000n:${row.value.toFixed(6)}`;
	}
	if (typeof row.value === 'string' && row.value.trim() !== '') {
		const n = Number(row.value.replace(',', '.'));
		if (Number.isFinite(n)) return `${scope}\u0000n:${n.toFixed(6)}`;
		return `${scope}\u0000s:${row.value.trim()}`;
	}
	if (row.value_label) return `${scope}\u0000l:${row.value_label}`;
	return `${scope}\u0000i:${index}`;
}

/** Value-bucket counts per property_key+unit_si scope. */
function scopedCounts(rows: readonly ValueLike[]): Map<string, Map<string, number>> {
	const scopes = new Map<string, Map<string, number>>();
	rows.forEach((row, index) => {
		const scope = scopeKey(row);
		let counts = scopes.get(scope);
		if (!counts) {
			counts = new Map<string, number>();
			scopes.set(scope, counts);
		}
		const key = canonicalKey(row, index);
		counts.set(key, (counts.get(key) ?? 0) + 1);
	});
	return scopes;
}

function splitCounts(counts: Map<string, number>): {
	distinct: number;
	max: number;
	maxima: number;
} {
	const distinct = counts.size;
	const max = distinct ? Math.max(...counts.values()) : 0;
	const maxima = [...counts.values()].filter((n) => n === max).length;
	return { distinct, max, maxima };
}

/**
 * Summarize sources in one contradiction group as "N kaynak · M uyumlu · K çelişkili".
 *
 * A value held by a unique majority is compatible; unique-value rows are
 * conflicting. A tie between value buckets has no agreement (M=0, K=N) and a
 * single-value set is fully compatible. Rows are compared only within their
 * own property_key + unit_si scope, so conductivity and salinity rows are both
 * compatible rather than falsely conflicting.
 */
export function summarizeConflictRows(rows: readonly ValueLike[]): ConflictSummary {
	const total = rows.length;
	if (total === 0) return { total: 0, compatible: 0, conflict: 0 };
	let compatible = 0;
	for (const counts of scopedCounts(rows).values()) {
		const scopeTotal = [...counts.values()].reduce((sum, n) => sum + n, 0);
		const { distinct, max, maxima } = splitCounts(counts);
		if (distinct <= 1) compatible += scopeTotal;
		else if (maxima === 1) compatible += max;
	}
	return { total, compatible, conflict: total - compatible };
}

/** Whether one row belongs to the agreeing majority of its property/unit group. */
export function isCompatibleRow(row: ValueLike, rows: readonly ValueLike[]): boolean {
	const index = rows.indexOf(row);
	if (index < 0) return false;
	return withConflictStatus(rows)[index].status === 'compatible';
}

/** Derived group rows with their compatible/conflict status attached per property/unit scope. */
export function withConflictStatus<T extends ValueLike>(
	rows: readonly T[]
): Array<{ row: T; status: 'compatible' | 'conflict' }> {
	const scopes = scopedCounts(rows);
	return rows.map((row, index) => {
		const counts = scopes.get(scopeKey(row));
		if (!counts) return { row, status: 'conflict' as const };
		const { distinct, max, maxima } = splitCounts(counts);
		let compatible: boolean;
		if (distinct <= 1) compatible = true;
		else if (maxima > 1) compatible = false;
		else compatible = (counts.get(canonicalKey(row, index)) ?? 0) === max;
		return { row, status: compatible ? 'compatible' : 'conflict' };
	});
}

export interface EvidencePropertyGroup<T extends ValueLike = ValueLike> {
	key: string;
	propertyKey: string | null;
	unitSi: string | null;
	rows: T[];
	summary: ConflictSummary;
	statusRows: Array<{ row: T; status: 'compatible' | 'conflict' }>;
}

/**
 * Split rows into separated per-property sections (property_key + unit_si).
 * Each section carries its own honest conflict summary; no cross-property
 * conflict badge or counter is produced by grouping.
 */
export function groupEvidenceRowsByProperty<T extends ValueLike>(
	rows: readonly T[]
): EvidencePropertyGroup<T>[] {
	const groups = new Map<
		string,
		{ propertyKey: string | null; unitSi: string | null; rows: T[] }
	>();
	for (const row of rows) {
		const propertyKey = row.property_key ?? null;
		const unitSi = row.unit_si ?? null;
		const key = `${propertyKey ?? ''}\u0000${unitSi ?? ''}`;
		const existing = groups.get(key);
		if (existing) existing.rows.push(row);
		else groups.set(key, { propertyKey, unitSi, rows: [row] });
	}
	return [...groups.entries()].map(([key, group]) => ({
		key,
		propertyKey: group.propertyKey,
		unitSi: group.unitSi,
		rows: group.rows,
		summary: summarizeConflictRows(group.rows),
		statusRows: withConflictStatus(group.rows)
	}));
}

/** Display source label: DergiPark for article rows, GBIF for occurrence-only rows. */
export function evidenceSourceLabel(row: Pick<EvidenceRow, 'source' | 'source_label' | 'paper_id'>): string {
	const explicit = row.source_label ?? row.source;
	if (explicit) return explicit;
	return row.paper_id != null ? 'DergiPark' : 'GBIF';
}

const CONTROL_OR_SPACE_RE = /[\u0000-\u0020\u007f\\]/;

/**
 * Strict allowlist parser for evidence hrefs (Parse, Don't Validate).
 *
 * Accepts only absolute http(s) URLs with a host and no embedded credentials,
 * or same-origin paths that are not protocol-relative and not raw `/api/...`
 * JSON endpoints. `file:`, `sqlite:`, `modeled:`, `hydroindex-artifact:`,
 * `javascript:`, `data:` and malformed values fail closed to null.
 */
export function parseEvidenceHref(value: unknown): string | null {
	if (typeof value !== 'string') return null;
	const text = value.trim();
	if (!text || CONTROL_OR_SPACE_RE.test(text)) return null;
	if (text.startsWith('/')) {
		if (
			text.startsWith('//') ||
			text.startsWith('/api/') ||
			text.startsWith('/makaleler/')
		) {
			return null;
		}
		return text;
	}
	let parsed: URL;
	try {
		parsed = new URL(text);
	} catch {
		return null;
	}
	if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null;
	if (!parsed.hostname || parsed.username || parsed.password) return null;
	return text;
}

/** True when a value is an allowlisted navigable evidence href. */
export function isSafeEvidenceHref(href: string | null | undefined): boolean {
	return parseEvidenceHref(href) !== null;
}

/** True for absolute http(s) links that should open in a new tab. */
export function isExternalEvidenceHref(href: string | null | undefined): boolean {
	return typeof href === 'string' && /^https?:\/\//i.test(href);
}

function withEvidencePage(href: string, pageNo: number | null | undefined): string {
	if (typeof pageNo === 'number' && Number.isInteger(pageNo) && pageNo > 0) {
		return `${href.split('#', 1)[0]}#page=${pageNo}`;
	}
	return href;
}

/**
 * "Makaleyi gör" target: validated DergiPark PDF URL with `#page=N` when
 * positive, else the DergiPark article page. Never synthesizes `/pdf/{id}`.
 */
export function evidencePdfHref(row: {
	paper_id?: number | null;
	page_no?: number | null;
	pdf_url?: string | null;
	dergipark_url?: string | null;
	pdf_present?: boolean | null;
}): string | null {
	const pdf = parseEvidenceHref(row.pdf_url);
	if (pdf) return withEvidencePage(pdf, row.page_no ?? null);
	const article = parseEvidenceHref(row.dergipark_url);
	if (article) return article;
	return null;
}

/**
 * "Kanıtı incele" target: validated DergiPark article URL, else an already
 * safe external source record (GBIF/DOI/provenance docs). Legacy
 * `/makaleler/{id}` and raw `/api/...` links are never emitted.
 */
export function evidenceArticleHref(row: {
	paper_id?: number | null;
	measurement_id?: number | null;
	evidence_link?: string | null;
	dergipark_url?: string | null;
}): string | null {
	const dergipark = parseEvidenceHref(row.dergipark_url);
	if (dergipark) return dergipark;
	const link = parseEvidenceHref(row.evidence_link);
	if (!link) return null;
	if (link.startsWith('/pdf/')) return null;
	return link;
}

/** Human-visible link label without raw technical tokens. */
export function evidenceArticleLinkLabel(
	row: {
		paper_id?: number | null;
		source_label?: string | null;
		source?: string | null;
		source_link_label?: string | null;
	},
	locale: Locale = 'tr'
): string {
	if (row.source_link_label) return row.source_link_label;
	if (row.paper_id != null) return tIn(locale, 'evidence.inspect');
	if (row.source_label === 'GBIF' || row.source === 'GBIF') return tIn(locale, 'evidence.inspectGbif');
	return tIn(locale, 'evidence.inspectSource');
}

/** Split a quote around the row's value/highlight so it renders inside <mark>. */
export function highlightParts(
	quote: string,
	highlight: string | null | undefined
): [string, string, string] | null {
	if (!highlight) return null;
	const needle = highlight.trim();
	if (!needle) return null;
	const at = quote.indexOf(needle);
	if (at < 0) return null;
	return [quote.slice(0, at), needle, quote.slice(at + needle.length)];
}
