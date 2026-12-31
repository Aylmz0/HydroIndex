/**
 * Evidence-chain adapters for `/ikiz/[id]`: turns LakeTwinBundle observation
 * rows and geospatial provenance entries into the existing `EvidenceRow`
 * shape and `DrawerRequest` objects consumed unchanged by EvidenceDrawer.
 *
 * Conflicts are never averaged; provenance categories stay visibly separate.
 */

import type { DrawerRequest } from './data.ts';
import type { DictionaryKey } from './i18n/dictionary.ts';
import type { EvidenceRow } from './entityEvidence.ts';
import { summarizeConflictRows, type ConflictSummary } from './evidence.ts';
import type {
	TwinBundle,
	TwinCatalogLake,
	TwinEntityGate,
	TwinEntityItem,
	TwinObservationProvenance,
	TwinProvenanceEntry,
	TwinProvenanceKind,
	TwinWorkshopEntity
} from './twinSchema.ts';
import { formatDecimal, formatInteger } from './i18n/format.ts';
import { formatMessage, tIn, type Locale } from './i18n/dictionary.ts';
import { entityName, entityShortDescription, type CanonicalEntityId } from './i18n/entities.ts';
import {
	TWIN_CANONICAL_ENTITY_IDS_V1,
	hasTwinBathymetry,
	safeNavigableEvidenceUrl,
	twinArchetypeLabel,
	twinRepresentationLabelFor,
	twinSectionName
} from './twinSchema.ts';
import {
	evidencePolicyLabel,
	gateEvidenceTypeLabel,
	gateRuleSummaryLabel,
	gateStatusLabel,
	guildLabel,
	hasBannedJargon,
	layerLabel,
	matchMethodLabel,
	provenanceDatasetLabel,
	provenanceKindLabel,
	provenanceLicenseLabel,
	provenanceLicenseShortLabel,
	sanitizeVisitorText
} from './copy.ts';

const FIELD_PROPERTY: Record<string, string> = {
	depth_m: 'depth',
	ph: 'ph',
	salinity_quote_ppt: 'salinity'
};

const GEOLOGY_FIELDS = new Set([
	'flow',
	'length',
	'temperature',
	'conductivity',
	'microbialite',
	'microbialite_field'
]);
const MAX_ENTITY_CITATION_ROWS = 8;
const MAX_GEOLOGY_OBSERVATION_ROWS = 12;

/** Clean human-readable dataset documentation/homepage URLs (never raw artifacts). */
const PROVENANCE_DOC_URLS: Array<{ pattern: RegExp; url: string }> = [
	{ pattern: /Overpass/i, url: 'https://wiki.openstreetmap.org/wiki/Overpass_API' },
	{ pattern: /Nominatim/i, url: 'https://nominatim.org/' },
	{ pattern: /HydroLAKES/i, url: 'https://www.hydrosheds.org/products/hydrolakes' },
	{ pattern: /WorldCover/i, url: 'https://esa-worldcover.org/' },
	{ pattern: /Copernicus\s+DEM/i, url: 'https://dataspace.copernicus.eu/' },
	{ pattern: /GLOBathy/i, url: 'https://doi.org/10.6084/m9.figshare.13404635.v1' },
	{ pattern: /EMODnet/i, url: 'https://emodnet.ec.europa.eu/en/bathymetry' },
	{ pattern: /OpenStreetMap/i, url: 'https://www.openstreetmap.org/' }
];

/** Resolve a provenance dataset to its clean docs/homepage URL when known. */
export function provenanceDatasetDocUrl(dataset: string): string | null {
	for (const entry of PROVENANCE_DOC_URLS) {
		if (entry.pattern.test(dataset)) return safeNavigableEvidenceUrl(entry.url);
	}
	return null;
}

/** True for observation rows extracted from geology/habitat characteristics. */
export function isGeologyObservation(entry: TwinObservationProvenance): boolean {
	const id = entry.provenance_id ?? '';
	const field = entry.field ?? '';
	return (
		id.startsWith('obs:habitat:') ||
		id.startsWith('obs:measurement:') ||
		GEOLOGY_FIELDS.has(field)
	);
}

/**
 * Honest neutral label for an observation row. "Maksimum derinlik" is
 * reserved for the selected bathymetry max-depth evidence, never for every
 * cited depth/average/geology value.
 */
