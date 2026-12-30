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

/** Human labels for entity evidence policies (raw policy tokens stay internal). */
export const EVIDENCE_POLICY_LABELS_TR: Record<string, string> = {
	ambient_biome: 'Ortam türü',
	evidence_gated: 'Kanıtla desteklenen'
};

export function evidencePolicyLabel(policy: string | null | undefined): string {
	return EVIDENCE_POLICY_LABELS_TR[policy ?? ''] ?? 'Kanıt kuralıyla';
}

/** Human labels for entity gate outcomes. */
export const GATE_STATUS_LABELS_TR: Record<string, string> = {
	suitability_gate_passed: 'Uygunluk kapısı geçildi',
	evidence_backed_occurrence: 'Kanıtlı tür kaydıyla doğrulandı'
};

export function gateStatusLabel(status: string | null | undefined): string {
	return GATE_STATUS_LABELS_TR[status ?? ''] ?? 'Kanıt kapısı sonucu';
}

/** Human labels for the evidence type behind an entity gate. */
export const GATE_EVIDENCE_TYPE_LABELS_TR: Record<string, string> = {
	geo_suitability: 'Coğrafi uygunluk',
	paper_observation: 'Makale gözlemi',
	gbif_occurrence: 'GBIF tür kaydı'
};

export function gateEvidenceTypeLabel(kind: string | null | undefined): string {
	return GATE_EVIDENCE_TYPE_LABELS_TR[kind ?? ''] ?? 'Kanıt kaydı';
}

/** Human labels for how a GBIF occurrence matched a lake polygon. */
export const MATCH_METHOD_LABELS_TR: Record<string, string> = {
	spatial_inside: 'göl alanı içinde',
	spatial_shore_buffer: 'kıyı kuşağında'
};

export function matchMethodLabel(method: string | null | undefined): string {
	return MATCH_METHOD_LABELS_TR[method ?? ''] ?? 'konuma göre eşleşti';
}

