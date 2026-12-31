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
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import {
		ArrowLeft,
		Boxes,
		CalendarClock,
		ChevronLeft,
		ChevronRight,
		Layers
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
		TWIN_SEASON_LABELS_TR,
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
		type TwinProvenanceBadge
	} from '$lib/twinEvidence';
	import TechnicalDetails from '$lib/TechnicalDetails.svelte';
	import {
		bathymetrySummaryLabel,
		extractionMethodLabel,
		layerLabel,
		paletteLabel,
		provenanceKindLabel,
		shorelineLabel as shorelineText
	} from '$lib/copy';
	import {
		catalogNeighbors,
		decodeTwinGrids,
		findCatalogLake,
		loadTwinBundle,
		loadTwinCatalog,
		loadTwinTemporal,
		loadWorkshopAssets,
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
	const EVIDENCE_BADGE_ICONS: Record<string, typeof DESIGN_ICONS.evidence_drawer.observed> = {
		observation: DESIGN_ICONS.evidence_drawer.observed,
		geospatial_measured: DESIGN_ICONS.evidence_drawer.depth_ruler,
		geospatial_modeled: DESIGN_ICONS.evidence_drawer.simulated_context,
		simulated: DESIGN_ICONS.evidence_drawer.simulated_context
	};
	const ContradictionIcon = DESIGN_ICONS.evidence_drawer.contradiction;

	let season = $state<TwinSeason>('spring');
	let temporal = $state<TwinTemporal | null>(null);
	let temporalSource = $state<'api' | 'static' | null>(null);
	let temporalLoading = $state(true);
	let temporalError = $state('');
	let selectedYear = $state<number | null>(null);
	let temporalSeq = 0;
	let openTemporalGroup = $state<string | null>(null);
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

	const lakeName = $derived(bundle?.name ?? `Su kütlesi ${bodyId}`);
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

	onMount(() => {
		const requestedSeason = parseTwinSeason(
			new URLSearchParams(window.location.search).get('mevsim')
		);
		if (requestedSeason) season = requestedSeason;
		started = true;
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
</script>

<svelte:head>
	<title>{lakeName} — Dijital İkiz Kesit Dioraması — HydroIndex</title>
	<meta
		name="description"
		content="{lakeName} ({archetypeLabel} · {representationLabel}) için gerçek yükseklik, kıyı ve derinlik verisinden türetilen teraslı kesit dioraması; kanıt zinciri ve kaynak lisanslarıyla."
	/>
</svelte:head>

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
>
	<div class="twin-viewport">
		<header class="twin-hud lg-hud-bar lg-surface" aria-label="Dijital ikiz başlığı">
			<div class="hud-top">
				<a class="lg-pill-glass hud-back" href="/sular/{bodyId}" data-testid="twin-back-link">
					<span class="lg-sheen" aria-hidden="true"></span>
					<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 19-7-7 7-7"/><path d="M19 12H5"/></svg>
					<span>Bilimsel dosya</span>
				</a>
				<span class="lg-badge lg-badge--obs hud-source">Gözlem</span>
			</div>
			<h1 class="hud-title lg-display" data-testid="twin-title">{lakeName}</h1>
			<p class="hud-meta lg-tabular">
				<span data-testid="twin-shoreline-label">{shorelineLabel}</span>
				{#if bundle}
					· {archetypeLabel}
				{/if}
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
			<nav class="twin-switcher" aria-label="Dijital ikiz kataloğu" data-testid="twin-switcher">
				{#if catalogError}
					<p class="twin-switcher-error" role="alert" data-testid="twin-switcher-error">
						Katalog yüklenemedi: {catalogError}
					</p>
				{:else if catalog}
					<div class="twin-switcher-row">
						<a class="hud-icon-link lg-pill-glass" href="/ikiz" data-testid="twin-catalog-back" aria-label="Tüm dijital ikizler">
							<Boxes size={15} strokeWidth={1.75} aria-hidden="true" />
							<span class="sr-only">Tüm dijital ikizler</span>
						</a>
						{#if neighbors.prev}
							<a
								class="hud-icon-link lg-pill-glass"
								href="/ikiz/{neighbors.prev.water_body_id}"
								rel="prev"
								data-testid="twin-prev-link"
								aria-label="Önceki dijital ikiz: {neighbors.prev.name}"
								><ChevronLeft size={16} strokeWidth={1.75} aria-hidden="true" /><span class="sr-only">{neighbors.prev.name}</span></a
							>
						{:else}
							<span class="hud-icon-link is-disabled lg-pill-glass" aria-disabled="true" data-testid="twin-prev-disabled"
								><ChevronLeft size={16} strokeWidth={1.75} aria-hidden="true" /><span class="sr-only">Önceki ikiz yok</span></span
							>
						{/if}
						<label class="sr-only" for="twin-lake-picker">Dijital ikiz seç</label>
						<select
							id="twin-lake-picker"
							class="twin-picker lg-pill-glass"
							aria-label="Dijital ikiz seç"
							value={neighbors.index >= 0 ? String(bodyId) : ''}
							onchange={pickLake}
							data-testid="twin-lake-picker"
						>
							{#if neighbors.index < 0}
								<option value="" disabled>Bir dijital ikiz seç…</option>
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
								aria-label="Sonraki dijital ikiz: {neighbors.next.name}"
								><ChevronRight size={16} strokeWidth={1.75} aria-hidden="true" /><span class="sr-only">{neighbors.next.name}</span></a
							>
						{:else}
							<span class="hud-icon-link is-disabled lg-pill-glass" aria-disabled="true" data-testid="twin-next-disabled"
								><ChevronRight size={16} strokeWidth={1.75} aria-hidden="true" /><span class="sr-only">Sonraki ikiz yok</span></span
							>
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
		</header>

		{#if !hasStageData && loading}
			<p class="twin-state" role="status" data-testid="twin-loading">Dijital ikiz paketi yükleniyor…</p>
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
			<div class="twin-stage-host">
				{#if loading}
					<p class="twin-switch-status lg-pill-glass" role="status" data-testid="twin-loading">Dijital ikiz yükleniyor…</p>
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
				/>
			</div>

			{#if assembly}
				<div class="twin-dock-wrap">
					<div class="lg-season-dock lg-surface" role="group" aria-label="Mevsim ve kesit kontrolü">
						<div
							class="twin-season-switcher"
							role="group"
							aria-label="Mevsim seçici"
							data-testid="twin-season-switcher"
						>
							{#each TWIN_SEASONS as option (option)}
								{@const SeasonIcon = SEASON_ICONS[option]}
								<button
									type="button"
									class="lg-pill-glass twin-season-btn"
									class:is-active={season === option}
									class:active={season === option}
									aria-pressed={season === option}
									data-testid="twin-season-{option}"
									onclick={() => setSeason(option)}
								>
									<span class="lg-sheen" aria-hidden="true"></span>
									<SeasonIcon size={13} strokeWidth={1.75} aria-hidden="true" />
									<span>{TWIN_SEASON_LABELS_TR[option]}</span>
								</button>
							{/each}
						</div>
						<span class="dock-sep" aria-hidden="true"></span>
						<div class="slice-readout" aria-hidden="true">
							<span>Kesit %50</span>
							<span class="slice-track"><span class="slice-fill"></span><span class="slice-thumb"></span></span>
							<span>0–{Math.round((bundle.bathymetry.max_depth_m ?? 0) / 2)} m</span>
						</div>
						<span class="dock-sep" aria-hidden="true"></span>
						<button
							type="button"
							class="lg-pill-glass twin-evidence-btn"
							onclick={() =>
								openDrawer({
									kind: 'rows',
									title: `${lakeName} · Kanıt Zinciri`,
									rows: inlineEvidenceRows,
									note: 'Değerler ortalanmaz veya birleştirilmez; her kaynak kendi alıntı, sayfa ve yöntemiyle ayrı satırdır.'
								})}
						>
							<span class="lg-sheen" aria-hidden="true"></span>
							<span>Kanıt Zinciri</span>
						</button>
						<span class="sr-only" data-testid="twin-season-state">
							{assembly.weather.season_label_tr} · gökyüzü tonu {assembly.weather.sky_hex} · pus{' '}
							{assembly.weather.haze_opacity.toFixed(2)} · buharlaşma{' '}
							{assembly.weather.evaporation.toFixed(2)} · kar/kar sınırı{' '}
							{assembly.weather.snow_rim_intensity.toFixed(2)}
						</span>
						<span class="sr-only" data-testid="twin-season-honesty">{TWIN_SEASON_HONESTY_NOTE}</span>
					</div>
				</div>
			{/if}
		{/if}
	</div>

	{#if !notFound && !errorMessage && bundle && grids && workshop && palettes}
		<div class="lg-container twin-below">
									{#if assembly}
			<section class="twin-life-panels" aria-label="Katmanlı yaşam ve zaman serisi">
							<section class="twin-card twin-guilds" aria-labelledby="twin-guilds-h" data-testid="twin-guild-summary">
								<h2 id="twin-guilds-h" class="twin-card-title twin-card-title--icon">
									<Layers size={14} strokeWidth={1.75} aria-hidden="true" />
									Katmanlı yaşam · 6 lonca
								</h2>
								<ul class="twin-guild-list">
									{#each assembly.guilds as guild (guild.guild)}
										<li
											data-testid="twin-guild-{guild.guild}"
											data-evidenced-ids={guild.evidenced_ids.join(' ')}
											data-ambient-pieces={guild.ambient_pieces.join(' ')}
										>
											<strong>{guild.label_tr}</strong>
											<span class="nv-mono">
												kanıtlı {guild.evidenced_count} · ortam {guild.ambient_count}
											</span>
											<span class="twin-guild-pieces">
												{guild.evidenced_count > 0
													? 'Kanıtlı kayıtlar ve ortam bağlamı'
													: 'Yalnız ortam bağlamı'}
											</span>
										</li>
									{/each}
								</ul>
								<p class="twin-note" data-testid="twin-ambient-honesty">{TWIN_AMBIENT_HONESTY_NOTE}</p>
							</section>
			
							<section class="twin-card twin-temporal" aria-labelledby="twin-temporal-h" data-testid="twin-temporal-section">
								<h2 id="twin-temporal-h" class="twin-card-title twin-card-title--icon">
									<CalendarClock size={14} strokeWidth={1.75} aria-hidden="true" />
									Yıllara Göre Değişim
								</h2>
								{#if temporalLoading}
									<p class="twin-note" role="status" data-testid="twin-temporal-loading">Gözlem yılları yükleniyor…</p>
								{:else if temporalError}
									<p class="twin-note twin-note--warn" role="alert" data-testid="twin-temporal-error">
										Zaman serisi yüklenemedi: {temporalError}. Eksik yıllar gösterilmez ve uydurulmaz.
									</p>
								{:else if !temporal || timeline.observed_years.length === 0}
									<p class="twin-note" role="status" data-testid="twin-temporal-empty">
										Bu su kütlesi için tarihli yayınlanabilir gözlem kaydı yok. Boş yıllar uydurulmaz; model veya
										simülasyon gözlem olarak gösterilmez.
									</p>
									<p class="twin-note" data-testid="twin-temporal-notes">
										{temporal?.notes ??
											'Bu su kütlesi için tarihli gözlem kaydı yok; eksik yıllar uydurulmaz ve model/simülasyon gözlem sayılmaz.'}
									</p>
								{:else}
									<p class="nv-mono twin-temporal-meta" data-testid="twin-temporal-summary">
										Gerçek gözlem yılları: {timeline.observed_years.length} yıl · {timeline.year_min}–{timeline.year_max} ·
										{timeline.gap_count} boşluk · {temporal.total_dated_observations} tarihli satır
										· kaynak: {temporalSource === 'api' ? 'yerel servis' : 'yerel kayıt'}
									</p>
									<div class="twin-temporal-controls">
										<label class="twin-temporal-label" for="twin-temporal-slider">
											Yıl: <strong data-testid="twin-temporal-year">{selectedYear ?? '—'}</strong>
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
											aria-label="Gözlem yılı"
										/>
										<div class="button-row">
											<button
												type="button"
												class="twin-btn lg-pill-glass"
												onclick={() => stepObservedYear(-1)}
												data-testid="twin-temporal-prev"
												><ChevronLeft size={14} strokeWidth={1.75} aria-hidden="true" /> Önceki gözlem
												yılı</button
											>
											<button
												type="button"
												class="twin-btn lg-pill-glass"
												onclick={() => stepObservedYear(1)}
												data-testid="twin-temporal-next"
												>Sonraki gözlem yılı <ChevronRight size={14} strokeWidth={1.75} aria-hidden="true"
												/></button
											>
										</div>
									</div>
									{#if assembly.temporal.gap_count > 0}
										<p class="nv-mono twin-temporal-gaps" data-testid="twin-temporal-gaps">
											Gözlem olmayan yıllar ({assembly.temporal.gap_count}): {assembly.temporal.gaps
												.slice(0, 24)
												.join(', ')}{assembly.temporal.gaps.length > 24 ? '…' : ''}
										</p>
									{/if}
									<p class="twin-temporal-message" role="status" data-testid="twin-temporal-message">
										{assembly.temporal.message}
									</p>
									{#if assembly.temporal.observed && assembly.temporal.groups.length > 0}
										<ul class="twin-temporal-groups" data-testid="twin-temporal-groups">
											{#each assembly.temporal.groups as group (group.property_key + '|' + group.unit_si)}
												<li data-testid="twin-temporal-group-{group.property_key}">
													<p class="twin-temporal-group-head">
														<strong>{group.label_tr}</strong>
														<span class="nv-mono">{group.unit_si || 'birimsiz'}</span>
														{#if group.conflict_count > 0}
															<span class="twin-conflict-badge" data-testid="twin-temporal-conflict-{group.property_key}">
																çelişkili — değerler ayrı
															</span>
														{/if}
														{#if group.returned_points < group.total_points}
															<span
																class="twin-conflict-badge"
																data-testid="twin-temporal-group-limited-{group.property_key}"
															>
																bu grupta {group.returned_points}/{group.total_points} satır gösteriliyor
															</span>
														{/if}
													</p>
													<ul class="twin-temporal-points">
														{#each group.points as point (point.measurement_id)}
															{@const pointHref = temporalPointHref(point)}
															<li data-testid="twin-temporal-point-{point.measurement_id}">
																{#if pointHref}
																	<a
																		href={pointHref}
																		class="twin-temporal-point"
																		data-testid="twin-temporal-link-{point.measurement_id}"
																		target={isExternalEvidenceHref(pointHref) ? '_blank' : undefined}
																		rel={isExternalEvidenceHref(pointHref) ? 'noopener noreferrer' : undefined}
																	>
																		<span class="nv-mono">{point.value_si} {group.unit_si}</span>
																		<span class="nv-mono">
																			{point.year} · Makale {point.paper_id} · Sayfa {point.page_no}
																		</span>
																	</a>
																{:else}
																	<span class="twin-temporal-point" data-testid="twin-temporal-unlinked-{point.measurement_id}">
																		<span class="nv-mono">{point.value_si} {group.unit_si}</span>
																		<span class="nv-mono">
																			{point.year} · Makale {point.paper_id} · Sayfa {point.page_no}
																		</span>
																	</span>
																{/if}
															</li>
														{/each}
													</ul>
													<button
														type="button"
														class="twin-detail-toggle"
														aria-expanded={openTemporalGroup ===
															temporalGroupKey(group.property_key, group.unit_si)}
														data-testid="twin-temporal-details-toggle-{group.property_key}"
														onclick={() => toggleTemporalGroup(group.property_key, group.unit_si)}
													>
														Alıntı ve çıkarım ayrıntıları
													</button>
													{#if openTemporalGroup === temporalGroupKey(group.property_key, group.unit_si)}
														<ul
															class="twin-temporal-quotes"
															data-testid="twin-temporal-quotes-{group.property_key}"
														>
															{#each group.points as point (point.measurement_id)}
																<li data-testid="twin-temporal-quote-{point.measurement_id}">
																	<p class="twin-temporal-quote">
																		<strong>Alıntı:</strong> “{point.quote_span}”
																	</p>
																	<p class="twin-temporal-quote">
																		<strong>Çıkarım yöntemi:</strong>{' '}
																		{extractionMethodLabel(point.extraction_method)}
																	</p>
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
							</section>
						</section>
					{/if}
			
					<section class="twin-provenance" aria-labelledby="twin-provenance-h" data-testid="twin-provenance">
						<header class="twin-section-head">
							<div>
								<p class="nv-caps">KANIT KATEGORİLERİ · AYRI TUTULUR</p>
								<h2 id="twin-provenance-h" class="twin-section-title">Kaynak türleri ve lisanslar</h2>
							</div>
							{#if conflict}
								<button
									type="button"
									class="twin-contradiction"
									onclick={() => bundle && openDrawer(buildContradictionRequest(bundle))}
									data-testid="twin-contradiction-badge"
									aria-label="Çelişkili derinlik kaynaklarını aç: {conflict.total} kaynak, {conflict.compatible} uyumlu, {conflict.conflict} çelişkili"
								>
									<ContradictionIcon size={14} strokeWidth={1.9} aria-hidden="true" />
									{conflict.total} kaynak · {conflict.compatible} uyumlu · {conflict.conflict} çelişkili
								</button>
							{/if}
						</header>
			
						<ul class="provenance-badges" aria-label="Dört kaynak kategorisi">
							{#each badges as badge (badge.kind)}
								{@const BadgeIcon = EVIDENCE_BADGE_ICONS[badge.kind] ?? DESIGN_ICONS.evidence_drawer.simulated_context}
								<li
									class="provenance-badge provenance-badge--{badge.kind}"
									data-testid="twin-provenance-{badge.kind}"
								>
									<p class="provenance-kind nv-mono">
										<BadgeIcon size={13} strokeWidth={1.75} aria-hidden="true" />
										<span>{badge.label}</span>
									</p>
									<p class="provenance-label">{badge.count} kayıt</p>
									<p class="provenance-meta nv-mono">
										{badge.count > 0 ? 'Ayrı kaynak kategorisi' : 'Bu pakette kayıt yok'}
									</p>
								</li>
							{/each}
						</ul>
			
						<div class="provenance-detail-grid">
							<article class="twin-card">
								<h3 class="twin-card-title">Örneklem ve çelişki politikası</h3>
								<p class="twin-note" data-testid="twin-contradiction-policy">
									Çelişen gözlemler ayrı satırlarda durur; asla ortalanmaz veya birleştirilmez.
								</p>
								<p class="twin-note">
									{bundle.contradictions.length} çelişki grubu pakette ayrı satırlarda taşınır; her gözlem
									satırı makale, sayfa, alıntı ve çıkarım yöntemiyle birlikte teknik detaylarda yer alır.
								</p>
								<p class="twin-note">
									{geometryCount} coğrafi katman kaydı; kaynak veri kümesi, çözünürlük, lisans ve SHA-256
									özeti teknik detaylarda listelenir. {bundle.entities.evidence_gaps?.length ?? 0} varlık
									kimliği bu su kütlesi için uygunluk kanıtı olmadığından sahnede çizilmedi.
								</p>
								<p class="twin-note nv-mono" data-testid="twin-contour-note">
									Yükselti aralığı {fmtNumber(bundle.contour_interval_m)} m · palet {paletteLabel(defaultPresetName(palettes))}.
								</p>
							</article>
			
							<TechnicalDetails testid="twin-technical-details">
								<h3 class="twin-card-title">Kanıt zinciri</h3>
								{#if inlineEvidenceRows.length > 0}
									<div class="tech-evidence-list">
										{#each inlineEvidenceRows as row, i (i)}
											<article class="mini-evidence" data-testid="twin-technical-evidence-row">
												<p><strong>Makale:</strong> {row.paper_id ?? 'Kayıtta yok'}</p>
												<p><strong>Sayfa:</strong> {row.page_no ?? 'Kayıtta yok'}</p>
												<p>
													<strong>Çıkarım yöntemi:</strong>
													{row.extraction_method ? extractionMethodLabel(row.extraction_method) : 'Kayıtta yok'}
												</p>
												{#if row.confidence != null}
													<p><strong>Güven:</strong> {fmtNumber(row.confidence)}</p>
												{/if}
												{#if row.quote_span}
													<p><strong>Alıntı:</strong></p>
													<blockquote>“{row.quote_span}”</blockquote>
												{:else}
													<p class="layer-meta"><strong>Alıntı:</strong> kayıtta yok.</p>
												{/if}
											</article>
										{/each}
									</div>
								{:else}
									<p class="layer-meta">Bu pakette makale alıntılı kanıt satırı yok.</p>
								{/if}
			
								<h3 class="twin-card-title">Katman kayıtları ({bundle.provenance.length})</h3>
								<ul class="layer-list">
									{#each bundle.provenance as entry (entry.id)}
										<li>
											<p class="layer-head">
												<span class="nv-mono">{provenanceKindLabel(entry.kind)}</span> ·
												<strong>{layerLabel(entry.layer)}</strong>
											</p>
											<p class="layer-meta">Veri kümesi: {entry.dataset}</p>
											<p class="layer-meta nv-mono">
												Lisans: {entry.license}
												{#if entry.resolution_m != null}
													· {fmtNumber(entry.resolution_m)} m
												{/if}
												· sha256 {entry.sha256.slice(0, 12)}…
											</p>
											{#if entry.attribution}
												<p class="layer-meta">Atıf: {entry.attribution}</p>
											{/if}
										</li>
									{/each}
								</ul>
							</TechnicalDetails>
						</div>
					</section>
		</div>
	{/if}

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
	.twin-page {
		min-height: 100dvh;
		background: transparent;
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
		padding-top: 0;
		padding-bottom: 0;
	}
	.twin-viewport {
		position: relative;
		height: 100dvh;
		min-height: 720px;
		overflow: hidden;
	}
	.twin-stage-host {
		position: absolute;
		inset: 0;
	}
	.twin-hud {
		position: fixed;
		top: var(--lg-nav-clearance);
		left: 24px;
		width: 396px;
		z-index: 20;
		display: flex;
		flex-direction: column;
		gap: 8px;
		padding: 18px 20px;
		border-radius: var(--lg-radius-card);
		background: var(--lg-glass-nav-fill);
		color: var(--lg-text-1);
		max-height: calc(100dvh - var(--lg-nav-clearance) - 24px);
		overflow-y: auto;
		overscroll-behavior: contain;
		scrollbar-width: thin;
		scrollbar-color: rgba(255, 255, 255, 0.34) transparent;
	}
	.hud-top {
		display: flex;
		justify-content: space-between;
		align-items: center;
		gap: 10px;
	}
	.hud-back {
		min-height: 44px;
		padding: 0 14px;
		font-size: 13px;
		text-decoration: none;
	}
	.hud-source {
		flex: none;
	}
	.hud-title {
		margin: 2px 0 0;
		font-family: var(--lg-font-display);
		font-size: 32px;
		font-weight: 400;
		letter-spacing: -0.02em;
		line-height: 1.08;
		color: var(--lg-text-1);
	}
	.hud-meta {
		margin: 0;
		font-size: 13px;
		color: var(--lg-text-2);
	}
	.hud-chips {
		display: flex;
		flex-wrap: wrap;
		gap: 5px;
	}
	.hud-chips .lg-badge {
		font-size: 10.5px;
		padding: 4px 8px;
	}
	.twin-switcher {
		display: flex;
		flex-direction: column;
		gap: 4px;
		margin-top: 4px;
	}
	.twin-switcher-row {
		display: flex;
		align-items: center;
		gap: 6px;
	}
	.hud-icon-link {
		width: 44px;
		height: 44px;
		min-width: 44px;
		min-height: 44px;
		padding: 0;
		border-radius: 9999px;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		color: var(--lg-text-1);
		text-decoration: none;
		flex: none;
	}
	.hud-icon-link.is-disabled {
		opacity: 0.45;
	}
	.twin-picker {
		display: block;
		flex: 1 1 auto;
		min-width: 0;
		min-height: 44px;
		height: 44px;
		padding: 0 12px;
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
		font-size: 12px;
		text-align: left;
	}
	.twin-picker option {
		color: #052c3e;
	}
	.twin-switcher-meta {
		margin: 0;
		font-size: 10.5px;
		color: var(--lg-text-muted);
	}
	.hud-disclaimer {
		margin: 4px 0 0;
		padding-top: 10px;
		border-top: 1px solid var(--lg-divider);
		font-size: 11.5px;
		line-height: 1.45;
		color: var(--lg-text-muted);
	}
	.twin-depth-divergence {
		margin: 0;
		padding: 10px 12px;
		font-size: 11px;
		line-height: 1.4;
	}
	.twin-dock-wrap {
		position: fixed;
		left: 0;
		right: 0;
		bottom: 24px;
		display: flex;
		justify-content: center;
		z-index: 21;
		pointer-events: none;
		padding-inline: 12px;
	}
	.twin-dock-wrap .lg-season-dock {
		pointer-events: auto;
		max-width: 100%;
		background: var(--lg-glass-nav-fill);
	}
	.twin-season-switcher {
		display: flex;
		align-items: center;
		gap: 6px;
		flex-wrap: wrap;
		justify-content: center;
	}
	.twin-season-btn {
		min-width: 44px;
		padding: 0 15px;
		font-size: 13px;
	}
	.twin-season-btn :global(svg) {
		display: none;
	}
	.dock-sep {
		width: 1px;
		height: 24px;
		background: var(--lg-divider);
		margin-inline: 2px;
	}
	.slice-readout {
		display: inline-flex;
		align-items: center;
		gap: 10px;
		padding: 0 10px;
		font-family: var(--lg-font-mono);
		font-size: 11.5px;
		color: var(--lg-text-1);
		white-space: nowrap;
	}
	.slice-track {
		width: 78px;
		height: 5px;
		border-radius: 9999px;
		background: rgba(255, 255, 255, 0.24);
		position: relative;
	}
	.slice-fill {
		position: absolute;
		left: 0;
		top: 0;
		bottom: 0;
		width: 50%;
		border-radius: 9999px;
		background: var(--lg-text-1);
	}
	.slice-thumb {
		position: absolute;
		left: 50%;
		top: 50%;
		width: 14px;
		height: 14px;
		border-radius: 50%;
		background: #ffffff;
		box-shadow: 0 2px 8px rgba(0, 14, 28, 0.35);
		transform: translate(-50%, -50%);
	}
	.twin-evidence-btn {
		min-width: 44px;
		padding: 0 15px;
		font-size: 13px;
	}
	.twin-switch-status {
		position: absolute;
		top: calc(var(--lg-nav-clearance) + 8px);
		left: 50%;
		transform: translateX(-50%);
		z-index: 26;
		margin: 0;
		padding: 8px 14px;
		font-size: 12px;
		color: var(--lg-text-1);
		pointer-events: none;
	}
	.twin-state,
	.twin-state-card {
		position: relative;
		z-index: 5;
		margin: 140px auto 0;
		max-width: 560px;
		padding: 20px;
		border-radius: var(--lg-radius-card);
		color: var(--lg-text-1);
	}
	.twin-state-card {
		display: flex;
		flex-direction: column;
		gap: 10px;
		align-items: flex-start;
	}
	.twin-state-card h2 {
		margin: 0;
		font-family: var(--lg-font-display);
		font-weight: 400;
	}
	.twin-below {
		position: relative;
		z-index: 10;
		padding-top: 32px;
		padding-bottom: 80px;
		display: flex;
		flex-direction: column;
		gap: 16px;
	}
	.twin-below :global(.twin-life-panels) {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 16px;
		align-items: start;
	}
	.twin-below :global(.twin-card) {
		display: flex;
		flex-direction: column;
		gap: 10px;
		padding: 18px 20px;
		border-radius: var(--lg-radius-card);
		background: var(--lg-glass-map-fill);
		box-shadow: var(--lg-shadow);
		color: var(--lg-text-1);
	}
	.twin-below :global(.twin-card-title) {
		margin: 0;
		font-family: var(--lg-font-body);
		font-size: 15px;
		font-weight: 600;
		color: var(--lg-text-1);
	}
	.twin-below :global(.twin-guild-list) {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	.twin-below :global(.twin-guild-list li) {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 4px 10px;
		padding: 8px 10px;
		border-radius: var(--lg-radius-sm);
		background: var(--lg-glass-inset-bg);
		font-size: 12px;
	}
	.twin-below :global(.twin-guild-pieces) {
		width: 100%;
		font-size: 11px;
		color: var(--lg-text-muted);
	}
	.twin-below :global(.twin-note),
	.twin-below :global(.twin-mono),
	.twin-below :global(.twin-temporal-meta),
	.twin-below :global(.twin-temporal-message),
	.twin-below :global(.twin-temporal-gaps),
	.twin-below :global(.layer-meta) {
		margin: 0;
		font-size: 12px;
		line-height: 1.45;
		color: var(--lg-text-muted);
	}
	.twin-below :global(.twin-temporal-controls) {
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.twin-below :global(.twin-temporal-label) {
		font-size: 12px;
		color: var(--lg-text-2);
	}
	.twin-below :global(.twin-slider) {
		width: 100%;
		min-height: 44px;
		accent-color: var(--lg-chart-line);
	}
	.twin-below :global(.twin-btn),
	.twin-below :global(.twin-detail-toggle),
	.twin-below :global(.twin-contradiction),
	.twin-below :global(.twin-temporal-point) {
		min-height: 44px;
		padding: 8px 12px;
		border: 1px solid var(--lg-glass-row-border);
		border-radius: var(--lg-radius-pill);
		background: var(--lg-glass-row-bg);
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
		font-size: 12px;
		text-decoration: none;
		display: inline-flex;
		align-items: center;
		gap: 6px;
		cursor: pointer;
	}
	.twin-below :global(.button-row) {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
	.twin-below :global(.twin-temporal-groups),
	.twin-below :global(.twin-temporal-points),
	.twin-below :global(.twin-temporal-quotes),
	.twin-below :global(.layer-list),
	.twin-below :global(.provenance-badges) {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.twin-below :global(.twin-temporal-group-head) {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 6px 10px;
		margin: 0;
		font-size: 12.5px;
	}
	.twin-below :global(.twin-conflict-badge) {
		padding: 3px 8px;
		border-radius: var(--lg-radius-pill);
		background: var(--lg-badge-con-bg);
		color: var(--lg-badge-con-fg);
		font-size: 10.5px;
	}
	.twin-below :global(.twin-temporal-point) {
		width: 100%;
		border-radius: var(--lg-radius-sm);
		justify-content: space-between;
		flex-wrap: wrap;
	}
	.twin-below :global(.twin-temporal-quotes) {
		margin-top: 6px;
	}
	.twin-below :global(.twin-temporal-quote) {
		margin: 0;
		font-size: 12px;
		color: var(--lg-text-2);
	}
	.twin-below :global(.twin-provenance) {
		display: flex;
		flex-direction: column;
		gap: 12px;
		padding: 18px 20px;
		border-radius: var(--lg-radius-card);
		background: var(--lg-glass-fill);
		box-shadow: var(--lg-shadow);
	}
	.twin-below :global(.twin-section-head) {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		align-items: center;
		gap: 8px;
	}
	.twin-below :global(.twin-section-title) {
		margin: 2px 0 0;
		font-family: var(--lg-font-display);
		font-weight: 400;
		font-size: 22px;
	}
	.twin-below :global(.provenance-badge) {
		display: flex;
		flex-direction: column;
		gap: 4px;
		padding: 12px;
		border-radius: var(--lg-radius-md);
		background: var(--lg-glass-inset-bg);
	}
	.twin-below :global(.provenance-kind),
	.twin-below :global(.provenance-label),
	.twin-below :global(.provenance-meta) {
		margin: 0;
		font-size: 11.5px;
		color: var(--lg-text-2);
	}
	.twin-below :global(.provenance-badges) {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
	}
	.twin-below :global(.provenance-detail-grid) {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		gap: 12px;
	}
	.twin-below :global(.layer-list li) {
		padding: 8px 10px;
		border-radius: var(--lg-radius-sm);
		background: var(--lg-glass-inset-bg);
	}
	.twin-below :global(.layer-head) {
		margin: 0 0 2px;
		font-size: 12px;
	}
	.twin-below :global(.mini-evidence) {
		padding: 10px;
		border-radius: var(--lg-radius-sm);
		background: var(--lg-glass-inset-bg);
		font-size: 12px;
	}
	.twin-below :global(.tech-evidence-list) {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
		gap: 8px;
	}
	@media (max-width: 1360px) {
		.slice-readout {
			display: none;
		}
		.twin-dock-wrap .dock-sep {
			display: none;
		}
	}
	@media (max-width: 1024px) {
		.twin-viewport {
			height: auto;
			min-height: 0;
			overflow: visible;
			padding-top: var(--lg-nav-clearance);
		}
		.twin-stage-host {
			position: relative;
			inset: auto;
		}
		.twin-hud {
			position: relative;
			top: auto;
			left: auto;
			width: auto;
			max-height: none;
			margin: 0 var(--lg-gutter-mobile) 12px;
			overflow: visible;
		}
		.twin-dock-wrap {
			position: fixed;
			bottom: 10px;
			padding-inline: 8px;
		}
		.twin-dock-wrap .lg-season-dock {
			padding: 6px 8px;
			gap: 6px;
		}
		.slice-readout {
			display: none;
		}
		.twin-below :global(.twin-life-panels),
		.twin-below :global(.provenance-detail-grid) {
			grid-template-columns: 1fr;
		}
		.twin-below :global(.provenance-badges) {
			grid-template-columns: repeat(2, minmax(0, 1fr));
		}
		.twin-below {
			padding-bottom: 120px;
		}
	}
	@media (max-width: 640px) {
		.twin-season-btn,
		.twin-evidence-btn {
			padding: 0 10px;
			font-size: 11.5px;
		}
		.twin-dock-wrap .dock-sep {
			display: none;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.twin-season-btn {
			transform: none !important;
		}
	}
	@media (prefers-reduced-transparency: reduce) {
		.twin-hud,
		.twin-below :global(.twin-card),
		.twin-below :global(.twin-provenance) {
			background: var(--lg-glass-solid-fallback);
			backdrop-filter: none;
			-webkit-backdrop-filter: none;
		}
	}
	@media (forced-colors: active) {
		.twin-hud,
		.twin-state-card,
		.twin-below :global(.twin-card) {
			background: Canvas;
			color: CanvasText;
			border: 2px solid ButtonText;
		}
	}
</style>
