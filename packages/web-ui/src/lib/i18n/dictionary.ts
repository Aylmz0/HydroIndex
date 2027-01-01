/**
 * Pure TR/EN i18n dictionary and typed token-label mappings.
 *
 * No DOM, Svelte or fetch access at import time so Node's native TypeScript
 * test runner can import this module directly. Compile-time parity is enforced
 * by deriving `DictionaryKey` from the TR source and typing the EN source with
 * `satisfies Dictionary`: a missing or extra EN key fails `npm run check`.
 */

import { EN_MESSAGES, TR_MESSAGES } from './messages.ts';

export const LOCALES = ['tr', 'en'] as const;
export type Locale = (typeof LOCALES)[number];

export const DEFAULT_LOCALE: Locale = 'tr';

export const LOCALE_TAGS: Record<Locale, string> = {
	tr: 'tr-TR',
	en: 'en-US'
};

const trBase = {
	// ---- Common UI chrome ----
	'common.loading': 'Yükleniyor…',
	'common.error': 'Bir hata oluştu.',
	'common.retry': 'Yeniden dene',
	'common.close': 'Kapat',
	'common.open': 'Aç',
	'common.back': 'Geri',
	'common.search': 'Ara',
	'common.all': 'Tümü',
	'common.none': 'Yok',
	'common.unknown': 'Bilinmiyor',
	'common.noData': 'Veri yok',
	'common.showMore': 'Daha fazla göster',
	'common.showLess': 'Daha az göster',
	'common.evidence': 'Kanıt',
	'common.source': 'Kaynak',
	'common.zoomIn': 'Yakınlaştır',
	'common.zoomOut': 'Uzaklaştır',
	'common.resetView': 'Görünümü sıfırla',
	'common.map': 'Harita',
	'common.compare': 'Karşılaştır',
	'common.atlas': 'Atlas',
	'common.discover': 'Keşfet',
	'common.twins': 'Dijital İkizler',

	// ---- Global navigation / document chrome ----
	'nav.brand': 'HydroIndex',
	'nav.homeAria': 'HydroIndex ana sayfa',
	'nav.primaryAria': 'Ana gezinme',
	'nav.discover': 'Keşfet',
	'nav.twins': 'İkizler',
	'nav.map': 'Harita',
	'nav.compare': 'Karşılaştır',
	'nav.atlas': 'Atlas',
	'nav.themeToLight': 'Açık temaya geç (Sunlit Aqua)',
	'nav.themeToDark': 'Koyu temaya geç (Deep Sapphire)',
	'nav.themeLight': 'Açık tema',
	'nav.themeDark': 'Koyu tema',
	'nav.languageAria': 'Dil seçimi',
	'nav.switchToEnglish': 'İngilizceye geç',
	'nav.switchToTurkish': 'Türkçeye geç',
	'nav.languageTr': 'Türkçe',
	'nav.languageEn': 'İngilizce',
	'nav.skipToContent': 'İçeriğe geç',
	'site.title': 'HydroIndex — Türkiye Su Atlası',
	'site.description':
		'HydroIndex Türkiye su atlası: göller, sulak alanlar ve akarsular için kanıtlı bilimsel veri, grafikler ve dijital ikizler. Her sayı makalesine kanıt zinciriyle götürür.',

	// ---- Seasons (entity-atlas-v4 tokens) ----
	'seasons.ilkbahar': 'İlkbahar',
	'seasons.yaz': 'Yaz',
	'seasons.sonbahar': 'Sonbahar',
	'seasons.kis': 'Kış',

	// ---- Climate zones (entity-atlas-v4 tokens) ----
	'climateZones.karasal': 'Karasal',
	'climateZones.akdeniz': 'Akdeniz',
	'climateZones.karadeniz': 'Karadeniz',
	'climateZones.marmara': 'Marmara',
	'climateZones.yuksek_dag': 'Yüksek Dağ',
	'climateZones.kurak_step': 'Kurak Step',

	// ---- Workshop guilds (entity-atlas-v4 tokens) ----
	'guilds.flora_shore': 'Kıyı florası',
	'guilds.geology_landform': 'Jeoloji & yer şekli',
	'guilds.aquatic_benthic': 'Sucul & bentik',
	'guilds.fauna_underwater': 'Su altı faunası',
	'guilds.fauna_birds_riparian': 'Kuşlar & kıyı yaşamı',
	'guilds.climate_atmosphere': 'İklim & atmosfer',

	// ---- Habitat zones (API zone tokens) ----
	'habitatZones.shore_air': 'Kıyı / Hava',
	'habitatZones.littoral': 'Kıyı sığlığı',
	'habitatZones.surface': 'Su yüzeyi',
	'habitatZones.pelagic': 'Açık su',
	'habitatZones.benthic': 'Dip / sediment',
	'habitatZones.basin': 'Havza',
	'habitatZones.unproven': 'Bölgesi kanıtlanmamış',

	// ---- Workshop depth bands (entity-atlas-v4 tokens) ----
	'depthBands.benthic': 'Bentik',
	'depthBands.pelagic': 'Pelajik',
	'depthBands.shallow_littoral': 'Sığ kıyı',
	'depthBands.shoreline': 'Kıyı',
	'depthBands.sky_atmosphere': 'Gökyüzü & atmosfer',
	'depthBands.surface': 'Su yüzeyi',
	'depthBands.upland': 'Yüksek kara',

	// ---- Habitat layer filters (ux.ts K0–K3 tokens) ----
	'habitatLayers.all': 'Tümü',
	'habitatLayers.K0': 'K0 Kıyı & Yüzey',
	'habitatLayers.K1': 'K1 Üst Su',
	'habitatLayers.K2': 'K2 Orta Su',
	'habitatLayers.K3': 'K3 Dip',
	'habitatLayers.measurements': 'Kanıtlı Ölçümler',
	'habitatLayers.unproven': 'Bölgesi kanıtlanmamış',

	// ---- Provenance dataset layers (copy.ts tokens) ----
	'provenanceLayers.bathymetry': 'Derinlik verisi',
	'provenanceLayers.shoreline': 'Kıyı çizgisi',
	'provenanceLayers.terrain': 'Yükseklik / arazi',
	'provenanceLayers.worldcover': 'Kara örtüsü',
	'provenanceLayers.water_chemistry': 'Su kimyası',
	'provenanceLayers.water_quality': 'Su kalitesi',
	'provenanceLayers.habitat_evidence': 'Habitat kanıtı',
	'provenanceLayers.geology_characteristics': 'Jeoloji özellikleri',
	'provenanceLayers.fauna_occurrences': 'Fauna kayıtları',
	'provenanceLayers.species_evidence': 'Tür kanıtı',
	'provenanceLayers.theme_evidence': 'Tema kanıtı',
	'provenanceLayers.dam_structure': 'Baraj yapısı',

	// ---- Provenance categories (copy.ts tokens) ----
	'provenanceKinds.observation': 'Gözlem (makale)',
	'provenanceKinds.geospatial_measured': 'Coğrafi ölçüm',
	'provenanceKinds.geospatial_modeled': 'Coğrafi model',
	'provenanceKinds.simulated': 'Simülasyon',

	// ---- Water optics presets (design-system-v3 water_depth_optics tokens) ----
	'waterOptics.oligotrophic_karst': 'Berrak Karstik (Salda tipi)',
	'waterOptics.soda_alkaline': 'Sodalı / Alkalin (Van tipi)',
	'waterOptics.hypersaline_pan': 'Yüksek Tuzlu (Tuz tipi)',
	'waterOptics.mesotrophic_freshwater_river': 'Tatlı Su / Akarsu / Sulak Alan',
	'waterOptics.marine_coastal': 'Deniz / Kıyı (Ege · Akdeniz · Karadeniz)',

	// ---- Twin water presets (copy.ts tokens) ----
	'waterPresets.mesotrophic_freshwater': 'Tatlı su',
	'waterPresets.soda_lake': 'Sodalı göl suyu',
	'waterPresets.saline_pan': 'Tuzlu sığ su',
	'waterPresets.oligotrophic_karst': 'Berrak karst suyu',
	'waterPresets.wetland': 'Sulak alan suyu',

	// ---- Scene archetypes (catalog.ts SCENE_ARCHETYPES) ----
	'archetypes.lake': 'Göl',
	'archetypes.soda_lake': 'Sodalı göl',
	'archetypes.reservoir': 'Baraj',
	'archetypes.wetland': 'Sulak alan',
	'archetypes.river': 'Akarsu',
	'archetypes.sea': 'Deniz',

	// ---- Habitat entity kinds (copy.ts tokens) ----
	'entityKinds.environment': 'Çevre ölçümü',
	'entityKinds.taxon': 'Tür',
	'entityKinds.feature': 'Habitat öğesi',
	'entityKinds.trait': 'Özellik / olgu'
} as const;

