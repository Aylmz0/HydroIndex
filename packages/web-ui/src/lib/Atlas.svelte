<script lang="ts">
	import { onMount } from 'svelte';
	import { get } from 'svelte/store';
	import type { RasterTileSource, StyleSpecification } from 'maplibre-gl';
	import 'maplibre-gl/dist/maplibre-gl.css';
	import { ArrowUpRight, Boxes, ChartNoAxesColumn } from '@lucide/svelte';
	import { DESIGN_ICONS } from '$lib/icons';
	import { basinName, typeLabel, waterBodyName, type WaterBody } from '$lib/data';
	import { dictionaryFor, formatMessage, locale, type DictionaryKey } from '$lib/i18n';
	const GitCompareArrows = DESIGN_ICONS.compare_and_controls.compare;
	const MapPin = DESIGN_ICONS.compare_and_controls.map_pin;
	const Search = DESIGN_ICONS.navigation.search;
	import { loadTwinIdSet, waterBodyDefaultHref } from '$lib/twinRoutes';
	import { suppressCanvasContextLoss } from '$lib/webglLifecycle';
	import { designSystemState } from '$lib/designSystemStore';
	import type { LiquidGlassThemeName } from '$lib/designSystemV4';

	/**
	 * Full-bleed MapLibre GL Turkey atlas (issue #47; issue #113 twin default;
	 * issue #138 theme-matched Esri basemap): Esri raster tiles on
	 * `server.arcgisonline.com` only (zero CartoDB/OSM tiles/watermarks).
	 * Sunlit Aqua uses cool Ocean/World_Ocean_Base + Reference; Deep Sapphire
	 * uses Canvas/World_Dark_Gray_Base + Reference over a #061932 tint grade.
	 * Both themes share one MapLibre instance and canvas: theme switches call
	 * source.setTiles + setPaintProperty and never tear down WebGL.
	 * Turkey fitBounds, featured flagship HTML markers + GeoJSON point layer,
	 * translucent museum search/filter overlay with Turkish type labels.
	 * Clicks and list selections route through the shared twin-default helper
	 * (`/ikiz/{id}` for twins, `/sular/{id}` fallback). MapLibre is dynamically
	 * imported so the shell boots instantly and WebGL failure degrades to the
	 * list UI.
	 */
	const TURKEY_BOUNDS: [[number, number], [number, number]] = [
		[26.0, 36.0],
		[45.0, 42.3]
	];
	const ESRI_ROOT = 'https://server.arcgisonline.com/ArcGIS/rest/services';
	const esriTile = (service: string): string =>
		`${ESRI_ROOT}/${service}/MapServer/tile/{z}/{y}/{x}`;
	type BasemapPaint = Record<string, string | number>;
	interface BasemapSpec {
		base: string;
		reference: string;
		background: string;
		basePaint: BasemapPaint;
		tintPaint: BasemapPaint;
		referencePaint: BasemapPaint;
		markerFill: string;
	}
	const BASEMAPS: Record<LiquidGlassThemeName, BasemapSpec> = {
		'sunlit-aqua': {
			base: esriTile('Ocean/World_Ocean_Base'),
			reference: esriTile('Ocean/World_Ocean_Reference'),
			background: '#0D4C64',
			basePaint: {
				'raster-opacity': 0.96,
				'raster-saturation': 0.14,
				'raster-contrast': 0.02,
				'raster-brightness-min': 0.02,
				'raster-brightness-max': 0.94
			},
			tintPaint: { 'background-color': 'rgba(13, 92, 118, 0.18)' },
			referencePaint: { 'raster-opacity': 0.92, 'raster-saturation': 0.05 },
			markerFill: '#58BEC0'
		},
		'deep-sapphire': {
			base: esriTile('Canvas/World_Dark_Gray_Base'),
			reference: esriTile('Canvas/World_Dark_Gray_Reference'),
			background: '#061932',
			basePaint: {
				'raster-opacity': 0.86,
				'raster-saturation': 0.25,
				'raster-contrast': 0.03,
				'raster-brightness-min': 0.01,
				'raster-brightness-max': 0.88
			},
			tintPaint: { 'background-color': 'rgba(8, 40, 84, 0.54)' },
			referencePaint: { 'raster-opacity': 0.88, 'raster-saturation': 0.08 },
			markerFill: '#7CE4F0'
		}
	};
	const TYPE_TOKENS = ['lake', 'reservoir', 'wetland', 'river', 'sea'] as const;
	const BODY_MARKER_STROKE = '#06171C';

	/** Embedded mode renders the same MapLibre atlas inside `/` Keşfet. */
	let { embedded = false }: { embedded?: boolean } = $props();

	let host: HTMLDivElement | null = null;
	let zoom = $state(0);
	let query = $state('');
	let typeFilter = $state('');
	let results = $state<WaterBody[]>([]);
	let featured = $state<WaterBody[]>([]);
	const messages = $derived(dictionaryFor($locale));
	let status = $state<{ key: DictionaryKey; params?: Record<string, string | number> }>({ key: 'map.loading' });
	const statusText = $derived(formatMessage(status.key, $locale, status.params ?? {}));
	let mapReady = $state(false);
	let basemapTheme = $state<LiquidGlassThemeName>('sunlit-aqua');
	let mapApi = $state<{
		zoomIn: () => void;
		zoomOut: () => void;
		reset: () => void;
	} | null>(null);
	let pillFilter = $state('');

	async function setTypeFilter(value: string): Promise<void> {
		typeFilter = value;
		pillFilter = value;
		await search();
	}

	async function dive(id: number): Promise<void> {
		const twinIds = await loadTwinIdSet();
		window.location.href = waterBodyDefaultHref(id, twinIds);
	}

	async function search(): Promise<void> {
		const params = new URLSearchParams({ limit: '12' });
		if (query.trim()) params.set('q', query.trim());
		if (typeFilter) params.set('type', typeFilter);
		try {
			const res = await fetch(`/api/v1/water-bodies?${params.toString()}`, {
				headers: { accept: 'application/json' }
			});
			if (!res.ok) throw new Error(String(res.status));
			const data = (await res.json()) as { items?: WaterBody[] };
			results = data.items ?? [];
			status = results.length ? { key: 'map.resultCount', params: { count: results.length } } : { key: 'map.noResults' };
		} catch {
			status = { key: 'map.searchFailed' };
		}
	}

	let searchTimer: ReturnType<typeof setTimeout> | undefined;
	function queueSearch(): void {
		clearTimeout(searchTimer);
		searchTimer = setTimeout(() => void search(), 250);
	}

	onMount(() => {
		let destroyed = false;
		const mapLifecycle: { state: 'idle' | 'ready' | 'disposed' } = { state: 'idle' };
		const isMapDisposed = (): boolean => mapLifecycle.state === 'disposed';
		const isMapReady = (): boolean => mapLifecycle.state === 'ready';
		let declutterFrame = 0;
		let unsubscribeTheme: (() => void) | null = null;
		let lastBasemapTheme: LiquidGlassThemeName = get(designSystemState).theme;
		let pendingBasemapTheme: LiquidGlassThemeName | null = null;
		basemapTheme = lastBasemapTheme;
		void loadTwinIdSet();
		let map: import('maplibre-gl').Map | null = null;
		const markers: import('maplibre-gl').Marker[] = [];

		const applyBasemap = (theme: LiquidGlassThemeName): void => {
			basemapTheme = theme;
			if (!map || !map.isStyleLoaded()) {
				pendingBasemapTheme = theme;
				return;
			}
			const spec = BASEMAPS[theme];
			const base = map.getSource('esri-base') as RasterTileSource | undefined;
			const reference = map.getSource('esri-reference') as RasterTileSource | undefined;
			if (base && typeof base.setTiles === 'function') base.setTiles([spec.base]);
			if (reference && typeof reference.setTiles === 'function') reference.setTiles([spec.reference]);
			map.setPaintProperty('map-bg', 'background-color', spec.background);
			for (const [key, value] of Object.entries(spec.basePaint)) {
				map.setPaintProperty('esri-base', key, value);
			}
			for (const [key, value] of Object.entries(spec.tintPaint)) {
				map.setPaintProperty('map-tint', key, value);
			}
			for (const [key, value] of Object.entries(spec.referencePaint)) {
				map.setPaintProperty('esri-reference', key, value);
			}
			if (map.getLayer('bodies-points')) {
				map.setPaintProperty('bodies-points', 'circle-color', spec.markerFill);
				map.setPaintProperty('bodies-points', 'circle-stroke-color', BODY_MARKER_STROKE);
			}
			pendingBasemapTheme = null;
		};

		void (async () => {
			// Featured flagships + default search list (real API, bounded).
			try {
				const [summaryRes, listRes] = await Promise.all([
					fetch('/api/v1/home/summary', { headers: { accept: 'application/json' } }),
					fetch('/api/v1/water-bodies?limit=12', { headers: { accept: 'application/json' } })
				]);
				if (summaryRes.ok) {
					const summary = (await summaryRes.json()) as { featured?: WaterBody[] };
					featured = summary.featured ?? [];
				}
				if (listRes.ok) {
					const list = (await listRes.json()) as { items?: WaterBody[] };
					results = list.items ?? [];
				}
			} catch {
				status = { key: 'map.dataFailed' };
			}
			if (destroyed || isMapDisposed() || !host || map) return;

			try {
				const maplibregl = await import('maplibre-gl');
				if (destroyed || isMapDisposed() || !host || map) return;
				lastBasemapTheme = get(designSystemState).theme;
				basemapTheme = lastBasemapTheme;
				const initialSpec = BASEMAPS[lastBasemapTheme];
				map = new maplibregl.Map({
					container: host,
					style: {
						version: 8,
						sources: {
							'esri-base': {
								type: 'raster',
								tiles: [initialSpec.base],
								tileSize: 256,
								attribution: 'Esri'
							},
							'esri-reference': {
								type: 'raster',
								tiles: [initialSpec.reference],
								tileSize: 256
							}
						},
						layers: [
							{
								id: 'map-bg',
								type: 'background',
								paint: { 'background-color': initialSpec.background }
							},
							{
								id: 'esri-base',
								type: 'raster',
								source: 'esri-base',
								paint: initialSpec.basePaint
							},
							{
								id: 'map-tint',
								type: 'background',
								paint: initialSpec.tintPaint
							},
							{
								id: 'esri-reference',
								type: 'raster',
								source: 'esri-reference',
								paint: initialSpec.referencePaint
							}
						]
					} as StyleSpecification,
					bounds: TURKEY_BOUNDS,
					fitBoundsOptions: { padding: 48 },
					attributionControl: { compact: true }
				});
				// MapLibre's map.remove() calls WEBGL_lose_context.loseContext();
				// the canvas is removed here, so hide that diagnostic extension to
				// avoid Firefox's spurious "WebGL context was lost." warning.
				suppressCanvasContextLoss(map.getCanvas());
				mapLifecycle.state = 'ready';
				const activeMap = map;
				mapApi = {
					zoomIn: () => activeMap.zoomIn(),
					zoomOut: () => activeMap.zoomOut(),
					reset: () => activeMap.fitBounds(TURKEY_BOUNDS, { padding: 48 })
				};
				const debugWindow = window as unknown as {
					__hydroAtlasMap?: import('maplibre-gl').Map;
				};
				debugWindow.__hydroAtlasMap = activeMap;
				let markerLayerFailed = false;
				const refreshStatus = (): void => {
					if (markerLayerFailed) status = { key: 'map.readyNoPoints' };
					else if (mapReady) status = { key: 'map.ready' };
				};
				map.on('load', () => {
					if (pendingBasemapTheme) applyBasemap(pendingBasemapTheme);
					zoom = map ? map.getZoom() : 0;
					mapReady = true;
					refreshStatus();
				});
				unsubscribeTheme = designSystemState.subscribe((state) => {
					if (state.theme === lastBasemapTheme) return;
					lastBasemapTheme = state.theme;
					applyBasemap(state.theme);
				});
				map.on('moveend', () => {
					if (map) zoom = map.getZoom();
				});

				// Featured flagship markers mount immediately (HTML overlay) and are
				// fully independent of the GeoJSON fetch/parse path below.
				const markerEls: HTMLElement[] = [];
				for (const body of featured) {
					if (body.lat == null || body.lon == null || destroyed || !isMapReady()) {
						continue;
					}
					const el = document.createElement('span');
					el.className = 'flagship-marker';
					el.dataset.testid = `flagship-${body.id}`;
					el.setAttribute('aria-hidden', 'true');
					el.innerHTML = `<span class="flagship-dot"></span><span class="flagship-label"></span>`;
					const label = el.querySelector('.flagship-label');
					if (label) label.textContent = waterBodyName(body, $locale);
					markerEls.push(el);
					markers.push(new maplibregl.Marker({ element: el }).setLngLat([body.lon, body.lat]).addTo(activeMap));
				}
				const declutterMarkers = (): void => {
					if (destroyed || !isMapReady()) return;
					const placed: Array<{ l: number; t: number; r: number; b: number }> = [];
					for (const el of markerEls) {
						el.style.display = '';
						const rect = el.getBoundingClientRect();
						if (rect.width === 0) continue;
						const hit = placed.some(
							(p) =>
								Math.min(p.r, rect.right) - Math.max(p.l, rect.left) > 0 &&
								Math.min(p.b, rect.bottom) - Math.max(p.t, rect.top) > 0
						);
						if (hit) {
							el.style.display = 'none';
						} else {
							placed.push({ l: rect.left, t: rect.top, r: rect.right, b: rect.bottom });
						}
					}
				};
				map.on('load', declutterMarkers);
				map.on('moveend', declutterMarkers);
				declutterFrame = requestAnimationFrame(declutterMarkers);

				const styleReady = new Promise<boolean>((resolve) => {
					if (activeMap.isStyleLoaded()) {
						resolve(true);
						return;
					}
					activeMap.once('load', () => resolve(true));
					activeMap.once('remove', () => resolve(false));
				});

				// GeoJSON point layer waits for BOTH MapLibre style readiness and
				// `/api/v1/map/markers`; never call addSource/addLayer before the
				// style is done loading, guard duplicates and disposal.
				try {
					const [styleLoaded, markersRes] = await Promise.all([
						styleReady,
						fetch('/api/v1/map/markers?limit=500', {
							headers: { accept: 'application/json' }
						})
					]);
					if (
						!styleLoaded ||
						destroyed ||
						!map ||
						map !== activeMap ||
						!isMapReady()
					) {
						return;
					}
					if (!markersRes.ok) {
						throw new Error(`markers HTTP ${markersRes.status}`);
					}
					const fc = (await markersRes.json()) as GeoJSON.FeatureCollection;
					if (destroyed || !map || map !== activeMap || !isMapReady()) return;
					if (!fc || !Array.isArray(fc.features)) {
						throw new Error('markers payload has no features array');
					}
					if (!map.getSource('bodies')) {
						map.addSource('bodies', { type: 'geojson', data: fc });
					}
					if (!map.getLayer('bodies-points')) {
						map.addLayer({
							id: 'bodies-points',
							type: 'circle',
							source: 'bodies',
							paint: {
								'circle-radius': 5,
								'circle-color': BASEMAPS[basemapTheme].markerFill,
								'circle-stroke-color': BODY_MARKER_STROKE,
								'circle-stroke-width': 1.5
							}
						});
						map.on('click', 'bodies-points', (e) => {
							const id = e.features?.[0]?.properties?.id as number | undefined;
							if (id != null) void dive(Number(id));
						});
						map.on('mouseenter', 'bodies-points', () => {
							if (map) map.getCanvas().style.cursor = 'pointer';
						});
						map.on('mouseleave', 'bodies-points', () => {
							if (map) map.getCanvas().style.cursor = '';
						});
					}
				} catch (error) {
					markerLayerFailed = true;
					refreshStatus();
					console.error('Atlas marker layer failed to mount:', error);
				}
			} catch {
				status = { key: 'map.initFailed' };
			}
		})();

		return () => {
			destroyed = true;
			mapLifecycle.state = 'disposed';
			clearTimeout(searchTimer);
			unsubscribeTheme?.();
			unsubscribeTheme = null;
			if (declutterFrame) cancelAnimationFrame(declutterFrame);
			declutterFrame = 0;
			for (const m of markers) m.remove();
			markers.length = 0;
			mapApi = null;
			const debugWindow = window as unknown as {
				__hydroAtlasMap?: import('maplibre-gl').Map;
			};
			if (map && debugWindow.__hydroAtlasMap === map) delete debugWindow.__hydroAtlasMap;
			map?.remove();
			map = null;
		};
	});
