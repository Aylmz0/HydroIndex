/**
 * Pure mapping for the G2-1 habitat entity evidence contract (#57 review).
 *
 * ``env:*`` entities return ``items`` (measurement rows); ``feature:*``,
 * ``trait:*`` and ``taxon:*`` entities return four separate row groups.
 * This module maps the non-env groups into the shared EvidenceRow shape and
 * keeps the evidence chain intact: source/source_label (DergiPark vs GBIF),
 * paper_id, page_no, quote_span, extraction_method and evidence_link.
 */

import { parseEvidenceHref } from './evidence.ts';
import { tIn, type Locale } from './i18n/dictionary.ts';
import { formatDecimal } from './i18n/format.ts';

export interface EvidenceRow {
	measurement_id?: number;
	year_label?: string;
	paper_id?: number;
	title?: string;
	page_no?: number;
	quote_span?: string;
	extraction_method?: string;
	confidence?: number;
	doi?: string | null;
	doi_url?: string | null;
	evidence_link?: string;
	value_label?: string;
	source?: string;
	source_label?: string;
	value_si?: number | null;
	unit_si?: string | null;
	property_key?: string | null;
	highlight?: string;
	pdf_url?: string | null;
	dergipark_url?: string | null;
	pdf_present?: boolean;
	source_link_label?: string;
	mention_type?: string;
	link_scope?: string;
	relation?: string;
	/** Twin provenance-only row: dataset/resolution/license note instead of a paper quote. */
	provenance_note?: string;
}

export interface EntityEvidenceRow {
	feature_id?: unknown;
	trait_id?: unknown;
	trait_key?: unknown;
	feature_key?: unknown;
	mention_id?: unknown;
	year_label?: unknown;
	doi?: unknown;
	doi_url?: unknown;
	source?: unknown;
	source_label?: unknown;
	paper_id?: unknown;
	title?: unknown;
	page_no?: unknown;
	quote_span?: unknown;
	extraction_method?: unknown;
	confidence?: unknown;
	evidence_link?: unknown;
	value_label?: unknown;
	bibliography?: {
		doi?: unknown;
		doi_url?: unknown;
		title?: unknown;
		year?: unknown;
		pdf_url?: unknown;
		dergipark_url?: unknown;
	} | null;
	source_record_url?: unknown;
	scientific_name?: unknown;
	event_date?: unknown;
	license_id?: unknown;
	occurrence_id?: unknown;
	mention_type?: unknown;
	link_scope?: unknown;
	value_si?: unknown;
	unit_si?: unknown;
	property_key?: unknown;
	pdf_url?: unknown;
	dergipark_url?: unknown;
	pdf_present?: unknown;
}

export interface EntityEvidencePayload {
	entity_key?: string;
	kind?: string | null;
	remaining_count?: number;
	items?: EntityEvidenceRow[] | null;
	presence_rows?: EntityEvidenceRow[] | null;
	other_mention_rows?: EntityEvidenceRow[] | null;
	weak_links?: EntityEvidenceRow[] | null;
	occurrence_rows?: EntityEvidenceRow[] | null;
	source_labels?: string[] | null;
	source_count?: number | null;
	agreed_count?: number | null;
	conflict_count?: number | null;
	truncated?: boolean;
	data_snapshot_hash?: string;
}

/** Separated entity evidence: values, absence/lab records and weak same_paper links never mix. */
export interface EntityEvidenceBundle {
	entityKey: string;
	kind: string | null;
	isEnv: boolean;
	items: EvidenceRow[];
	presence: EvidenceRow[];
	otherMentions: EvidenceRow[];
	weakLinks: EvidenceRow[];
	occurrences: EvidenceRow[];
	sourceLabels: string[];
	sourceCount: number | null;
	agreedCount: number | null;
	conflictCount: number | null;
	remainingCount: number | null;
	truncated: boolean;
	snapshotHash: string | null;
}

/** Hard cap on rows rendered by the drawer/placard (matches the API limit). */
export const ENTITY_EVIDENCE_ROW_CAP = 4;

function text(value: unknown): string | undefined {
	if (typeof value !== 'string') return undefined;
	const trimmed = value.trim();
	return trimmed ? trimmed : undefined;
}

function numeric(value: unknown): number | undefined {
	if (typeof value === 'number' && Number.isFinite(value)) return value;
	if (typeof value === 'string' && value.trim() !== '') {
		const n = Number(value);
		if (Number.isFinite(n)) return n;
	}
	return undefined;
}

function formatNumber(value: number, locale: Locale = 'tr'): string {
	return formatDecimal(value, locale, { maximumFractionDigits: 2 });
}

function rowSourceLabel(row: EntityEvidenceRow, paperId: number | undefined): string | undefined {
	const explicit = text(row.source_label) ?? text(row.source);
	if (explicit) return explicit;
	// Feature/trait artifact rows come from DergiPark articles even when the
	// endpoint omits the explicit label; GBIF occurrence rows always carry it.
	return paperId != null ? 'DergiPark' : undefined;
}