export function observationFieldLabel(entry: TwinObservationProvenance, locale: Locale = 'tr'): string {
	const field = entry.field ?? '';
	if (field === 'depth_m') return tIn(locale, 'evidence.observationField.depth');
	if (field === 'ph') return tIn(locale, 'evidence.observationField.ph');
	if (field === 'salinity_quote_ppt') return tIn(locale, 'evidence.observationField.salinity');
	if (isGeologyObservation(entry)) return tIn(locale, 'evidence.observationField.geology');
	return tIn(locale, 'evidence.observationField.fallback');
}

export const TWIN_PROVENANCE_KIND_LABELS: Record<TwinProvenanceKind, string> = {
	observation: tIn('tr', 'provenanceKinds.observation'),
	geospatial_measured: tIn('tr', 'provenanceKinds.geospatial_measured'),
	geospatial_modeled: tIn('tr', 'provenanceKinds.geospatial_modeled'),
	simulated: tIn('tr', 'provenanceKinds.simulated')
};

export const TWIN_PROVENANCE_KINDS: TwinProvenanceKind[] = [
	'observation',
	'geospatial_measured',
	'geospatial_modeled',
	'simulated'
];

export interface TwinProvenanceBadge {
	kind: TwinProvenanceKind;
	label: string;
	count: number;
	layers: string[];
	datasets: string[];
	licenses: string[];
}

export function fmtNumber(
	value: number | null | undefined,
	digits = 2,
	locale: Locale = 'tr'
): string {
	if (value == null || !Number.isFinite(value)) return tIn(locale, 'common.missingValue');
	return formatDecimal(value, locale, { maximumFractionDigits: digits });
}

/** Honest Turkish bathymetry summary for one catalog manifest entry. */
export function catalogBathymetryLabel(lake: TwinCatalogLake, locale: Locale = 'tr'): string {
	if (lake.bathymetry_status === 'no_bathymetry' || lake.max_depth_m == null) {
		return tIn(locale, 'bathymetry.noData');
	}
	const depth = fmtNumber(lake.max_depth_m, 2, locale);
	if (lake.bathymetry_status === 'marine_bathymetry_matched') {
		return formatMessage('bathymetry.marineWithDepth', locale, { depth });
	}
	if (lake.bathymetry_status === 'globathy_matched') {
		return formatMessage('bathymetry.modeledWithDepth', locale, { depth });
	}
	if (lake.bathymetry_status === 'modeled_fallback' || lake.bathymetry_is_modeled) {
		return formatMessage('bathymetry.modeledWithDepth', locale, { depth });
	}
	return formatMessage('bathymetry.dataWithDepth', locale, { depth });
}

export type TwinCatalogEvidenceStatus = 'observation' | 'contradiction' | 'model';

/**
 * Derive the catalog card evidence status from real manifest fields.
 *
 * A flagged modeled-vs-cited depth divergence is a contradiction; a modeled
 * bathymetry without any cited depth observation is a model; every other
 * catalog entry is backed by observation evidence.
 */
export function catalogEvidenceStatus(lake: TwinCatalogLake): TwinCatalogEvidenceStatus {
	if (lake.depth_divergence_flagged && lake.depth_divergence) return 'contradiction';
	if (lake.bathymetry_is_modeled && !lake.depth_divergence) return 'model';
	return 'observation';
}

/** Short honest status badge text for one `/ikiz` catalog card. */
export function catalogEvidenceBadgeLabel(lake: TwinCatalogLake, locale: Locale = 'tr'): string {
	const status = catalogEvidenceStatus(lake);
	if (status === 'contradiction') return tIn(locale, 'twinEvidence.catalogConflict');
	const layers = lake.provenance_layers?.length ?? 0;
	const kind = status === 'model' ? tIn(locale, 'common.modelBadge') : tIn(locale, 'common.observationBadge');
	const key = layers === 1 ? 'twinEvidence.catalogLayerBadgeOne' : 'twinEvidence.catalogLayerBadgeMany';
	return formatMessage(key, locale, { kind, layers });
}

/** Real dated observation count from the static manifest, never a sample number. */
export function catalogObservationCountLabel(lake: TwinCatalogLake, locale: Locale = 'tr'): string {
	const count = lake.temporal_dated_observations;
	if (count == null || !Number.isFinite(count) || count <= 0) return tIn(locale, 'twinEvidence.noDatedObservations');
	return formatMessage('twinEvidence.catalogObservations', locale, { count: formatInteger(count, locale) });
}

