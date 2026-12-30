/**
 * Pure visitor-copy helpers for the HYDRO-LEGO-UX Epic 1 jargon purge.
 *
 * No DOM, fetch or framework access: Node's native TypeScript test runner
 * imports this module directly, while Svelte components stay thin and call
 * these label maps. Raw enum tokens and pipeline field names may only appear
 * inside the expanded technical evidence panel; all default visitor copy
 * passes through the mappings below.
 */

export const TECHNICAL_DETAILS_TITLE = 'Teknik & Kanıt Detayları';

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
	/\b(?:taxon|feature|trait|environment|unproven|littoral|pelagic|benthic|basin|simulated)\b/i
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
	const cleaned = text.replace(/DergiPark PDF/g, 'DergiParkBelgesi');
	for (const pattern of BANNED_JARGON_PATTERNS) {
		const global = new RegExp(pattern.source, pattern.flags.includes('g') ? pattern.flags : `${pattern.flags}g`);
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

/** Warm Turkish labels for twin bathymetry provenance statuses. */
export const BATHYMETRY_STATUS_LABELS_TR: Record<string, string> = {
	no_bathymetry: 'Ölçülmüş derinlik verisi yok',
	marine_bathymetry_matched: 'Deniz tabanı derinlik haritası',
	globathy_matched: 'Modellenmiş derinlik haritası',
	modeled_fallback: 'Modellenmiş derinlik haritası'
};

export function bathymetryStatusLabel(status: string | null | undefined): string {
	return BATHYMETRY_STATUS_LABELS_TR[status ?? ''] ?? 'Derinlik verisi';
}

/** Provenance category labels (four categories stay separate). */
export const PROVENANCE_KIND_LABELS_TR: Record<string, string> = {
	observation: 'Gözlem (makale)',
	geospatial_measured: 'Coğrafi ölçüm',
	geospatial_modeled: 'Coğrafi model',
	simulated: 'Simülasyon'
};

export function provenanceKindLabel(kind: string | null | undefined): string {
	return PROVENANCE_KIND_LABELS_TR[kind ?? ''] ?? 'Diğer kaynak';
}

/** Human labels for habitat entity kinds returned by the read-only API. */
export const ENTITY_KIND_LABELS_TR: Record<string, string> = {
	environment: 'Çevre ölçümü',
	taxon: 'Tür',
	feature: 'Habitat öğesi',
	trait: 'Özellik / olgu'
};

export function entityKindLabel(kind: string | null | undefined): string {
	return ENTITY_KIND_LABELS_TR[kind ?? ''] ?? 'Habitat öğesi';
}

/** Human labels for habitat depth zones returned by the read-only API. */
export const ENTITY_ZONE_LABELS_TR: Record<string, string> = {
	shore_air: 'Kıyı / Hava',
	littoral: 'Kıyı sığlığı',
	surface: 'Su yüzeyi',
	pelagic: 'Açık su',
	benthic: 'Dip / sediment',
	basin: 'Havza',
	unproven: 'Bölgesi kanıtlanmamış'
};

export function entityZoneLabel(zone: string | null | undefined): string {
	return ENTITY_ZONE_LABELS_TR[zone ?? ''] ?? 'Bölgesi kanıtlanmamış';
}

/** Human labels for provenance dataset layers. */
export const LAYER_LABELS_TR: Record<string, string> = {
	bathymetry: 'Derinlik verisi',
	shoreline: 'Kıyı çizgisi',
	terrain: 'Yükseklik / arazi',
	worldcover: 'Kara örtüsü',
	water_chemistry: 'Su kimyası',
	water_quality: 'Su kalitesi',
	habitat_evidence: 'Habitat kanıtı',
	geology_characteristics: 'Jeoloji özellikleri',
	fauna_occurrences: 'Fauna kayıtları',
	species_evidence: 'Tür kanıtı',
	theme_evidence: 'Tema kanıtı',
	dam_structure: 'Baraj yapısı'
};

export function layerLabel(layer: string | null | undefined): string {
	return LAYER_LABELS_TR[layer ?? ''] ?? 'Coğrafi katman';
}

/** Human labels for entity guild ids. */
export const GUILD_LABELS_TR: Record<string, string> = {
	flora_shore: 'Kıyı florası',
	geology_landform: 'Jeoloji & yer şekli',
	aquatic_benthic: 'Sucul & bentik',
	fauna_underwater: 'Su altı faunası',
	fauna_birds_riparian: 'Kuşlar & kıyı yaşamı',
	climate_atmosphere: 'İklim & atmosfer',
	// Legacy v2 guild tokens remain outside visitor copy; kept for old data.
	flora: 'Kıyı florası',
	geology_shore: 'Jeoloji & yer şekli',
	structure: 'Jeoloji & yer şekli',
	fauna_evidence_gated: 'Kanıtla desteklenen fauna'
};

export function guildLabel(guild: string | null | undefined): string {
	return GUILD_LABELS_TR[guild ?? ''] ?? 'Varlık';
}

/** Warm shoreline source labels (source names live in the technical panel). */
export const SHORELINE_LABELS_TR: Record<string, string> = {
	osm: 'Açık harita kıyı çizgisi',
	hydrolakes: 'Göl sınırı veri kümesi',
	worldcover: 'Uydu kara örtüsü'
};

export function shorelineLabel(source: string | null | undefined): string {
	const normalized = String(source ?? '').trim().toLowerCase();
	return SHORELINE_LABELS_TR[normalized] ?? 'Kıyı çizgisi verisi';
}

/** Human extraction-method labels; raw pipeline method names stay in data attributes. */
export const EXTRACTION_METHOD_LABELS_TR: Record<string, string> = {
	'pattern-v1': 'Metin kalıbı eşleştirmesi',
	'habitat-traits-v1': 'Habitat özellikleri çıkarımı',
	'taxon-mentions-v1': 'Tür kaydı çıkarımı',
	manual: 'El ile doğrulama'
};

export function extractionMethodLabel(method: string | null | undefined): string {
	const raw = String(method ?? '').trim();
	if (!raw) return 'Belirtilmemiş';
	const known = EXTRACTION_METHOD_LABELS_TR[raw.toLowerCase()];
	if (known) return known;
	if (/^regex(?:$|_)/i.test(raw)) return 'Metin kuralıyla çıkarım';
	if (/table/i.test(raw)) return 'Tablo metninden çıkarım';
	if (/caption/i.test(raw)) return 'Başlık ve altyazıdan çıkarım';
	return 'Belgelenmiş çıkarım yöntemi';
}

/** Warm labels for twin water-optics preset keys. */
export const WATER_PRESET_LABELS_TR: Record<string, string> = {
	mesotrophic_freshwater: 'Tatlı su',
	soda_lake: 'Sodalı göl suyu',
	saline_pan: 'Tuzlu sığ su',
	oligotrophic_karst: 'Berrak karst suyu',
	wetland: 'Sulak alan suyu'
};

export function waterPresetLabel(presetKey: string | null | undefined): string {
	return WATER_PRESET_LABELS_TR[presetKey ?? ''] ?? 'Doğal su';
}

/** Human palette preset names. */
export const PALETTE_LABELS_TR: Record<string, string> = {
	nocturne_monolith: 'Nocturne Monolith (gece)',
	daylight_imhof: 'Daylight Imhof (gündüz)'
};

export function paletteLabel(name: string | null | undefined): string {
	const raw = String(name ?? '');
	return PALETTE_LABELS_TR[raw] ?? 'Gece paleti';
}

/** Warm sentence for a twin bathymetry source; technical identifiers stay in the panel. */
export function bathymetrySummaryLabel(options: {
	status?: string | null;
	isModeled?: boolean | null;
	model?: string | null;
	dataset?: string | null;
	sourceLicense?: string | null;
	sourceAttribution?: string | null;
}): string {
	const status = options.status ?? '';
	if (status === 'no_bathymetry') {
		return 'Bu su kütlesi için ölçülmüş derinlik bulunmuyor; düz su yüzeyi gösterilir, kesit çanağı ve su seviyesi senaryosu devre dışıdır.';
	}
	if (status === 'marine_bathymetry_matched') {
		return 'Deniz tabanı için hazırlanmış derinlik haritası kullanılıyor; bu bir alan ölçümü değil, raster tabanlı bir kaynaktır.';
	}
	if (status === 'modeled_fallback' || options.isModeled) {
		return 'Modellenmiş derinlik kullanılıyor; bu bir alan ölçümü değildir.';
	}
	return 'Derinlik verisi kullanılıyor; kaynak ve lisans bilgisi teknik detaylarda yer alır.';
}