const trDictionary = {
	...trBase,
	...TR_MESSAGES
} as const;

export type DictionaryKey = keyof typeof trDictionary;

type Dictionary = { readonly [K in DictionaryKey]: string };

export const TR_DICTIONARY: Dictionary = trDictionary;

const enBase = {
	// ---- Common UI chrome ----
	'common.loading': 'Loading…',
	'common.error': 'Something went wrong.',
	'common.retry': 'Try again',
	'common.close': 'Close',
	'common.open': 'Open',
	'common.back': 'Back',
	'common.search': 'Search',
	'common.all': 'All',
	'common.none': 'None',
	'common.unknown': 'Unknown',
	'common.noData': 'No data',
	'common.showMore': 'Show more',
	'common.showLess': 'Show less',
	'common.evidence': 'Evidence',
	'common.source': 'Source',
	'common.zoomIn': 'Zoom in',
	'common.zoomOut': 'Zoom out',
	'common.resetView': 'Reset view',
	'common.map': 'Map',
	'common.compare': 'Compare',
	'common.atlas': 'Atlas',
	'common.discover': 'Discover',
	'common.twins': 'Digital Twins',

	// ---- Global navigation / document chrome ----
	'nav.brand': 'HydroIndex',
	'nav.homeAria': 'HydroIndex home',
	'nav.primaryAria': 'Primary navigation',
	'nav.discover': 'Discover',
	'nav.twins': 'Twins',
	'nav.map': 'Map',
	'nav.compare': 'Compare',
	'nav.atlas': 'Atlas',
	'nav.themeToLight': 'Switch to light theme (Sunlit Aqua)',
	'nav.themeToDark': 'Switch to dark theme (Deep Sapphire)',
	'nav.themeLight': 'Light theme',
	'nav.themeDark': 'Dark theme',
	'nav.languageAria': 'Language selection',
	'nav.switchToEnglish': 'Switch to English',
	'nav.switchToTurkish': 'Switch to Turkish',
	'nav.languageTr': 'Turkish',
	'nav.languageEn': 'English',
	'nav.skipToContent': 'Skip to content',
	'site.title': 'HydroIndex — Türkiye Water Atlas',
	'site.description':
		'HydroIndex Türkiye water atlas: evidenced scientific data, charts and digital twins for lakes, wetlands and rivers. Every number links to its source paper through an evidence chain.',

	// ---- Seasons ----
	'seasons.ilkbahar': 'Spring',
	'seasons.yaz': 'Summer',
	'seasons.sonbahar': 'Autumn',
	'seasons.kis': 'Winter',

	// ---- Climate zones ----
	'climateZones.karasal': 'Continental',
	'climateZones.akdeniz': 'Mediterranean',
	'climateZones.karadeniz': 'Black Sea',
	'climateZones.marmara': 'Marmara',
	'climateZones.yuksek_dag': 'High Mountain',
	'climateZones.kurak_step': 'Arid Steppe',

	// ---- Workshop guilds ----
	'guilds.flora_shore': 'Shore Flora',
	'guilds.geology_landform': 'Geology & Landforms',
	'guilds.aquatic_benthic': 'Aquatic & Bottom Life',
	'guilds.fauna_underwater': 'Underwater Fauna',
	'guilds.fauna_birds_riparian': 'Birds & Riparian Life',
	'guilds.climate_atmosphere': 'Climate & Atmosphere',

	// ---- Habitat zones ----
	'habitatZones.shore_air': 'Shore / Air',
	'habitatZones.littoral': 'Shoreline Shallows',
	'habitatZones.surface': 'Water Surface',
	'habitatZones.pelagic': 'Open Water',
	'habitatZones.benthic': 'Bottom / Sediment',
	'habitatZones.basin': 'Watershed',
	'habitatZones.unproven': 'Unverified Zone',

	// ---- Workshop depth bands ----
	'depthBands.benthic': 'Bottom',
	'depthBands.pelagic': 'Open Water',
	'depthBands.shallow_littoral': 'Shallow Shoreline',
	'depthBands.shoreline': 'Shoreline',
	'depthBands.sky_atmosphere': 'Sky & Atmosphere',
	'depthBands.surface': 'Water Surface',
	'depthBands.upland': 'Upland',

	// ---- Habitat layer filters ----
	'habitatLayers.all': 'All',
	'habitatLayers.K0': 'K0 Shore & Surface',
	'habitatLayers.K1': 'K1 Upper Water',
	'habitatLayers.K2': 'K2 Mid Water',
	'habitatLayers.K3': 'K3 Bottom',
	'habitatLayers.measurements': 'Evidenced Measurements',
	'habitatLayers.unproven': 'Unverified Zone',

	// ---- Provenance dataset layers ----
	'provenanceLayers.bathymetry': 'Bathymetry',
	'provenanceLayers.shoreline': 'Shoreline',
	'provenanceLayers.terrain': 'Elevation / Terrain',
	'provenanceLayers.worldcover': 'Land Cover',
	'provenanceLayers.water_chemistry': 'Water Chemistry',
	'provenanceLayers.water_quality': 'Water Quality',
	'provenanceLayers.habitat_evidence': 'Habitat Evidence',
	'provenanceLayers.geology_characteristics': 'Geological Characteristics',
	'provenanceLayers.fauna_occurrences': 'Fauna Records',
	'provenanceLayers.species_evidence': 'Species Evidence',
	'provenanceLayers.theme_evidence': 'Theme Evidence',
	'provenanceLayers.dam_structure': 'Dam Structure',

	// ---- Provenance categories ----
	'provenanceKinds.observation': 'Observation (article)',
	'provenanceKinds.geospatial_measured': 'Geospatial measurement',
	'provenanceKinds.geospatial_modeled': 'Geospatial model',
	'provenanceKinds.simulated': 'Simulation',

	// ---- Water optics presets ----
	'waterOptics.oligotrophic_karst': 'Clear Karstic (Salda type)',
	'waterOptics.soda_alkaline': 'Soda / Alkaline (Lake Van type)',
	'waterOptics.hypersaline_pan': 'Hypersaline Pan (Salt Lake type)',
	'waterOptics.mesotrophic_freshwater_river': 'Freshwater / River / Wetland',
	'waterOptics.marine_coastal': 'Marine / Coastal (Aegean · Mediterranean · Black Sea)',

	// ---- Twin water presets ----
	'waterPresets.mesotrophic_freshwater': 'Freshwater',
	'waterPresets.soda_lake': 'Soda lake water',
	'waterPresets.saline_pan': 'Saline shallow water',
	'waterPresets.oligotrophic_karst': 'Clear karst water',
	'waterPresets.wetland': 'Wetland water',

	// ---- Scene archetypes ----
	'archetypes.lake': 'Lake',
	'archetypes.soda_lake': 'Soda Lake',
	'archetypes.reservoir': 'Reservoir',
	'archetypes.wetland': 'Wetland',
	'archetypes.river': 'River',
	'archetypes.sea': 'Sea',

	// ---- Habitat entity kinds ----
	'entityKinds.environment': 'Environmental Measurement',
	'entityKinds.taxon': 'Species',
	'entityKinds.feature': 'Habitat Element',
	'entityKinds.trait': 'Characteristic / Phenomenon'
} as const;