/** Explicit warning when modeled depth diverges >=2x from cited observation. */
export function catalogDepthDivergenceLabel(lake: TwinCatalogLake, locale: Locale = 'tr'): string | null {
	const div = lake.depth_divergence;
	if (!lake.depth_divergence_flagged || !div) return null;
	const relation = tIn(locale, div.direction === 'underestimate' ? 'bathymetry.relationLow' : 'bathymetry.relationHigh');
	return formatMessage('bathymetry.catalogSigned', locale, {
		modeled: fmtNumber(div.modeled_max_depth_m, 2, locale),
		cited: fmtNumber(div.cited_max_depth_m, 2, locale),
		ratio: fmtNumber(div.ratio, 2, locale),
		relation
	});
}

/** Explicit warning for the `/ikiz/[id]` provenance banner. */
export function bundleDepthDivergenceLabel(bundle: TwinBundle, locale: Locale = 'tr'): string | null {
	const div = bundle.bathymetry.depth_divergence;
	if (!div?.flagged) return null;
	const relation = tIn(locale, div.direction === 'underestimate' ? 'bathymetry.relationLow' : 'bathymetry.relationHigh');
	return formatMessage('bathymetry.bundleSigned', locale, {
		modeled: fmtNumber(div.modeled_max_depth_m, 2, locale),
		cited: fmtNumber(div.cited_max_depth_m, 2, locale),
		ratio: fmtNumber(div.ratio, 2, locale),
		relation
	});
}

/** Provenance category names in the catalog card, separated never merged. */
export function catalogProvenanceLabel(lake: TwinCatalogLake, locale: Locale = 'tr'): string {
	return lake.provenance_kinds
		.map((kind) => provenanceKindLabel(kind, locale))
		.join(' · ');
}

export function provenanceBadges(bundle: TwinBundle, locale: Locale = 'tr'): TwinProvenanceBadge[] {
	return TWIN_PROVENANCE_KINDS.map((kind) => {
		const entries = bundle.provenance.filter((entry) => entry.kind === kind);
		const layers = [...new Set(entries.map((entry) => entry.layer))];
		const datasets = [...new Set(entries.map((entry) => entry.dataset))];
		const licenses = [...new Set(entries.map((entry) => entry.license))];
		return {
			kind,
			label: provenanceKindLabel(kind, locale),
			count: kind === 'observation' ? bundle.provenance_categories.observation.length : entries.length,
			layers,
			datasets,
			licenses
		};
	});
}

export function isPaperObservation(entry: TwinObservationProvenance): boolean {
	return entry.record_type !== 'layer_summary';
}

export function observationToTwinEvidence(entry: TwinObservationProvenance, locale: Locale = 'tr'): EvidenceRow {
	const value = typeof entry.value === 'number' ? entry.value : null;
	const field = entry.field ?? '';
	const geology = isGeologyObservation(entry);
	const label = observationFieldLabel(entry, locale);
	const valueLabel =
		value != null && !geology
			? `${label}: ${fmtNumber(value, 2, locale)} ${entry.unit ?? ''}`.trim()
			: label;
	return {
		paper_id: entry.paper_id,
		measurement_id: entry.measurement_id,
		page_no: entry.page_no,
		quote_span: entry.quote_span,
		extraction_method: entry.extraction_method,
		confidence: entry.confidence,
		value_si: value,
		unit_si: entry.unit ?? null,
		property_key: geology ? null : (FIELD_PROPERTY[field] ?? null),
		value_label: valueLabel,
		highlight: value != null ? fmtNumber(value, 2, locale) : undefined,
		source: 'DergiPark',
		source_label: 'DergiPark'
	};
}

/** Selected maximum-depth evidence row; the only place the max label applies. */
export function maxDepthEvidenceRow(bundle: TwinBundle, locale: Locale = 'tr'): EvidenceRow | null {
	if (!hasTwinBathymetry(bundle)) return null;
	const ev = bundle.bathymetry.max_depth_evidence;
	if (!ev) return null;
	const value = typeof ev.value_m === 'number' ? ev.value_m : null;
	return {
		paper_id: ev.paper_id,
		measurement_id: ev.measurement_id,
		page_no: ev.page_no,
		quote_span: ev.quote_span,
		extraction_method: ev.extraction_method,
		confidence: ev.confidence,
		value_si: value,
		unit_si: 'm',
		property_key: 'depth',
		value_label: formatMessage('evidence.bathymetryFlag.promise', locale, {
			value: value != null ? fmtNumber(value, 2, locale) : tIn(locale, 'common.missingValue')
		}),
		highlight: value != null ? fmtNumber(value, 2, locale) : undefined,
		source: 'DergiPark',
		source_label: 'DergiPark'
	};
}

