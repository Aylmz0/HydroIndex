/**
 * Visitor-copy helpers for the HYDRO-LEGO-UX jargon purge, now locale-aware.
 *
 * Pure (no DOM/fetch): Node's native TypeScript runner imports this module
 * directly, while Svelte components stay thin and pass `$locale`. Every
 * label comes from the typed TR/EN dictionary; unknown runtime tokens fall
 * back to safe warm copy instead of leaking raw enum values.
 */

import {
	tIn,
	type DictionaryKey,
	type Locale
} from './i18n/dictionary.ts';

export const TECHNICAL_DETAILS_TITLE = tIn('tr', 'copy.technicalTitle');

/** Pure initial state for the technical details disclosure (collapsed). */
export function technicalDetailsInitialState(): { open: boolean } {
	return { open: false };
}

/**
 * Patterns that must never appear in default visitor-facing text.
 * They cover raw pipeline field names, snake_case enum tokens, cryptic
 * acronyms and bare PDF link labels called out by the epic spec.
 */
export const BANNED_JARGON_PATTERNS: readonly RegExp[] = [
	/\bpaper_id\b/i,
	/\bpage_no\b/i,
	/\bquote_span\b/i,
	/\bextraction_method\b/i,
	/\bh-A-V\b/,
	/\bregex_[a-z0-9_]+\b/i,
	/\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b/i,
	/\bHydroLAKES\b/i,
	/\bGLOBathy\b/i,
	/\bEMODnet\b/i,
	/\bOSM\b/,
	/\bPDF\b/,
	/\bno_bathymetry\b/i,
	/\bmarine_bathymetry_matched\b/i,
	/\bmodeled_fallback\b/i,
	/\bglobathy_matched\b/i,
	/\bscaled_corroborated\b/i,
	/\bnominal_absent\b/i,
	/\bflow_cross_section\b/i,
	/\bgeospatial_modeled\b/i,
	/\bgeospatial_measured\b/i,
	/\b(?:taxon|feature|trait|environment|unproven|littoral|pelagic|benthic|basin|simulated)\b/i,
	// Engineering/internal phrases that must stay out of visitor copy.
	/\bRejim WebGL\b/i,
	/\bWebGL\b/i,
	/\bortografik\b/i,
	/Düşey abartı/i,
	/\bKontur\b/i,
	/statik katalog/i,
	/çevrimdışı katalog/i,
	/\bsalt okunur\b/i,
	/Lego düzeneği/i,
	/\bAPI\b/,
	/\(#\d+\)/
];

/**
 * Return unique banned jargon matches found in a text block.
 *
 * Args:
 *   text: Visitor-visible text (for example document.body.innerText).
 *
 * Returns:
 *   Sorted lowercase match strings; empty when the copy is clean.
 */
export function findBannedJargon(text: string): string[] {
	const found = new Set<string>();
	// Owner-approved Liquid Glass v4 Evidence Card pill label; bare "PDF" stays banned.
	// URLs are machine-addressed provenance links (source_url), not visitor copy.
	const cleaned = text
		.replace(/DergiPark PDF/g, 'DergiParkBelgesi')
		.replace(/[a-z][a-z0-9+.-]*:\/\/\S+/gi, ' ');
	for (const pattern of BANNED_JARGON_PATTERNS) {
		const global = new RegExp(
			pattern.source,
			pattern.flags.includes('g') ? pattern.flags : `${pattern.flags}g`
		);
		for (const match of cleaned.matchAll(global)) {
			const token = (match[0] ?? '').trim();
			if (token) found.add(token.toLowerCase());
		}
	}
	return [...found].sort();
}

/** True when a text block contains any banned jargon token. */
export function hasBannedJargon(text: string): boolean {
	return findBannedJargon(text).length > 0;
}

const BATHYMETRY_STATUS_KEYS: Record<string, DictionaryKey> = {
	no_bathymetry: 'bathymetry.noData',
	marine_bathymetry_matched: 'bathymetry.marine',
	globathy_matched: 'bathymetry.modeled',
	modeled_fallback: 'bathymetry.modeled'
};

/** Warm labels for twin bathymetry provenance statuses (TR map kept for compatibility). */
export const BATHYMETRY_STATUS_LABELS_TR: Record<string, string> = {
	no_bathymetry: tIn('tr', 'bathymetry.noData'),
	marine_bathymetry_matched: tIn('tr', 'bathymetry.marine'),
	globathy_matched: tIn('tr', 'bathymetry.modeled'),
	modeled_fallback: tIn('tr', 'bathymetry.modeled')
};

export function bathymetryStatusLabel(
	status: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const key = BATHYMETRY_STATUS_KEYS[status ?? ''];
	return tIn(locale, key ?? 'bathymetry.data');
}

/** Provenance category labels (four categories stay separate). */
const PROVENANCE_KIND_KEYS: Record<string, DictionaryKey> = {
	observation: 'provenanceKinds.observation',
	geospatial_measured: 'provenanceKinds.geospatial_measured',
	geospatial_modeled: 'provenanceKinds.geospatial_modeled',
	simulated: 'provenanceKinds.simulated'
};

export const PROVENANCE_KIND_LABELS_TR: Record<string, string> = {
	observation: tIn('tr', 'provenanceKinds.observation'),
	geospatial_measured: tIn('tr', 'provenanceKinds.geospatial_measured'),
	geospatial_modeled: tIn('tr', 'provenanceKinds.geospatial_modeled'),
	simulated: tIn('tr', 'provenanceKinds.simulated')
};

export function provenanceKindLabel(
	kind: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const key = PROVENANCE_KIND_KEYS[kind ?? ''];
	return tIn(locale, key ?? 'copy.otherSource');
}

/** Human labels for habitat entity kinds returned by the read-only API. */
const ENTITY_KIND_KEYS: Record<string, DictionaryKey> = {
	environment: 'entityKinds.environment',
	taxon: 'entityKinds.taxon',
	feature: 'entityKinds.feature',
	trait: 'entityKinds.trait'
};

export const ENTITY_KIND_LABELS_TR: Record<string, string> = {
	environment: tIn('tr', 'entityKinds.environment'),
	taxon: tIn('tr', 'entityKinds.taxon'),
	feature: tIn('tr', 'entityKinds.feature'),
	trait: tIn('tr', 'entityKinds.trait')
};

export function entityKindLabel(
	kind: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const key = ENTITY_KIND_KEYS[kind ?? ''];
	return tIn(locale, key ?? 'entityKinds.feature');
}


/** Localized labels for habitat badge_label strings returned by the read-only API. */
const HABITAT_BADGE_KEYS: Record<string, DictionaryKey> = {
	'Ölçüm şamandırası': 'habitatBadge.measurementBuoy',
	'Literatür': 'habitatBadge.literature',
	'Gözlem kaydı': 'habitatBadge.observation',
	'Gözlem kaydı + Literatür': 'habitatBadge.observationLiterature',
	'Habitat öğesi': 'habitatBadge.habitatElement',
	'Karakteristik olgu': 'habitatBadge.characteristicPhenomenon'
};

export function habitatBadgeLabel(
	label: string | null | undefined,
	kind: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const raw = label?.trim() ?? '';
	if (!raw) return '';
	const key = HABITAT_BADGE_KEYS[raw];
	if (key) return tIn(locale, key);
	return locale === 'en' ? entityKindLabel(kind, locale) : raw;
}

/** Human labels for habitat depth zones returned by the read-only API. */
const ENTITY_ZONE_KEYS: Record<string, DictionaryKey> = {
	shore_air: 'habitatZones.shore_air',
	littoral: 'habitatZones.littoral',
	surface: 'habitatZones.surface',
	pelagic: 'habitatZones.pelagic',
	benthic: 'habitatZones.benthic',
	basin: 'habitatZones.basin',
	unproven: 'habitatZones.unproven'
};

export const ENTITY_ZONE_LABELS_TR: Record<string, string> = {
	shore_air: tIn('tr', 'habitatZones.shore_air'),
	littoral: tIn('tr', 'habitatZones.littoral'),
	surface: tIn('tr', 'habitatZones.surface'),
	pelagic: tIn('tr', 'habitatZones.pelagic'),
	benthic: tIn('tr', 'habitatZones.benthic'),
	basin: tIn('tr', 'habitatZones.basin'),
	unproven: tIn('tr', 'habitatZones.unproven')
};

export function entityZoneLabel(
	zone: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const key = ENTITY_ZONE_KEYS[zone ?? ''];
	return tIn(locale, key ?? 'habitatZones.unproven');
}

/** Human labels for provenance dataset layers. */
const LAYER_KEYS: Record<string, DictionaryKey> = {
	bathymetry: 'provenanceLayers.bathymetry',
	shoreline: 'provenanceLayers.shoreline',
	terrain: 'provenanceLayers.terrain',
	worldcover: 'provenanceLayers.worldcover',
	water_chemistry: 'provenanceLayers.water_chemistry',
	water_quality: 'provenanceLayers.water_quality',
	habitat_evidence: 'provenanceLayers.habitat_evidence',
	geology_characteristics: 'provenanceLayers.geology_characteristics',
	fauna_occurrences: 'provenanceLayers.fauna_occurrences',
	species_evidence: 'provenanceLayers.species_evidence',
	theme_evidence: 'provenanceLayers.theme_evidence',
	dam_structure: 'provenanceLayers.dam_structure'
};

export const LAYER_LABELS_TR: Record<string, string> = {
	bathymetry: tIn('tr', 'provenanceLayers.bathymetry'),
	shoreline: tIn('tr', 'provenanceLayers.shoreline'),
	terrain: tIn('tr', 'provenanceLayers.terrain'),
	worldcover: tIn('tr', 'provenanceLayers.worldcover'),
	water_chemistry: tIn('tr', 'provenanceLayers.water_chemistry'),
	water_quality: tIn('tr', 'provenanceLayers.water_quality'),
	habitat_evidence: tIn('tr', 'provenanceLayers.habitat_evidence'),
	geology_characteristics: tIn('tr', 'provenanceLayers.geology_characteristics'),
	fauna_occurrences: tIn('tr', 'provenanceLayers.fauna_occurrences'),
	species_evidence: tIn('tr', 'provenanceLayers.species_evidence'),
	theme_evidence: tIn('tr', 'provenanceLayers.theme_evidence'),
	dam_structure: tIn('tr', 'provenanceLayers.dam_structure')
};

export function layerLabel(
	layer: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const key = LAYER_KEYS[layer ?? ''];
	return tIn(locale, key ?? 'copy.geoLayers');
}

/** Human labels for entity guild ids (legacy v2 tokens map to current guilds). */
const GUILD_KEYS: Record<string, DictionaryKey> = {
	flora_shore: 'guilds.flora_shore',
	geology_landform: 'guilds.geology_landform',
	aquatic_benthic: 'guilds.aquatic_benthic',
	fauna_underwater: 'guilds.fauna_underwater',
	fauna_birds_riparian: 'guilds.fauna_birds_riparian',
	climate_atmosphere: 'guilds.climate_atmosphere',
	flora: 'guilds.flora_shore',
	geology_shore: 'guilds.geology_landform',
	structure: 'guilds.geology_landform',
	fauna_evidence_gated: 'copy.faunaGated'
};

export const GUILD_LABELS_TR: Record<string, string> = {
	flora_shore: tIn('tr', 'guilds.flora_shore'),
	geology_landform: tIn('tr', 'guilds.geology_landform'),
	aquatic_benthic: tIn('tr', 'guilds.aquatic_benthic'),
	fauna_underwater: tIn('tr', 'guilds.fauna_underwater'),
	fauna_birds_riparian: tIn('tr', 'guilds.fauna_birds_riparian'),
	climate_atmosphere: tIn('tr', 'guilds.climate_atmosphere'),
	flora: tIn('tr', 'guilds.flora_shore'),
	geology_shore: tIn('tr', 'guilds.geology_landform'),
	structure: tIn('tr', 'guilds.geology_landform'),
	fauna_evidence_gated: tIn('tr', 'copy.faunaGated')
};

export function guildLabel(
	guild: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const key = GUILD_KEYS[guild ?? ''];
	return tIn(locale, key ?? 'copy.entityFallback');
}

/** Warm shoreline source labels (source names live in the technical panel). */
const SHORELINE_KEYS: Record<string, DictionaryKey> = {
	osm: 'shoreline.osm',
	hydrolakes: 'shoreline.hydrolakes',
	worldcover: 'shoreline.worldcover'
};

export const SHORELINE_LABELS_TR: Record<string, string> = {
	osm: tIn('tr', 'shoreline.osm'),
	hydrolakes: tIn('tr', 'shoreline.hydrolakes'),
	worldcover: tIn('tr', 'shoreline.worldcover')
};

export function shorelineLabel(
	source: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const normalized = String(source ?? '').trim().toLowerCase();
	return tIn(locale, SHORELINE_KEYS[normalized] ?? 'shoreline.unknown');
}

/** Human extraction-method labels; raw pipeline method names stay in data attributes. */
const EXTRACTION_METHOD_KEYS: Record<string, DictionaryKey> = {
	'pattern-v1': 'extraction.pattern',
	'habitat-traits-v1': 'extraction.habitatTraits',
	'taxon-mentions-v1': 'extraction.taxonMentions',
	manual: 'extraction.manual'
};

export const EXTRACTION_METHOD_LABELS_TR: Record<string, string> = {
	'pattern-v1': tIn('tr', 'extraction.pattern'),
	'habitat-traits-v1': tIn('tr', 'extraction.habitatTraits'),
	'taxon-mentions-v1': tIn('tr', 'extraction.taxonMentions'),
	manual: tIn('tr', 'extraction.manual')
};

export function extractionMethodLabel(
	method: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const raw = String(method ?? '').trim();
	if (!raw) return tIn(locale, 'extraction.unspecified');
	const key = EXTRACTION_METHOD_KEYS[raw.toLowerCase()];
	if (key) return tIn(locale, key);
	if (/^regex(?:$|_)/i.test(raw)) return tIn(locale, 'extraction.regex');
	if (/table/i.test(raw)) return tIn(locale, 'extraction.table');
	if (/caption/i.test(raw)) return tIn(locale, 'extraction.caption');
	return tIn(locale, 'extraction.fallback');
}

/** Warm labels for twin water-optics preset keys. */
const WATER_PRESET_KEYS: Record<string, DictionaryKey> = {
	mesotrophic_freshwater: 'waterPresets.mesotrophic_freshwater',
	soda_lake: 'waterPresets.soda_lake',
	saline_pan: 'waterPresets.saline_pan',
	oligotrophic_karst: 'waterPresets.oligotrophic_karst',
	wetland: 'waterPresets.wetland'
};

export const WATER_PRESET_LABELS_TR: Record<string, string> = {
	mesotrophic_freshwater: tIn('tr', 'waterPresets.mesotrophic_freshwater'),
	soda_lake: tIn('tr', 'waterPresets.soda_lake'),
	saline_pan: tIn('tr', 'waterPresets.saline_pan'),
	oligotrophic_karst: tIn('tr', 'waterPresets.oligotrophic_karst'),
	wetland: tIn('tr', 'waterPresets.wetland')
};

export function waterPresetLabel(
	presetKey: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const key = WATER_PRESET_KEYS[presetKey ?? ''];
	return tIn(locale, key ?? 'copy.naturalWater');
}

/** Human palette preset names. */
export const PALETTE_LABELS_TR: Record<string, string> = {
	nocturne_monolith: tIn('tr', 'palettes.nocturne_monolith'),
	daylight_imhof: tIn('tr', 'palettes.daylight_imhof')
};

export function paletteLabel(
	name: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const raw = String(name ?? '');
	if (raw === 'nocturne_monolith') return tIn(locale, 'palettes.nocturne_monolith');
	if (raw === 'daylight_imhof') return tIn(locale, 'palettes.daylight_imhof');
	return tIn(locale, 'palettes.default');
}

/** Human labels for entity evidence policies (raw policy tokens stay internal). */
const POLICY_KEYS: Record<string, DictionaryKey> = {
	ambient_biome: 'policy.ambient_biome',
	evidence_gated: 'policy.evidence_gated'
};

export const EVIDENCE_POLICY_LABELS_TR: Record<string, string> = {
	ambient_biome: tIn('tr', 'policy.ambient_biome'),
	evidence_gated: tIn('tr', 'policy.evidence_gated')
};

export function evidencePolicyLabel(
	policy: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const key = POLICY_KEYS[policy ?? ''];
	return tIn(locale, key ?? 'policy.fallback');
}

/** Human labels for entity gate outcomes. */
const GATE_STATUS_KEYS: Record<string, DictionaryKey> = {
	suitability_gate_passed: 'gateStatus.suitability_gate_passed',
	evidence_backed_occurrence: 'gateStatus.evidence_backed_occurrence'
};

export const GATE_STATUS_LABELS_TR: Record<string, string> = {
	suitability_gate_passed: tIn('tr', 'gateStatus.suitability_gate_passed'),
	evidence_backed_occurrence: tIn('tr', 'gateStatus.evidence_backed_occurrence')
};

export function gateStatusLabel(
	status: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const key = GATE_STATUS_KEYS[status ?? ''];
	return tIn(locale, key ?? 'gateStatus.fallback');
}

/** Human labels for the evidence type behind an entity gate. */
const GATE_EVIDENCE_TYPE_KEYS: Record<string, DictionaryKey> = {
	geo_suitability: 'gateEvidence.geo_suitability',
	paper_observation: 'gateEvidence.paper_observation',
	gbif_occurrence: 'gateEvidence.gbif_occurrence'
};

export const GATE_EVIDENCE_TYPE_LABELS_TR: Record<string, string> = {
	geo_suitability: tIn('tr', 'gateEvidence.geo_suitability'),
	paper_observation: tIn('tr', 'gateEvidence.paper_observation'),
	gbif_occurrence: tIn('tr', 'gateEvidence.gbif_occurrence')
};

export function gateEvidenceTypeLabel(
	kind: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const key = GATE_EVIDENCE_TYPE_KEYS[kind ?? ''];
	return tIn(locale, key ?? 'gateEvidence.fallback');
}

/** Human labels for how a GBIF occurrence matched a lake polygon. */
const MATCH_METHOD_KEYS: Record<string, DictionaryKey> = {
	spatial_inside: 'matchMethod.spatial_inside',
	spatial_shore_buffer: 'matchMethod.spatial_shore_buffer'
};

export const MATCH_METHOD_LABELS_TR: Record<string, string> = {
	spatial_inside: tIn('tr', 'matchMethod.spatial_inside'),
	spatial_shore_buffer: tIn('tr', 'matchMethod.spatial_shore_buffer')
};

export function matchMethodLabel(
	method: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const key = MATCH_METHOD_KEYS[method ?? ''];
	return tIn(locale, key ?? 'matchMethod.fallback');
}

/** Variables replaced so raw dataset/attribution tokens never reach visitor copy. */
const VISITOR_TEXT_REPLACEMENTS_TR: Array<[RegExp, string]> = [
	[/no_bathymetry/gi, 'ölçülmüş derinlik verisi yok'],
	[/HydroLAKES/gi, 'göl sınırı veri kümesi'],
	[/GLOBathy/gi, 'küresel göl derinlik veri kümesi'],
	[/EMODnet/gi, 'Avrupa deniz tabanı derinlik ağı'],
	[/\bOSM\b/g, 'açık harita'],
	[/\bPDF\b/gi, 'belge'],
	[/habitat\s+feature\s+extraction/gi, 'habitat öğesi çıkarımı'],
	[/habitat\s+trait\s+extraction/gi, 'habitat özelliği çıkarımı'],
	[/\btaxa\b/gi, 'türler'],
	[/\btaxon\b/gi, 'tür'],
	[/\bfeatures\b/gi, 'öğeler'],
	[/\bfeature\b/gi, 'öğe'],
	[/\btraits\b/gi, 'özellikler'],
	[/\btrait\b/gi, 'özellik'],
	[/\benvironments\b/gi, 'çevreler'],
	[/\benvironment\b/gi, 'çevre'],
	[/\bunproven\b/gi, 'kanıtlanmamış'],
	[/\blittoral\b/gi, 'kıyı'],
	[/\bpelagic\b/gi, 'açık su'],
	[/\bbenthic\b/gi, 'dip'],
	[/\bbasins\b/gi, 'havzalar'],
	[/\bbasin\b/gi, 'havza'],
	[/\bsimulated\b/gi, 'benzetim']
];

const VISITOR_TEXT_REPLACEMENTS_EN: Array<[RegExp, string]> = [
	[/no_bathymetry/gi, 'no measured depth data'],
	[/HydroLAKES/gi, 'lake boundary dataset'],
	[/GLOBathy/gi, 'global lake depth dataset'],
	[/EMODnet/gi, 'European seafloor bathymetry network'],
	[/\bOSM\b/g, 'open map'],
	[/\bPDF\b/gi, 'document'],
	[/habitat\s+feature\s+extraction/gi, 'habitat feature extraction'],
	[/habitat\s+trait\s+extraction/gi, 'habitat trait extraction'],
	[/\btaxa\b/gi, 'taxa'],
	[/\btaxon\b/gi, 'species'],
	[/\bfeatures\b/gi, 'features'],
	[/\bfeature\b/gi, 'feature'],
	[/\btraits\b/gi, 'traits'],
	[/\btrait\b/gi, 'trait'],
	[/\benvironments\b/gi, 'environments'],
	[/\benvironment\b/gi, 'environment'],
	[/\bunproven\b/gi, 'unproven'],
	[/\blittoral\b/gi, 'shoreline'],
	[/\bpelagic\b/gi, 'open water'],
	[/\bbenthic\b/gi, 'benthic'],
	[/\bbasins\b/gi, 'basins'],
	[/\bbasin\b/gi, 'basin'],
	[/\bsimulated\b/gi, 'simulated']
];

/** Replace raw tokens and snake_case words inside otherwise human-readable text. */
export function sanitizeVisitorText(
	text: string | null | undefined,
	locale: Locale = 'tr'
): string {
	let out = String(text ?? '');
	const replacements = locale === 'en' ? VISITOR_TEXT_REPLACEMENTS_EN : VISITOR_TEXT_REPLACEMENTS_TR;
	for (const [pattern, replacement] of replacements) {
		out = out.replace(pattern, replacement);
	}
	out = out.replace(/\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b/gi, (token) => token.replace(/_/g, ' '));
	return out.trim();
}

/** Human dataset labels (never raw dataset slugs or product tokens). */
export function provenanceDatasetLabel(
	dataset: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const raw = String(dataset ?? '');
	if (/no_bathymetry/i.test(raw) && /delta|wetland/i.test(raw)) {
		return tIn(locale, 'dataset.noBathymetryDelta');
	}
	if (/no_bathymetry/i.test(raw)) return tIn(locale, 'dataset.noBathymetryRiver');
	if (/GLOBathy/i.test(raw)) return tIn(locale, 'dataset.globathy');
	if (/EMODnet/i.test(raw)) return tIn(locale, 'dataset.emodnet');
	if (/HydroLAKES/i.test(raw)) return tIn(locale, 'dataset.hydrolakes');
	if (/WorldCover/i.test(raw) && /permanent\s+water/i.test(raw)) {
		return tIn(locale, 'dataset.worldcoverWater');
	}
	if (/WorldCover/i.test(raw)) return tIn(locale, 'dataset.worldcover');
	if (/Copernicus\s+DEM/i.test(raw)) return tIn(locale, 'dataset.copernicusDem');
	if (/Nominatim/i.test(raw) && /dam/i.test(raw)) return tIn(locale, 'dataset.nominatimDam');
	if (/Nominatim/i.test(raw)) return tIn(locale, 'dataset.nominatim');
	if (/Overpass/i.test(raw)) return tIn(locale, 'dataset.overpass');
	if (/OpenStreetMap/i.test(raw)) return tIn(locale, 'dataset.openStreetMap');
	if (!raw.trim()) return tIn(locale, 'dataset.missing');
	return sanitizeVisitorText(raw, locale);
}

/** Short human license label for evidence row value cells. */
export function provenanceLicenseShortLabel(
	license: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const raw = String(license ?? '');
	if (/^CC0/i.test(raw)) return tIn(locale, 'license.short.cc0');
	if (/^CC-BY/i.test(raw)) return tIn(locale, 'license.short.ccBy');
	if (/^ODbL/i.test(raw)) return tIn(locale, 'license.short.odbl');
	if (/Copernicus\s+DEM/i.test(raw)) return tIn(locale, 'license.short.copernicus');
	if (/Source-paper/i.test(raw)) return tIn(locale, 'license.short.paper');
	if (!raw.trim()) return tIn(locale, 'license.short.missing');
	return tIn(locale, 'license.short.fallback');
}

/** Full human license label for technical provenance notes. */
export function provenanceLicenseLabel(
	license: string | null | undefined,
	locale: Locale = 'tr'
): string {
	const raw = String(license ?? '');
	if (/^CC0/i.test(raw)) {
		if (/no_bathymetry|no depth/i.test(raw)) return tIn(locale, 'license.long.cc0NoDepth');
		if (/raster/i.test(raw)) return tIn(locale, 'license.long.cc0Raster');
		return tIn(locale, 'license.long.cc0');
	}
	if (/^CC-BY/i.test(raw)) return tIn(locale, 'license.long.ccBy');
	if (/^ODbL/i.test(raw)) return tIn(locale, 'license.long.odbl');
	if (/Copernicus\s+DEM/i.test(raw)) return tIn(locale, 'license.long.copernicus');
	if (/Source-paper/i.test(raw)) return tIn(locale, 'license.long.paper');
	if (!raw.trim()) return tIn(locale, 'license.long.missing');
	return sanitizeVisitorText(raw, locale);
}

export function gateRuleSummaryLabel(
	rule: string | null | undefined,
	locale: Locale = 'tr'
): string | null {
	const raw = String(rule ?? '');
	if (!raw.trim()) return null;
	const low = raw.toLowerCase();
	const key = ruleKey(low);
	return tIn(locale, key);
}

function ruleKey(low: string): DictionaryKey {
	if (low.includes('dam crest')) return 'gateRule.damCrest';
	if (low.includes('cited salinity')) return 'gateRule.citedSalinity';
	if (low.includes('cited salt crust')) return 'gateRule.citedSaltCrust';
	if (low.includes('cited volcanic/basalt')) return 'gateRule.citedVolcanic';
	if (low.includes('cited karst/limestone')) return 'gateRule.citedKarst';
	if (low.includes('hydromagnesite')) return 'gateRule.hydromagnesite';
	if (low.includes('posidonia') || low.includes('deniz çayırı')) return 'gateRule.posidonia';
	if (low.includes('river riparian gallery')) return 'gateRule.riverRiparian';
	if (low.includes('river alluvial bar')) return 'gateRule.riverAlluvial';
	if (low.includes('coastal cliff')) return 'gateRule.coastalCliff';
	if (low.includes('reed_bed')) return 'gateRule.reedBed';
	if (low.includes('wetland water/herbaceous_wetland')) return 'gateRule.wetland';
	if (low.includes('depth_m>=') || low.includes('max_depth')) return 'gateRule.depth';
	if (low.includes('worldcover=tree_cover')) return 'gateRule.treeCover';
	if (low.includes('water') && low.includes('depth_m')) return 'gateRule.waterDepth';
	if (low.includes('worldcover in') && low.includes('land')) return 'gateRule.landVegetation';
	if (low.includes('slope_deg') && low.includes('shore_dist_m')) return 'gateRule.slopeShore';
	if (low.includes('slope_deg')) return 'gateRule.slope';
	if (low.includes('georeferenced occurrence')) return 'gateRule.georeferenced';
	return 'gateRule.fallback';
}

/** Warm sentence for a twin bathymetry source; technical identifiers stay in the panel. */
export function bathymetrySummaryLabel(
	options: {
		status?: string | null;
		isModeled?: boolean | null;
		model?: string | null;
		dataset?: string | null;
		sourceLicense?: string | null;
		sourceAttribution?: string | null;
	},
	locale: Locale = 'tr'
): string {
	const status = options.status ?? '';
	if (status === 'no_bathymetry') return tIn(locale, 'bathymetry.summary.noData');
	if (status === 'marine_bathymetry_matched') return tIn(locale, 'bathymetry.summary.marine');
	if (status === 'modeled_fallback' || options.isModeled) return tIn(locale, 'bathymetry.summary.modeled');
	return tIn(locale, 'bathymetry.summary.data');
}