export const EN_DICTIONARY = {
	...enBase,
	...EN_MESSAGES
} as const satisfies Dictionary;

export const dictionaries: Record<Locale, Dictionary> = {
	tr: TR_DICTIONARY,
	en: EN_DICTIONARY
};

export class UnknownLocaleError extends Error {
	readonly value: unknown;
	constructor(value: unknown) {
		super(`unknown locale: ${String(value)}`);
		this.name = 'UnknownLocaleError';
		this.value = value;
	}
}

export class UnknownI18nKeyError extends Error {
	readonly key: string;
	constructor(key: string) {
		super(`unknown i18n key: ${key}`);
		this.name = 'UnknownI18nKeyError';
		this.key = key;
	}
}

export class UnknownI18nTokenError extends Error {
	readonly domain: string;
	readonly token: string;
	constructor(domain: string, token: string) {
		super(`unknown ${domain} token: ${token}`);
		this.name = 'UnknownI18nTokenError';
		this.domain = domain;
		this.token = token;
	}
}

export class EmptyI18nValueError extends Error {
	readonly locale: Locale;
	readonly key: string;
	constructor(locale: Locale, key: string) {
		super(`empty i18n value for ${locale}.${key}`);
		this.name = 'EmptyI18nValueError';
		this.locale = locale;
		this.key = key;
	}
}