export function provenanceToEvidenceRow(entry: TwinProvenanceEntry, locale: Locale = 'tr'): EvidenceRow {
	const resolution =
		entry.resolution_m != null && Number.isFinite(entry.resolution_m)
			? `${fmtNumber(entry.resolution_m, 2, locale)} m`
			: tIn(locale, 'evidence.resolutionMissing');
	const note = [
		formatMessage('evidence.provenanceNoteLine', locale, { kind: provenanceKindLabel(entry.kind, locale) }),
		formatMessage('evidence.provenanceLayerLine', locale, { layer: layerLabel(entry.layer, locale) }),
		formatMessage('evidence.provenanceDatasetLine', locale, { dataset: provenanceDatasetLabel(entry.dataset, locale) }),
		formatMessage('evidence.provenanceLicenseLine', locale, { license: provenanceLicenseLabel(entry.license, locale) }),
		formatMessage('evidence.provenanceResolutionLine', locale, { resolution }),
		entry.attribution
			? formatMessage('evidence.provenanceAttributionLine', locale, {
					attribution: sanitizeVisitorText(entry.attribution, locale)
				})
			: null,
		formatMessage('evidence.provenanceRetrievedLine', locale, { date: entry.retrieved_at }),
		formatMessage('evidence.provenanceSourceLine', locale, { url: entry.source_url }),
		formatMessage('evidence.provenanceShaLine', locale, { sha: entry.sha256.slice(0, 16) })
	]
		.filter(Boolean)
		.join(' · ');
	const licenseLabel = provenanceLicenseShortLabel(entry.license, locale);
	const docUrl = provenanceDatasetDocUrl(entry.dataset);
	return {
		source_label: provenanceKindLabel(entry.kind, locale),
		value_label: `${licenseLabel} · ${resolution}`,
		title: formatMessage('evidence.layerRecordTitle', locale, { layer: layerLabel(entry.layer, locale) }),
		provenance_note: note,
		// Raw artifact URLs stay plain text in TechnicalDetails; only the
		// mapped dataset documentation/homepage becomes a labeled anchor.
		source_link_label: docUrl ? tIn(locale, 'evidence.datasetSource') : undefined,
		evidence_link: docUrl ?? undefined
	};
}

export function observationRowsFor(bundle: TwinBundle, fields?: string[], locale: Locale = 'tr'): EvidenceRow[] {
	return bundle.provenance_categories.observation
		.filter(isPaperObservation)
		.filter((entry) => !fields || (entry.field != null && fields.includes(entry.field)))
		.map((entry) => observationToTwinEvidence(entry, locale));
}

export function provenanceRowsFor(
	bundle: TwinBundle,
	predicate: (entry: TwinProvenanceEntry) => boolean,
	locale: Locale = 'tr'
): EvidenceRow[] {
	return bundle.provenance.filter(predicate).map((entry) => provenanceToEvidenceRow(entry, locale));
}

export function contradictionRows(bundle: TwinBundle, locale: Locale = 'tr'): EvidenceRow[] {
	const rows = observationRowsFor(bundle, ['depth_m'], locale);
	// If the bundle has multiple cited values but the observation rows are
	// shorter, keep only real rows; never synthesize values from the summary list.
	return rows;
}

export function contradictionSummary(bundle: TwinBundle): ConflictSummary {
	return summarizeConflictRows(
		contradictionRows(bundle).map((row) => ({ value_si: row.value_si ?? null, property_key: row.property_key ?? null, unit_si: row.unit_si ?? null }))
	);
}

export function buildContradictionRequest(bundle: TwinBundle, locale: Locale = 'tr'): DrawerRequest {
	const rows = contradictionRows(bundle, locale);
	const summary = summarizeConflictRows(
		rows.map((row) => ({ value_si: row.value_si ?? null, property_key: row.property_key ?? null, unit_si: row.unit_si ?? null }))
	);
	return {
		kind: 'rows',
		title: formatMessage('evidence.conflictTitle', locale, { name: twinBundleName(bundle, locale) }),
		rows,
		conflict: true,
		note: formatMessage('evidence.conflictNote', locale, {
			total: summary.total,
			compatible: summary.compatible,
			conflict: summary.conflict
		})
	};
}

