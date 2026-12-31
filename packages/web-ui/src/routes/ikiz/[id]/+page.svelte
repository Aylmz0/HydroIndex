<script module lang="ts">
	import { createTwinCache, type TwinCacheEntry } from '$lib/twinCache';
	import type {
		TwinCatalog as TwinCatalogModule,
		TwinTerrainPalettes as TwinTerrainPalettesModule,
		TwinWorkshopManifest as TwinWorkshopManifestModule
	} from '$lib/twinSchema';

	const twinCache = createTwinCache();
	let workshopAssetsPromise: Promise<{
		workshop: TwinWorkshopManifestModule;
		palettes: TwinTerrainPalettesModule;
	}> | null = null;
	let catalogPromise: Promise<TwinCatalogModule> | null = null;
</script>

<script lang="ts">
	import { onMount } from 'svelte';
	import '$lib/twin-workspace-v5.css';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import {
		ArrowLeft,
		ArrowLeftRight,
		BookOpen,
		Box,
		Boxes,
		CalendarClock,
		ChevronLeft,
		ChevronRight,
		EyeOff,
		House,
		Layers,
		Pause,
		Play,
		RefreshCw,
		RotateCcw,
		RotateCw,
		Scan,
		Tags,
		ZoomIn,
		ZoomOut
	} from '@lucide/svelte';
	import { DESIGN_ICONS } from '$lib/icons';
	import EvidenceDrawer from '$lib/EvidenceDrawer.svelte';
	import TwinDioramaStage from '$lib/TwinDioramaStage.svelte';
	import {
		cachedArticleLinks,
		resolveArticleLinks,
		type ArticleLinks,
		type DrawerRequest
	} from '$lib/data';
	import {
		evidenceArticleHref,
		evidencePdfHref,
		isExternalEvidenceHref
	} from '$lib/evidence';
	import {
		TWIN_HONESTY_NOTE,
		computeTwinLayout,
		defaultPresetName
	} from '$lib/twinRenderer';
	import {
		TWIN_AMBIENT_HONESTY_NOTE,
		TWIN_SEASONS,
		TWIN_SEASON_HONESTY_NOTE,
		assembleTwin,
		buildFallbackRecipe,
		parseTwinSeason,
		temporalTimeline,
		twinSeasonQueryValue,
		type TwinSeason
	} from '$lib/twinAssembler';
	import {
		buildContradictionRequest,
		bundleDepthDivergenceLabel,
		contradictionRows,
		contradictionSummary,
		fmtNumber,
		maxDepthEvidenceRow,
		provenanceBadges,
		type TwinProvenanceBadge,
		buildBathymetryRequest,
		buildEntityRequest,
		buildGeologyRequest,
		buildTerrainRequest,
		buildWaterRequest
	} from '$lib/twinEvidence';
	import {
		TWIN_ZONE_IDS,
		TWIN_ZONE_SPEC,
		twinEntitySourceCount,
		twinSpritePosition,
		twinZoneSourceCount,
		type TwinZoneId
	} from '$lib/twinAffordance';
	import {
		resolvePalettePreset,
		scenarioMetrics,
		scenarioSliderBounds,
		selectWaterOptics
	} from '$lib/twinRenderer';
	import {
		clampPanelOffsetForViewport,
		createDefaultTwinLayout,
		loadTwinLayout,
		parseTwinWorkspaceView,
		readTwinWorkspaceViewFromSearch,
		buildTwinWorkspaceUrl,
		resetTwinLayout,
		resolveTwinSides,
		saveTwinLayout,
		setPanelOffset,
		setBriefingHudVisible,
		setWingCollapsed,
		swapTwinPanels,
		toggleBriefingHudVisible,
		toggleWingCollapsed,
		TWIN_PANEL_VIEWPORT_MARGIN_PX,
		type TwinLayoutState,
		type TwinPanelOffset,
		type TwinWing,
		type TwinWorkspaceView
	} from '$lib/twinLayoutStore';
	import {
		computeBriefingHudLayout,
		formatLeaderPoints,
		leaderDashArray,
		type BriefingHudLayout,
		type TwinSceneAnchor
	} from '$lib/twinBriefingHud';
	import {
		entityName,
		formatDecimal,
		formatInteger,
		locale,
		provenanceKindLabel as provenanceKindLabelI18n,
		seasonLabel,
		type CanonicalEntityId
	} from '$lib/i18n';
	import {
		atlasSeasonToken,
		entityVisibleInSeason,
		resolveSeasonProfile,
		seasonHonestyBadge
	} from '$lib/twinSeasons';
	import TechnicalDetails from '$lib/TechnicalDetails.svelte';
	import {
		bathymetrySummaryLabel,
		extractionMethodLabel,
		layerLabel,
		paletteLabel,
		provenanceKindLabel,
		shorelineLabel as shorelineText,
		waterPresetLabel
	} from '$lib/copy';
	import {
		catalogNeighbors,
		decodeTwinGrids,
		findCatalogLake,
		loadTwinBundle,
		loadTwinCatalog,
		loadTwinTemporal,
		loadWorkshopAssets,
		hasTwinBathymetry,
		twinArchetypeLabel,
		twinRepresentationLabelFor,
		twinSectionName,
		type DecodedTwinGrids,
		type TwinArchetype,
		type TwinBundle,
		type TwinCatalog,
		type TwinLegoRecipe,
		type TwinTerrainPalettes,
		type TwinTemporal,
		type TwinWorkshopManifest
	} from '$lib/twinSchema';

	const bodyId = $derived(Number(page.params.id ?? '0'));

	let bundle = $state<TwinBundle | null>(null);
	let grids = $state<DecodedTwinGrids | null>(null);
	let workshop = $state<TwinWorkshopManifest | null>(null);
	let palettes = $state<TwinTerrainPalettes | null>(null);
	let source = $state<'api' | 'static' | null>(null);
	let loading = $state(true);
	let started = $state(false);
	let loadedBodyId = 0;
	let notFound = $state(false);
	let errorMessage = $state('');
	let drawerRequest = $state<DrawerRequest | null>(null);
	let loadSeq = 0;
	let catalog = $state<TwinCatalog | null>(null);
	let catalogError = $state('');
	let recipe = $state<TwinLegoRecipe | null>(null);
	const SEASON_ICONS = {
		spring: DESIGN_ICONS.seasons.ilkbahar,
		summer: DESIGN_ICONS.seasons.yaz,
		autumn: DESIGN_ICONS.seasons.sonbahar,
		winter: DESIGN_ICONS.seasons.kis
	} as const;
	const MODE_ICONS = {
		twin: Box,
		life: Layers,
		timeline: CalendarClock,
		sources: BookOpen
	} as const;
	const EVIDENCE_BADGE_ICONS: Record<string, typeof DESIGN_ICONS.evidence_drawer.observed> = {
		observation: DESIGN_ICONS.evidence_drawer.observed,
		geospatial_measured: DESIGN_ICONS.evidence_drawer.depth_ruler,
		geospatial_modeled: DESIGN_ICONS.evidence_drawer.simulated_context,
		simulated: DESIGN_ICONS.evidence_drawer.simulated_context
	};
	const ContradictionIcon = DESIGN_ICONS.evidence_drawer.contradiction;

	const WORKSPACE_UI = {
		tr: {
			modes: { twin: '3B İkiz', life: 'Katmanlı Yaşam', timeline: 'Yıllara Göre Değişim', sources: 'Kaynaklar' },
			modesShort: { twin: '3B İkiz', life: 'Yaşam', timeline: 'Yıllar', sources: 'Kaynak' },
			viewsAria: 'Çalışma alanı görünümleri',
			briefingAria: 'Bilimsel dosya',
			atelierAria: 'Varlık atölyesi',
			backDossier: 'Bilimsel dosya',
			observation: 'Gözlem',
			hide: 'Gizle',
			show: 'Göster',
			hidePanelAria: 'Paneli gizle',
			showPanelAria: 'Paneli göster',
			opacity: 'opaklık',
			entitiesTitle: 'Varlık işaretçileri',
			entitiesNote: 'Yalnız paketteki gerçek uygunluk/oluşum kayıtları çizilir; kanıt kapısı olmadan görünmez.',
			entitiesGroupAria: 'Varlık varlıkları ve kanıt kapıları',
			entityMarker: 'işaretçi',
			openEvidence: 'kanıtı aç',
			opticsTitle: 'Su optiği ve kesit',
			opticsNote: 'Optik ton/berraklık paketteki gerçek pH ve tuzluluk sınırlarından türetilir; eksik Secchi/klorofil uydurulmaz.',
			opticsBathyTail: 'Su yüzeyi yarı saydamdır, derinlik çanağı kesitle açılır.',
			opticsNoBathyTail: 'Ölçülmüş derinlik verisi yok: kesit çanağı, kesit derinliği ve su seviyesi senaryosu gösterilmez; düz su yüzeyi çizilir.',
			scaleTitle: 'Ölçek ve lejant',
			scaleHorizontal: 'Yatay ölçek',
			scaleHeight: 'Yükseklik',
			scaleDepth: 'Derinlik',
			heightScale: 'yükseklik ölçeği',
			aboveWater: 'su üstü',
			intervalWord: 'aralık',
			depthModeled: 'modellenmiş derinlik haritası',
			depthMarine: 'deniz tabanı derinlik haritası (raster kaynak)',
			depthData: 'derinlik verisi',
			noDepth: 'ölçülmüş derinlik verisi yok',
			legendSurface: 'su yüzeyi',
			legendCutaway: 'jeolojik kesit duvarı',
			sceneControlsTitle: 'Sahne kontrolleri',
			seasonAria: 'Mevsim seçici',
			pickerAria: 'Dijital ikiz kataloğu',
			pickerPlaceholder: 'Bir dijital ikiz seç…',
			pickerSelect: 'Dijital ikiz seç',
			catalogBackAria: 'Tüm dijital ikizler',
			prevTwinAria: 'Önceki dijital ikiz',
			nextTwinAria: 'Sonraki dijital ikiz',
			prevNone: 'Önceki ikiz yok',
			nextNone: 'Sonraki ikiz yok',
			moveUp: 'Yukarı',
			moveDown: 'Aşağı',
			mobileSheetAria: 'Mobil panel',
			article: 'Makale',
			page: 'Sayfa',
			confidence: 'Güven',
			dataLoading: 'Dijital ikiz paketi yükleniyor…',
			hudBtn: 'Brifing HUD',
			swapBtn: '⇆ Yer Değiştir',
			resetBtn: 'Yerleşimi Sıfırla',
			collapseLeft: '« Daralt',
			collapseRight: 'Daralt »',
			briefingTitle: 'Bilimsel dosya',
			atelierTitle: 'Varlık Atölyesi',
			lakeSub: 'Sodalı Göl · Van Gölü Havzası',
			pickerLbl: 'Su kütlesi seç',
			secTelemetry: 'Temel Ölçümler',
			secControls: 'Sahne ve Kesit Ayarları',
			secSeason: 'Mevsim Durumu · Görsel Bağlam',
			secEntities: 'Sahnede Yerleşik Varlıklar',
			secLayers: 'Katman Kanıtları · 4 Bölge',
			obs: 'Ölçüm',
			mod: 'Model',
			con: 'Çelişkili',
			evidenced: 'Kanıtlı',
			ambient: 'Ortam',
			sourcesWord: 'kaynak',
			maxDepth: 'Maks. Derinlik',
			obsDepth: 'Gözlem Derinliği',
			area: 'Yüzey Alanı',
			volume: 'Hacim',
			elev: 'Yüzey Rakımı',
			waterLevel: 'Su seviyesi',
			slicePlane: 'Kesit düzlemi',
			sliceOpen: 'Açık',
			paletteLbl: 'Görünüm paleti',
			reliefNote: 'Derinlik ölçeği görünürlük için ×4,2 vurgulanmıştır. Çelişen kaynaklar ortalanmaz.',
			missingFauna: 'Bu gölde konumlu su içi gözlem kaydı henüz yok; kanıt olmadan tür eklenmez.',
			openDossier: 'Bilimsel dosyaya git →',
			chainBtn: 'Kanıt Zinciri',
			backTo3d: '← 3B İkize Dön',
			webglPaused: '3B sahne duraklatıldı · GPU tasarrufu açık',
			visualContext: 'Görsel bağlam · ölçüm değildir',
			seasons: { spring: 'İlkbahar', summer: 'Yaz', autumn: 'Sonbahar', winter: 'Kış' },
			seasonCues: {
				spring: 'Yağmur ve yüzey halkaları',
				summer: 'Turkuaz yansıma · buharlaşma',
				autumn: 'Altın örtü · V-göç sürüsü',
				winter: 'Kar örtüsü · Sığ kıyı buz şeridi'
			},
			seasonDescs: {
				spring: 'İlkbahar görünümü hafif yağmur çizgilerini, kıyı çiçeklerini ve su halkalarını simgeler; ölçüm değildir.',
				summer: 'Yaz görünümü yüksek güneş açısını, turkuaz parıltıyı ve hafif buharlaşmayı simgeler; ölçüm değildir.',
				autumn: 'Sonbahar görünümü altın-kızıl yaprak örtüsünü ve V düzeninde göç eden kuş sürülerini simgeler; ölçüm değildir.',
				winter: 'Kış görünümü kar örtüsünü, kar yağışını ve sığ kıyı buz şeridini simgeler; ölçüm değildir.'
			},
			mobileBtns: { briefing: 'Brifing', season: 'Mevsim', atelier: 'Atölye' },
			layerLabels: {
				water_surface: 'Su yüzeyi',
				terrain_contour: 'Arazi ve yükseklik',
				geological_cutaway: 'Jeolojik kesit',
				bathymetry_slice: 'Derinlik ve kesit'
			},
			guildShort: {
				flora_shore: 'Kıyı',
				geology_landform: 'Jeoloji',
				aquatic_benthic: 'Sucul',
				fauna_underwater: 'Fauna',
				fauna_birds_riparian: 'Kuş Yaşamı',
				climate_atmosphere: 'İklim'
			},
			guildTitles: {
				flora_shore: 'Kıyı Florası',
				geology_landform: 'Jeoloji ve Yer Şekli',
				aquatic_benthic: 'Sucul ve Dip Yaşamı',
				fauna_underwater: 'Su Altı Faunası',
				fauna_birds_riparian: 'Kuşlar ve Kıyı Yaşamı',
				climate_atmosphere: 'İklim ve Atmosfer'
			},
			guildDescriptions: {
				flora_shore: 'Kıyı sazlığı, tuzcul bitkiler ve yüksek yamaçlarda Anadolu karaçamı ile Toros sediri.',
				geology_landform: 'Sualtı mikrobiyalit kuleleri, volkanik bazalt kayalıkları ve termal kaynak çıkışları.',
				aquatic_benthic: 'Sığ kıyı çakıl kuşağı, makrofit örtüsü ve yüksek pH sodalı su kolonu geçişi.',
				fauna_underwater: '',
				fauna_birds_riparian: 'Allı Turna kıyı gözlemleri ve mevsimsel göç koridoru görsel bağlamı.',
				climate_atmosphere: 'İlkbahar yağmuru, yaz buharlaşması, sonbahar göçü ve kış kar örtüsü ölçüm değildir.'
			},
			controls: {
				scenario: 'Keşif senaryosu — su seviyesi',
				scenarioNote: 'keşif senaryosu (gözlem/tahmin değildir): alan',
				area: 'km² (kayıp',
				volume: 'km³ (kayıp',
				maxDrawdown: 'seviye–alan–hacim eğrisinin sonuna ulaşıldı',
				cutawayOpen: 'Kesit derinlik düzlemini aç',
				cutawayDepth: 'Kesit derinliği',
				palette: 'Palet',
				cameraGroup: 'Kamera denetimleri',
				zoomIn: 'Yakınlaştır +',
				zoomOut: 'Uzaklaştır −',
				orbitLeft: 'Döndür ↺',
				orbitRight: 'Döndür ↻',
				resetView: 'Görünümü sıfırla',
				motionStart: 'Hareketi başlat',
				motionPause: 'Hareketi duraklat',
				hotspots: 'Etiketler',
				noBathy: 'Ölçülmüş derinlik verisi yok',
				noBathyNote: 'düz su yüzeyi gösterilir; kesit çanağı, kesit derinlik düzlemi ve su seviyesi senaryosu devre dışıdır.'
			},
			hud: {
				measured: 'Ölçüm',
				modeled: 'Model',
				interval: 'aralık',
				separateRows: 'ayrı kaynak satırı',
				reliefFactor: '×4,2'
			},
			layerSubs: {
				water_surface: 'Yüzey alanı ve kimya',
				terrain_contour: 'Kıyı çizgisi ve yükseklik',
				geological_cutaway: 'Tabaka yapısı ve bazalt',
				bathymetry_slice: 'Derinlik ve kesit'
			},
			life: {
				note: 'Kanıtlı kayıtlar ve ortam bağlamı',
				ambientOnly: 'Yalnız ortam bağlamı',
				empty: 'Bu su kütlesi için tarihli yayınlanabilir gözlem kaydı yok. Boş yıllar uydurulmaz; model veya simülasyon gözlem olarak gösterilmez.'
			},
			timeline: {
				loading: 'Gözlem yılları yükleniyor…',
				error: 'Zaman serisi yüklenemedi',
				errorTail: 'Eksik yıllar gösterilmez ve uydurulmaz.',
				year: 'Yıl',
				prev: 'Önceki gözlem yılı',
				next: 'Sonraki gözlem yılı',
				summary: 'Gerçek gözlem yılları',
				yearLabel: 'yıl',
				gap: 'boşluk',
				rows: 'tarihli satır',
				source: 'kaynak',
				localService: 'yerel servis',
				localRecord: 'yerel kayıt',
				gaps: 'Gözlem olmayan yıllar',
				conflict: 'çelişkili — değerler ayrı',
				limited: 'bu grupta',
				limitedTail: 'satır gösteriliyor',
				details: 'Alıntı ve çıkarım ayrıntıları',
				quote: 'Alıntı',
				method: 'Çıkarım yöntemi',
				kicker: 'ÖLÇÜM & ÇELİŞKİLİ'
			},
			sources: {
				kicker: 'KANIT KATEGORİLERİ · AYRI TUTULUR',
				title: 'Kaynak türleri ve lisanslar',
				contradiction: 'Çelişkili derinlik kaynaklarını aç',
				categories: 'Dört kaynak kategorisi',
				records: 'kayıt',
				separate: 'Ayrı kaynak kategorisi',
				noRecord: 'Bu pakette kayıt yok',
				policyTitle: 'Örneklem ve çelişki politikası',
				policy: 'Çelişen gözlemler ayrı satırlarda durur; asla ortalanmaz veya birleştirilmez.',
				chainTitle: 'Kanıt zinciri',
				layersTitle: 'Katman kayıtları',
				quoteTitle: 'Alıntı',
				methodTitle: 'Çıkarım yöntemi',
				dataset: 'Veri kümesi',
				license: 'Lisans',
				attribution: 'Atıf',
				noRows: 'Bu pakette makale alıntılı kanıt satırı yok.',
				noQuote: 'kayıtta yok.',
				missingField: 'Kayıtta yok'
			},
			technical: 'Teknik & Kanıt Detayları',
			reducedMotionNotice: 'Azaltılmış hareket tercihi açık: sahne varsayılan olarak sabit kalır.',
			close: 'Kapat'
		},
		en: {
			modes: { twin: '3D Twin', life: 'Layered Life', timeline: 'Timeline', sources: 'Sources' },
			modesShort: { twin: '3D Twin', life: 'Life', timeline: 'Timeline', sources: 'Sources' },
			viewsAria: 'Workspace views',
			briefingAria: 'Scientific dossier',
			atelierAria: 'Asset workshop',
			backDossier: 'Scientific dossier',
			observation: 'Observation',
			hide: 'Hide',
			show: 'Show',
			hidePanelAria: 'Hide panel',
			showPanelAria: 'Show panel',
			opacity: 'opacity',
			entitiesTitle: 'Entity markers',
			entitiesNote: 'Only real suitability/occurrence records in the package are drawn; without an evidence gate they stay hidden.',
			entitiesGroupAria: 'Entity assets and evidence gates',
			entityMarker: 'markers',
			openEvidence: 'open evidence',
			opticsTitle: 'Water optics & section',
			opticsNote: 'Optical tone/clarity is derived from the package’s real pH and salinity bounds; missing Secchi/chlorophyll is never invented.',
			opticsBathyTail: 'The water surface is translucent; the depth bowl opens with the section.',
			opticsNoBathyTail: 'No measured depth data: section bowl, section depth and water-level scenario are hidden; a flat water surface is drawn.',
			scaleTitle: 'Scale & legend',
			scaleHorizontal: 'Horizontal scale',
			scaleHeight: 'Elevation',
			scaleDepth: 'Depth',
			heightScale: 'height scale',
			aboveWater: 'above water',
			intervalWord: 'interval',
			depthModeled: 'modeled depth map',
			depthMarine: 'seafloor depth map (raster source)',
			depthData: 'depth data',
			noDepth: 'no measured depth data',
			legendSurface: 'water surface',
			legendCutaway: 'geological section wall',
			sceneControlsTitle: 'Scene controls',
			seasonAria: 'Season selector',
			pickerAria: 'Digital twin catalogue',
			pickerPlaceholder: 'Choose a digital twin…',
			pickerSelect: 'Choose digital twin',
			catalogBackAria: 'All digital twins',
			prevTwinAria: 'Previous digital twin',
			nextTwinAria: 'Next digital twin',
			prevNone: 'No previous twin',
			nextNone: 'No next twin',
			moveUp: 'Move up',
			moveDown: 'Move down',
			mobileSheetAria: 'Mobile panel',
			article: 'Article',
			page: 'Page',
			confidence: 'Confidence',
			dataLoading: 'Loading digital twin package…',
			hudBtn: 'Briefing HUD',
			swapBtn: '⇆ Swap Panels',
			resetBtn: 'Reset Layout',
			collapseLeft: '« Collapse',
			collapseRight: 'Collapse »',
			briefingTitle: 'Scientific dossier',
			atelierTitle: 'Asset Workshop',
			lakeSub: 'Soda Lake · Lake Van region',
			pickerLbl: 'Select lake',
			secTelemetry: 'Core Telemetry',
			secControls: 'Scene & Section Controls',
			secSeason: 'Season State · Visual Context',
			secEntities: 'Placed Lake Assets',
			secLayers: 'Layer Evidence · 4 Zones',
			obs: 'Measured',
			mod: 'Modeled',
			con: 'Conflict',
			evidenced: 'Evidenced',
			ambient: 'Ambient',
			sourcesWord: 'sources',
			maxDepth: 'Max Depth',
			obsDepth: 'Observed Depth',
			area: 'Surface Area',
			volume: 'Volume',
			elev: 'Elevation',
			waterLevel: 'Water level',
			slicePlane: 'Section plane',
			sliceOpen: 'On',
			paletteLbl: 'Visual palette',
			reliefNote: 'Depth relief scaled ×4.2 for clarity. Conflicting sources are never averaged.',
			missingFauna: 'No georeferenced underwater records for this lake yet; unverified species are never placed.',
			openDossier: 'Go to scientific dossier →',
			chainBtn: 'Evidence Chain',
			backTo3d: '← Back to 3D Twin',
			webglPaused: '3D scene paused · GPU saver active',
			visualContext: 'Visual context · not measured',
			seasons: { spring: 'Spring', summer: 'Summer', autumn: 'Autumn', winter: 'Winter' },
			seasonCues: {
				spring: 'Rain & surface ripples',
				summer: 'Turquoise shimmer · mist',
				autumn: 'Golden foliage · V-flocks',
				winter: 'Snow cover · shore ice rim'
			},
			seasonDescs: {
				spring: 'Spring mood depicts gentle rain streaks, blooming shore flora, and surface ripples; not measured.',
				summer: 'Summer mood depicts high sunlight, turquoise specular sheen, and faint evaporation mist; not measured.',
				autumn: 'Autumn mood depicts ochre-amber foliage and migrating bird V-flocks; not measured.',
				winter: 'Winter mood depicts alpine snow cover, snowfall, and a frozen shallow-shore ice rim; not measured.'
			},
			mobileBtns: { briefing: 'Briefing', season: 'Season', atelier: 'Assets' },
			layerLabels: {
				water_surface: 'Water surface',
				terrain_contour: 'Terrain & elevation',
				geological_cutaway: 'Geological cutaway',
				bathymetry_slice: 'Depth & section'
			},
			guildShort: {
				flora_shore: 'Shore',
				geology_landform: 'Geology',
				aquatic_benthic: 'Aquatic',
				fauna_underwater: 'Fauna',
				fauna_birds_riparian: 'Avifauna',
				climate_atmosphere: 'Climate'
			},
			guildTitles: {
				flora_shore: 'Shore Flora',
				geology_landform: 'Geology & Landforms',
				aquatic_benthic: 'Aquatic & Bottom Life',
				fauna_underwater: 'Underwater Fauna',
				fauna_birds_riparian: 'Birds & Riparian Life',
				climate_atmosphere: 'Climate & Atmosphere'
			},
			guildDescriptions: {
				flora_shore: 'Shore reedbeds, halophytes, and upland Anatolian black pine with Taurus cedar.',
				geology_landform: 'Submerged microbialite towers, volcanic basalt ridges, and thermal vents.',
				aquatic_benthic: 'Shallow shore cobbles, macrophyte beds, and high-pH soda water column.',
				fauna_underwater: '',
				fauna_birds_riparian: 'Greater flamingo shore records and seasonal migratory corridor context.',
				climate_atmosphere: 'Spring rain, summer mist, autumn flocks, and winter snow cover are not measured.'
			},
			controls: {
				scenario: 'Exploration scenario — water level',
				scenarioNote: 'exploration scenario (not observation/forecast): area',
				area: 'km² (loss',
				volume: 'km³ (loss',
				maxDrawdown: 'reached end of level–area–volume curve',
				cutawayOpen: 'Open section depth plane',
				cutawayDepth: 'Section depth',
				palette: 'Palette',
				cameraGroup: 'Camera controls',
				zoomIn: 'Zoom in +',
				zoomOut: 'Zoom out −',
				orbitLeft: 'Orbit ↺',
				orbitRight: 'Orbit ↻',
				resetView: 'Reset view',
				motionStart: 'Start motion',
				motionPause: 'Pause motion',
				hotspots: 'Labels',
				noBathy: 'No measured depth data',
				noBathyNote: 'flat water surface is shown; section bowl, section depth plane and water-level scenario are disabled.'
			},
			hud: {
				measured: 'Measured',
				modeled: 'Modeled',
				interval: 'interval',
				separateRows: 'separate source rows',
				reliefFactor: '×4.2'
			},
			layerSubs: {
				water_surface: 'Surface area and chemistry',
				terrain_contour: 'Shoreline and elevation',
				geological_cutaway: 'Strata and basalt',
				bathymetry_slice: 'Depth and section'
			},
			life: {
				note: 'Evidenced records and ambient context',
				ambientOnly: 'Ambient context only',
				empty: 'No dated publishable observation record for this lake. Empty years are never invented; models or simulations are never shown as observations.'
			},
			timeline: {
				loading: 'Loading observation years…',
				error: 'Timeline could not be loaded',
				errorTail: 'Missing years are not shown or invented.',
				year: 'Year',
				prev: 'Previous observation year',
				next: 'Next observation year',
				summary: 'Real observation years',
				yearLabel: 'years',
				gap: 'gaps',
				rows: 'dated rows',
				source: 'source',
				localService: 'local service',
				localRecord: 'local record',
				gaps: 'Years without observation',
				conflict: 'conflicting — values kept separate',
				limited: 'in this group',
				limitedTail: 'rows shown',
				details: 'Quote and extraction details',
				quote: 'Quote',
				method: 'Extraction method',
				kicker: 'MEASURED & CONFLICTING'
			},
			sources: {
				kicker: 'EVIDENCE CATEGORIES · KEPT SEPARATE',
				title: 'Source types and licenses',
				contradiction: 'Open conflicting depth sources',
				categories: 'Four source categories',
				records: 'records',
				separate: 'Separate source category',
				noRecord: 'No record in this package',
				policyTitle: 'Sampling and conflict policy',
				policy: 'Conflicting observations stay in separate rows; they are never averaged or merged.',
				chainTitle: 'Evidence chain',
				layersTitle: 'Layer records',
				quoteTitle: 'Quote',
				methodTitle: 'Extraction method',
				dataset: 'Dataset',
				license: 'License',
				attribution: 'Attribution',
				noRows: 'No article-quoted evidence row in this package.',
				noQuote: 'not in record.',
				missingField: 'Not in record'
			},
			technical: 'Technical & Evidence Details',
			reducedMotionNotice: 'Reduced motion is active: the scene stays still by default.',
			close: 'Close'
		}
	} as const;

	let season = $state<TwinSeason>('spring');
	const CurrentSeasonIcon = $derived(SEASON_ICONS[season]);
	let temporal = $state<TwinTemporal | null>(null);
	let temporalSource = $state<'api' | 'static' | null>(null);
	let temporalLoading = $state(true);
	let temporalError = $state('');
	let selectedYear = $state<number | null>(null);
	let temporalSeq = 0;
	let openTemporalGroup = $state<string | null>(null);
	let workspaceView = $state<TwinWorkspaceView>('twin');
	let workspaceLayout = $state<TwinLayoutState>(createDefaultTwinLayout());
	let workspaceLayoutError = $state('');
	let activeSheet = $state<'none' | 'briefing' | 'season' | 'atelier'>('none');
	let waterDeltaM = $state(0);
	let cutawayOn = $state(false);
	let cutawayDepthM = $state(0);
	let presetName = $state('');
	let motionPaused = $state(true);
	let selectedStageId = $state<string | null>(null);
	let hotspotsVisible = $state(true);
	let isMobileViewport = $state(false);
	let reducedMotion = $state(false);
	let briefingAnchors = $state<TwinSceneAnchor[]>([]);
	let hudLayout = $state<BriefingHudLayout>({
		callouts: [],
		bounds: { left: 0, top: 0, right: 0, bottom: 0 },
		bracketPath: '',
		leaderDash: { obs: null, mod: '5 3' }
	});
	let modeBarEl = $state<HTMLElement | null>(null);
	let seasonDockEl = $state<HTMLElement | null>(null);
	let mobileBarEl = $state<HTMLDivElement | null>(null);
	let briefingWingEl = $state<HTMLElement | null>(null);
	let atelierWingEl = $state<HTMLElement | null>(null);
	let stageControls = $state<{
		zoomBy: (delta: number) => void;
		orbitBy: (deltaYaw: number) => void;
		resetCamera: () => void;
	} | null>(null);
	let hudRaf = 0;
	let panelDragCleanup: (() => void) | null = null;
	let draggedPanel = $state<TwinWing | null>(null);
	let articleLinks = $state<Record<number, ArticleLinks | null>>({});
	const linkRequests = new Set<number>();

	function temporalPointHref(point: {
		paper_id: number;
		page_no?: number | null;
	}): string | null {
		const links = articleLinks[point.paper_id] ?? cachedArticleLinks(point.paper_id);
		if (!links) return null;
		return evidenceArticleHref({
			paper_id: point.paper_id,
			dergipark_url: links.dergipark_url
		}) ?? evidencePdfHref({
			paper_id: point.paper_id,
			page_no: point.page_no ?? null,
			pdf_url: links.pdf_url,
			dergipark_url: links.dergipark_url
		});
	}

	const lakeName = $derived(
		$locale === 'en'
			? (bundle?.name_en ?? bundle?.name ?? `Water body ${bodyId}`)
			: (bundle?.name_tr ?? bundle?.name ?? `Su kütlesi ${bodyId}`)
	);
	const archetype = $derived<TwinArchetype>(bundle?.archetype ?? 'lake');
	const ArchetypeIcon = $derived(DESIGN_ICONS.archetypes[archetype]);
	const archetypeLabel = $derived(twinArchetypeLabel(archetype));
	const representationLabel = $derived(
		bundle?.representation_label_tr ?? twinRepresentationLabelFor(bundle?.representation_mode)
	);
	const sectionName = $derived(twinSectionName(bundle?.section_metadata));
	const shorelineLabel = $derived(
		bundle ? shorelineText(bundle.shoreline.source) : shorelineText(null)
	);
	const neighbors = $derived(
		catalog ? catalogNeighbors(catalog, bodyId) : { index: -1, prev: null, next: null }
	);
	const badges = $derived.by<TwinProvenanceBadge[]>(() =>
		bundle ? provenanceBadges(bundle) : []
	);
	const conflict = $derived.by(() => (bundle ? contradictionSummary(bundle) : null));
	const geometryCount = $derived(
		bundle
			? bundle.provenance.reduce(
					(acc, entry) =>
						entry.kind === 'geospatial_measured' || entry.kind === 'geospatial_modeled'
							? acc + 1
							: acc,
					0
				)
			: 0
	);
	const depthDivergence = $derived.by(() => (bundle ? bundleDepthDivergenceLabel(bundle) : null));
	const bathymetryFlag = $derived.by(() => {
		const b = bundle;
		if (!b) return '';
		return bathymetrySummaryLabel({
			status: b.bathymetry.status,
			isModeled: b.bathymetry.is_modeled,
			model: b.bathymetry.model,
			dataset: b.bathymetry.dataset,
			sourceLicense: b.bathymetry.source_license,
			sourceAttribution: b.bathymetry.source_attribution
		});
	});
	const inlineEvidenceRows = $derived.by(() => {
		if (!bundle) return [];
		const maxRow = maxDepthEvidenceRow(bundle);
		const candidates = [...(maxRow ? [maxRow] : []), ...contradictionRows(bundle)];
		const seen = new Set<string>();
		return candidates
			.filter((row) => {
				const key = `${row.paper_id ?? ''}:${row.page_no ?? ''}:${row.quote_span ?? ''}`;
				if (seen.has(key)) return false;
				seen.add(key);
				return true;
			})
			.slice(0, 8);
	});

	const layout = $derived(bundle && grids ? computeTwinLayout(bundle, grids) : null);
	const assembly = $derived.by(() =>
		recipe && bundle && grids && layout
			? assembleTwin(recipe, bundle, grids, layout, {
					season,
					year: selectedYear,
					temporal
				})
			: null
	);
	const timeline = $derived(temporalTimeline(temporal));
	const hasStageData = $derived(Boolean(bundle && grids && workshop && palettes));

	const ui = $derived(WORKSPACE_UI[$locale]);
	const seasonToken = $derived(atlasSeasonToken(season));
	const seasonHonesty = $derived(seasonHonestyBadge($locale));
	const seasonProfile = $derived(resolveSeasonProfile(season));
	function seasonLabelFor(option: TwinSeason): string {
		return seasonLabel(atlasSeasonToken(option), $locale);
	}
	const sides = $derived(resolveTwinSides(workspaceLayout));
	const briefingOnLeft = $derived(sides.left === 'briefing');
	const hasBathymetry = $derived(bundle ? hasTwinBathymetry(bundle) : false);
	const PANEL_WIDTH_BRIEFING_PX = 340;
	const PANEL_WIDTH_ATELIER_PX = 340;
	const leftPanelWidthPx = $derived(
		sides.left === 'briefing' ? PANEL_WIDTH_BRIEFING_PX : PANEL_WIDTH_ATELIER_PX
	);
	const rightPanelWidthPx = $derived(
		sides.right === 'briefing' ? PANEL_WIDTH_BRIEFING_PX : PANEL_WIDTH_ATELIER_PX
	);
	const leftPanelHidden = $derived(
		sides.left === 'briefing' ? workspaceLayout.briefingCollapsed : workspaceLayout.atelierCollapsed
	);
	const rightPanelHidden = $derived(
		sides.right === 'briefing' ? workspaceLayout.briefingCollapsed : workspaceLayout.atelierCollapsed
	);
	const stageInsetLeft = $derived(
		isMobileViewport ? 8 : leftPanelHidden ? 20 : 20 + leftPanelWidthPx + 20
	);
	const stageInsetRight = $derived(
		isMobileViewport ? 8 : rightPanelHidden ? 20 : 20 + rightPanelWidthPx + 20
	);
	const activePresetName = $derived(presetName || (palettes ? defaultPresetName(palettes) : ''));
	const activePreset = $derived(
		palettes ? resolvePalettePreset(palettes, activePresetName) : null
	);
	const activeOptics = $derived(
		bundle && activePreset ? selectWaterOptics(bundle, activePreset) : null
	);
	const staticLegend = $derived(
		activePreset
			? activePreset.elevation_strata.slice(0, 6).map((stratum) => ({
					label: stratum.label_tr ?? 'Yükseklik basamağı',
					color: stratum.color.hex
				}))
			: []
	);
	const elevationScaleGradient = $derived(
		activePreset
			? `linear-gradient(90deg, ${activePreset.elevation_strata.map((stratum) => stratum.color.hex).join(', ')})`
			: ''
	);
	const depthScaleGradient = $derived(
		activePreset
			? `linear-gradient(90deg, ${activePreset.bathymetry_strata.map((stratum) => stratum.color.hex).join(', ')})`
			: ''
	);
	const waterMeshSummary = $derived(
		activeOptics
			? `${waterPresetLabel(activeOptics.presetKey)} · ${ui.opacity} ${activeOptics.opacity.toFixed(2)} · ${activeOptics.chemistryNote}${hasBathymetry ? '' : ` · ${ui.noDepth}`}`
			: ''
	);
	const scenarioBounds = $derived(
		bundle ? scenarioSliderBounds(bundle) : { min: 0, max: 0, step: 1 }
	);
	const scenario = $derived(bundle ? scenarioMetrics(bundle, waterDeltaM) : null);
	const cutawayDepthMax = $derived(Math.round((bundle?.bathymetry.max_depth_m ?? 0) * 10) / 10);
	const presetOptions = $derived(
		palettes ? palettes.available_presets.filter((name) => Boolean(palettes?.presets[name])) : []
	);
	const workshopByIdMap = $derived(
		new Map((workshop?.entities ?? []).map((entry) => [entry.id as string, entry]))
	);
	const entityGroups = $derived.by(() => {
		if (!bundle || !workshop) return [];
		const map = new Map<
			string,
			{
				canonicalId: string;
				count: number;
				firstIndex: number;
				ws: (typeof workshop.entities)[number] | undefined;
			}
		>();
		bundle.entities.items.forEach((item, index) => {
			const existing = map.get(item.canonical_id);
			if (existing) existing.count += 1;
			else {
				map.set(item.canonical_id, {
					canonicalId: item.canonical_id,
					count: 1,
					firstIndex: index,
					ws: workshopByIdMap.get(item.canonical_id)
				});
			}
		});
		return [...map.values()]
			.filter((group) => entityVisibleInSeason(group.ws, season))
			.map((group) => {
				let label = group.ws?.name_tr ?? group.canonicalId;
				try {
					label = entityName(group.canonicalId as CanonicalEntityId, $locale);
				} catch (error) {
					label = group.ws?.name_tr ?? group.canonicalId;
					void error;
				}
				const guild = group.ws
					? (ui.guildTitles[group.ws.guild as keyof typeof ui.guildTitles] ?? group.ws.guild)
					: group.canonicalId;
				const policy = group.ws?.evidence_policy === 'evidence_gated' ? ui.evidenced : ui.ambient;
				return {
					canonicalId: group.canonicalId,
					count: group.count,
					firstIndex: group.firstIndex,
					ws: group.ws,
					label,
					sub: `${guild} · ${policy}`,
					spritePos: twinSpritePosition(group.ws),
					sourceCount: bundle ? twinEntitySourceCount(bundle, group.canonicalId) : 0,
					seasons: group.ws?.seasons ?? []
				};
			});
	});
	const visibleEntityCount = $derived(entityGroups.reduce((sum, group) => sum + group.count, 0));
	const layerRows = $derived(TWIN_ZONE_IDS);
	const provenanceCounts = $derived.by(() => {
		const categories = bundle?.provenance_categories;
		const countFor = (key: keyof NonNullable<TwinBundle['provenance_categories']>) => {
			if (!categories) return 0;
			const value = categories[key];
			return Array.isArray(value) ? value.length : 0;
		};
		return [
			{ kind: 'observation', count: countFor('observation') },
			{ kind: 'geospatial_measured', count: countFor('geospatial_measured') },
			{ kind: 'geospatial_modeled', count: countFor('geospatial_modeled') },
			{ kind: 'simulated', count: countFor('simulated') }
		] as const;
	});
	const bathymetryStats = $derived.by(() => {
		if (!bundle) return { areaKm2: null as number | null, volumeKm3: null as number | null, observedDepthM: null as number | null, sourceRows: 0 };
		const curves = bundle.bathymetry.curves;
		const areaM2 = Array.isArray(curves?.area_m2) ? curves.area_m2[0] : null;
		const volumeM3 = Array.isArray(curves?.volume_m3) ? curves.volume_m3.at(-1) ?? null : null;
		const observations = bundle.bathymetry.depth_observations ?? [];
		let observedDepthM: number | null = null;
		for (const item of observations) {
			const value = Number(item.value_m);
			if (Number.isFinite(value) && value > 0) observedDepthM = observedDepthM == null ? value : Math.max(observedDepthM, value);
		}
		const cited = bundle.bathymetry.depth_divergence?.cited_max_depth_m;
		if (observedDepthM == null && typeof cited === 'number' && Number.isFinite(cited) && cited > 0) observedDepthM = cited;
		return {
			areaKm2: typeof areaM2 === 'number' && Number.isFinite(areaM2) ? areaM2 / 1e6 : null,
			volumeKm3: typeof volumeM3 === 'number' && Number.isFinite(volumeM3) ? volumeM3 / 1e9 : null,
			observedDepthM,
			sourceRows: observations.length > 0 ? observations.length : (bundle.contradictions[0]?.sources?.length ?? 0)
		};
	});
	const hudCallouts = $derived.by(() => {
		return hudLayout.callouts.map((callout) => {
			if (callout.id.startsWith('entity:')) {
				const entityId = callout.id.slice('entity:'.length);
				const group = entityGroups.find((entry) => entry.canonicalId === entityId);
				return {
					...callout,
					kicker: '',
					value: '',
					meta: `${ui.evidenced} · ${group?.sourceCount ?? 0} ${ui.sourcesWord}`,
					name: group?.label ?? entityId,
					spritePos: group?.spritePos ?? null
				};
			}
			if (callout.id === 'max_depth_model') {
				const maxDepth = bundle?.bathymetry.max_depth_m;
				return {
					...callout,
					kicker: `${ui.maxDepth} · ${ui.hud.modeled}`,
					value: typeof maxDepth === 'number' ? `${formatDecimal(maxDepth, $locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 })} m` : '—',
					meta: `${formatInteger(bundle?.contour_interval_m ?? 0, $locale)} m ${ui.hud.interval} · ${ui.hud.reliefFactor}`,
					name: '',
					spritePos: null
				};
			}
			if (callout.id === 'max_depth_obs') {
				const depth = bathymetryStats.observedDepthM;
				return {
					...callout,
					kicker: `${ui.obsDepth} · ${ui.hud.measured}`,
					value: depth != null ? `${formatDecimal(depth, $locale, { maximumFractionDigits: 0 })} m` : '—',
					meta: `${formatInteger(bathymetryStats.sourceRows, $locale)} ${ui.hud.separateRows}`,
					name: '',
					spritePos: null
				};
			}
			const elev = grids?.waterElevationM ?? 0;
			const lat = bundle?.center.lat ?? 0;
			const lon = bundle?.center.lon ?? 0;
			const latHemi = $locale === 'en' ? ['N', 'S'] : ['K', 'G'];
			const lonHemi = $locale === 'en' ? ['E', 'W'] : ['D', 'B'];
			const coord = `${formatCoord(lat, latHemi[0], latHemi[1])} ${formatCoord(lon, lonHemi[0], lonHemi[1])}`;
			const elevText = `${formatInteger(Math.round(elev), $locale)} m`;
			return {
				...callout,
				kicker: `${ui.elev} · ${ui.hud.measured}`,
				value: elevText,
				meta: coord,
				name: '',
				spritePos: null
			};
		});
	});
	const formatCoord = (value: number, positive: string, negative: string): string => {
		const hemi = value >= 0 ? positive : negative;
		const abs = Math.abs(value);
		const deg = Math.floor(abs);
		const minutes = Math.round((abs - deg) * 60);
		return `${deg}°${String(minutes).padStart(2, '0')}′${hemi}`;
	};

	$effect(() => {
		const ids = new Set<number>();
		if (temporal) {
			for (const group of temporal.groups) {
				for (const point of group.points) ids.add(point.paper_id);
			}
		}
		if (bundle) {
			for (const entry of bundle.provenance_categories.observation) {
				if (entry.paper_id != null) ids.add(entry.paper_id);
			}
		}
		const missing = [...ids].filter((id) => !(id in articleLinks) && !linkRequests.has(id));
		if (missing.length === 0) return;
		for (const id of missing) linkRequests.add(id);
		void resolveArticleLinks(missing).then((resolved) => {
			const patch: Record<number, ArticleLinks | null> = {};
			for (const id of missing) {
				patch[id] = resolved.get(id) ?? cachedArticleLinks(id);
				linkRequests.delete(id);
			}
			articleLinks = { ...articleLinks, ...patch };
		});
	});

	function getWorkshopAssets(): Promise<{
		workshop: TwinWorkshopManifest;
		palettes: TwinTerrainPalettes;
	}> {
		if (!workshopAssetsPromise) {
			workshopAssetsPromise = loadWorkshopAssets().catch((error) => {
				workshopAssetsPromise = null;
				throw error;
			});
		}
		return workshopAssetsPromise;
	}

	function getCatalog(): Promise<TwinCatalog> {
		if (!catalogPromise) {
			catalogPromise = loadTwinCatalog().catch((error) => {
				catalogPromise = null;
				throw error;
			});
		}
		return catalogPromise;
	}

	async function loadLakeEntry(targetId: number): Promise<TwinCacheEntry> {
		const cached = twinCache.get(targetId);
		if (cached) return cached;
		const loaded = await loadTwinBundle(targetId);
		const decoded = await decodeTwinGrids(loaded.bundle);
		const entry: TwinCacheEntry = {
			bodyId: targetId,
			bundle: loaded.bundle,
			grids: decoded,
			source: loaded.source,
			recipe: null
		};
		twinCache.set(entry);
		return entry;
	}

	async function loadAll(targetId: number = bodyId): Promise<void> {
		const seq = ++loadSeq;
		loading = true;
		notFound = false;
		errorMessage = '';
		temporalSeq += 1;
		temporal = null;
		temporalSource = null;
		selectedYear = null;
		temporalError = '';
		temporalLoading = true;
		try {
			if (!Number.isInteger(targetId) || targetId <= 0) {
				bundle = null;
				grids = null;
				recipe = null;
				notFound = true;
				loading = false;
				return;
			}
			const bundleLoadStart = typeof performance !== 'undefined' ? performance.now() : 0;
			const [entry, assets, loadedCatalog] = await Promise.all([
				loadLakeEntry(targetId),
				getWorkshopAssets(),
				getCatalog().catch((error) => {
					catalogError =
						error instanceof Error ? error.message : 'Dijital ikiz kataloğu yüklenemedi.';
					return null;
				})
			]);
			if (typeof performance !== 'undefined') {
				performance.clearMeasures('twin-bundle-load');
				performance.measure('twin-bundle-load', {
					start: bundleLoadStart,
					end: performance.now()
				});
			}
			if (seq !== loadSeq) return;
			bundle = entry.bundle;
			source = entry.source;
			grids = entry.grids;
			workshop = assets.workshop;
			palettes = assets.palettes;
			if (loadedCatalog) {
				catalog = loadedCatalog;
				catalogError = '';
			}
			const catalogEntry = loadedCatalog ? findCatalogLake(loadedCatalog, targetId) : null;
			recipe = catalogEntry?.lego_recipe ?? buildFallbackRecipe(entry.bundle);
			entry.recipe = recipe;
			loading = false;
			void loadTemporal(targetId);
		} catch (error) {
			if (seq !== loadSeq) return;
			const status =
				error && typeof error === 'object' && 'status' in error
					? (error as { status?: number }).status
					: undefined;
			notFound = status === 404;
			bundle = null;
			grids = null;
			recipe = null;
			errorMessage =
				error instanceof Error
					? error.message
					: 'Dijital ikiz paketi yüklenemedi.';
			loading = false;
			temporalLoading = false;
		}
	}

	function openDrawer(request: DrawerRequest): void {
		drawerRequest = request;
	}

	async function loadTemporal(targetId: number = bodyId): Promise<void> {
		const seq = ++temporalSeq;
		temporalLoading = true;
		temporalError = '';
		try {
			const loaded = await loadTwinTemporal(targetId);
			if (seq !== temporalSeq) return;
			temporal = loaded.temporal;
			temporalSource = loaded.source;
			selectedYear = loaded.temporal.year_max;
		} catch (error) {
			if (seq !== temporalSeq) return;
			temporal = null;
			temporalSource = null;
			selectedYear = null;
			temporalError =
				error instanceof Error
					? error.message
					: 'Gözlem zaman serisi yüklenemedi.';
		} finally {
			if (seq === temporalSeq) temporalLoading = false;
		}
	}

	function setSeason(next: TwinSeason): void {
		season = next;
		if (typeof window !== 'undefined' && window.location.pathname === `/ikiz/${bodyId}`) {
			const url = new URL(window.location.href);
			url.searchParams.set('mevsim', twinSeasonQueryValue(next));
			// Preserve SvelteKit's history state so browser Back restores the route.
			window.history.replaceState(window.history.state, '', url);
		}
	}

	function setSelectedYear(value: number): void {
		if (!Number.isFinite(value)) return;
		selectedYear = Math.trunc(value);
	}

	function temporalGroupKey(propertyKey: string, unitSi: string): string {
		return `${propertyKey}|${unitSi}`;
	}

	function toggleTemporalGroup(propertyKey: string, unitSi: string): void {
		const key = temporalGroupKey(propertyKey, unitSi);
		openTemporalGroup = openTemporalGroup === key ? null : key;
	}

	function stepObservedYear(direction: -1 | 1): void {
		if (!temporal || temporal.observed_years.length === 0) return;
		const years = temporal.observed_years;
		let index = selectedYear === null ? years.length - 1 : years.indexOf(selectedYear);
		if (index < 0) index = direction > 0 ? 0 : years.length - 1;
		else index = Math.max(0, Math.min(years.length - 1, index + direction));
		selectedYear = years[index];
	}

	function pickLake(event: Event): void {
		const target = event.currentTarget as HTMLSelectElement;
		const id = Number(target.value);
		if (Number.isInteger(id) && id > 0 && id !== bodyId) {
			void goto(`/ikiz/${id}`);
		}
	}

	function storageRef(): Storage | null {
		return typeof window !== 'undefined' ? window.localStorage : null;
	}

	function rectOf(element: Element | null): DOMRect | null {
		if (!element) return null;
		const rect = element.getBoundingClientRect();
		if (rect.width <= 0 || rect.height <= 0) return null;
		return rect;
	}

	function persistLayout(next: TwinLayoutState): void {
		workspaceLayout = next;
		try {
			saveTwinLayout(storageRef(), next);
			workspaceLayoutError = '';
		} catch (error) {
			workspaceLayoutError = error instanceof Error ? error.message : String(error);
		}
		scheduleHudLayout();
	}

	function updateHudLayout(): void {
		if (typeof window === 'undefined') return;
		if (
			workspaceView !== 'twin' ||
			(!workspaceLayout.briefingHudVisible && !hotspotsVisible) ||
			window.innerWidth <= 0 ||
			window.innerHeight <= 0
		) {
			hudLayout = {
				callouts: [],
				bounds: { left: 0, top: 0, right: 0, bottom: 0 },
				bracketPath: '',
				leaderDash: { obs: null, mod: '5 3' }
			};
			return;
		}
		const mobile = window.innerWidth <= 768;
		const leftKind = resolveTwinSides(workspaceLayout).left;
		const rightKind = resolveTwinSides(workspaceLayout).right;
		const leftCollapsed =
			leftKind === 'briefing' ? workspaceLayout.briefingCollapsed : workspaceLayout.atelierCollapsed;
		const rightCollapsed =
			rightKind === 'briefing' ? workspaceLayout.briefingCollapsed : workspaceLayout.atelierCollapsed;
		const leftWing = mobile || leftCollapsed
			? null
			: rectOf(leftKind === 'briefing' ? briefingWingEl : atelierWingEl);
		const rightWing = mobile || rightCollapsed
			? null
			: rectOf(rightKind === 'briefing' ? briefingWingEl : atelierWingEl);
		const bottomDock = mobile ? rectOf(mobileBarEl) : rectOf(seasonDockEl);
		const navEl = typeof document !== 'undefined' ? document.querySelector('.global-nav .lg-nav') : null;
		const topBar = mobile ? rectOf(seasonDockEl) : rectOf(navEl);
		const visibleAnchors = briefingAnchors.filter((anchor) =>
			anchor.id.startsWith('entity:') ? hotspotsVisible : workspaceLayout.briefingHudVisible
		);
		hudLayout = computeBriefingHudLayout({
			anchors: visibleAnchors,
			viewport: { width: window.innerWidth, height: window.innerHeight },
			modeBar: topBar,
			bottomDock,
			leftWing,
			rightWing,
			isMobile: mobile
		});
	}

	function scheduleHudLayout(): void {
		if (typeof window === 'undefined' || typeof requestAnimationFrame !== 'function') return;
		if (hudRaf) cancelAnimationFrame(hudRaf);
		hudRaf = requestAnimationFrame(() => {
			hudRaf = 0;
			updateHudLayout();
		});
	}

	function handleBriefingAnchors(anchors: TwinSceneAnchor[]): void {
		briefingAnchors = anchors;
		scheduleHudLayout();
	}

	function setWorkspaceView(next: TwinWorkspaceView): void {
		const target = parseTwinWorkspaceView(next);
		workspaceView = target;
		activeSheet = 'none';
		if (typeof window !== 'undefined' && window.location.pathname === `/ikiz/${bodyId}`) {
			const url = buildTwinWorkspaceUrl(window.location.href, target);
			window.history.replaceState(window.history.state, '', url);
		}
		scheduleHudLayout();
	}

	function panelOffsetStyle(wing: TwinWing): string {
		const offset = workspaceLayout.panelOffsets[wing];
		return `--panel-dx:${offset.x}px;--panel-dy:${offset.y}px;`;
	}

	function panelElement(wing: TwinWing): HTMLElement | null {
		return wing === 'briefing' ? briefingWingEl : atelierWingEl;
	}

	function reclampPanelOffsets(): void {
		if (typeof window === 'undefined') return;
		let next = workspaceLayout;
		for (const wing of ['briefing', 'atelier'] as const) {
			const collapsed =
				wing === 'briefing' ? workspaceLayout.briefingCollapsed : workspaceLayout.atelierCollapsed;
			if (collapsed) continue;
			const el = panelElement(wing);
			if (!el) continue;
			const current = next.panelOffsets[wing];
			const rect = el.getBoundingClientRect();
			if (rect.width <= 0 || rect.height <= 0) continue;
			const base = {
				left: rect.left - current.x,
				top: rect.top - current.y,
				width: rect.width,
				height: rect.height
			};
			const clamped = clampPanelOffsetForViewport(
				current,
				base,
				{ width: window.innerWidth, height: window.innerHeight },
				TWIN_PANEL_VIEWPORT_MARGIN_PX
			);
			if (clamped.x !== current.x || clamped.y !== current.y) {
				next = setPanelOffset(next, wing, clamped);
			}
		}
		if (next !== workspaceLayout) persistLayout(next);
		else scheduleHudLayout();
	}

	function toggleWing(wing: TwinWing): void {
		const next = toggleWingCollapsed(workspaceLayout, wing);
		persistLayout(next);
		const reopened = wing === 'briefing' ? !next.briefingCollapsed : !next.atelierCollapsed;
		if (reopened && typeof requestAnimationFrame === 'function') {
			requestAnimationFrame(() => reclampPanelOffsets());
		}
	}

	function toggleBriefingHud(): void {
		persistLayout(toggleBriefingHudVisible(workspaceLayout));
	}

	function toggleSwapPanels(): void {
		persistLayout(swapTwinPanels(workspaceLayout));
		if (typeof requestAnimationFrame === 'function') {
			requestAnimationFrame(() => reclampPanelOffsets());
		}
	}

	function resetWorkspaceLayout(): void {
		persistLayout(resetTwinLayout());
	}

	function setHudVisible(visible: boolean): void {
		persistLayout(setBriefingHudVisible(workspaceLayout, visible));
	}

	function interactiveDragTarget(target: EventTarget | null): boolean {
		if (!(target instanceof Element)) return false;
		return Boolean(
			target.closest(
				'button, a[href], input, select, textarea, label, summary, details, [contenteditable="true"], [role="button"], [role="slider"], [role="tab"], [role="checkbox"], [role="switch"]'
			)
		);
	}

	function startPanelDrag(wing: TwinWing, event: PointerEvent): void {
		if (event.pointerType === 'mouse' && event.button !== 0) return;
		if (interactiveDragTarget(event.target)) return;
		const panel = panelElement(wing);
		if (!panel) return;
		panelDragCleanup?.();
		const startOffset = { ...workspaceLayout.panelOffsets[wing] };
		const rect = panel.getBoundingClientRect();
		if (rect.width <= 0 || rect.height <= 0) return;
		const base = {
			left: rect.left - startOffset.x,
			top: rect.top - startOffset.y,
			width: rect.width,
			height: rect.height
		};
		const startX = event.clientX;
		const startY = event.clientY;
		let moved = false;
		let latest = startOffset;

		const cleanup = (): void => {
			window.removeEventListener('pointermove', onMove);
			window.removeEventListener('pointerup', onEnd);
			window.removeEventListener('pointercancel', onEnd);
			panel.classList.remove('is-dragging');
			docBodyDragging(false);
			draggedPanel = null;
			panelDragCleanup = null;
		};

		const onMove = (moveEvent: PointerEvent): void => {
			const dx = moveEvent.clientX - startX;
			const dy = moveEvent.clientY - startY;
			if (!moved) {
				if (Math.hypot(dx, dy) < 5) return;
				moved = true;
				draggedPanel = wing;
				panel.classList.add('is-dragging');
				docBodyDragging(true);
			}
			moveEvent.preventDefault();
			latest = clampPanelOffsetForViewport(
				{ x: startOffset.x + dx, y: startOffset.y + dy },
				base,
				{ width: window.innerWidth, height: window.innerHeight },
				TWIN_PANEL_VIEWPORT_MARGIN_PX
			);
			workspaceLayout = setPanelOffset(workspaceLayout, wing, latest);
			scheduleHudLayout();
		};

		const onEnd = (): void => {
			cleanup();
			if (moved) persistLayout(setPanelOffset(workspaceLayout, wing, latest));
		};

		panelDragCleanup = cleanup;
		window.addEventListener('pointermove', onMove);
		window.addEventListener('pointerup', onEnd);
		window.addEventListener('pointercancel', onEnd);
	}

	function docBodyDragging(active: boolean): void {
		if (typeof document === 'undefined') return;
		document.body.classList.toggle('twin-panel-dragging', active);
	}

	function openEntityById(id: string): void {
		if (!bundle) return;
		const index = bundle.entities.items.findIndex((item) => item.canonical_id === id);
		if (index < 0) return;
		const item = bundle.entities.items[index];
		const workshopEntity = workshop?.entities.find((entry) => entry.id === item.canonical_id);
		selectedStageId = id;
		openDrawer(buildEntityRequest(bundle, item, workshopEntity));
	}

	function openZoneById(zone: TwinZoneId): void {
		if (!bundle) return;
		selectedStageId = zone;
		const request =
			zone === 'water_surface'
				? buildWaterRequest(bundle)
				: zone === 'terrain_contour'
					? buildTerrainRequest(bundle)
					: zone === 'geological_cutaway'
						? buildGeologyRequest(bundle)
						: buildBathymetryRequest(bundle);
		openDrawer(request);
	}

	function selectCallout(id: string): void {
		if (id.startsWith('entity:')) {
			openEntityById(id.slice('entity:'.length));
		} else if (id === 'elev') {
			openZoneById('water_surface');
		} else {
			openZoneById('bathymetry_slice');
		}
	}

	function toggleMotion(): void {
		motionPaused = !motionPaused;
	}

	function openSheet(sheet: 'briefing' | 'season' | 'atelier'): void {
		activeSheet = activeSheet === sheet ? 'none' : sheet;
	}

	function handleWindowKeydown(event: KeyboardEvent): void {
		if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
		const target = event.target as HTMLElement | null;
		if (
			target &&
			(target.closest('input, textarea, select, [contenteditable="true"]') !== null)
		) {
			return;
		}
		const key = event.key;
		if (key === '1') setWorkspaceView('twin');
		else if (key === '2') setWorkspaceView('life');
		else if (key === '3') setWorkspaceView('timeline');
		else if (key === '4') setWorkspaceView('sources');
		else if (key.toLowerCase() === 'h') toggleBriefingHud();
		else if (key === '[') toggleWing('briefing');
		else if (key === ']') toggleWing('atelier');
		else if (key.toLowerCase() === 'r') resetWorkspaceLayout();
	}

	function handleWindowResize(): void {
		if (typeof window === 'undefined') return;
		isMobileViewport = window.innerWidth <= 768;
		reclampPanelOffsets();
		scheduleHudLayout();
	}

	onMount(() => {
		const params = new URLSearchParams(window.location.search);
		const requestedSeason = parseTwinSeason(params.get('mevsim'));
		if (requestedSeason) season = requestedSeason;
		workspaceView = readTwinWorkspaceViewFromSearch(window.location.search);
		const loaded = loadTwinLayout(storageRef());
		workspaceLayout = loaded.state;
		if (loaded.error) workspaceLayoutError = loaded.error;
		isMobileViewport = window.innerWidth <= 768;
		const motionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
		reducedMotion = motionQuery.matches;
		const onMotionPreferenceChange = (event: MediaQueryListEvent): void => {
			reducedMotion = event.matches;
		};
		motionQuery.addEventListener('change', onMotionPreferenceChange);
		document.documentElement.dataset.route = 'ikiz';
		window.addEventListener('keydown', handleWindowKeydown);
		window.addEventListener('resize', handleWindowResize);
		if (typeof document !== 'undefined' && document.fonts) {
			void document.fonts.ready.then(() => {
				reclampPanelOffsets();
				scheduleHudLayout();
			});
		}
		scheduleHudLayout();
		if (typeof requestAnimationFrame === 'function') {
			requestAnimationFrame(() => reclampPanelOffsets());
		}
		started = true;
		return () => {
			motionQuery.removeEventListener('change', onMotionPreferenceChange);
			window.removeEventListener('keydown', handleWindowKeydown);
			window.removeEventListener('resize', handleWindowResize);
			panelDragCleanup?.();
			panelDragCleanup = null;
			docBodyDragging(false);
			if (hudRaf) cancelAnimationFrame(hudRaf);
			hudRaf = 0;
			if (document.documentElement.dataset.route === 'ikiz') {
				delete document.documentElement.dataset.route;
			}
		};
	});

	$effect(() => {
		if (!started) return;
		const id = bodyId;
		if (id === loadedBodyId) return;
		loadedBodyId = id;
		void loadAll(id);
	});

	$effect(() => {
		if (typeof document !== 'undefined' && bundle) {
			document.title = `${bundle.name} — Dijital İkiz Kesit Dioraması — HydroIndex`;
		}
	});

	$effect(() => {
		if (typeof document === 'undefined') return;
		document.documentElement.dataset.season = season;
		document.documentElement.dataset.briefingHud = workspaceLayout.briefingHudVisible ? 'on' : 'off';
	});

	$effect(() => {
		void workspaceView;
		void workspaceLayout.swapped;
		void workspaceLayout.briefingCollapsed;
		void workspaceLayout.atelierCollapsed;
		void workspaceLayout.briefingHudVisible;
		void workspaceLayout.panelOffsets.briefing.x;
		void workspaceLayout.panelOffsets.briefing.y;
		void workspaceLayout.panelOffsets.atelier.x;
		void workspaceLayout.panelOffsets.atelier.y;
		void season;
		void $locale;
		void briefingAnchors;
		void hotspotsVisible;
		void activeSheet;
		scheduleHudLayout();
	});