/** Strict locale guard used by storage, formatters and token helpers. */
export function isLocale(value: unknown): value is Locale {
	return value === 'tr' || value === 'en';
}

export function parseLocale(value: unknown): Locale {
	if (isLocale(value)) return value;
	throw new UnknownLocaleError(value);
}

export function dictionaryFor(locale: Locale): Dictionary {
	if (!isLocale(locale)) throw new UnknownLocaleError(locale);
	return dictionaries[locale];
}

function dictionaryValue(locale: Locale, key: DictionaryKey): string {
	const dictionary = dictionaryFor(locale);
	if (!Object.prototype.hasOwnProperty.call(dictionary, key)) {
		throw new UnknownI18nKeyError(String(key));
	}
	const value = dictionary[key];
	if (typeof value !== 'string' || value.trim() === '') {
		throw new EmptyI18nValueError(locale, String(key));
	}
	return value;
}

/** Pure translation lookup: unknown locale/key fails loud, never returns a raw key. */
export function tIn(locale: Locale, key: DictionaryKey): string {
	return dictionaryValue(locale, key);
}

/**
 * Interpolate `{placeholder}` tokens in a typed dictionary message. Unknown
 * locale/key or a missing placeholder parameter fails loud instead of leaking
 * raw `{token}` text into the interface.
 */