export function buildWaterRequest(bundle: TwinBundle, locale: Locale = 'tr'): DrawerRequest {
	const rows = [
		...observationRowsFor(bundle, ['ph', 'salinity_quote_ppt', 'depth_m'], locale).slice(0, 10),
		...provenanceRowsFor(bundle, (entry) =>
			['shoreline', 'water_chemistry', 'bathymetry', 'worldcover'].includes(entry.layer)
		, locale)
	];
	const chem = bundle.meta.chemistry_summary;
	const bits: string[] = [];
	if (chem?.ph_min != null && chem?.ph_max != null) bits.push(formatMessage('evidence.waterPh', locale, { min: chem.ph_min, max: chem.ph_max }));
	if (chem?.salinity_quote_ppt_max != null) bits.push(formatMessage('evidence.waterSalinity', locale, { value: chem.salinity_quote_ppt_max }));
	return {
		kind: 'rows',
		title: formatMessage('evidence.waterTitle', locale, { name: twinBundleName(bundle, locale) }),
		rows,
		note: formatMessage('evidence.waterNote', locale, {
			bits: bits.join(' · ') || tIn(locale, 'evidence.waterBitsMissing')
		})
	};
}

export function buildTerrainRequest(bundle: TwinBundle, locale: Locale = 'tr'): DrawerRequest {
	const rows = [
		...provenanceRowsFor(bundle, (entry) => ['terrain', 'worldcover', 'shoreline'].includes(entry.layer), locale),
		...observationRowsFor(bundle, ['depth_m'], locale).slice(0, 8)
	];
	return {
		kind: 'rows',
		title: formatMessage('twinEvidence.terrainTitle', locale, { name: twinBundleName(bundle, locale) }),
		rows,
		note: formatMessage('twinEvidence.terrainNote', locale, {
			interval: fmtNumber(bundle.contour_interval_m, 2, locale)
		})
	};
}

/** Geology/habitat observation citations first, then water-depth/chemistry context. */
export function geologyObservationRows(bundle: TwinBundle, locale: Locale = 'tr'): EvidenceRow[] {
	const all = bundle.provenance_categories.observation.filter(isPaperObservation);
	const geology = all.filter(isGeologyObservation);
	const context = all.filter(
		(entry) =>
			!isGeologyObservation(entry) &&
			['depth_m', 'ph', 'salinity_quote_ppt'].includes(entry.field ?? '')
	);
	const selected: TwinObservationProvenance[] = [];
	const seen = new Set<string>();
	for (const entry of [...geology.slice(0, 8), ...context.slice(0, 4)]) {
		const key = entry.provenance_id ?? `${entry.paper_id}:${entry.page_no}:${entry.field}`;
		if (seen.has(key)) continue;
		seen.add(key);
		selected.push(entry);
		if (selected.length >= MAX_GEOLOGY_OBSERVATION_ROWS) break;
	}
	return selected.map((entry) => observationToTwinEvidence(entry, locale));
}

/** Resolve an entity's gate evidence ids against paper observation rows. */
export function entityCitationRows(bundle: TwinBundle, item: TwinEntityItem, locale: Locale = 'tr'): EvidenceRow[] {
	const ids = item.evidence_gate.evidence_ids ?? [];
	if (ids.length === 0) return [];
	const byProvId = new Map<string, TwinObservationProvenance>();
	for (const entry of bundle.provenance_categories.observation) {
		if (!isPaperObservation(entry)) continue;
		if (entry.provenance_id) byProvId.set(entry.provenance_id, entry);
	}
	const rows: EvidenceRow[] = [];
	const seen = new Set<string>();
	for (const id of ids) {
		const entry = byProvId.get(id);
		if (!entry || seen.has(id)) continue;
		seen.add(id);
		rows.push(observationToTwinEvidence(entry, locale));
		if (rows.length >= MAX_ENTITY_CITATION_ROWS) break;
	}
	return rows;
}

export function buildGeologyRequest(bundle: TwinBundle, locale: Locale = 'tr'): DrawerRequest {
	const rows = [
		...geologyObservationRows(bundle, locale),
		...provenanceRowsFor(bundle, (entry) =>
			[
				'habitat_evidence',
				'geology_characteristics',
				'terrain',
				'shoreline',
				'bathymetry'
			].includes(entry.layer)
		, locale)
	];
	const section = bundle.section_metadata;
	const sectionName = twinSectionName(section, locale);
	const sectionNote =
		section && sectionName
			? formatMessage('twinEvidence.sectionNote', locale, {
					section: sectionName,
					span: fmtNumber(section.span_km, 2, locale),
					declaration: twinRepresentationLabelFor(bundle.representation_mode, locale)
				})
			: '';
	const mode = bundle.representation_mode ?? 'full_basin';
	const declared = twinRepresentationLabelFor(mode, locale);
	return {
		kind: 'rows',
		title: formatMessage('twinEvidence.geologyTitle', locale, {
			name: twinBundleName(bundle, locale),
			archetype: twinArchetypeLabel(bundle.archetype, locale)
		}),
		rows,
		note: formatMessage('twinEvidence.geologyNote', locale, {
			representation: twinRepresentationLabelFor(mode, locale),
			declared: sanitizeVisitorText(declared, locale),
			section: sectionNote
		})
	};
}

