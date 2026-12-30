/**
 * Evidence-chain adapters for `/ikiz/[id]`: turns LakeTwinBundle observation
 * rows and geospatial provenance entries into the existing `EvidenceRow`
 * shape and `DrawerRequest` objects consumed unchanged by EvidenceDrawer.
 *
 * Conflicts are never averaged; provenance categories stay visibly separate.
 */

import type { DrawerRequest } from './data.ts';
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
export function observationFieldLabel(entry: TwinObservationProvenance): string {
	const field = entry.field ?? '';
	if (field === 'depth_m') return 'Derinlik değeri (makale)';
	if (field === 'ph') return 'pH (makale)';
	if (field === 'salinity_quote_ppt') return 'Tuzluluk (makale)';
	if (isGeologyObservation(entry)) return 'Jeoloji/habitat kanıtı (makale)';
	return 'Makale değeri';
}

export const TWIN_PROVENANCE_KIND_LABELS: Record<TwinProvenanceKind, string> = {
	observation: 'Gözlem (makale)',
	geospatial_measured: 'Coğrafi ölçüm',
	geospatial_modeled: 'Coğrafi model',
	simulated: 'Simülasyon'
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

export function fmtNumber(value: number | null | undefined, digits = 2): string {
	if (value == null || !Number.isFinite(value)) return 'kayıtta yok';
	if (Number.isInteger(value)) return String(value);
	return String(Number(value.toFixed(digits)));
}

/** Honest Turkish bathymetry summary for one catalog manifest entry. */
export function catalogBathymetryLabel(lake: TwinCatalogLake): string {
	if (lake.bathymetry_status === 'no_bathymetry' || lake.max_depth_m == null) {
		return 'Ölçülmüş derinlik verisi yok';
	}
	const depth = `en fazla ${fmtNumber(lake.max_depth_m)} m`;
	if (lake.bathymetry_status === 'marine_bathymetry_matched') {
		return `Deniz tabanı derinlik haritası (${depth})`;
	}
	if (lake.bathymetry_status === 'globathy_matched') {
		return `Modellenmiş derinlik haritası (${depth})`;
	}
	if (lake.bathymetry_status === 'modeled_fallback' || lake.bathymetry_is_modeled) {
		return `Modellenmiş derinlik haritası (${depth})`;
	}
	return `Derinlik verisi (${depth})`;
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
export function catalogEvidenceBadgeLabel(lake: TwinCatalogLake): string {
	const status = catalogEvidenceStatus(lake);
	if (status === 'contradiction') return 'Çelişki · derinlik';
	const layers = lake.provenance_layers?.length ?? 0;
	return `${status === 'model' ? 'Model' : 'Gözlem'} · ${layers} katman`;
}

/** Real dated observation count from the static manifest, never a sample number. */
export function catalogObservationCountLabel(lake: TwinCatalogLake): string {
	const count = lake.temporal_dated_observations;
	if (count == null || !Number.isFinite(count) || count <= 0) return 'tarihli ölçüm yok';
	return `${Math.trunc(count).toLocaleString('tr-TR')} ölçüm`;
}

/** Explicit Turkish warning when GLOBathy modeled depth diverges >=2x from cited observation. */
export function catalogDepthDivergenceLabel(lake: TwinCatalogLake): string | null {
	const div = lake.depth_divergence;
	if (!lake.depth_divergence_flagged || !div) return null;
	const relation = div.direction === 'underestimate' ? 'düşük' : 'yüksek';
	return `Bilimsel uyarı: Sayısal derinlik modeli ${fmtNumber(div.modeled_max_depth_m)} m · makale gözlemi ${fmtNumber(div.cited_max_depth_m)} m (${fmtNumber(div.ratio)}× ${relation})`;
}

/** Explicit Turkish warning for the `/ikiz/[id]` provenance banner. */
export function bundleDepthDivergenceLabel(bundle: TwinBundle): string | null {
	const div = bundle.bathymetry.depth_divergence;
	if (!div?.flagged) return null;
	const relation = div.direction === 'underestimate' ? 'düşük' : 'yüksek';
	const obs = div.cited_observation;
	void obs;
	return `Bilimsel kaynak uyarısı: Modellenmiş taban profili en fazla ${fmtNumber(div.modeled_max_depth_m)} m derinlik verirken alıntılı makale gözlemi ${fmtNumber(div.cited_max_depth_m)} m (${fmtNumber(div.ratio)}× ${relation}). Model bir alan ölçümü değildir; gözlem makale alıntısında ayrı satırda tutulur.`;
}

/** Provenance category names in the catalog card, separated never merged. */
export function catalogProvenanceLabel(lake: TwinCatalogLake): string {
	return lake.provenance_kinds
		.map((kind) => TWIN_PROVENANCE_KIND_LABELS[kind] ?? provenanceKindLabel(kind))
		.join(' · ');
}

export function provenanceBadges(bundle: TwinBundle): TwinProvenanceBadge[] {
	return TWIN_PROVENANCE_KINDS.map((kind) => {
		const entries = bundle.provenance.filter((entry) => entry.kind === kind);
		const layers = [...new Set(entries.map((entry) => entry.layer))];
		const datasets = [...new Set(entries.map((entry) => entry.dataset))];
		const licenses = [...new Set(entries.map((entry) => entry.license))];
		return {
			kind,
			label: TWIN_PROVENANCE_KIND_LABELS[kind],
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

export function observationToTwinEvidence(entry: TwinObservationProvenance): EvidenceRow {
	const value = typeof entry.value === 'number' ? entry.value : null;
	const field = entry.field ?? '';
	const geology = isGeologyObservation(entry);
	const label = observationFieldLabel(entry);
	const valueLabel =
		value != null && !geology
			? `${label}: ${fmtNumber(value)} ${entry.unit ?? ''}`.trim()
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
		highlight: value != null ? fmtNumber(value) : undefined,
		source: 'DergiPark',
		source_label: 'DergiPark'
	};
}

/** Selected maximum-depth evidence row; the only place the max label applies. */
export function maxDepthEvidenceRow(bundle: TwinBundle): EvidenceRow | null {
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
		value_label: `Maksimum derinlik (seçilen kanıt): ${fmtNumber(value)} m`,
		highlight: value != null ? fmtNumber(value) : undefined,
		source: 'DergiPark',
		source_label: 'DergiPark'
	};
}

export function provenanceToEvidenceRow(entry: TwinProvenanceEntry): EvidenceRow {
	const resolution =
		entry.resolution_m != null && Number.isFinite(entry.resolution_m)
			? `${fmtNumber(entry.resolution_m)} m`
			: 'çözünürlük kayıtta yok';
	const note = [
		`Tür: ${provenanceKindLabel(entry.kind)}`,
		`Katman: ${layerLabel(entry.layer)}`,
		`Veri kümesi: ${provenanceDatasetLabel(entry.dataset)}`,
		`Lisans: ${provenanceLicenseLabel(entry.license)}`,
		`Çözünürlük: ${resolution}`,
		entry.attribution ? `Atıf: ${sanitizeVisitorText(entry.attribution)}` : null,
		`Alınma: ${entry.retrieved_at}`,
		`Kaynak adresi: ${entry.source_url}`,
		`SHA-256: ${entry.sha256.slice(0, 16)}…`
	]
		.filter(Boolean)
		.join(' · ');
	const licenseLabel = provenanceLicenseShortLabel(entry.license);
	const docUrl = provenanceDatasetDocUrl(entry.dataset);
	return {
		source_label: provenanceKindLabel(entry.kind),
		value_label: `${licenseLabel} · ${resolution}`,
		title: `${layerLabel(entry.layer)} kaydı`,
		provenance_note: note,
		// Raw artifact URLs stay plain text in TechnicalDetails; only the
		// mapped dataset documentation/homepage becomes a labeled anchor.
		source_link_label: docUrl ? 'Veri kümesi kaynağı' : undefined,
		evidence_link: docUrl ?? undefined
	};
}

export function observationRowsFor(bundle: TwinBundle, fields?: string[]): EvidenceRow[] {
	return bundle.provenance_categories.observation
		.filter(isPaperObservation)
		.filter((entry) => !fields || (entry.field != null && fields.includes(entry.field)))
		.map(observationToTwinEvidence);
}

export function provenanceRowsFor(bundle: TwinBundle, predicate: (entry: TwinProvenanceEntry) => boolean): EvidenceRow[] {
	return bundle.provenance.filter(predicate).map(provenanceToEvidenceRow);
}

export function contradictionRows(bundle: TwinBundle): EvidenceRow[] {
	const rows = observationRowsFor(bundle, ['depth_m']);
	// If the bundle has multiple cited values but the observation rows are
	// shorter, keep only real rows; never synthesize values from the summary list.
	return rows;
}

export function contradictionSummary(bundle: TwinBundle): ConflictSummary {
	return summarizeConflictRows(
		contradictionRows(bundle).map((row) => ({ value_si: row.value_si ?? null, property_key: row.property_key ?? null, unit_si: row.unit_si ?? null }))
	);
}

export function buildContradictionRequest(bundle: TwinBundle): DrawerRequest {
	const rows = contradictionRows(bundle);
	const summary = summarizeConflictRows(
		rows.map((row) => ({ value_si: row.value_si ?? null, property_key: row.property_key ?? null, unit_si: row.unit_si ?? null }))
	);
	return {
		kind: 'rows',
		title: `${bundle.name} · Çelişen derinlik kaynakları`,
		rows,
		conflict: true,
		note: `${summary.total} kaynak · ${summary.compatible} uyumlu · ${summary.conflict} çelişkili. Değerler ortalanmaz; her makale alıntısı ayrı satırdır.`
	};
}

export function buildWaterRequest(bundle: TwinBundle): DrawerRequest {
	const rows = [
		...observationRowsFor(bundle, ['ph', 'salinity_quote_ppt', 'depth_m']).slice(0, 10),
		...provenanceRowsFor(bundle, (entry) =>
			['shoreline', 'water_chemistry', 'bathymetry', 'worldcover'].includes(entry.layer)
		)
	];
	const chem = bundle.meta.chemistry_summary;
	const bits: string[] = [];
	if (chem?.ph_min != null && chem?.ph_max != null) bits.push(`pH ${chem.ph_min}–${chem.ph_max}`);
	if (chem?.salinity_quote_ppt_max != null) bits.push(`tuzluluk max ${chem.salinity_quote_ppt_max}‰`);
	return {
		kind: 'rows',
		title: `${bundle.name} · Su yüzeyi ve optik kanıt`,
		rows,
		note: `Su optik tonu/berraklığı kayıtlı gerçek kimyasal sınırlardan türetilir (${bits.join(' · ') || 'kimyasal sınır kayıtta yok'}); Secchi/klorofil kaydı bu kayıtta yoktur, uydurulmaz.`
	};
}

export function buildTerrainRequest(bundle: TwinBundle): DrawerRequest {
	const rows = [
		...provenanceRowsFor(bundle, (entry) => ['terrain', 'worldcover', 'shoreline'].includes(entry.layer)),
		...observationRowsFor(bundle, ['depth_m']).slice(0, 8)
	];
	return {
		kind: 'rows',
		title: `${bundle.name} · Teraslı yükselti ve arazi kanıtı`,
		rows,
		note: `Yükselti basamak aralığı ${fmtNumber(bundle.contour_interval_m)} m; renk basamakları gösterim amaçlıdır. Ölçüm ve kaynak satırları ayrı tutulur.`
	};
}

/** Geology/habitat observation citations first, then water-depth/chemistry context. */
export function geologyObservationRows(bundle: TwinBundle): EvidenceRow[] {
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
	return selected.map(observationToTwinEvidence);
}

/** Resolve an entity's gate evidence ids against paper observation rows. */
export function entityCitationRows(bundle: TwinBundle, item: TwinEntityItem): EvidenceRow[] {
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
		rows.push(observationToTwinEvidence(entry));
		if (rows.length >= MAX_ENTITY_CITATION_ROWS) break;
	}
	return rows;
}

export function buildGeologyRequest(bundle: TwinBundle): DrawerRequest {
	const rows = [
		...geologyObservationRows(bundle),
		...provenanceRowsFor(bundle, (entry) =>
			[
				'habitat_evidence',
				'geology_characteristics',
				'terrain',
				'shoreline',
				'bathymetry'
			].includes(entry.layer)
		)
	];
	const section = bundle.section_metadata;
	const sectionName = twinSectionName(section);
	const sectionNote =
		section && sectionName
			? ` Bölüm: ${sectionName} · ${fmtNumber(section.span_km)} km · ${section.declaration_tr}.`
			: '';
	return {
		kind: 'rows',
		title: `${bundle.name} · ${twinArchetypeLabel(bundle.archetype)} · Jeolojik kesit ve kıyı kanıtı`,
		rows,
		note: `Kesit gösterimi: ${twinRepresentationLabelFor(bundle.representation_mode)} (${sanitizeVisitorText(bundle.representation_label_tr ?? twinRepresentationLabelFor(bundle.representation_mode))}).${sectionNote} Kesit blok duvarları jeolojik kesit gösterimidir; jeoloji/habitat gözlem satırları makale alıntılıdır; katman kayıtları veri kümesi, lisans ve çözünürlük taşır.`
	};
}

export function buildBathymetryRequest(bundle: TwinBundle): DrawerRequest {
	const hasBathy = hasTwinBathymetry(bundle);
	const maxRow = maxDepthEvidenceRow(bundle);
	const rows = [
		...(maxRow ? [maxRow] : []),
		...provenanceRowsFor(bundle, (entry) => ['bathymetry'].includes(entry.layer)),
		...observationRowsFor(bundle, ['depth_m']).slice(0, 10)
	];

	const sourceNote =
		'Kaynak veri kümesi, lisans ve atıf bilgisi teknik detaylarda listelenir.';
	const nodataCells = bundle.bathymetry.nodata_water_cells;
	const validCells = bundle.bathymetry.valid_water_cells;
	if (typeof nodataCells === 'number' && typeof validCells === 'number') {
		rows.splice(maxRow ? 1 : 0, 0, {
			source_label: 'Derinlik kaydı',
			title: 'Kıyı uyuşmazlığı boş su hücreleri',
			value_label: `${fmtNumber(nodataCells)} boş su hücresi · ${fmtNumber(validCells)} geçerli su hücresi`,
			provenance_note:
				'Kıyı çizgisiyle örtüşmeyen su hücreleri 0 m modellenir; delik veya dikey sivri uç oluşturmaz, sayı şeffafça taşınır.'
		});
	}
	const divergence = bundle.bathymetry.depth_divergence;
	if (divergence?.flagged) {
		const obs = divergence.cited_observation;
		rows.splice(maxRow ? 1 : 0, 0, {
			source_label: 'Derinlik kaydı',
			title: 'Modellenmiş derinlik ile makale gözlemi ayrıdır',
			value_label: `Model ${fmtNumber(divergence.modeled_max_depth_m)} m · makale ${fmtNumber(divergence.cited_max_depth_m)} m (${fmtNumber(divergence.ratio)}×)`,
			provenance_note: `Model gözlem değildir; alıntı makale ${obs.paper_id} · sayfa ${obs.page_no} satırında ayrı tutulur.`,
			paper_id: obs.paper_id,
			page_no: obs.page_no
		});
	}
	if (!hasBathy) {
		return {
			kind: 'rows',
			title: `${bundle.name} · Ölçülmüş derinlik verisi yok`,
			rows,
			note: 'Bu su kütlesi için ölçülmüş derinlik bulunmuyor: kesit çanağı, kesit derinlik düzlemi ve su seviyesi senaryosu gösterilmez; varsa makale derinlik gözlemleri ayrı satırdır.'
		};
	}
	const modelNote =
		bundle.bathymetry.status === 'marine_bathymetry_matched'
			? 'Deniz tabanı derinlik haritası kullanılıyor; raster tabanlı kaynaktır, alan ölçümü değildir.'
			: bundle.bathymetry.status === 'modeled_fallback' || bundle.bathymetry.is_modeled
				? 'Derinlik modellenmiştir; alan ölçümü değildir.'
				: 'Derinlik verisi kullanılıyor.';
	const divergenceNote = bundle.bathymetry.depth_divergence?.flagged
		? ` Model derinliği alıntılı gözlemden en az 2× sapıyor (model ${fmtNumber(bundle.bathymetry.depth_divergence.modeled_max_depth_m)} m, makale ${fmtNumber(bundle.bathymetry.depth_divergence.cited_max_depth_m)} m).`
		: '';
	const noCitedNote =
		bundle.bathymetry.depth_evidence_status === 'no_cited_max_depth_observation'
			? ' Alıntılı maksimum derinlik gözlemi yoktur; maksimum değer kaynak raster/model sınırıdır.'
			: '';
	return {
		kind: 'rows',
		title: `${bundle.name} · Derinlik ve kesit kanıtı`,
		rows,
		note: `${modelNote}${sourceNote ? ` ${sourceNote}.` : ''}${noCitedNote}${divergenceNote} Maksimum derinlik iddiası ${fmtNumber(bundle.bathymetry.max_depth_m)} m; çelişen kaynaklar ayrı satırdır.`
	};
}

export function entityGateNote(item: TwinEntityItem, workshop?: TwinWorkshopEntity): string {
	const gate = item.evidence_gate;
	const name = workshop?.name_tr ?? guildLabel(item.guild);
	const scientific =
		gate.scientific_name && !hasBannedJargon(gate.scientific_name) ? gate.scientific_name : null;
	const ruleSummary = gateRuleSummaryLabel(gate.rule);
	const evidenceCount = gate.evidence_ids?.length ?? 0;
	const evidenceType = (gate as TwinEntityGate & { evidence_type?: string }).evidence_type;
	const lines = [
		`Varlık: ${name}`,
		workshop?.short_desc_tr ? `Açıklama: ${sanitizeVisitorText(workshop.short_desc_tr)}` : null,
		`Grup: ${guildLabel(item.guild)}`,
		workshop?.evidence_policy
			? `Kanıt ilkesi: ${evidencePolicyLabel(workshop.evidence_policy)}`
			: null,
		evidenceType ? `Kanıt dayanağı: ${gateEvidenceTypeLabel(evidenceType)}` : null,
		`Kanıt sonucu: ${gateStatusLabel(gate.status)} (${gate.passed ? 'geçti' : 'geçmedi'})`,
		ruleSummary ? `Değerlendirme: ${ruleSummary}` : null,
		scientific ? `Bilimsel ad: ${scientific}` : null,
		gate.occurrence_id ? `GBIF kayıt no: ${gate.occurrence_id}` : null,
		gate.license_id ? `GBIF lisansı: ${provenanceLicenseLabel(gate.license_id)}` : null,
		evidenceCount > 0 ? `Dayanak makale alıntısı: ${evidenceCount} kayıt` : null,
		`Konum: ${fmtNumber(item.lat, 5)}, ${fmtNumber(item.lon, 5)} · yükseklik ${fmtNumber(item.elevation_m)} m · derinlik ${fmtNumber(item.depth_m)} m`
	];
	return lines.filter(Boolean).join(' · ');
}

export function buildEntityRequest(
	bundle: TwinBundle,
	item: TwinEntityItem,
	workshop?: TwinWorkshopEntity
): DrawerRequest {
	const provIds = new Set(item.provenance_ids);
	const provenanceRows = provenanceRowsFor(bundle, (entry) => provIds.has(entry.id));
	const visitorName = workshop?.name_tr ?? guildLabel(item.guild);
	const gateRow: EvidenceRow = {
		source_label: guildLabel(item.guild),
		title: `${visitorName} · ${guildLabel(item.guild)}`,
		value_label: item.evidence_gate.passed ? 'kanıt kapısı geçti' : 'kanıt kapısı geçmedi',
		provenance_note: entityGateNote(item, workshop),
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
					: guildLabel(item.guild),
			title: `GBIF gözlem kaydı ${item.evidence_gate.occurrence_id}`,
			provenance_note: `Kanıt türü: GBIF tür gözlemi · lisans: ${provenanceLicenseLabel(item.evidence_gate.license_id)} · eşleşme: ${matchMethodLabel(item.evidence_gate.match_method)} · kaynak adresi: ${item.evidence_gate.source_record_url ?? 'kayıtta yok'}`,
			evidence_link: item.evidence_gate.source_record_url
		});
	}
	const citationRows = entityCitationRows(bundle, item);
	const rows = [gateRow, ...occurrenceRows, ...citationRows, ...provenanceRows];
	const cssPos = workshop?.css_bg_pos_pct?.value;
	return {
		kind: 'rows',
		title: `${visitorName} · Varlık kanıtı`,
		rows,
		...(cssPos
			? {
					sprite: {
						bgPos: cssPos,
						name: visitorName,
						badge: workshop
							? `${guildLabel(item.guild)} · ${workshop.evidence_policy === 'evidence_gated' ? 'Kanıtlı' : 'Ortam'}`
							: guildLabel(item.guild)
					}
				}
			: {}),
		note: 'Varlık işaretçisi yalnız kayıtlı gerçek uygunluk/oluşum bilgisinden gelir; kanıt kimlikleri makale alıntılarına çözülür, fauna işaretleri kanıt kapısı olmadan çizilmez.'
	};
}

const GAP_REASON_LABELS_TR: Record<string, string> = {
	no_gbif_occurrences_artifact_for_lake: 'Bu göl için GBIF tür kaydı bulunmuyor',
	no_cells_passed_suitability_gate: 'Uygunluk kapısını geçen hücre yok',
	missing_karst_limestone_observation_evidence: 'Karst/kireçtaşı makale gözlemi yok',
	missing_volcanic_basalt_observation_evidence: 'Volkanik/bazalt makale gözlemi yok',
	missing_salt_crust_observation_evidence: 'Tuz kabuğu makale gözlemi yok',
	missing_reed_bed_feature_evidence: 'Sazlık öğesi kanıtı yok',
	missing_high_salinity_evidence: 'Yüksek tuzluluk kanıtı yok',
	missing_hydromagnesite_observation_evidence: 'Hidromanyezit makale gözlemi yok',
	missing_microbialite_observation_evidence: 'Mikrobiyalit makale gözlemi yok',
	missing_posidonia_observation_evidence: 'Deniz çayırı makale gözlemi yok',
	high_salinity_evidence_blocks_riparian_willow_gate: 'Yüksek tuzluluk kanıtı kıyı söğüdü koşulunu engelliyor',
	no_water_cell_occurrence: 'Su hücresinde oluşum yok',
	microbialite_tower_setting_excluded: 'Mikrobiyalit kule ortamı bu su kütlesi için uygun değil',
	no_matching_georeferenced_occurrence: 'Eşleşen konumlu tür kaydı yok'
};

function gapReasonLabel(reason: string | null | undefined): string {
	const raw = String(reason ?? '').trim();
	if (!raw) return 'Uygunluk kapısı geçmedi';
	return GAP_REASON_LABELS_TR[raw] ?? 'Bu su kütlesi için uygunluk koşulları sağlanmadı';
}

export function entityGapRows(bundle: TwinBundle): Array<{ canonicalId: string; reason: string; status: string; rule: string }> {
	const byId = new Map(
		(bundle.entities.evidence_gaps ?? []).map((gap) => [
			gap.canonical_id,
			{
				canonicalId: gap.canonical_id,
				reason: gapReasonLabel(gap.reason),
				status: 'İşaretçi çizilmedi',
				rule: gateRuleSummaryLabel(gap.rule) ?? ''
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
					reason: 'Bu su kütlesi için uygunluk kapısı geçmedi',
					status: 'İşaretçi çizilmedi',
					rule: gateRuleSummaryLabel(contract[id]?.evidence_gate) ?? ''
				}
			);
		});
}