export function formatMessage(
	key: DictionaryKey,
	locale: Locale,
	params: Record<string, string | number> = {}
): string {
	const template = tIn(locale, key);
	return template.replace(/\{([a-z][a-zA-Z0-9]*)\}/g, (_match, name: string) => {
		if (!Object.prototype.hasOwnProperty.call(params, name)) {
			throw new RangeError(`missing i18n parameter ${name} for ${key}`);
		}
		return String(params[name]);
	});
}

function resolveTokenKey<T extends string>(
	domain: string,
	map: Record<T, DictionaryKey>,
	token: T
): DictionaryKey {
	if (!Object.prototype.hasOwnProperty.call(map, token)) {
		throw new UnknownI18nTokenError(domain, String(token));
	}
	const key = (map as Record<string, DictionaryKey | undefined>)[token];
	if (key === undefined) throw new UnknownI18nTokenError(domain, String(token));
	return key;
}

// ---- Typed token → dictionary-key maps (compile-time complete) ----

export const SEASON_TOKENS = ['ilkbahar', 'yaz', 'sonbahar', 'kis'] as const;
export type SeasonToken = (typeof SEASON_TOKENS)[number];
export const SEASON_KEYS = {
	ilkbahar: 'seasons.ilkbahar',
	yaz: 'seasons.yaz',
	sonbahar: 'seasons.sonbahar',
	kis: 'seasons.kis'
} as const satisfies Record<SeasonToken, DictionaryKey>;

export const CLIMATE_ZONE_TOKENS = [
	'karasal',
	'akdeniz',
	'karadeniz',
	'marmara',
	'yuksek_dag',
	'kurak_step'
] as const;
export type ClimateZoneToken = (typeof CLIMATE_ZONE_TOKENS)[number];
export const CLIMATE_ZONE_KEYS = {
	karasal: 'climateZones.karasal',
	akdeniz: 'climateZones.akdeniz',
	karadeniz: 'climateZones.karadeniz',
	marmara: 'climateZones.marmara',
	yuksek_dag: 'climateZones.yuksek_dag',
	kurak_step: 'climateZones.kurak_step'
} as const satisfies Record<ClimateZoneToken, DictionaryKey>;

export const GUILD_TOKENS = [
	'flora_shore',
	'geology_landform',
	'aquatic_benthic',
	'fauna_underwater',
	'fauna_birds_riparian',
	'climate_atmosphere'
] as const;
export type GuildToken = (typeof GUILD_TOKENS)[number];
export const GUILD_KEYS = {
	flora_shore: 'guilds.flora_shore',
	geology_landform: 'guilds.geology_landform',
	aquatic_benthic: 'guilds.aquatic_benthic',
	fauna_underwater: 'guilds.fauna_underwater',
	fauna_birds_riparian: 'guilds.fauna_birds_riparian',
	climate_atmosphere: 'guilds.climate_atmosphere'
} as const satisfies Record<GuildToken, DictionaryKey>;