export function buildBathymetryRequest(bundle: TwinBundle, locale: Locale = 'tr'): DrawerRequest {
	const hasBathy = hasTwinBathymetry(bundle);
	const maxRow = maxDepthEvidenceRow(bundle, locale);
	const rows = [
		...(maxRow ? [maxRow] : []),
		...provenanceRowsFor(bundle, (entry) => ['bathymetry'].includes(entry.layer), locale),
		...observationRowsFor(bundle, ['depth_m'], locale).slice(0, 10)
	];

	const sourceNote = tIn(locale, 'twinEvidence.bathySourceNote');
	const nodataCells = bundle.bathymetry.nodata_water_cells;
	const validCells = bundle.bathymetry.valid_water_cells;
	if (typeof nodataCells === 'number' && typeof validCells === 'number') {
		rows.splice(maxRow ? 1 : 0, 0, {
			source_label: tIn(locale, 'twinEvidence.depthRecordLabel'),
			title: tIn(locale, 'twinEvidence.nodataTitle'),
			value_label: formatMessage('twinEvidence.nodataValue', locale, {
				nodata: fmtNumber(nodataCells, 2, locale),
				valid: fmtNumber(validCells, 2, locale)
			}),
			provenance_note: tIn(locale, 'twinEvidence.nodataNote')
		});
	}
	const divergence = bundle.bathymetry.depth_divergence;
	if (divergence?.flagged) {
		const obs = divergence.cited_observation;
		rows.splice(maxRow ? 1 : 0, 0, {
			source_label: tIn(locale, 'twinEvidence.depthRecordLabel'),
			title: tIn(locale, 'twinEvidence.divergenceRowTitle'),
			value_label: formatMessage('twinEvidence.divergenceRowValue', locale, {
				modeled: fmtNumber(divergence.modeled_max_depth_m, 2, locale),
				cited: fmtNumber(divergence.cited_max_depth_m, 2, locale),
				ratio: fmtNumber(divergence.ratio, 2, locale)
			}),
			provenance_note: formatMessage('twinEvidence.divergenceRowNote', locale, {
				paper: obs.paper_id,
				page: obs.page_no
			}),
			paper_id: obs.paper_id,
			page_no: obs.page_no
		});
	}
	if (!hasBathy) {
		return {
			kind: 'rows',
			title: formatMessage('twinEvidence.noBathyTitle', locale, { name: twinBundleName(bundle, locale) }),
			rows,
			note: tIn(locale, 'twinEvidence.noBathyNote')
		};
	}
	const modelNote =
		bundle.bathymetry.status === 'marine_bathymetry_matched'
			? tIn(locale, 'twinEvidence.modelMarine')
			: bundle.bathymetry.status === 'modeled_fallback' || bundle.bathymetry.is_modeled
				? tIn(locale, 'twinEvidence.modelModeled')
				: tIn(locale, 'twinEvidence.modelData');
	const divergenceNote = bundle.bathymetry.depth_divergence?.flagged
		? formatMessage('twinEvidence.divergenceNote', locale, {
				modeled: fmtNumber(bundle.bathymetry.depth_divergence.modeled_max_depth_m, 2, locale),
				cited: fmtNumber(bundle.bathymetry.depth_divergence.cited_max_depth_m, 2, locale)
			})
		: '';
	const noCitedNote =
		bundle.bathymetry.depth_evidence_status === 'no_cited_max_depth_observation'
			? tIn(locale, 'twinEvidence.noCitedNote')
			: '';
	return {
		kind: 'rows',
		title: formatMessage('twinEvidence.bathyTitle', locale, { name: twinBundleName(bundle, locale) }),
		rows,
		note: formatMessage('twinEvidence.bathyFinalNote', locale, {
			model: modelNote,
			source: sourceNote ? formatMessage('twinEvidence.sourceNoteSuffix', locale, { note: sourceNote }) : '',
			noCited: noCitedNote,
			divergence: divergenceNote,
			depth: fmtNumber(bundle.bathymetry.max_depth_m, 2, locale)
		})
	};
}

function twinBundleName(bundle: TwinBundle, locale: Locale): string {
	if (locale === 'en' && bundle.name_en && bundle.name_en.trim()) return bundle.name_en;
	return bundle.name;
}