</script>

<svelte:element
	this={embedded ? 'section' : 'main'}
	class="atlas nv-root"
	class:embedded
	role={embedded ? 'region' : undefined}
	aria-label={embedded ? messages['map.regionAria'] : undefined}
	data-testid="atlas-root"
	data-embedded={embedded}
	data-route={embedded ? undefined : 'harita'}
	data-basemap-theme={basemapTheme}
	data-basemap-base={BASEMAPS[basemapTheme].base}
	data-zoom={zoom.toFixed(2)}
	data-map-ready={mapReady}
>
	<div bind:this={host} class="map-host" data-testid="map-host" role="region" aria-label={messages['map.hostAria']}></div>

	<section class="overlay lg-surface" class:lg-map-rail={!embedded} aria-label={messages['map.overlayAria']}>
		<span class="sheet-handle lg-sheet-handle-wrap" aria-hidden="true"><span class="lg-sheet-handle"></span></span>
		<div class="rail-head">
			<p class="kicker lg-kicker">{embedded ? messages['map.kickerEmbedded'] : messages['map.kickerFull']}</p>
			{#if embedded}
				<h2 class="overlay-title lg-display">{messages['map.titleEmbedded']}</h2>
				<p class="status" role="status">{formatMessage('map.statusWithZoom', $locale, { status: statusText, zoom: zoom.toFixed(2) })}</p>
			{:else}
				<h1 class="lg-display">{messages['map.titleFull']}</h1>
				<p class="map-sub">{messages['map.sub']}</p>
				<p class="status" role="status">{formatMessage('map.statusWithZoom', $locale, { status: statusText, zoom: zoom.toFixed(2) })}</p>
			{/if}
		</div>
		{#if !embedded}
			<nav class="atlas-nav" aria-label={messages['map.navAria']}>
				<a class="lg-pill-glass" href="/ikiz"><Boxes size={14} strokeWidth={1.75} aria-hidden="true" /><span class="lg-sheen"></span><span>{messages['map.navTwins']}</span></a>
				<a class="lg-pill-glass" href="/atlas"><ChartNoAxesColumn size={14} strokeWidth={1.75} aria-hidden="true" /><span class="lg-sheen"></span><span>{messages['map.navOverview']}</span></a>
				<a class="lg-pill-glass" href="/karsilastir"><GitCompareArrows size={14} strokeWidth={1.75} aria-hidden="true" /><span class="lg-sheen"></span><span>{messages['map.navCompare']}</span></a>
			</nav>
		{/if}
		<form
			class="search map-search"
			role="search"
			onsubmit={(e) => {
				e.preventDefault();
				void search();
			}}
		>
			<label class="sr-only" for="atlas-q">{messages['map.searchLabel']}</label>
			<span class="search-field">
				<Search size={16} strokeWidth={1.75} aria-hidden="true" />
				<input
					id="atlas-q"
					type="search"
					placeholder={messages['map.searchPlaceholder']}
					bind:value={query}
					oninput={queueSearch}
				/>
			</span>
			<label class="sr-only" for="atlas-type">{messages['map.typeLabel']}</label>
			<select id="atlas-type" bind:value={typeFilter} onchange={() => { pillFilter = typeFilter; void search(); }}>
				<option value="">{messages['map.allTypes']}</option>
				{#each TYPE_TOKENS as token (token)}
					<option value={token}>{typeLabel(token, $locale)}</option>
				{/each}
			</select>
			<button type="submit" class="lg-pill-primary search-submit" aria-label={messages['map.searchButton']}>
				<Search size={14} strokeWidth={2} aria-hidden="true" />
				<span>{messages['map.searchButton']}</span>
			</button>
		</form>
		<div class="map-filters" role="group" aria-label={messages['map.quickFilterAria']}>
			<button type="button" class="lg-pill-glass" class:is-active={pillFilter === ''} aria-pressed={pillFilter === ''} onclick={() => void setTypeFilter('')}>
				<span class="lg-sheen" aria-hidden="true"></span><span>{messages['map.all']}</span>
			</button>
			{#each TYPE_TOKENS as token (token)}
				<button type="button" class="lg-pill-glass" class:is-active={pillFilter === token} aria-pressed={pillFilter === token} onclick={() => void setTypeFilter(token)}>
					<span class="lg-sheen" aria-hidden="true"></span><span>{typeLabel(token, $locale)}</span>
				</button>
			{/each}
		</div>
		<ul class="results map-rows" data-testid="atlas-results">
			{#each results as body (body.id)}
				<li>
					<button type="button" class="result map-row" onclick={() => void dive(body.id)}>
						<span class="result-name map-row-title">
							<MapPin size={14} strokeWidth={1.75} aria-hidden="true" />
							{waterBodyName(body, $locale)}
						</span>
						<span class="result-meta map-row-sub">{typeLabel(body.type, $locale)}{body.basin ? ` · ${basinName(body.basin, $locale)}` : ''}</span>
						<span class="result-arrow" aria-hidden="true"
							><ArrowUpRight size={14} strokeWidth={1.75} /></span
						>
					</button>
				</li>
			{/each}
		</ul>
		{#if featured.length}
			<p class="featured-title lg-kicker">{messages['map.featured']}</p>
			<ul class="featured-list">
				{#each featured.slice(0, 6) as body (body.id)}
					<li><button type="button" class="lg-pill-glass" onclick={() => void dive(body.id)}><span class="lg-sheen" aria-hidden="true"></span><span>{waterBodyName(body, $locale)}</span></button></li>
				{/each}
			</ul>
		{/if}
	</section>

	{#if !embedded}
		<div class="map-zoom-stack">
			<button type="button" class="lg-icon-pill lg-surface" aria-label={messages['common.zoomIn']} onclick={() => mapApi?.zoomIn()}>
				<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14"/><path d="M12 5v14"/></svg>
			</button>
			<button type="button" class="lg-icon-pill lg-surface" aria-label={messages['common.zoomOut']} onclick={() => mapApi?.zoomOut()}>
				<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14"/></svg>
			</button>
			<button type="button" class="lg-icon-pill lg-surface" aria-label={messages['common.resetView']} onclick={() => mapApi?.reset()}>
				<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/></svg>
			</button>
		</div>
	{/if}
</svelte:element>

<style>
	.sr-only {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip: rect(0 0 0 0);
		white-space: nowrap;
	}
	.atlas {
		position: fixed;
		inset: 0;
		z-index: 1;
		font-family: var(--lg-font-body);
		color: var(--lg-text-1);
		background: var(--lg-map-canvas-bg);
		overflow: hidden;
	}
	.atlas.embedded {
		position: relative;
		inset: auto;
		height: clamp(320px, 48vh, 540px);
		border-radius: 0;
		background: var(--lg-map-canvas-bg);
	}
	.map-host {
		position: absolute;
		inset: 0;
		background: var(--lg-map-canvas-bg);
	}
	.map-host :global(.maplibregl-canvas) {
		display: block;
	}
	.map-host :global(.maplibregl-map),
	.map-host :global(.maplibregl-canvas-container) {
		background: transparent;
	}
	.overlay {
		position: fixed;
		width: 372px;
		overflow-y: auto;
		overscroll-behavior: contain;
		border-radius: var(--lg-radius-drawer);
		padding: 18px;
		background: var(--lg-glass-drawer-fill);
		display: flex;
		flex-direction: column;
		gap: 12px;
		z-index: 20;
		max-height: calc(100dvh - var(--lg-nav-clearance) - 48px);
		color: var(--lg-text-1);
	}
	.atlas.embedded .overlay {
		position: absolute;
		left: 14px;
		top: 14px;
		width: min(330px, calc(100% - 28px));
		max-height: calc(100% - 28px);
		padding: 14px;
		border-radius: var(--lg-radius-card);
		background: var(--lg-glass-drawer-fill);
	}
	.sheet-handle {
		display: none;
	}
	.rail-head {
		display: flex;
		flex-direction: column;
		gap: 2px;
	}
	.kicker {
		margin: 0;
	}
	.overlay h1,
	.overlay-title {
		margin: 0;
		font-family: var(--lg-font-display);
		font-weight: 400;
		letter-spacing: -0.025em;
		line-height: 1.05;
	}
	.overlay h1 {
		font-size: 26px;
	}
	.overlay-title {
		font-size: 22px;
	}
	.map-sub {
		margin: 2px 0 0;
		font-size: 12.5px;
		color: var(--lg-text-muted);
	}
	.status {
		margin: 4px 0 0;
		font-family: var(--lg-font-mono);
		font-size: 10.5px;
		color: var(--lg-text-muted);
	}
	.atlas-nav {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
	.atlas-nav a {
		min-width: 44px;
		min-height: 44px;
		padding: 0 12px;
		font-size: 11.5px;
		text-decoration: none;
	}
	.atlas.embedded .atlas-nav {
		display: none;
	}
	.search {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 8px;
	}
	.search-field {
		display: flex;
		align-items: center;
		gap: 8px;
		flex: 1 1 150px;
		min-width: 0;
		padding: 0 14px;
		height: 44px;
		border-radius: var(--lg-radius-pill);
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-1);
	}
	.search-field input {
		flex: 1;
		min-width: 0;
		height: 44px;
		min-height: 44px;
		border: 0;
		background: transparent;
		color: var(--lg-text-1);
		font: inherit;
		font-size: 13.5px;
		outline: none;
	}
	.search-field input::placeholder {
		color: var(--lg-text-muted);
	}
	.search select {
		height: 44px;
		min-height: 44px;
		border: 0;
		border-radius: var(--lg-radius-pill);
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-1);
		font: inherit;
		font-size: 12px;
		padding: 0 12px;
		cursor: pointer;
	}
	.search select option {
		color: #052c3e;
	}
	.search-submit {
		min-width: 44px;
		min-height: 44px;
		padding: 0 14px;
		font-size: 13px;
	}
	.map-filters {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
	.map-filters .lg-pill-glass {
		min-width: 44px;
		min-height: 44px;
		padding: 0 13px;
		font-size: 12.5px;
	}
	.results {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 6px;
		overflow-y: auto;
		min-height: 0;
	}
	.result {
		position: relative;
		width: 100%;
		min-height: 58px;
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		justify-content: center;
		gap: 2px;
		padding: 10px 32px 10px 12px;
		border: 0;
		border-radius: var(--lg-radius-sm);
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-1);
		font: inherit;
		text-align: left;
		cursor: pointer;
		transition: background-color var(--lg-dur-fast) ease, transform var(--lg-dur-fast) var(--lg-ease-spring);
	}
	.result:hover {
		background: var(--lg-glass-row-hover);
		transform: translate3d(2px, 0, 0);
	}
	.result-name {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		font-size: 14.5px;
		font-weight: 600;
		color: var(--lg-text-1);
	}
	.result-meta {
		font-size: 12px;
		color: var(--lg-text-muted);
	}
	.result-arrow {
		position: absolute;
		right: 10px;
		top: 50%;
		transform: translateY(-50%);
		display: inline-flex;
		color: var(--lg-text-muted);
	}
	.featured-title {
		margin: 4px 0 0;
	}
	.featured-list {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
	.featured-list button {
		min-width: 44px;
		min-height: 44px;
		padding: 0 12px;
		font-size: 12px;
	}
	.atlas.embedded .results {
		max-height: 150px;
	}
	.map-zoom-stack {
		position: fixed;
		right: 24px;
		bottom: 78px;
		z-index: 20;
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.map-zoom-stack .lg-icon-pill {
		border: 0;
		cursor: pointer;
	}
	:global(.flagship-marker) {
		display: flex;
		align-items: center;
		gap: 6px;
		min-height: 32px;
		border: none;
		background: transparent;
		pointer-events: none;
		font-family: var(--lg-font-body);
	}
	:global(.flagship-dot) {
		width: 14px;
		height: 14px;
		border-radius: 50%;
		background: var(--lg-map-pin);
		border: 2px solid var(--lg-map-pin-core);
		box-shadow: 0 0 12px rgba(255, 255, 255, 0.55);
		flex: none;
	}
	:global(.flagship-label) {
		font-size: 12px;
		font-weight: 600;
		color: #FFFFFF;
		background: var(--lg-glass-map-fill);
		backdrop-filter: var(--lg-glass-map-filter);
		-webkit-backdrop-filter: var(--lg-glass-map-filter);
		border: 1px solid var(--lg-glass-map-chip-border);
		border-radius: var(--lg-radius-pill);
		padding: 3px 10px;
		white-space: nowrap;
		box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.48), 0 8px 18px rgba(2, 20, 34, 0.24);
	}
	@media (max-width: 640px) {
		.atlas:not(.embedded) .overlay {
			position: fixed;
			left: 0;
			right: 0;
			top: auto;
			bottom: 0;
			width: 100%;
			max-height: 56dvh;
			padding: 8px 12px calc(12px + env(safe-area-inset-bottom, 0px));
			border-radius: 28px 28px 0 0;
			z-index: 25;
			gap: 8px;
			overflow-y: auto;
		}
		.atlas:not(.embedded) .map-sub,
		.atlas:not(.embedded) .status {
			display: none;
		}
		.atlas:not(.embedded) .overlay h1 {
			font-size: 22px;
		}
		.atlas:not(.embedded) .atlas-nav {
			flex-wrap: nowrap;
			overflow-x: auto;
			scrollbar-width: none;
		}
		.atlas:not(.embedded) .atlas-nav::-webkit-scrollbar {
			display: none;
		}
		.atlas:not(.embedded) .atlas-nav a {
			flex: none;
		}
		.atlas:not(.embedded) .search {
			flex-wrap: nowrap;
		}
		.atlas:not(.embedded) .search-field {
			flex: 1 1 auto;
			min-width: 100px;
		}
		.atlas:not(.embedded) .search select {
			flex: none;
			padding: 0 8px;
			font-size: 11px;
		}
		.atlas:not(.embedded) .search-submit {
			flex: none;
			padding: 0 10px;
		}
		.atlas:not(.embedded) .search-submit span {
			display: none;
		}
		.atlas:not(.embedded) .map-filters {
			flex-wrap: nowrap;
			overflow-x: auto;
			scrollbar-width: none;
		}
		.atlas:not(.embedded) .map-filters::-webkit-scrollbar {
			display: none;
		}
		.atlas:not(.embedded) .map-filters .lg-pill-glass {
			flex: none;
		}
		.atlas:not(.embedded) .results {
			max-height: 116px;
			overflow-y: auto;
		}
		.atlas:not(.embedded) .featured-list {
			flex-wrap: nowrap;
			overflow-x: auto;
			scrollbar-width: none;
		}
		.atlas:not(.embedded) .featured-list::-webkit-scrollbar {
			display: none;
		}
		.atlas:not(.embedded) .featured-list li {
			flex: none;
		}
		.atlas:not(.embedded) .sheet-handle {
			display: flex;
			min-height: 28px;
			align-items: center;
			justify-content: center;
		}
		.sheet-handle :global(.lg-sheet-handle) {
			display: block;
		}
		.atlas.embedded .overlay {
			left: 10px;
			top: 10px;
			width: calc(100% - 20px);
			max-height: calc(100% - 20px);
			padding: 12px;
		}
		.atlas.embedded .results {
			max-height: 120px;
		}
		.map-zoom-stack {
			top: calc(var(--lg-nav-clearance) + 8px);
			bottom: auto;
			right: 12px;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.result {
			transition: none;
		}
		.result:hover {
			transform: none;
		}
	}
	@media (prefers-reduced-transparency: reduce) {
		.overlay {
			background: var(--lg-glass-solid-fallback);
			backdrop-filter: none;
			-webkit-backdrop-filter: none;
		}
	}
	@media (forced-colors: active) {
		.overlay {
			background: Canvas;
			color: CanvasText;
			border: 2px solid ButtonText;
		}
	}
</style>