</script>

<svelte:head>
	<title>{lakeName} — Dijital İkiz Kesit Dioraması — HydroIndex</title>
	<meta
		name="description"
		content="{lakeName} ({archetypeLabel} · {representationLabel}) için gerçek yükseklik, kıyı ve derinlik verisinden türetilen teraslı kesit dioraması; kanıt zinciri ve kaynak lisanslarıyla."
	/>
</svelte:head>

{#snippet technicalDetailsBody()}
	{#if bundle}
		<h3 class="twin-card-title">{ui.sources.chainTitle}</h3>
		{#if inlineEvidenceRows.length > 0}
			<div class="tech-evidence-list">
				{#each inlineEvidenceRows as row, i (i)}
					<article class="mini-evidence" data-testid="twin-technical-evidence-row">
						<p><strong>{ui.article}:</strong> {row.paper_id ?? ui.sources.missingField}</p>
						<p><strong>{ui.page}:</strong> {row.page_no ?? ui.sources.missingField}</p>
						<p>
							<strong>{ui.sources.methodTitle}:</strong>
							{row.extraction_method ? extractionMethodLabel(row.extraction_method) : ui.sources.missingField}
						</p>
						{#if row.confidence != null}
							<p><strong>{ui.confidence}:</strong> {fmtNumber(row.confidence)}</p>
						{/if}
						{#if row.quote_span}
							<p><strong>{ui.sources.quoteTitle}:</strong></p>
							<blockquote>“{row.quote_span}”</blockquote>
						{:else}
							<p class="layer-meta"><strong>{ui.sources.quoteTitle}:</strong> {ui.sources.noQuote}</p>
						{/if}
					</article>
				{/each}
			</div>
		{:else}
			<p class="layer-meta">{ui.sources.noRows}</p>
		{/if}

		<h3 class="twin-card-title">{ui.sources.layersTitle} ({bundle.provenance.length})</h3>
		<ul class="layer-list">
			{#each bundle.provenance as entry (entry.id)}
				<li>
					<p class="layer-head">
						<span class="nv-mono">{provenanceKindLabel(entry.kind)}</span> ·
						<strong>{layerLabel(entry.layer)}</strong>
					</p>
					<p class="layer-meta">{ui.sources.dataset}: {entry.dataset}</p>
					<p class="layer-meta nv-mono">
						{ui.sources.license}: {entry.license}
						{#if entry.resolution_m != null}
							· {fmtNumber(entry.resolution_m)} m
						{/if}
						· sha256 {entry.sha256.slice(0, 12)}…
					</p>
					{#if entry.attribution}
						<p class="layer-meta">{ui.sources.attribution}: {entry.attribution}</p>
					{/if}
				</li>
			{/each}
		</ul>
	{/if}
{/snippet}

{#snippet cameraControls()}
	<div class="button-row" role="group" aria-label={ui.controls.cameraGroup}>
		<button
			type="button"
			class="twin-btn twin-icon-btn lg-pill-glass"
			aria-label={ui.controls.zoomIn}
			title={ui.controls.zoomIn}
			onclick={() => stageControls?.zoomBy(0.18)}
			data-testid="twin-zoom-in"
		>
			<ZoomIn size={17} strokeWidth={1.85} aria-hidden="true" />
		</button>
		<button
			type="button"
			class="twin-btn twin-icon-btn lg-pill-glass"
			aria-label={ui.controls.zoomOut}
			title={ui.controls.zoomOut}
			onclick={() => stageControls?.zoomBy(-0.18)}
			data-testid="twin-zoom-out"
		>
			<ZoomOut size={17} strokeWidth={1.85} aria-hidden="true" />
		</button>
		<button
			type="button"
			class="twin-btn twin-icon-btn lg-pill-glass"
			aria-label={ui.controls.orbitLeft}
			title={ui.controls.orbitLeft}
			onclick={() => stageControls?.orbitBy(-5)}
			data-testid="twin-orbit-left"
		>
			<RotateCcw size={17} strokeWidth={1.85} aria-hidden="true" />
		</button>
		<button
			type="button"
			class="twin-btn twin-icon-btn lg-pill-glass"
			aria-label={ui.controls.orbitRight}
			title={ui.controls.orbitRight}
			onclick={() => stageControls?.orbitBy(5)}
			data-testid="twin-orbit-right"
		>
			<RotateCw size={17} strokeWidth={1.85} aria-hidden="true" />
		</button>
		<button
			type="button"
			class="twin-btn twin-icon-btn lg-pill-glass"
			aria-label={ui.controls.resetView}
			title={ui.controls.resetView}
			onclick={() => stageControls?.resetCamera()}
			data-testid="twin-reset-camera"
		>
			<House size={17} strokeWidth={1.85} aria-hidden="true" />
		</button>
		<button
			type="button"
			class="twin-btn twin-icon-btn lg-pill-glass"
			aria-pressed={!motionPaused}
			aria-label={motionPaused ? ui.controls.motionStart : ui.controls.motionPause}
			title={motionPaused ? ui.controls.motionStart : ui.controls.motionPause}
			onclick={toggleMotion}
			data-testid="twin-motion-toggle"
		>
			{#if motionPaused}
				<Play size={17} strokeWidth={1.85} aria-hidden="true" />
			{:else}
				<Pause size={17} strokeWidth={1.85} aria-hidden="true" />
			{/if}
		</button>
		<button
			type="button"
			class="twin-btn twin-icon-btn lg-pill-glass"
			aria-pressed={hotspotsVisible}
			aria-label={ui.controls.hotspots}
			title={ui.controls.hotspots}
			onclick={() => (hotspotsVisible = !hotspotsVisible)}
			data-testid="twin-hotspot-toggle"
		>
			<Tags size={17} strokeWidth={1.85} aria-hidden="true" />
		</button>
	
	</div>
{/snippet}

{#snippet briefingBody(showHide = false)}
	<div class="hud-top">
		<a class="lg-pill-glass hud-back" href="/sular/{bodyId}" data-testid="twin-back-link">
			<span class="lg-sheen" aria-hidden="true"></span>
			<ArrowLeft size={14} strokeWidth={1.85} aria-hidden="true" />
			<span>{ui.backDossier}</span>
		</a>
		<div class="hud-top-right">
			<span class="lg-badge lg-badge--obs hud-source">{ui.observation}</span>
			{#if showHide}
				<button
					type="button"
					class="lg-pill-glass inspector-toggle twin-icon-btn"
					data-testid="twin-collapse-briefing"
					aria-expanded="true"
					aria-label={`${ui.hidePanelAria}: ${ui.briefingTitle}`}
					title={ui.hide}
					onclick={() => toggleWing('briefing')}
				>
					<EyeOff size={18} strokeWidth={1.8} aria-hidden="true" />
				</button>
			{/if}
		</div>
	</div>
	<h1 class="hud-title lg-display" data-testid="twin-title">{lakeName}</h1>
	<p class="hud-meta lg-tabular">
		<span data-testid="twin-shoreline-label">{shorelineLabel}</span>
		{#if bundle}· {archetypeLabel}{/if}
	</p>
	{#if bundle}
		<div class="hud-chips">
			<span class="lg-badge lg-badge--sim twin-chip--archetype" data-testid="twin-archetype-label">
				<ArchetypeIcon size={12} strokeWidth={1.75} aria-hidden="true" />
				<span>{archetypeLabel}</span>
			</span>
			<span class="lg-badge lg-badge--obs twin-chip--representation" data-testid="twin-representation-label">{representationLabel}</span>
			{#if sectionName && bundle.section_metadata}
				<span class="lg-badge lg-badge--sim twin-chip--section" data-testid="twin-section-metadata">
					{sectionName} · {fmtNumber(bundle.section_metadata.span_km)} km · {bundle.section_metadata.declaration_tr}
				</span>
			{/if}
			<span class="sr-only">Kaynak {source === 'api' ? 'canlı servis' : 'statik paket'} · çözünürlük {fmtNumber(bundle.dx_m)} m</span>
		</div>
	{/if}
	<nav class="twin-switcher" aria-label={ui.pickerAria} data-testid="twin-switcher">
		{#if catalogError}
			<p class="twin-switcher-error" role="alert" data-testid="twin-switcher-error">
				Katalog yüklenemedi: {catalogError}
			</p>
		{:else if catalog}
			<div class="twin-switcher-row">
				<a class="hud-icon-link lg-pill-glass" href="/ikiz" data-testid="twin-catalog-back" aria-label={ui.catalogBackAria}>
					<Boxes size={15} strokeWidth={1.75} aria-hidden="true" />
					<span class="sr-only">{ui.catalogBackAria}</span>
				</a>
				{#if neighbors.prev}
					<a
						class="hud-icon-link lg-pill-glass"
						href="/ikiz/{neighbors.prev.water_body_id}"
						rel="prev"
						data-testid="twin-prev-link"
						aria-label={`${ui.prevTwinAria}: ${neighbors.prev.name}`}
					>
						<ChevronLeft size={16} strokeWidth={1.75} aria-hidden="true" />
						<span class="sr-only">{neighbors.prev.name}</span>
					</a>
				{:else}
					<span class="hud-icon-link is-disabled lg-pill-glass" aria-disabled="true" data-testid="twin-prev-disabled">
						<ChevronLeft size={16} strokeWidth={1.75} aria-hidden="true" />
						<span class="sr-only">{ui.prevNone}</span>
					</span>
				{/if}
				<label class="sr-only" for="twin-lake-picker">{ui.pickerSelect}</label>
				<select
					id="twin-lake-picker"
					class="twin-picker lg-pill-glass"
					aria-label={ui.pickerSelect}
					value={neighbors.index >= 0 ? String(bodyId) : ''}
					onchange={pickLake}
					data-testid="twin-lake-picker"
				>
					{#if neighbors.index < 0}
						<option value="" disabled>{ui.pickerPlaceholder}</option>
					{/if}
					{#each catalog.lakes as lake (lake.water_body_id)}
						<option value={String(lake.water_body_id)}>{lake.name}</option>
					{/each}
				</select>
				{#if neighbors.next}
					<a
						class="hud-icon-link lg-pill-glass"
						href="/ikiz/{neighbors.next.water_body_id}"
						rel="next"
						data-testid="twin-next-link"
						aria-label={`${ui.nextTwinAria}: ${neighbors.next.name}`}
					>
						<ChevronRight size={16} strokeWidth={1.75} aria-hidden="true" />
						<span class="sr-only">{neighbors.next.name}</span>
					</a>
				{:else}
					<span class="hud-icon-link is-disabled lg-pill-glass" aria-disabled="true" data-testid="twin-next-disabled">
						<ChevronRight size={16} strokeWidth={1.75} aria-hidden="true" />
						<span class="sr-only">{ui.nextNone}</span>
					</span>
				{/if}
			</div>
			{#if neighbors.index >= 0}
				<p class="twin-switcher-meta nv-mono" data-testid="twin-switcher-position">
					{neighbors.index + 1} / {catalog.lakes.length}
				</p>
			{/if}
		{/if}
	</nav>
	<p class="hud-disclaimer" data-testid="twin-honesty-note">
		{TWIN_HONESTY_NOTE} {bathymetryFlag}
		<strong>keşif senaryosu</strong> gözlem veya tahmin değildir.
	</p>
	{#if depthDivergence}
		<p
			class="twin-depth-divergence lg-conflict-note"
			role="note"
			data-testid="twin-depth-divergence-banner"
			data-divergence-ratio={bundle?.bathymetry.depth_divergence?.ratio ?? ''}
		>
			<strong>Kaynak ayrımı</strong>
			{depthDivergence}
		</p>
	{/if}
	<div class="twin-controls" data-testid="twin-controls">
		<p class="controls-title">{ui.sceneControlsTitle}</p>
		{#if hasBathymetry}
			<div class="control-group">
				<label class="control-label" for="twin-water-delta">
					{ui.controls.scenario} — {waterDeltaM === 0 ? '0 m' : `${waterDeltaM} m`}
				</label>
				<input
					id="twin-water-delta"
					class="twin-slider"
					type="range"
					min={scenarioBounds.min}
					max={scenarioBounds.max}
					step={scenarioBounds.step}
					value={waterDeltaM}
					oninput={(event) => (waterDeltaM = Number((event.currentTarget as HTMLInputElement).value))}
					data-testid="twin-water-slider"
					aria-label={ui.controls.scenario}
				/>
				{#if scenario}
					<p class="control-readout nv-mono" data-testid="twin-scenario-readout">
						<strong>{ui.controls.scenarioNote.split(' (')[0]}</strong> ({ui.controls.scenarioNote.split(' (')[1] ?? ''} {formatDecimal(scenario.areaKm2, $locale, { maximumFractionDigits: 2 })} {ui.controls.area}
						{formatDecimal(scenario.areaLossKm2, $locale, { maximumFractionDigits: 2 })} km²) · {ui.volume.toLowerCase()}
						{formatDecimal(scenario.volumeKm3, $locale, { maximumFractionDigits: 2 })} {ui.controls.volume} %{formatDecimal(scenario.volumeFractionLost * 100, $locale, { maximumFractionDigits: 1 })})
						{#if scenario.atMaxDrawdown}· {ui.controls.maxDrawdown}{/if}
					</p>
				{/if}
			</div>
			<div class="control-group control-group--cutaway">
				<label class="control-check" for="twin-cutaway-toggle">
					<input
						id="twin-cutaway-toggle"
						type="checkbox"
						checked={cutawayOn}
						onchange={(event) => (cutawayOn = (event.currentTarget as HTMLInputElement).checked)}
						data-testid="twin-cutaway-toggle"
					/>
					<span>{ui.controls.cutawayOpen}</span>
				</label>
				<label class="control-label" for="twin-cutaway-depth">
					{ui.controls.cutawayDepth} {cutawayDepthM} m
				</label>
				<input
					id="twin-cutaway-depth"
					class="twin-slider"
					type="range"
					min="0"
					max={cutawayDepthMax}
					step="0.5"
					value={cutawayDepthM}
					oninput={(event) => (cutawayDepthM = Number((event.currentTarget as HTMLInputElement).value))}
					disabled={!cutawayOn}
					data-testid="twin-cutaway-depth"
					aria-label={ui.controls.cutawayDepth}
				/>
			</div>
		{:else}
			<div class="control-group control-group--no-bathy" data-testid="twin-no-bathymetry">
				<p class="control-label">{ui.controls.noBathy}</p>
				<p class="control-readout nv-mono">{ui.controls.noBathyNote}</p>
			</div>
		{/if}
		<div class="control-group control-group--buttons">
			<label class="control-label" for="twin-preset-select">{ui.controls.palette}</label>
			<select
				id="twin-preset-select"
				class="twin-select lg-pill-glass"
				value={activePresetName}
				onchange={(event) => (presetName = (event.currentTarget as HTMLSelectElement).value)}
				data-testid="twin-preset-select"
			>
				{#each presetOptions as option (option)}
					<option value={option}>{paletteLabel(option)}</option>
				{/each}
			</select>
			{#if isMobileViewport}
				{@render cameraControls()}
			{/if}
			{#if reducedMotion}
				<p class="control-hint" data-testid="twin-reduced-motion">{ui.reducedMotionNotice}</p>
			{/if}
		</div>
	</div>
{/snippet}

{#snippet atelierBody(showHead = true)}
	{#if showHead}
		<div class="wp-head">
			<div class="wp-title-row">
				<Layers size={14} strokeWidth={1.75} aria-hidden="true" />
				<h2 class="wp-title">{ui.atelierTitle}</h2>
			</div>
			<button
				type="button"
				class="lg-pill-glass inspector-toggle twin-icon-btn"
				data-testid="twin-collapse-atelier"
				aria-expanded="true"
				aria-label={`${ui.hidePanelAria}: ${ui.atelierTitle}`}
				title={ui.hide}
				onclick={() => toggleWing('atelier')}
			>
				<EyeOff size={18} strokeWidth={1.8} aria-hidden="true" />
			</button>
		</div>
	{/if}
	<div class="wp-body">
		<section class="twin-card" aria-labelledby="twin-entities-h">
			<h3 id="twin-entities-h" class="twin-card-title" data-testid="twin-entity-count">
				{ui.entitiesTitle} · {visibleEntityCount}
			</h3>
			<p class="twin-note">{ui.entitiesNote}</p>
			<div class="entity-buttons wp-desktop-only" role="group" aria-label={ui.entitiesGroupAria}>
				{#each entityGroups as group (group.canonicalId)}
					<button
						type="button"
						class="twin-entity-btn twin-entity-card"
						class:is-active={selectedStageId === group.canonicalId}
						aria-pressed={selectedStageId === group.canonicalId}
						data-testid="twin-entity-{group.canonicalId}"
						data-target-id={group.canonicalId}
						data-kind="entity"
						aria-label={`${group.label} (${group.count} ${ui.entityMarker}) — ${ui.openEvidence}`}
						onclick={() => {
							selectedStageId = group.canonicalId;
							openEntityById(group.canonicalId);
						}}
					>
						<span class="wp-thumb-box">
							{#if group.spritePos}
								<span
									class="twin-sprite twin-sprite--32"
									style={`background-position: ${group.spritePos};`}
									aria-hidden="true"
								></span>
							{/if}
						</span>
						<span class="wp-text">
							<span class="wp-name">{group.label}</span>
							<span class="wp-sub">{group.sub}</span>
						</span>
						<span class="wp-count nv-mono entity-count">×{group.count}</span>
						<span class="wp-chev" aria-hidden="true">›</span>
					</button>
				{/each}
			</div>
		</section>
		<section class="twin-card" aria-labelledby="twin-optics-h">
			<h3 id="twin-optics-h" class="twin-card-title">{ui.opticsTitle}</h3>
			<p class="twin-mono" data-testid="twin-optics-summary">{waterMeshSummary}</p>
			<p class="twin-note">
				{ui.opticsNote}
				{hasBathymetry ? ui.opticsBathyTail : ui.opticsNoBathyTail}
			</p>
			<div class="evidence-actions">
				{#each layerRows as zone (zone)}
					{@const spec = TWIN_ZONE_SPEC[zone]}
					<button
						type="button"
						class="twin-link-btn twin-layer-btn"
						class:is-active={selectedStageId === zone}
						data-testid={zone === 'water_surface' ? 'twin-open-water' : zone === 'terrain_contour' ? 'twin-open-terrain' : zone === 'geological_cutaway' ? 'twin-open-geology' : 'twin-open-bathymetry'}
						data-target-id={zone}
						data-kind="layer"
						id={spec.layer_button_id}
						onclick={() => openZoneById(zone)}
					>
						<span class="wp-layer-icon" aria-hidden="true">
							{#if zone === 'water_surface'}
								<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12c2-2 4-2 6 0s4 2 6 0 4-2 6 0" /><path d="M2 17c2-2 4-2 6 0s4 2 6 0 4-2 6 0" /></svg>
							{:else if zone === 'terrain_contour'}
								<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m3 18 6-9 4 5 3-4 5 8Z" /></svg>
							{:else if zone === 'geological_cutaway'}
								<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 3 21 8 12 13 3 8 12 3" /><polyline points="3 13 12 18 21 13" /><polyline points="3 17 12 22 21 17" /></svg>
							{:else}
								<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="3" x2="12" y2="21" /><polyline points="8 7 12 3 16 7" /><polyline points="8 17 12 21 16 17" /></svg>
							{/if}
						</span>
						<span class="wp-text">
							<span class="wp-name">{ui.layerLabels[zone]}</span>
							<span class="wp-sub">{ui.layerSubs[zone]} · {bundle ? twinZoneSourceCount(bundle, zone) : 0} {ui.sourcesWord}</span>
						</span>
						<span class="wp-chev" aria-hidden="true">›</span>
					</button>
				{/each}
			</div>
		</section>
		<section class="twin-card" aria-labelledby="twin-legend-h">
			<h3 id="twin-legend-h" class="twin-card-title">{ui.scaleTitle}</h3>
			{#if bundle && grids && layout && activePreset && activeOptics}
				<div class="scale-bars" data-testid="twin-metric-scales">
					<p class="scale-line nv-mono">
						<b>{ui.scaleHorizontal}:</b> {(layout.widthM / 1000).toFixed(1)} × {(layout.heightM / 1000).toFixed(1)} km ·
						{ui.heightScale} ×{layout.verticalExaggeration.toFixed(1)}
					</p>
					<p class="scale-line nv-mono">
						<b>{ui.scaleHeight}:</b> {Math.round(bundle.terrain.elevation_min_m)}–{Math.round(bundle.terrain.elevation_max_m)} m
						({ui.aboveWater} +{Math.round(grids.reliefAboveWaterM)} m; {ui.intervalWord} {bundle.contour_interval_m} m)
					</p>
					<div class="scale-bar" style:background={elevationScaleGradient} aria-hidden="true"></div>
					{#if hasBathymetry}
						<p class="scale-line nv-mono">
							<b>{ui.scaleDepth}:</b> 0–{Math.round(bundle.bathymetry.max_depth_m ?? 0)} m
							({bundle.bathymetry.status === 'marine_bathymetry_matched'
								? ui.depthMarine
								: bundle.bathymetry.status === 'modeled_fallback' ||
									  bundle.bathymetry.is_modeled ||
									  bundle.bathymetry.status === 'globathy_matched'
									? ui.depthModeled
									: ui.depthData})
						</p>
						<div class="scale-bar" style:background={depthScaleGradient} aria-hidden="true"></div>
					{:else}
						<p class="scale-line nv-mono" data-testid="twin-no-bathymetry-scale">
							<b>{ui.scaleDepth}:</b> {ui.noDepth}
						</p>
					{/if}
				</div>
				<ul class="legend-list">
					{#each staticLegend as item (item.label)}
						<li><span class="legend-swatch" style:background={item.color}></span>{item.label}</li>
					{/each}
					<li><span class="legend-swatch" style:background={activeOptics.preset.surface.hex}></span>{ui.legendSurface}</li>
					<li>
						<span class="legend-swatch" style:background={activePreset.cutaway_plinth.face_left?.hex ?? '#0b1a22'}></span
						>{ui.legendCutaway}{archetypeLabel ? ` · ${archetypeLabel}` : ''}{representationLabel ? ` (${representationLabel})` : ''}
					</li>
				</ul>
				<p class="twin-note" data-testid="twin-scale-relief-note">{ui.reliefNote}</p>
			{/if}
		</section>
		<a class="lg-pill-primary wp-cta" href="/sular/{bodyId}">
			<span>{ui.openDossier}</span>
		</a>
		<div class="twin-details-wrap">
			<TechnicalDetails testid="twin-technical-details" summary={ui.technical}>
				{@render technicalDetailsBody()}
			</TechnicalDetails>
		</div>
	</div>
{/snippet}

<main
	class="twin-page nv-root lg-page"
	data-testid="twin-page"
	data-lake-id={bodyId}
	data-load-state={loading ? 'loading' : notFound ? 'not-found' : errorMessage ? 'error' : 'ready'}
	data-bundle-source={source ?? ''}
	data-archetype={bundle?.archetype ?? ''}
	data-representation-mode={bundle?.representation_mode ?? ''}
	data-bathymetry-status={bundle?.bathymetry.status ?? ''}
	data-shoreline-source={bundle?.shoreline.source ?? ''}
	data-workspace-view={workspaceView}
	data-briefing-hud={workspaceLayout.briefingHudVisible ? 'on' : 'off'}
	data-entity-markers={hotspotsVisible ? 'on' : 'off'}
	data-season={season}
	data-season-entity-count={visibleEntityCount}
	data-layout-error={workspaceLayoutError ? 'true' : 'false'}
	style={`--twin-stage-top: ${isMobileViewport ? '176px' : '148px'}; --twin-stage-bottom: ${isMobileViewport ? '92px' : '84px'}; --twin-stage-left: ${stageInsetLeft}px; --twin-stage-right: ${stageInsetRight}px;`}
>
	<div class="twin-3d-shell" id="view-twin" hidden={workspaceView !== 'twin'}>
		{#if bundle && grids && workshop && palettes}
			<p
				class="twin-season-honesty-badge"
				data-testid="twin-season-honesty-badge"
				data-season={season}
				role="note"
			>{seasonHonesty}</p>
		{/if}
		<div class="twin-stage-host">
			{#if !hasStageData && loading}
				<p class="twin-state" role="status" data-testid="twin-loading">{ui.dataLoading}</p>
			{:else if !hasStageData && notFound}
				<section class="twin-state-card lg-surface" role="status" data-testid="twin-not-found">
					<h2>Bu su kütlesi için dijital ikiz paketi kayıtta yok (404).</h2>
					<p>
						Su kütlesi <span class="nv-mono">{bodyId}</span> için yayınlanmış bir dijital ikiz paketi
						bulunamadı. Panoramaya dönebilirsiniz.
					</p>
					<a class="lg-pill-glass" href="/sular/{bodyId}">Panoramaya dön</a>
				</section>
			{:else if !hasStageData && errorMessage}
				<section class="twin-state-card lg-surface" role="alert" data-testid="twin-error-card">
					<h2>Dijital ikiz yüklenemedi.</h2>
					<p class="nv-mono">{errorMessage || 'Paket doğrulanamadı.'}</p>
					<button type="button" class="lg-pill-primary" onclick={() => void loadAll()}>Tekrar dene</button>
					<a class="lg-pill-glass" href="/sular/{bodyId}">Panoramaya dön</a>
				</section>
			{:else if bundle && grids && workshop && palettes}
				{#if loading}
					<p class="twin-switch-status lg-pill-glass" role="status" data-testid="twin-loading">{ui.dataLoading}</p>
				{/if}
				<TwinDioramaStage
					{bundle}
					{grids}
					{workshop}
					{palettes}
					{assembly}
					archetypeLabel={archetypeLabel}
					representationLabel={representationLabel}
					onEvidence={openDrawer}
					pausedByView={workspaceView !== 'twin'}
					bind:waterDeltaM
					bind:cutawayOn
					bind:cutawayDepthM
					bind:presetName
					bind:motionPaused
					bind:selectedId={selectedStageId}
					hotspotsVisible={false}
					onBriefingAnchors={handleBriefingAnchors}
					onRegisterControls={(api) => (stageControls = api)}
				/>
			{/if}
		</div>
	</div>

	{#if workspaceView === 'twin'}
		{#if bundle && grids && workshop && palettes}
			{#if workspaceLayout.briefingHudVisible || hotspotsVisible}
				<svg class="twin-hud-svg" aria-hidden="true">
					{#each hudLayout.callouts as callout (callout.id)}
						{@const leaderColor = callout.kind === 'obs' ? 'var(--lg-chart-line)' : 'var(--lg-chart-conflict)'}
						<polyline
							points={formatLeaderPoints(callout)}
							fill="none"
							stroke={leaderColor}
							stroke-width="1.2"
							stroke-dasharray={leaderDashArray(callout.kind)}
						/>
						<circle
							class="twin-leader-halo"
							cx={callout.anchorX}
							cy={callout.anchorY}
							r="12"
							fill={leaderColor}
							fill-opacity="0.18"
						/>
						<circle
							class="twin-leader-circle"
							cx={callout.anchorX}
							cy={callout.anchorY}
							r={callout.kind === 'obs' ? '6.5' : '7'}
							fill="none"
							stroke={leaderColor}
							stroke-width="1.2"
							stroke-dasharray={leaderDashArray(callout.kind)}
						/>
						<circle cx={callout.anchorX} cy={callout.anchorY} r="2.4" fill={leaderColor} />
					{/each}
				</svg>
				<div class="twin-hud-callouts">
					{#each hudCallouts as callout (callout.id)}
						<button
							type="button"
							class="twin-callout twin-callout--{callout.id.startsWith('entity:') ? 'entity' : 'briefing'} twin-callout--{callout.kind}"
							class:is-selected={selectedStageId === callout.id || (callout.id.startsWith('entity:') && selectedStageId === callout.id.slice('entity:'.length))}
							data-kind={callout.kind}
							data-callout-id={callout.id}
							data-testid={`twin-callout-${callout.id}`}
							style:left={`${callout.x}px`}
							style:top={`${callout.y}px`}
							style:width={`${callout.width}px`}
							onclick={() => selectCallout(callout.id)}
						>
							{#if callout.spritePos}
								<div class="co-row">
									<span
										class="twin-sprite"
										style={`width:22px;height:22px;background-position:${callout.spritePos};`}
										aria-hidden="true"
									></span>
									<div>
										<div class="co-name">{callout.name}</div>
										<div class="co-meta">{callout.meta}</div>
									</div>
								</div>
							{:else}
								<span class="co-kicker">{callout.kicker}</span>
								<span class="co-val">{callout.value}</span>
								<span class="co-meta">{callout.meta}</span>
							{/if}
						</button>
					{/each}
				</div>
			{/if}

			{#if !isMobileViewport}
				{#if !workspaceLayout.briefingCollapsed}
				<aside
					bind:this={briefingWingEl}
					class="twin-panel twin-wing {briefingOnLeft ? 'twin-wing--left' : 'twin-wing--right'} twin-hud lg-hud-bar lg-surface"
					class:is-dragging={draggedPanel === 'briefing'}
					aria-label={ui.briefingAria}
					data-wing="briefing"
					data-testid="twin-wing-briefing"
					style={panelOffsetStyle('briefing')}
					onpointerdown={(event) => startPanelDrag('briefing', event)}
				>
					{@render briefingBody(true)}
				</aside>
			{:else}
				<button
					type="button"
					class="twin-edge-pill lg-surface {briefingOnLeft ? 'twin-edge-pill--left' : 'twin-edge-pill--right'}"
					data-testid="twin-edge-briefing"
					aria-label={`${ui.showPanelAria}: ${ui.briefingTitle}`}
					onclick={() => toggleWing('briefing')}
				>
					<span class="twin-edge-arrow" aria-hidden="true">{briefingOnLeft ? '›' : '‹'}</span>
					<span>{ui.briefingTitle}</span>
				</button>
			{/if}

			{#if !workspaceLayout.atelierCollapsed}
				<aside
					bind:this={atelierWingEl}
					class="twin-panel twin-wing {sides.right === 'atelier' ? 'twin-wing--right' : 'twin-wing--left'} twin-side lg-workshop-panel lg-surface"
					class:is-dragging={draggedPanel === 'atelier'}
					aria-label={ui.atelierAria}
					data-wing="atelier"
					data-testid="twin-wing-atelier"
					style={panelOffsetStyle('atelier')}
					onpointerdown={(event) => startPanelDrag('atelier', event)}
				>
					{@render atelierBody(true)}
				</aside>
			{:else}
				<button
					type="button"
					class="twin-edge-pill lg-surface {sides.right === 'atelier' ? 'twin-edge-pill--right' : 'twin-edge-pill--left'}"
					data-testid="twin-edge-atelier"
					aria-label={`${ui.showPanelAria}: ${ui.atelierTitle}`}
					onclick={() => toggleWing('atelier')}
				>
					<span class="twin-edge-arrow" aria-hidden="true">{sides.right === 'atelier' ? '‹' : '›'}</span>
					<span>{ui.atelierTitle}</span>
				</button>
			{/if}


			{:else}
				<div class="mobile-bottom-bar lg-surface" id="mobile-bar" bind:this={mobileBarEl}>
					<button type="button" class="mb-btn" class:is-active={activeSheet === 'briefing'} onclick={() => openSheet('briefing')}>{ui.mobileBtns.briefing}</button>
					<button type="button" class="mb-btn twin-icon-btn" class:is-active={activeSheet === 'season'} aria-label={seasonLabelFor(season)} title={seasonLabelFor(season)} onclick={() => openSheet('season')}>
						<CurrentSeasonIcon size={18} strokeWidth={1.75} aria-hidden="true" />
					</button>
					<button type="button" class="mb-btn" class:is-active={activeSheet === 'atelier'} onclick={() => openSheet('atelier')}>{ui.mobileBtns.atelier}</button>
				</div>
				{#if activeSheet !== 'none'}
					<div class="mobile-sheet lg-surface" role="dialog" aria-modal="false" aria-label={ui.mobileSheetAria} data-testid="mobile-sheet">
						<div class="ms-handle" aria-hidden="true"></div>
						<div class="ms-head">
							<strong>{activeSheet === 'briefing' ? ui.briefingTitle : activeSheet === 'atelier' ? ui.atelierTitle : ui.secSeason}</strong>
							<button type="button" class="ms-close lg-pill-glass" aria-label={ui.close} onclick={() => (activeSheet = 'none')}>×</button>
						</div>
						{#if activeSheet === 'briefing'}
							<div class="ms-body">{@render briefingBody(false)}</div>
						{:else if activeSheet === 'atelier'}
							<div class="ms-body">{@render atelierBody(false)}</div>
						{:else}
							<div class="ms-season-grid">
								{#each TWIN_SEASONS as option (option)}
									{@const OptionSeasonIcon = SEASON_ICONS[option]}
									<button
										type="button"
										class="mb-btn ms-season-btn"
										class:is-active={season === option}
										aria-label={seasonLabelFor(option)}
										title={seasonLabelFor(option)}
										onclick={() => {
											setSeason(option);
											activeSheet = 'none';
										}}
									><OptionSeasonIcon size={18} strokeWidth={1.75} aria-hidden="true" /></button>
								{/each}
							</div>
							<p class="season-desc">{ui.seasonDescs[season]}</p>
							<span class="twin-badge lg-badge lg-badge--sim" data-testid="twin-season-honesty-badge-mobile">{seasonHonesty}</span>
						{/if}
						{#if activeSheet === 'briefing' || activeSheet === 'atelier'}
							<button
								type="button"
								class="mb-btn mobile-hud-toggle"
								aria-pressed={workspaceLayout.briefingHudVisible}
								onclick={toggleBriefingHud}
							>{ui.hudBtn}</button>
						{/if}
					</div>
				{/if}
			{/if}
		{/if}
	{:else}
		<section class="twin-data-shell" id="view-data" data-view={workspaceView}>
			<div class="data-header-strip lg-surface lg-glass-card" data-header-strip>
				<div class="data-head-left">
					<h1 class="data-title lg-display">{ui.modes[workspaceView]} — {lakeName}</h1>
					<span class="data-paused-pill lg-badge lg-badge--sim" data-testid="twin-paused-badge">{ui.webglPaused}</span>
				</div>
				<button
					type="button"
					class="twin-util-btn data-back-btn lg-pill-primary"
					data-testid="twin-back-to-3d"
					onclick={() => setWorkspaceView('twin')}
				>{ui.backTo3d}</button>
			</div>

			{#if !bundle || !grids || !workshop || !palettes}
				<p class="twin-note" role="status">{ui.dataLoading}</p>
			{:else if workspaceView === 'life'}
				{#if assembly}
					<div class="data-grid-3" data-testid="twin-guild-summary">
						<h2 id="twin-guilds-h" class="sr-only">{ui.modes.life}</h2>
						{#each assembly.guilds as guild, index (guild.guild)}
							{@const total = guild.evidenced_count + guild.ambient_count}
							{@const pct = total > 0 ? Math.round((guild.evidenced_count / total) * 100) : 0}
							<article
								class="twin-data-card lg-surface lg-glass-card"
								data-testid={`twin-guild-${guild.guild}`}
								data-evidenced-ids={guild.evidenced_ids.join(' ')}
								data-ambient-pieces={guild.ambient_pieces.join(' ')}
							>
								<span class="dc-kicker">
									{String(index + 1).padStart(2, '0')} · {ui.guildShort[guild.guild] ?? guild.guild}
								</span>
								<h2 class="dc-title">{ui.guildTitles[guild.guild] ?? guild.guild}</h2>
								<span class="dc-stat">
									{ui.evidenced}: {guild.evidenced_count} · {ui.ambient}: {guild.ambient_count}
								</span>
								<div class="dc-bar"><div class="dc-fill" style:width={`${pct}%`}></div></div>
								<p class="dc-desc">
									{guild.guild === 'fauna_underwater'
										? ui.missingFauna
										: (ui.guildDescriptions[guild.guild] ?? ui.life.note)}
								</p>
							</article>
						{/each}
					</div>
					<p class="twin-note" data-testid="twin-ambient-honesty">{TWIN_AMBIENT_HONESTY_NOTE}</p>
				{:else}
					<p class="twin-note" role="status">{ui.dataLoading}</p>
				{/if}
			{:else if workspaceView === 'timeline'}
				<section class="twin-data-card lg-surface lg-glass-card" aria-labelledby="twin-temporal-h" data-testid="twin-temporal-section">
					<span class="dc-kicker">{ui.timeline.kicker}</span>
					<h2 id="twin-temporal-h" class="dc-title">{ui.modes.timeline} — {lakeName}</h2>
					<p class="dc-desc">{ui.reliefNote}</p>
					{#if assembly}
					{#if temporalLoading}
						<p class="twin-note" role="status" data-testid="twin-temporal-loading">{ui.timeline.loading}</p>
					{:else if temporalError}
						<p class="twin-note twin-note--warn" role="alert" data-testid="twin-temporal-error">
							{ui.timeline.error}: {temporalError}. {ui.timeline.errorTail}
						</p>
					{:else if !temporal || timeline.observed_years.length === 0}
						<p class="twin-note" role="status" data-testid="twin-temporal-empty">{ui.life.empty}</p>
						<p class="twin-note" data-testid="twin-temporal-notes">{temporal?.notes ?? ui.life.empty}</p>
					{:else}
						<p class="nv-mono twin-temporal-meta" data-testid="twin-temporal-summary">
							{ui.timeline.summary}: {timeline.observed_years.length} {ui.timeline.yearLabel} · {timeline.year_min}–{timeline.year_max} ·
							{timeline.gap_count} {ui.timeline.gap} · {temporal.total_dated_observations} {ui.timeline.rows}
							· {ui.timeline.source}: {temporalSource === 'api' ? ui.timeline.localService : ui.timeline.localRecord}
						</p>
						<div class="twin-temporal-controls">
							<label class="twin-temporal-label" for="twin-temporal-slider">
								{ui.timeline.year}: <strong data-testid="twin-temporal-year">{selectedYear ?? '—'}</strong>
							</label>
							<input
								id="twin-temporal-slider"
								class="twin-slider"
								type="range"
								min={timeline.year_min ?? 1900}
								max={timeline.year_max ?? 2026}
								step="1"
								value={selectedYear ?? timeline.year_min ?? 1900}
								oninput={(event) => setSelectedYear(Number((event.currentTarget as HTMLInputElement).value))}
								data-testid="twin-temporal-slider"
								aria-label={ui.timeline.year}
							/>
							<div class="button-row">
								<button type="button" class="twin-btn lg-pill-glass" onclick={() => stepObservedYear(-1)} data-testid="twin-temporal-prev">
									<ChevronLeft size={14} strokeWidth={1.75} aria-hidden="true" /> {ui.timeline.prev}
								</button>
								<button type="button" class="twin-btn lg-pill-glass" onclick={() => stepObservedYear(1)} data-testid="twin-temporal-next">
									{ui.timeline.next} <ChevronRight size={14} strokeWidth={1.75} aria-hidden="true" />
								</button>
							</div>
						</div>
						{#if assembly.temporal.gap_count > 0}
							<p class="nv-mono twin-temporal-gaps" data-testid="twin-temporal-gaps">
								{ui.timeline.gaps} ({assembly.temporal.gap_count}): {assembly.temporal.gaps.slice(0, 24).join(', ')}{assembly.temporal.gaps.length > 24 ? '…' : ''}
							</p>
						{/if}
						<p class="twin-temporal-message" role="status" data-testid="twin-temporal-message">
							{assembly.temporal.message}
						</p>
						{#if assembly.temporal.observed && assembly.temporal.groups.length > 0}
							<ul class="twin-temporal-groups" data-testid="twin-temporal-groups">
								{#each assembly.temporal.groups as group (group.property_key + '|' + group.unit_si)}
									<li data-testid={`twin-temporal-group-${group.property_key}`}>
										<p class="twin-temporal-group-head">
											<strong>{group.label_tr}</strong>
											<span class="nv-mono">{group.unit_si || '—'}</span>
											{#if group.conflict_count > 0}
												<span class="twin-conflict-badge" data-testid={`twin-temporal-conflict-${group.property_key}`}>{ui.timeline.conflict}</span>
											{/if}
											{#if group.returned_points < group.total_points}
												<span class="twin-conflict-badge" data-testid={`twin-temporal-group-limited-${group.property_key}`}>
													{ui.timeline.limited} {group.returned_points}/{group.total_points} {ui.timeline.limitedTail}
												</span>
											{/if}
										</p>
										<ul class="twin-temporal-points">
											{#each group.points as point (point.measurement_id)}
												{@const pointHref = temporalPointHref(point)}
												<li data-testid={`twin-temporal-point-${point.measurement_id}`}>
													{#if pointHref}
														<a
															href={pointHref}
															class="twin-temporal-point"
															data-testid={`twin-temporal-link-${point.measurement_id}`}
															target={isExternalEvidenceHref(pointHref) ? '_blank' : undefined}
															rel={isExternalEvidenceHref(pointHref) ? 'noopener noreferrer' : undefined}
														>
															<span class="nv-mono">{point.value_si} {group.unit_si}</span>
															<span class="nv-mono">{point.year} · {ui.article} {point.paper_id} · {ui.page} {point.page_no}</span>
														</a>
													{:else}
														<span class="twin-temporal-point" data-testid={`twin-temporal-unlinked-${point.measurement_id}`}>
															<span class="nv-mono">{point.value_si} {group.unit_si}</span>
															<span class="nv-mono">{point.year} · {ui.article} {point.paper_id} · {ui.page} {point.page_no}</span>
														</span>
													{/if}
												</li>
											{/each}
										</ul>
										<button
											type="button"
											class="twin-detail-toggle lg-pill-glass"
											aria-expanded={openTemporalGroup === temporalGroupKey(group.property_key, group.unit_si)}
											data-testid={`twin-temporal-details-toggle-${group.property_key}`}
											onclick={() => toggleTemporalGroup(group.property_key, group.unit_si)}
										>
											{ui.timeline.details}
										</button>
										{#if openTemporalGroup === temporalGroupKey(group.property_key, group.unit_si)}
											<ul class="twin-temporal-quotes" data-testid={`twin-temporal-quotes-${group.property_key}`}>
												{#each group.points as point (point.measurement_id)}
													<li data-testid={`twin-temporal-quote-${point.measurement_id}`}>
														<p class="twin-temporal-quote"><strong>{ui.timeline.quote}:</strong> “{point.quote_span}”</p>
														<p class="twin-temporal-quote"><strong>{ui.timeline.method}:</strong> {extractionMethodLabel(point.extraction_method)}</p>
													</li>
												{/each}
											</ul>
										{/if}
									</li>
								{/each}
							</ul>
						{/if}
						<p class="twin-note" data-testid="twin-temporal-notes">{temporal.notes}</p>
					{/if}
					{:else}
						<p class="twin-note" role="status">{ui.dataLoading}</p>
					{/if}
				</section>
			{:else if workspaceView === 'sources'}
				<section class="twin-provenance" aria-labelledby="twin-provenance-h" data-testid="twin-provenance">
					<header class="twin-section-head">
						<div>
							<p class="nv-caps">{ui.sources.kicker}</p>
							<h2 id="twin-provenance-h" class="twin-section-title">{ui.sources.title}</h2>
						</div>
						{#if conflict}
							<button
								type="button"
								class="twin-contradiction lg-badge lg-badge--con"
								onclick={() => bundle && openDrawer(buildContradictionRequest(bundle))}
								data-testid="twin-contradiction-badge"
								aria-label={`${ui.sources.contradiction}: ${conflict.total} · ${conflict.compatible} · ${conflict.conflict}`}
							>
								<ContradictionIcon size={14} strokeWidth={1.9} aria-hidden="true" />
								{conflict.total} · {conflict.compatible} · {conflict.conflict}
							</button>
						{/if}
					</header>
					<p class="dc-desc">{ui.reliefNote}</p>
					<ul class="provenance-badges" aria-label={ui.sources.categories}>
						{#each provenanceCounts as badge (badge.kind)}
							{@const BadgeIcon = EVIDENCE_BADGE_ICONS[badge.kind] ?? DESIGN_ICONS.evidence_drawer.simulated_context}
							<li class="provenance-badge provenance-badge--{badge.kind}" data-testid={`twin-provenance-${badge.kind}`}>
								<p class="provenance-kind nv-mono">
									<BadgeIcon size={13} strokeWidth={1.75} aria-hidden="true" />
									<span>{provenanceKindLabelI18n(badge.kind, $locale)}</span>
								</p>
								<p class="provenance-label">{badge.count} {ui.sources.records}</p>
								<p class="provenance-meta nv-mono">{badge.count > 0 ? ui.sources.separate : ui.sources.noRecord}</p>
							</li>
						{/each}
					</ul>
					<div class="provenance-detail-grid">
						<article class="twin-data-card lg-surface lg-glass-card">
							<h3 class="twin-card-title">{ui.sources.policyTitle}</h3>
							<p class="twin-note" data-testid="twin-contradiction-policy">{ui.sources.policy}</p>
							<p class="twin-note">
								{bundle.contradictions.length} {ui.timeline.conflict}
							</p>
							<p class="twin-note nv-mono" data-testid="twin-contour-note">
								Yükselti aralığı {fmtNumber(bundle.contour_interval_m)} m · palet {paletteLabel(defaultPresetName(palettes))}.
							</p>
						</article>
						<TechnicalDetails testid="twin-technical-details" summary={ui.technical}>
							{@render technicalDetailsBody()}
						</TechnicalDetails>
					</div>
				</section>
			{/if}
		</section>
	{/if}

	<footer class="twin-season-dock twin-bottom-dock lg-surface lg-season-dock" bind:this={seasonDockEl} role="group" aria-label={workspaceView === 'twin' ? ui.seasonAria : ui.viewsAria} data-testid="twin-bottom-dock">
		<header class="twin-mode-bar" bind:this={modeBarEl} data-testid="twin-mode-bar">
			<div class="twin-mode-seg" role="tablist" aria-label={ui.viewsAria}>
				{#each ['twin', 'life', 'timeline', 'sources'] as const as viewId}
					{@const ModeIcon = MODE_ICONS[viewId]}
					<button
						type="button"
						role="tab"
						class={`twin-mode-tab twin-icon-btn ${workspaceView === viewId ? 'lg-pill-primary' : 'lg-pill-glass'}`}
						aria-selected={workspaceView === viewId}
						aria-label={ui.modes[viewId]}
						title={ui.modes[viewId]}
						data-view={viewId}
						data-testid={`twin-mode-tab-${viewId}`}
						onclick={() => setWorkspaceView(viewId)}
					>
						<ModeIcon size={19} strokeWidth={1.85} aria-hidden="true" />
					</button>
				{/each}
			</div>
			<span class="sd-sep" aria-hidden="true"></span>
			<div class="twin-util-group">
				<button
					type="button"
					class="twin-util-btn twin-icon-btn lg-pill-glass"
					id="btn-hud"
					aria-pressed={workspaceLayout.briefingHudVisible}
					aria-label={ui.hudBtn}
					title={ui.hudBtn}
					data-testid="twin-hud-toggle"
					onclick={toggleBriefingHud}
				>
					<Scan size={18} strokeWidth={1.85} aria-hidden="true" />
				</button>
				<button
					type="button"
					class="twin-util-btn twin-icon-btn lg-pill-glass"
					aria-pressed={workspaceLayout.swapped}
					aria-label={ui.swapBtn}
					title={ui.swapBtn}
					data-testid="twin-swap-btn"
					onclick={toggleSwapPanels}
				>
					<ArrowLeftRight size={18} strokeWidth={1.85} aria-hidden="true" />
				</button>
				<button
					type="button"
					class="twin-util-btn twin-icon-btn lg-pill-glass"
					aria-label={ui.resetBtn}
					title={ui.resetBtn}
					data-testid="twin-reset-layout"
					onclick={resetWorkspaceLayout}
				>
					<RefreshCw size={18} strokeWidth={1.85} aria-hidden="true" />
				</button>
			</div>
	
		</header>
		{#if workspaceView === 'twin' && bundle && grids && workshop && palettes}
			<span class="sd-sep" aria-hidden="true"></span>
			<div class="twin-controls-dock" data-testid="twin-controls-dock">
				{@render cameraControls()}
			</div>
			<span class="sd-sep" aria-hidden="true"></span>
			<div class="twin-season-switcher" role="group" aria-label={ui.seasonAria} data-testid="twin-season-switcher">
				{#each TWIN_SEASONS as option (option)}
					{@const SeasonIcon = SEASON_ICONS[option]}
					<button
						type="button"
						class="sd-btn twin-icon-btn lg-pill-glass"
						aria-pressed={season === option}
						aria-label={seasonLabelFor(option)}
						title={seasonLabelFor(option)}
						data-testid={`twin-season-${option}`}
						onclick={() => setSeason(option)}
					>
						<SeasonIcon size={17} strokeWidth={1.75} aria-hidden="true" />
					</button>
				{/each}
			</div>
			<span class="sd-sep" aria-hidden="true"></span>
			<div class="slice-readout" aria-hidden="true">
				<span>Kesit %50</span>
				<span class="slice-track"><span class="slice-fill"></span><span class="slice-thumb"></span></span>
				<span>0–{Math.round((bundle.bathymetry.max_depth_m ?? 0) / 2)} m</span>
			</div>
			<span class="sd-sep" aria-hidden="true"></span>
			<button
				type="button"
				class="sd-evidence-btn lg-pill-primary"
				onclick={() =>
					openDrawer({
						kind: 'rows',
						title: `${lakeName} · ${ui.chainBtn}`,
						rows: inlineEvidenceRows,
						note: ui.sources.policy
					})}
			>
				{ui.chainBtn}
			</button>
			<span class="sr-only" data-testid="twin-season-state">
				{seasonLabelFor(season)} · {seasonProfile.cue_tr} · {seasonProfile.particles.count} parçacık · {seasonProfile.birds.flock_count * seasonProfile.birds.birds_per_flock} kuş
			</span>
			<span class="sr-only" data-testid="twin-season-honesty">{TWIN_SEASON_HONESTY_NOTE}</span>
		{/if}
	</footer>

	<EvidenceDrawer request={drawerRequest} onClose={() => (drawerRequest = null)} />
</main>

<style>
	.sr-only {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip: rect(0 0 0 0);
		white-space: nowrap;
	}
</style>