function localizedEntityName(item: TwinEntityItem, workshop: TwinWorkshopEntity | undefined, locale: Locale): string {
	try {
		const name = entityName(item.canonical_id as CanonicalEntityId, locale);
		if (name) return name;
	} catch {
		/* legacy id not in the v4 atlas: fall back to manifest/name */
	}
	return locale === 'en' ? tIn(locale, 'copy.entityFallback') : (workshop?.name_tr ?? guildLabel(item.guild, locale));
}

function localizedEntityDescription(item: TwinEntityItem, workshop: TwinWorkshopEntity | undefined, locale: Locale): string | null {
	if (locale === 'en') {
		try {
			const description = entityShortDescription(item.canonical_id as CanonicalEntityId, locale);
			if (description) return description;
		} catch {
			/* no English manifest description for legacy ids */
		}
		return null;
	}
	return workshop?.short_desc_tr ?? null;
}

export function entityGateNote(item: TwinEntityItem, workshop?: TwinWorkshopEntity, locale: Locale = 'tr'): string {
	const gate = item.evidence_gate;
	const name = localizedEntityName(item, workshop, locale);
	const description = localizedEntityDescription(item, workshop, locale);
	const scientific =
		gate.scientific_name && !hasBannedJargon(gate.scientific_name) ? gate.scientific_name : null;
	const ruleSummary = gateRuleSummaryLabel(gate.rule, locale);
	const evidenceCount = gate.evidence_ids?.length ?? 0;
	const evidenceType = (gate as TwinEntityGate & { evidence_type?: string }).evidence_type;
	const lines = [
		formatMessage('evidence.gateNote.asset', locale, { name }),
		description
			? formatMessage('evidence.gateNote.description', locale, {
					description: sanitizeVisitorText(description, locale)
				})
			: null,
		formatMessage('evidence.gateNote.group', locale, { guild: guildLabel(item.guild, locale) }),
		workshop?.evidence_policy
			? formatMessage('evidence.gateNote.policy', locale, {
					policy: evidencePolicyLabel(workshop.evidence_policy, locale)
				})
			: null,
		evidenceType
			? formatMessage('evidence.gateNote.evidenceType', locale, {
					type: gateEvidenceTypeLabel(evidenceType, locale)
				})
			: null,
		formatMessage('evidence.gateNote.result', locale, {
			status: gateStatusLabel(gate.status, locale),
			result: tIn(locale, gate.passed ? 'gateResult.passed' : 'gateResult.failed')
		}),
		ruleSummary ? formatMessage('evidence.gateNote.rule', locale, { rule: ruleSummary }) : null,
		scientific ? formatMessage('evidence.gateNote.scientific', locale, { name: scientific }) : null,
		gate.occurrence_id
			? formatMessage('evidence.gateNote.occurrence', locale, { id: gate.occurrence_id })
			: null,
		gate.license_id
			? formatMessage('evidence.gateNote.license', locale, {
					license: provenanceLicenseLabel(gate.license_id, locale)
				})
			: null,
		evidenceCount > 0
			? formatMessage('evidence.gateNote.citations', locale, { count: evidenceCount })
			: null,
		formatMessage('evidence.gateNote.location', locale, {
			lat: fmtNumber(item.lat, 5, locale),
			lon: fmtNumber(item.lon, 5, locale),
			elev: fmtNumber(item.elevation_m, 2, locale),
			depth: fmtNumber(item.depth_m, 2, locale)
		})
	];
	return lines.filter(Boolean).join(' · ');
}