export const HABITAT_ZONE_TOKENS = [
	'shore_air',
	'littoral',
	'surface',
	'pelagic',
	'benthic',
	'basin',
	'unproven'
] as const;
export type HabitatZoneToken = (typeof HABITAT_ZONE_TOKENS)[number];
export const HABITAT_ZONE_KEYS = {
	shore_air: 'habitatZones.shore_air',
	littoral: 'habitatZones.littoral',
	surface: 'habitatZones.surface',
	pelagic: 'habitatZones.pelagic',
	benthic: 'habitatZones.benthic',
	basin: 'habitatZones.basin',
	unproven: 'habitatZones.unproven'
} as const satisfies Record<HabitatZoneToken, DictionaryKey>;

export const DEPTH_BAND_TOKENS = [
	'benthic',
	'pelagic',
	'shallow_littoral',
	'shoreline',
	'sky_atmosphere',
	'surface',
	'upland'
] as const;
export type DepthBandToken = (typeof DEPTH_BAND_TOKENS)[number];
export const DEPTH_BAND_KEYS = {
	benthic: 'depthBands.benthic',
	pelagic: 'depthBands.pelagic',
	shallow_littoral: 'depthBands.shallow_littoral',
	shoreline: 'depthBands.shoreline',
	sky_atmosphere: 'depthBands.sky_atmosphere',
	surface: 'depthBands.surface',
	upland: 'depthBands.upland'
} as const satisfies Record<DepthBandToken, DictionaryKey>;

export const HABITAT_LAYER_TOKENS = [
	'all',
	'K0',
	'K1',
	'K2',
	'K3',
	'measurements',
	'unproven'
] as const;
export type HabitatLayerToken = (typeof HABITAT_LAYER_TOKENS)[number];
export const HABITAT_LAYER_KEYS = {
	all: 'habitatLayers.all',
	K0: 'habitatLayers.K0',
	K1: 'habitatLayers.K1',
	K2: 'habitatLayers.K2',
	K3: 'habitatLayers.K3',
	measurements: 'habitatLayers.measurements',
	unproven: 'habitatLayers.unproven'
} as const satisfies Record<HabitatLayerToken, DictionaryKey>;

export const PROVENANCE_LAYER_TOKENS = [
	'bathymetry',
	'shoreline',
	'terrain',
	'worldcover',
	'water_chemistry',
	'water_quality',
	'habitat_evidence',
	'geology_characteristics',
	'fauna_occurrences',
	'species_evidence',
	'theme_evidence',
	'dam_structure'
] as const;
export type ProvenanceLayerToken = (typeof PROVENANCE_LAYER_TOKENS)[number];
export const PROVENANCE_LAYER_KEYS = {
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
} as const satisfies Record<ProvenanceLayerToken, DictionaryKey>;

export const PROVENANCE_KIND_TOKENS = [
	'observation',
	'geospatial_measured',
	'geospatial_modeled',
	'simulated'
] as const;
export type ProvenanceKindToken = (typeof PROVENANCE_KIND_TOKENS)[number];
export const PROVENANCE_KIND_KEYS = {
	observation: 'provenanceKinds.observation',
	geospatial_measured: 'provenanceKinds.geospatial_measured',
	geospatial_modeled: 'provenanceKinds.geospatial_modeled',
	simulated: 'provenanceKinds.simulated'
} as const satisfies Record<ProvenanceKindToken, DictionaryKey>;

export const WATER_OPTICS_TOKENS = [
	'oligotrophic_karst',
	'soda_alkaline',
	'hypersaline_pan',
	'mesotrophic_freshwater_river',
	'marine_coastal'
] as const;
export type WaterOpticsToken = (typeof WATER_OPTICS_TOKENS)[number];
export const WATER_OPTICS_KEYS = {
	oligotrophic_karst: 'waterOptics.oligotrophic_karst',
	soda_alkaline: 'waterOptics.soda_alkaline',
	hypersaline_pan: 'waterOptics.hypersaline_pan',
	mesotrophic_freshwater_river: 'waterOptics.mesotrophic_freshwater_river',
	marine_coastal: 'waterOptics.marine_coastal'
} as const satisfies Record<WaterOpticsToken, DictionaryKey>;