function mapNonEnvRow(row: EntityEvidenceRow, locale: Locale = 'tr'): EvidenceRow {
	const paperId = numeric(row.paper_id);
	const bibliography = row.bibliography ?? null;
	const isOccurrence =
		row.occurrence_id != null || (paperId == null && row.source_record_url != null);
	const sourceLabel = rowSourceLabel(row, paperId);
	const explicitLink = parseEvidenceHref(text(row.evidence_link)) ?? undefined;
	// Never synthesize legacy `/makaleler/{id}` links; DergiPark rows resolve
	// via `dergipark_url` (or lazily through `/api/v1/articles/links`).
	const fallbackLink =
		paperId == null ? parseEvidenceHref(text(row.source_record_url)) ?? undefined : undefined;
	const link = explicitLink ?? fallbackLink;
	const eventDate = text(row.event_date);
	const scientificName = text(row.scientific_name);
	const occurrenceBits = [scientificName, eventDate, text(row.license_id)].filter(Boolean);
	const valueLabel =
		text(row.value_label) ??
		(isOccurrence
			? `${tIn(locale, 'evidence.gbifObservation')}${occurrenceBits.length ? ` · ${occurrenceBits.join(' · ')}` : ''}`
			: undefined);
	const year = numeric(bibliography?.year);
	const valueSi =
		typeof row.value_si === 'number' && Number.isFinite(row.value_si)
			? row.value_si
			: numeric(row.value_si);
	const mapped: EvidenceRow = {
		paper_id: paperId,
		title: text(row.title) ?? text(bibliography?.title),
		page_no: numeric(row.page_no),
		quote_span: text(row.quote_span),
		extraction_method: text(row.extraction_method),
		confidence: numeric(row.confidence),
		doi: text(row.doi) ?? text(bibliography?.doi) ?? null,
		doi_url: text(row.doi_url) ?? text(bibliography?.doi_url) ?? null,
		evidence_link: link,
		value_label: valueLabel,
		source: text(row.source) ?? sourceLabel,
		source_label: sourceLabel,
		year_label: year != null ? String(year) : text(row.year_label),
		value_si: valueSi,
		unit_si: text(row.unit_si),
		property_key: text(row.property_key),
		highlight: valueSi != null ? formatNumber(valueSi, locale) : undefined,
		pdf_url: text(row.pdf_url) ?? text(bibliography?.pdf_url),
		dergipark_url: text(row.dergipark_url) ?? text(bibliography?.dergipark_url),
		pdf_present: typeof row.pdf_present === 'boolean' ? row.pdf_present : undefined,
		mention_type: text(row.mention_type),
		link_scope: text(row.link_scope)
	};
	return mapped;
}

/**
 * Map a non-env evidence payload (feature/trait/taxon) into capped rows.
 *
 * Group order follows the API response: presence, other mentions, weak links,
 * then GBIF occurrences. Every row keeps its own source label and links; a
 * row with no paper_id/quote (GBIF occurrence) never invents article fields.
 */
export function mapNonEnvEvidence(
	payload: EntityEvidencePayload,
	limit: number = ENTITY_EVIDENCE_ROW_CAP,
	locale: Locale = 'tr'
): EvidenceRow[] {
	const cap = Math.max(0, Math.min(ENTITY_EVIDENCE_ROW_CAP, Math.trunc(limit)));
	if (cap === 0) return [];
	const rows: EntityEvidenceRow[] = [
		...(payload.presence_rows ?? []),
		...(payload.other_mention_rows ?? []),
		...(payload.weak_links ?? []),
		...(payload.occurrence_rows ?? [])
	];
	return rows.slice(0, cap).map((row) => mapNonEnvRow(row, locale));
}


/**
 * Map an entity evidence payload into separated groups.
 *
 * `items` are environment measurements; `presence_rows` are evidenced values;
 * `other_mention_rows` (absence/lab) and `weak_links` (same_paper) stay in
 * their own panels and never mix into values. Each group is capped so a card
 * click cannot grow unbounded in the DOM.
 */
export function mapEntityEvidencePayload(
	payload: EntityEvidencePayload,
	limit: number = 12,
	locale: Locale = 'tr'
): EntityEvidenceBundle {
	const cap = Math.max(0, Math.min(50, Math.trunc(limit)));
	const mapRows = (rows: EntityEvidenceRow[] | null | undefined): EvidenceRow[] =>
		(rows ?? []).slice(0, cap).map((row) => mapNonEnvRow(row, locale));
	const items = mapRows(payload.items);
	const presence = mapRows(payload.presence_rows);
	const otherMentions = mapRows(payload.other_mention_rows);
	const weakLinks = mapRows(payload.weak_links);
	const occurrences = mapRows(payload.occurrence_rows);
	const sourceLabels = Array.isArray(payload.source_labels)
		? payload.source_labels.filter((v): v is string => typeof v === 'string' && v.trim() !== '')
		: [...new Set([...items, ...presence, ...otherMentions, ...weakLinks, ...occurrences].map((r) => r.source_label).filter((v): v is string => Boolean(v)))];
	const remaining = typeof payload.remaining_count === 'number' ? payload.remaining_count : null;
	return {
		entityKey: payload.entity_key ?? '',
		kind: payload.kind ?? null,
		isEnv: Array.isArray(payload.items),
		items,
		presence,
		otherMentions,
		weakLinks,
		occurrences,
		sourceLabels,
		sourceCount: typeof payload.source_count === 'number' ? payload.source_count : null,
		agreedCount: typeof payload.agreed_count === 'number' ? payload.agreed_count : null,
		conflictCount: typeof payload.conflict_count === 'number' ? payload.conflict_count : null,
		remainingCount: remaining,
		truncated: Boolean(payload.truncated),
		snapshotHash: typeof payload.data_snapshot_hash === 'string' ? payload.data_snapshot_hash : null
	};
}