export function buildEntityRequest(
	bundle: TwinBundle,
	item: TwinEntityItem,
	workshop?: TwinWorkshopEntity,
	locale: Locale = 'tr'
): DrawerRequest {
	const provIds = new Set(item.provenance_ids);
	const provenanceRows = provenanceRowsFor(bundle, (entry) => provIds.has(entry.id), locale);
	const visitorName = localizedEntityName(item, workshop, locale);
	const guild = guildLabel(item.guild, locale);
	const gateRow: EvidenceRow = {
		source_label: guild,
		title: `${visitorName} · ${guild}`,
		value_label: tIn(locale, item.evidence_gate.passed ? 'evidence.entityGatePassed' : 'evidence.entityGateFailed'),
		provenance_note: entityGateNote(item, workshop, locale),
		evidence_link: item.evidence_gate.source_record_url
	};
	const occurrenceRows: EvidenceRow[] = [];
	const funnelFauna = item.guild === 'fauna_underwater' || item.guild === 'fauna_birds_riparian';
	if (funnelFauna && item.evidence_gate.occurrence_id) {
		occurrenceRows.push({
			source_label: 'GBIF',
			value_label:
				item.evidence_gate.scientific_name && !hasBannedJargon(item.evidence_gate.scientific_name)
					? item.evidence_gate.scientific_name
					: guild,
			title: formatMessage('evidence.gbifRecordTitle', locale, { id: item.evidence_gate.occurrence_id }),
			provenance_note: formatMessage('evidence.gbifRecordNote', locale, {
				license: provenanceLicenseLabel(item.evidence_gate.license_id, locale),
				match: matchMethodLabel(item.evidence_gate.match_method, locale),
				url: item.evidence_gate.source_record_url ?? tIn(locale, 'common.missingValue')
			}),
			evidence_link: item.evidence_gate.source_record_url
		});
	}
	const citationRows = entityCitationRows(bundle, item, locale);
	const rows = [gateRow, ...occurrenceRows, ...citationRows, ...provenanceRows];
	const cssPos = workshop?.css_bg_pos_pct?.value;
	return {
		kind: 'rows',
		title: formatMessage('evidence.entityEvidenceTitle', locale, { name: visitorName }),
		rows,
		...(cssPos
			? {
					sprite: {
						bgPos: cssPos,
						name: visitorName,
						badge: workshop
							? `${guild} · ${
									workshop.evidence_policy === 'evidence_gated'
										? tIn(locale, 'twinEvidence.evidenced')
										: tIn(locale, 'twinEvidence.ambient')
								}`
							: guild
					}
				}
			: {}),
		note: tIn(locale, 'evidence.entityEvidenceNote')
	};
}



const GAP_REASON_KEYS: Record<string, DictionaryKey> = {
	no_gbif_occurrences_artifact_for_lake: 'evidence.gap.noGbif',
	no_cells_passed_suitability_gate: 'evidence.gap.noCells',
	missing_karst_limestone_observation_evidence: 'evidence.gap.noKarst',
	missing_volcanic_basalt_observation_evidence: 'evidence.gap.noVolcanic',
	missing_salt_crust_observation_evidence: 'evidence.gap.noSaltCrust',
	missing_reed_bed_feature_evidence: 'evidence.gap.noReed',
	missing_high_salinity_evidence: 'evidence.gap.noHighSalinity',
	missing_hydromagnesite_observation_evidence: 'evidence.gap.noHydromagnesite',
	missing_microbialite_observation_evidence: 'evidence.gap.noMicrobialite',
	missing_posidonia_observation_evidence: 'evidence.gap.noPosidonia',
	high_salinity_evidence_blocks_riparian_willow_gate: 'evidence.gap.highSalinityBlocks',
	no_water_cell_occurrence: 'evidence.gap.noWaterCell',
	microbialite_tower_setting_excluded: 'evidence.gap.microbialiteExcluded',
	no_matching_georeferenced_occurrence: 'evidence.gap.noOccurrence'
};

function gapReasonLabel(reason: string | null | undefined, locale: Locale = 'tr'): string {
	const raw = String(reason ?? '').trim();
	if (!raw) return tIn(locale, 'evidence.gap.gateFailed');
	const key = GAP_REASON_KEYS[raw];
	return key ? tIn(locale, key) : tIn(locale, 'evidence.gap.fallback');
}

export function entityGapRows(
	bundle: TwinBundle,
	locale: Locale = 'tr'
): Array<{ canonicalId: string; reason: string; status: string; rule: string }> {
	const byId = new Map(
		(bundle.entities.evidence_gaps ?? []).map((gap) => [
			gap.canonical_id,
			{
				canonicalId: gap.canonical_id,
				reason: gapReasonLabel(gap.reason, locale),
				status: tIn(locale, 'evidence.gap.markerNotDrawn'),
				rule: gateRuleSummaryLabel(gap.rule, locale) ?? ''
			}
		])
	);
	const present = new Set<string>(bundle.entities.items.map((item) => item.canonical_id));
	const registry =
		bundle.entities.registry && bundle.entities.registry.length > 0
			? bundle.entities.registry
			: [...TWIN_CANONICAL_ENTITY_IDS_V1];
	const contract = bundle.entities.contract ?? {};
	return registry
		.filter((id) => {
			if (contract[id]?.status === 'archetype_excluded') return false;
			return !present.has(id) || byId.has(id);
		})
		.map((id) => {
			return (
				byId.get(id) ?? {
					canonicalId: id,
					reason: tIn(locale, 'evidence.gap.fallback'),
					status: tIn(locale, 'evidence.gap.markerNotDrawn'),
					rule: gateRuleSummaryLabel(contract[id]?.evidence_gate, locale) ?? ''
				}
			);
		});
}