export const WATER_PRESET_TOKENS = [
	'mesotrophic_freshwater',
	'soda_lake',
	'saline_pan',
	'oligotrophic_karst',
	'wetland'
] as const;
export type WaterPresetToken = (typeof WATER_PRESET_TOKENS)[number];
export const WATER_PRESET_KEYS = {
	mesotrophic_freshwater: 'waterPresets.mesotrophic_freshwater',
	soda_lake: 'waterPresets.soda_lake',
	saline_pan: 'waterPresets.saline_pan',
	oligotrophic_karst: 'waterPresets.oligotrophic_karst',
	wetland: 'waterPresets.wetland'
} as const satisfies Record<WaterPresetToken, DictionaryKey>;

export const ARCHETYPE_TOKENS = [
	'lake',
	'soda_lake',
	'reservoir',
	'wetland',
	'river',
	'sea'
] as const;
export type ArchetypeToken = (typeof ARCHETYPE_TOKENS)[number];
export const ARCHETYPE_KEYS = {
	lake: 'archetypes.lake',
	soda_lake: 'archetypes.soda_lake',
	reservoir: 'archetypes.reservoir',
	wetland: 'archetypes.wetland',
	river: 'archetypes.river',
	sea: 'archetypes.sea'
} as const satisfies Record<ArchetypeToken, DictionaryKey>;

export const ENTITY_KIND_TOKENS = ['environment', 'taxon', 'feature', 'trait'] as const;
export type EntityKindToken = (typeof ENTITY_KIND_TOKENS)[number];
export const ENTITY_KIND_KEYS = {
	environment: 'entityKinds.environment',
	taxon: 'entityKinds.taxon',
	feature: 'entityKinds.feature',
	trait: 'entityKinds.trait'
} as const satisfies Record<EntityKindToken, DictionaryKey>;

// ---- Typed label helpers (unknown runtime tokens throw) ----

export function seasonLabel(token: SeasonToken, locale: Locale): string {
	return tIn(locale, resolveTokenKey('season', SEASON_KEYS, token));
}
export function climateZoneLabel(token: ClimateZoneToken, locale: Locale): string {
	return tIn(locale, resolveTokenKey('climate zone', CLIMATE_ZONE_KEYS, token));
}
export function guildLabel(token: GuildToken, locale: Locale): string {
	return tIn(locale, resolveTokenKey('guild', GUILD_KEYS, token));
}
export function habitatZoneLabel(token: HabitatZoneToken, locale: Locale): string {
	return tIn(locale, resolveTokenKey('habitat zone', HABITAT_ZONE_KEYS, token));
}
export function depthBandLabel(token: DepthBandToken, locale: Locale): string {
	return tIn(locale, resolveTokenKey('depth band', DEPTH_BAND_KEYS, token));
}
export function habitatLayerLabel(token: HabitatLayerToken, locale: Locale): string {
	return tIn(locale, resolveTokenKey('habitat layer', HABITAT_LAYER_KEYS, token));
}
export function provenanceLayerLabel(token: ProvenanceLayerToken, locale: Locale): string {
	return tIn(locale, resolveTokenKey('provenance layer', PROVENANCE_LAYER_KEYS, token));
}
export function provenanceKindLabel(token: ProvenanceKindToken, locale: Locale): string {
	return tIn(locale, resolveTokenKey('provenance kind', PROVENANCE_KIND_KEYS, token));
}
export function waterOpticsLabel(token: WaterOpticsToken, locale: Locale): string {
	return tIn(locale, resolveTokenKey('water optics', WATER_OPTICS_KEYS, token));
}
export function waterPresetLabel(token: WaterPresetToken, locale: Locale): string {
	return tIn(locale, resolveTokenKey('water preset', WATER_PRESET_KEYS, token));
}
export function archetypeLabel(token: ArchetypeToken, locale: Locale): string {
	return tIn(locale, resolveTokenKey('archetype', ARCHETYPE_KEYS, token));
}
export function entityKindLabel(token: EntityKindToken, locale: Locale): string {
	return tIn(locale, resolveTokenKey('entity kind', ENTITY_KIND_KEYS, token));
}