/** Variables replaced so raw dataset/attribution tokens never reach visitor copy. */
const VISITOR_TEXT_REPLACEMENTS: Array<[RegExp, string]> = [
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

/** Replace raw tokens and snake_case words inside otherwise human-readable text. */
export function sanitizeVisitorText(text: string | null | undefined): string {
	let out = String(text ?? '');
	for (const [pattern, replacement] of VISITOR_TEXT_REPLACEMENTS) {
		out = out.replace(pattern, replacement);
	}
	out = out.replace(/\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b/gi, (token) => token.replace(/_/g, ' '));
	return out.trim();
}

/** Human dataset labels (never raw dataset slugs or product tokens). */
export function provenanceDatasetLabel(dataset: string | null | undefined): string {
	const raw = String(dataset ?? '');
	if (/no_bathymetry/i.test(raw) && /delta|wetland/i.test(raw)) {
		return 'Ölçülmüş derinlik verisi yok (delta sulak alanı)';
	}
	if (/no_bathymetry/i.test(raw)) {
		return 'Ölçülmüş derinlik verisi yok (akarsu yüzeyi)';
	}
	if (/GLOBathy/i.test(raw)) return 'Küresel göl derinlik modeli';
	if (/EMODnet/i.test(raw)) return 'Avrupa deniz tabanı derinlik modeli';
	if (/HydroLAKES/i.test(raw)) return 'Göl sınırı veri kümesi';
	if (/WorldCover/i.test(raw) && /permanent\s+water/i.test(raw)) {
		return 'ESA kara örtüsü (kalıcı su sınıfı)';
	}
	if (/WorldCover/i.test(raw)) return 'ESA kara örtüsü';
	if (/Copernicus\s+DEM/i.test(raw)) return 'Copernicus yükseklik modeli';
	if (/Nominatim/i.test(raw) && /dam/i.test(raw)) return 'Açık harita baraj sınırı';
	if (/Nominatim/i.test(raw)) return 'Açık harita su kütlesi sınırı';
	if (/Overpass/i.test(raw)) return 'Açık harita su ve sulak alan sınırı';
	if (/OpenStreetMap/i.test(raw)) return 'Açık harita sınırı';
	if (!raw.trim()) return 'Veri kümesi kayıtta yok';
	return sanitizeVisitorText(raw);
}

/** Short human license label for evidence row value cells. */
export function provenanceLicenseShortLabel(license: string | null | undefined): string {
	const raw = String(license ?? '');
	if (/^CC0/i.test(raw)) return 'CC0-1.0';
	if (/^CC-BY/i.test(raw)) return 'CC-BY-4.0';
	if (/^ODbL/i.test(raw)) return 'ODbL-1.0';
	if (/Copernicus\s+DEM/i.test(raw)) return 'Copernicus DEM lisansı';
	if (/Source-paper/i.test(raw)) return 'Makale alıntısı';
	if (!raw.trim()) return 'Lisans kayıtta yok';
	return 'Lisans teknik detaylarda';
}

/** Full human license label for technical provenance notes. */
export function provenanceLicenseLabel(license: string | null | undefined): string {
	const raw = String(license ?? '');
	if (/^CC0/i.test(raw)) {
		if (/no_bathymetry|no depth/i.test(raw)) {
			return 'CC0-1.0 (ölçülmüş derinlik verisi yok beyanı; derinlik verisi içermez)';
		}
		if (/raster/i.test(raw)) return 'CC0-1.0 (raster verisi) / CC-BY-4.0 (makale)';
		return 'CC0-1.0 (kamu malı)';
	}
	if (/^CC-BY/i.test(raw)) return 'CC-BY-4.0 (atıfla kullanım)';
	if (/^ODbL/i.test(raw)) return 'ODbL-1.0 (açık veri)';
	if (/Copernicus\s+DEM/i.test(raw)) return 'Copernicus DEM kullanım lisansı (atıfla ücretsiz)';
	if (/Source-paper/i.test(raw)) return 'Makale alıntısı kaydı (kaynak künyesi)';
	if (!raw.trim()) return 'Lisans kayıtta yok';
	return sanitizeVisitorText(raw);
}

/**
 * Human summary of a machine gate rule; raw expressions never reach copy.
 * Only the threshold-free ecological condition is described.
 */
export function gateRuleSummaryLabel(rule: string | null | undefined): string | null {
	const raw = String(rule ?? '');
	if (!raw.trim()) return null;
	const low = raw.toLowerCase();
	if (low.includes('dam crest')) {
		return 'Baraj kreti: kara üzerinde kıyıya yakınlık ve göl çıkış noktasına uzaklık koşulu.';
	}
	if (low.includes('cited salinity')) {
		return 'Alıntılı tuzluluk değeri ile kara, kıyı yakınlığı ve bitki örtüsü koşulu.';
	}
	if (low.includes('cited salt crust')) {
		return 'Alıntılı tuz kabuğu gözlemi ile tuzluluk, su derinliği veya kıyı koşulu.';
	}
	if (low.includes('cited volcanic/basalt')) {
		return 'Volkanik/bazalt makale gözlemi ile kara eğimi ve kıyı yakınlığı koşulu.';
	}
	if (low.includes('cited karst/limestone')) {
		return 'Alıntılı karst/kireçtaşı makale gözlemi ve kara eğimi koşulu.';
	}
	if (low.includes('hydromagnesite')) {
		return 'Alıntılı hidromanyezit makale gözlemi ile sığ raf veya kıyı koşulu.';
	}
	if (low.includes('posidonia') || low.includes('deniz çayırı')) {
		return 'Alıntılı deniz çayırı gözlemi ile deniz suyu derinliği ve kıyı yakınlığı koşulu.';
	}
	if (low.includes('river riparian gallery')) {
		return 'Nehir kıyısı galeri örtüsü, kıyı yakınlığı ve yükselti koşulu.';
	}
	if (low.includes('river alluvial bar')) {
		return 'Nehir alüvyon seddi için eğim, kıyı yakınlığı ve yükselti koşulu.';
	}
	if (low.includes('coastal cliff')) {
		return 'Deniz kıyısı yalıyarı için eğim, kıyı yakınlığı ve yükselti koşulu.';
	}
	if (low.includes('reed_bed')) {
		return 'Sazlık öğesi kanıtı ile kıyı yakınlığı ve eğim koşulu.';
	}
	if (low.includes('wetland water/herbaceous_wetland')) {
		return 'Sulak alan su/otsu örtü, kıyı yakınlığı, eğim ve sığ derinlik koşulu.';
	}
	if (low.includes('depth_m>=') || low.includes('max_depth')) {
		return 'Su derinliği ile göl tabanı koşulu.';
	}
	if (low.includes('worldcover=tree_cover')) {
		return 'Kara üzerinde ağaç örtüsü, yükselti ve eğim koşulu.';
	}
	if (low.includes('water') && low.includes('depth_m')) {
		return 'Su içi derinlik, kıyı yakınlığı ve eğim uygunluğu.';
	}
	if (low.includes('worldcover in') && low.includes('land')) {
		return 'Kara üzerinde bitki örtüsü, yükselti ve eğim uygunluğu.';
	}
	if (low.includes('slope_deg') && low.includes('shore_dist_m')) {
		return 'Eğim, kıyı yakınlığı ve arazi örtüsü uygunluğu.';
	}
	if (low.includes('slope_deg')) {
		return 'Eğim ve arazi koşulu.';
	}
	if (low.includes('georeferenced occurrence')) {
		return 'Konumlu tür kaydı ve uygunluk koşulu.';
	}
	return 'Uygunluk koşulu kayıtlı çevre ölçütlerine göre değerlendirildi.';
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
