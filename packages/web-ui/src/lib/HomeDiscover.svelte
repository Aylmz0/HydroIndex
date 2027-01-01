<script lang="ts">
	import { onMount, tick, type Component } from 'svelte';
	import {
		Activity,
		ArrowUpRight,
		ChartNoAxesColumn,
		Layers,
		Link,
		Scale,
		ShieldCheck
	} from '@lucide/svelte';
	import { DESIGN_ICONS } from '$lib/icons';
	const Boxes = DESIGN_ICONS.navigation.catalog;
	const BookOpen = DESIGN_ICONS.navigation.guide;
	const MapIcon = DESIGN_ICONS.navigation.atlas_map;
	const GitCompareArrows = DESIGN_ICONS.compare_and_controls.compare;
	const Sparkles = DESIGN_ICONS.evidence_drawer.sparkles_highlight;
	import {
		fetchRepresentativeBody,
		fetchHomeSummary,
		fetchLake,
		waterBodyName,
		basinName,
		type DrawerRequest,
		type HomeSummaryResponse,
		type LakeData,
		type RepresentativeBody
	} from '$lib/data';
	import { evidenceArticleHref, evidencePdfHref } from '$lib/evidence';
	import EvidenceDrawer from '$lib/EvidenceDrawer.svelte';
	import { archetypeLabel, depthSummaryLabel, formatCount } from '$lib/ux';
	import {
		TWIN_ARCHETYPES,
		twinArchetypeLabel,
		twinRepresentationLabelFor,
		type TwinArchetype,
		type TwinCatalog
	} from '$lib/twinSchema';
	import {
		formatDecimal,
		formatInteger,
		formatMessage,
		dictionaryFor,
		locale,
		tIn,
		type DictionaryKey
	} from '$lib/i18n';
	import {
		countTwinsByArchetype,
		loadDefaultTwinCatalog,
		waterBodyDefaultHref
	} from '$lib/twinRoutes';

	/**
	 * `/` Keşfet home (G2-5, Gate 1 §3.1; Gate 4 six-archetype showcase; issue
	 * #113 digital-twin front door): primary hero CTA opens `/ikiz`, a
	 * manifest-driven 35-twin archetype strip links into filtered `/ikiz`
	 * views, and each representative card (ids 1/42/4/35/67/34 via bounded
	 * API, all present in the 35-body bundle and twin manifest) routes to its
	 * digital twin while showing honest manifest metadata. Cards stay clean
	 * liquid-glass surfaces with contour linework only (issue #131 removed the
	 * retired illustrated aiorama thumbnail previews); the filtered Türkiye
	 * map reuses MapLibre. Loading, empty and error states stay honest; no
	 * invented metrics.
	 */
	const PRIORITY_IDS = [1, 42, 4] as const;
	const DEFERRED_IDS = [35, 67, 34] as const;
	const FLAGSHIP_IDS = [...PRIORITY_IDS, ...DEFERRED_IDS] as const;
	const messages = $derived(dictionaryFor($locale));
	const shortArchetype = (archetype: TwinArchetype): string =>
		tIn($locale, `home.shortArchetype.${archetype}` as DictionaryKey);

	let bodies = $state<RepresentativeBody[]>([]);
	let loading = $state(true);
	let failed = $state(false);
	let summary = $state<HomeSummaryResponse | null>(null);
	let twinCatalog = $state<TwinCatalog | null>(null);
	// Issue #145: Atlas (MapLibre) is dynamically imported only when the
	// below-fold map section approaches the viewport (rootMargin 300px).
	let AtlasComponent = $state<Component<{ embedded?: boolean }> | null>(null);
	let mapLoadFailed = $state(false);
	let mapSectionEl = $state<HTMLElement | null>(null);
	let atlasPromise: Promise<void> | null = null;

	function loadAtlas(): void {
		if (AtlasComponent || atlasPromise) return;
		mapLoadFailed = false;
		atlasPromise = import('$lib/Atlas.svelte')
			.then((mod) => {
				AtlasComponent = mod.default;
			})
			.catch(() => {
				mapLoadFailed = true;
				atlasPromise = null;
			});
	}
	const twinIds = $derived(
		twinCatalog ? new Set(twinCatalog.lakes.map((lake) => lake.water_body_id)) : null
	);
	const twinLakesById = $derived(
		new Map((twinCatalog?.lakes ?? []).map((lake) => [lake.water_body_id, lake]))
	);
	const twinCounts = $derived(twinCatalog ? countTwinsByArchetype(twinCatalog) : null);
	let evidenceLake = $state<LakeData | null>(null);
	let drawerRequest = $state<DrawerRequest | null>(null);
	const evidenceRow = $derived(evidenceLake?.maxDepthEvidence ?? null);
	const evidencePdf = $derived(evidenceRow ? evidencePdfHref(evidenceRow) : null);
	const evidenceArticle = $derived(evidenceRow ? evidenceArticleHref(evidenceRow) : null);
	const evidenceTitle = $derived(
		evidenceLake
			? waterBodyName(evidenceLake.body, $locale)
			: messages['home.fallbackLakeName']
	);
	const evidenceDepth = $derived(
		evidenceLake?.maxDepthM != null
			? `${formatDecimal(evidenceLake.maxDepthM, $locale, { maximumFractionDigits: 1 })} m`
			: messages['home.evidenceDepthMissing']
	);
	const evidenceSub = $derived(
		evidenceLake
			? `${archetypeLabel(evidenceLake.sceneArchetype, evidenceLake.body.type, $locale)} · ${evidenceDepth}`
			: messages['home.evidenceSubFallback']
	);
	const evidenceQuote = $derived(
		evidenceRow?.quote_span ?? messages['home.evidenceQuoteFallback']
	);
	const evidenceCite = $derived(
		evidenceRow
			? formatMessage('home.evidenceCite', $locale, { page: evidenceRow.page_no ?? '—' })
			: messages['home.evidenceCiteLoading']
	);
	const evidenceSourceCount = $derived(evidenceLake?.maxDepthEvidenceCount ?? 1);

	onMount(() => {
		let alive = true;
		let deferredRequested = false;
		let deferredTimer: ReturnType<typeof setTimeout> | null = null;
		let idleHandle: number | null = null;
		let belowObserver: IntersectionObserver | null = null;
		let mapObserver: IntersectionObserver | null = null;
		let priorityBodies: RepresentativeBody[] = [];

		const mergeBodies = (
			priority: RepresentativeBody[],
			deferred: RepresentativeBody[]
		): void => {
			const byId = new Map<number, RepresentativeBody>();
			for (const body of [...priority, ...deferred]) byId.set(body.id, body);
			bodies = FLAGSHIP_IDS.map((id) => byId.get(id))
				.filter((body): body is RepresentativeBody => Boolean(body));
		};

		const loadDeferred = (): void => {
			if (!alive || deferredRequested) return;
			deferredRequested = true;
			belowObserver?.disconnect();
			belowObserver = null;
			void Promise.allSettled(DEFERRED_IDS.map((id) => fetchRepresentativeBody(id))).then(
				(results) => {
					if (!alive) return;
					const deferred = results
						.filter(
							(r): r is PromiseFulfilledResult<RepresentativeBody> => r.status === 'fulfilled'
						)
						.map((r) => r.value);
					mergeBodies(priorityBodies, deferred);
				}
			);
		};

		void Promise.allSettled(PRIORITY_IDS.map((id) => fetchRepresentativeBody(id))).then((results) => {
			if (!alive) return;
			priorityBodies = results
				.filter((r): r is PromiseFulfilledResult<RepresentativeBody> => r.status === 'fulfilled')
				.map((r) => r.value);
			failed = priorityBodies.length === 0;
			mergeBodies(priorityBodies, []);
			loading = false;
			// Defer the below-fold cards until the first paint is idle; the
			// timeout guarantees they still load without scrolling.
			if (typeof window.requestIdleCallback === 'function') {
				idleHandle = window.requestIdleCallback(() => loadDeferred(), { timeout: 1200 });
			} else {
				deferredTimer = setTimeout(loadDeferred, 250);
			}
			const below = document.querySelector('.below-fold');
			if (below && 'IntersectionObserver' in window) {
				belowObserver = new IntersectionObserver(
					(entries) => {
						if (entries.some((entry) => entry.isIntersecting)) loadDeferred();
					},
					{ rootMargin: '200px 0px' }
				);
				belowObserver.observe(below);
			}
		});

		void fetchHomeSummary()
			.then((data) => {
				if (alive) summary = data;
			})
			.catch(() => undefined);
		void loadDefaultTwinCatalog()
			.then((catalog) => {
				if (alive) twinCatalog = catalog;
			})
			.catch(() => undefined);
		void fetchLake(1)
			.then((data) => {
				if (alive) evidenceLake = data;
			})
			.catch(() => undefined);

		void tick().then(() => {
			if (!alive) return;
			if (!mapSectionEl || !('IntersectionObserver' in window)) {
				loadAtlas();
				return;
			}
			mapObserver = new IntersectionObserver(
				(entries) => {
					if (entries.some((entry) => entry.isIntersecting)) {
						loadAtlas();
						mapObserver?.disconnect();
						mapObserver = null;
					}
				},
				{ rootMargin: '300px 0px' }
			);
			mapObserver.observe(mapSectionEl);
		});

		return () => {
			alive = false;
			belowObserver?.disconnect();
			mapObserver?.disconnect();
			if (deferredTimer != null) clearTimeout(deferredTimer);
			if (idleHandle != null && typeof window.cancelIdleCallback === 'function') {
				window.cancelIdleCallback(idleHandle);
			}
		};
	});
</script>

{#snippet bodyCard(body: RepresentativeBody, index: number)}
	{@const twin = twinLakesById.get(body.id) ?? null}
	<li class="home-card-wrap">
		<a
			class="lg-glass-card lg-surface home-card body-card"
			href={waterBodyDefaultHref(body.id, twinIds)}
			data-testid="home-card-{body.id}"
			data-archetype={body.sceneArchetype ?? body.type}
			data-twin-enabled={twin ? 'true' : 'false'}
		>
			<span class="lg-sheen" aria-hidden="true"></span>
			<div class="home-card-top">
				<div class="contour-box">
					<svg viewBox="0 0 240 68" fill="none" preserveAspectRatio="none" aria-hidden="true">
						{#if index % 3 === 0}
							<path d="M-8 50 C40 16, 98 60, 152 24 C194 -2, 224 40, 250 20" stroke="currentColor" stroke-width="1" opacity="0.30" />
							<path d="M-8 60 C44 30, 106 66, 160 36 C198 14, 228 48, 250 34" stroke="currentColor" stroke-width="0.9" opacity="0.20" />
							<ellipse cx="132" cy="34" rx="54" ry="15" stroke="currentColor" stroke-width="0.9" opacity="0.22" />
							<ellipse cx="132" cy="34" rx="26" ry="7.5" stroke="currentColor" stroke-width="0.85" opacity="0.16" />
						{:else if index % 3 === 1}
							<path d="M-6 58 C46 54, 86 42, 120 34 C150 26, 184 36, 248 16" stroke="currentColor" stroke-width="1" opacity="0.28" />
							<path d="M-6 58 C56 44, 102 22, 158 18 C196 16, 220 26, 248 28" stroke="currentColor" stroke-width="0.9" opacity="0.22" />
							<path d="M74 42 C112 52, 152 44, 248 52" stroke="currentColor" stroke-width="0.85" opacity="0.18" />
							<circle cx="166" cy="30" r="3" fill="currentColor" opacity="0.26" />
							<circle cx="122" cy="36" r="2.2" fill="currentColor" opacity="0.22" />
						{:else}
							<path d="M36 52 C52 24, 96 12, 134 18 C176 24, 198 18, 212 38 C222 52, 184 62, 126 58 C78 55, 28 62, 36 52 Z" stroke="currentColor" stroke-width="0.95" opacity="0.26" />
							<ellipse cx="126" cy="38" rx="52" ry="13" stroke="currentColor" stroke-width="0.85" opacity="0.20" />
							<ellipse cx="126" cy="38" rx="24" ry="6" stroke="currentColor" stroke-width="0.8" opacity="0.14" />
						{/if}
					</svg>
				</div>
				<div class="home-card-meta">
					<span class="lg-badge lg-badge--obs" style="align-self:flex-start;">{archetypeLabel(body.sceneArchetype, body.type, $locale)}</span>
					<h2 class="home-card-title">{waterBodyName(body, $locale)}</h2>
					<p class="home-card-sub lg-tabular">
						{body.basin ? basinName(body.basin, $locale) : archetypeLabel(body.sceneArchetype, body.type, $locale)} · {depthSummaryLabel(
							body.maxDepthM,
							body.maxDepthCorroborated,
							$locale
						)}
					</p>
					{#if twin}
						<span class="sr-only" data-testid="home-twin-badge-{body.id}">
							{twinArchetypeLabel(twin.archetype ?? 'lake', $locale)} · {twinRepresentationLabelFor(twin.representation_mode, $locale)}
						</span>
					{/if}
				</div>
			</div>
			<span class="home-card-foot card-cta">
				<span>{messages['home.cardCta']}</span>
			</span>
		</a>
	</li>
{/snippet}

<main class="discover nv-root lg-page" data-testid="home-discover">
	<section class="home-hero hero" aria-labelledby="home-title">
		<h1 id="home-title" class="lg-display" data-testid="home-title">
			{messages['home.titleLead']}<br />{messages['home.titleTail']}
		</h1>
		<p class="home-sub lede nv-body-copy">
			{messages['home.subtitle']}
		</p>
		<div class="home-ctas hero-actions">
			<a class="lg-pill-primary" href="/ikiz" data-testid="home-cta-twin">
				<span>{messages['home.ctaTwin']}</span>
			</a>
			<a class="lg-pill-glass" href="/harita" data-testid="home-cta-map">
				<span class="lg-sheen" aria-hidden="true"></span>
				<span>{messages['home.ctaMap']}</span>
			</a>
		</div>
		{#if summary?.counts}
			<ul class="home-stats hero-stats lg-tabular" aria-label={messages['home.statsAria']}>
				<li class="home-stat">
					<strong class="stat-value nv-mono">{formatInteger(twinCatalog?.lakes.length ?? 0, $locale)}</strong>
					<span class="stat-label">{messages['home.statTwins']}</span>
				</li>
				<li class="home-stat">
					<strong class="stat-value nv-mono">{formatInteger(summary.counts.observations ?? 0, $locale)}</strong>
					<span class="stat-label">{messages['home.statObservations']}</span>
				</li>
				<li class="home-stat">
					<strong class="stat-value nv-mono">{formatInteger(summary.counts.articles ?? 0, $locale)}</strong>
					<span class="stat-label">{messages['home.statArticles']}</span>
				</li>
			</ul>
		{/if}
	</section>

	<div data-testid="home-cards">
		<section class="lg-container home-bento" aria-label={messages['home.featuredAria']}>
			<div class="showcase" data-testid="home-showcase">
				<h2 id="showcase-title" class="sr-only">{messages['home.showcaseTitle']}</h2>
				{#if loading}
					<div class="home-cards cards" aria-busy="true">
						{#each [0, 1, 2] as i (i)}
							<div class="lg-glass-card lg-surface home-card skeleton" aria-hidden="true">
								<span></span><span></span><span></span>
							</div>
						{/each}
						<p role="status" class="state-note">{messages['home.loading']}</p>
					</div>
				{:else if failed}
					<p class="state-note error" role="alert" data-testid="home-showcase-error">
						{messages['home.loadError']}
						<a class="nv-link" href="/harita">{messages['home.loadErrorLink']}</a>
					</p>
				{:else if bodies.length === 0}
					<p class="state-note" data-testid="home-showcase-empty">
						{messages['home.empty']} <a class="nv-link" href="/harita">{messages['home.emptyLink']}</a> {messages['home.emptyTail']}
					</p>
				{:else}
					<ul class="home-cards cards">
						{#each bodies.slice(0, 3) as body, i (body.id)}
							{@render bodyCard(body, i)}
						{/each}
					</ul>
				{/if}
			</div>

			<aside class="home-evidence lg-surface" aria-label={messages['home.evidenceAria']} data-testid="home-evidence-card">
				<span class="lg-sheen" aria-hidden="true"></span>
				<div class="ev-top d-top">
					<div>
						<h2 class="ev-lake d-lake" data-testid="home-evidence-lake">{evidenceTitle}</h2>
						<p class="ev-meta d-depth" data-testid="home-evidence-sub">{evidenceSub}</p>
					</div>
					<span class="lg-badge lg-badge--obs status-pill">
						<ShieldCheck size={12} strokeWidth={2.1} aria-hidden="true" />
						<span>{formatMessage('home.evidenceBadge', $locale, { count: formatInteger(evidenceSourceCount, $locale) })}</span>
					</span>
				</div>
				<blockquote class="ev-quote d-quote" data-testid="home-evidence-quote">“{evidenceQuote}”</blockquote>
				<p class="ev-cite d-cite lg-tabular" data-testid="home-evidence-cite">{evidenceCite}</p>
				<div class="ev-actions d-actions">
					{#if evidencePdf}
						<a class="lg-pill-primary d-btn d-btn-p" href={evidencePdf} target="_blank" rel="noopener noreferrer" data-testid="home-evidence-pdf">
							<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5L14.5 2z"/><polyline points="14 2 14 8 20 8"/></svg>
							<span>{messages['home.evidencePdf']}</span>
						</a>
					{:else}
						<a class="lg-pill-primary d-btn d-btn-p" href="/sular/1" data-testid="home-evidence-pdf"><span>{messages['home.evidencePdf']}</span></a>
					{/if}
					{#if evidenceArticle}
						<a class="lg-pill-glass d-btn d-btn-s" href={evidenceArticle} target="_blank" rel="noopener noreferrer" data-testid="home-evidence-article">
							<span class="lg-sheen" aria-hidden="true"></span>
							<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg>
							<span>{messages['home.evidenceArticle']}</span>
						</a>
					{:else}
						<a class="lg-pill-glass d-btn d-btn-s" href="/sular/1" data-testid="home-evidence-article"><span>{messages['home.evidenceArticle']}</span></a>
					{/if}
				</div>
			</aside>
		</section>

		<section class="lg-container below-fold" aria-label={messages['home.belowAria']}>
			{#if bodies.length > 3}
				<ul class="home-cards cards cards-extra">
					{#each bodies.slice(3) as body, i (body.id)}
						{@render bodyCard(body, i + 3)}
					{/each}
				</ul>
			{/if}
			{#if twinCatalog}
				<section class="twin-strip lg-surface" aria-labelledby="home-twin-strip-title" data-testid="home-twin-strip">
					<div class="twin-strip-head">
						<h2 id="home-twin-strip-title" class="lg-display">{messages['home.twinCatalogTitle']}</h2>
					</div>
					<p class="twin-strip-summary" data-testid="home-twin-summary">{#each TWIN_ARCHETYPES as archetype, i (archetype)}<a href="/ikiz?archetype={archetype}" data-testid="home-twin-arch-{archetype}">{formatInteger(twinCounts?.[archetype] ?? 0, $locale)} {shortArchetype(archetype)}</a>{#if i < TWIN_ARCHETYPES.length - 1}<span class="twin-sep" aria-hidden="true">{' · '}</span>{/if}{/each}</p>
					<a class="nv-link twin-strip-all" href="/ikiz" data-testid="home-twin-strip-all">
						{messages['home.allTwins']}
					</a>
				</section>
			{/if}

			<p class="paths">
				<a class="nv-link" href="/ikiz"
					><Boxes size={14} strokeWidth={1.75} aria-hidden="true" />{messages['home.allTwins']}</a
				>
				<a class="nv-link" href="/harita"
					><MapIcon size={14} strokeWidth={1.75} aria-hidden="true" />{messages['home.pathMap']}</a
				>
				<a class="nv-link" href="/karsilastir"
					><GitCompareArrows size={14} strokeWidth={1.75} aria-hidden="true" />{messages['home.pathCompare']}</a
				>
				<a class="nv-link" href="/atlas" data-testid="home-cta-atlas"
					><BookOpen size={14} strokeWidth={1.75} aria-hidden="true" />{messages['home.pathAtlas']}</a
				>
			</p>
		</section>
	</div>

	<section
		class="lg-container map-section"
		aria-labelledby="home-map-title"
		data-testid="home-map-section"
		bind:this={mapSectionEl}
	>
		<div class="section-head">
			<div>
				<p class="nv-caps lg-kicker">{messages['home.mapKicker']}</p>
				<h2 id="home-map-title" class="lg-display">{messages['home.mapTitle']}</h2>
			</div>
			<p class="section-note">
				{messages['home.mapNote']}
			</p>
		</div>
		<div class="map-frame">
			{#if AtlasComponent}
				<AtlasComponent embedded />
			{:else if mapLoadFailed}
				<div class="map-skeleton map-skeleton--error" data-testid="home-map-error" role="alert">
					<p>{messages['home.mapError']}</p>
					<button type="button" class="lg-pill-primary" onclick={() => loadAtlas()}>{messages['home.retry']}</button>
					<a class="nv-link" href="/harita">{messages['home.goMap']}</a>
				</div>
			{:else}
				<div class="map-skeleton" data-testid="home-map-skeleton" role="status" aria-busy="true">
					<span class="sr-only">{messages['home.mapLoading']}</span>
					<span class="map-skeleton-pill" aria-hidden="true"></span>
				</div>
			{/if}
		</div>
	</section>

	<section class="lg-container proof" aria-labelledby="proof-title">
		<p class="lg-kicker fx-kicker">
			<ShieldCheck size={13} strokeWidth={1.75} aria-hidden="true" />
			{messages['home.proofKicker']}
		</p>
		<h2 id="proof-title" class="lg-display">{messages['home.proofTitle']}</h2>
		<div class="proof-grid">
			<article class="lg-glass-card lg-surface proof-card">
				<span class="proof-icon" aria-hidden="true"><Link size={18} strokeWidth={1.6} /></span>
				<h3>{messages['home.proof1Title']}</h3>
				<p>
					{messages['home.proof1Body']}
				</p>
			</article>
			<article class="lg-glass-card lg-surface proof-card">
				<span class="proof-icon" aria-hidden="true"><Scale size={18} strokeWidth={1.6} /></span>
				<h3>{messages['home.proof2Title']}</h3>
				<p>
					{messages['home.proof2Body']}
				</p>
			</article>
			<article class="lg-glass-card lg-surface proof-card">
				<span class="proof-icon" aria-hidden="true"><ShieldCheck size={18} strokeWidth={1.6} /></span>
				<h3>{messages['home.proof3Title']}</h3>
				<p>
					{messages['home.proof3Body']}
				</p>
			</article>
		</div>
	</section>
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
	.discover {
		min-height: 100dvh;
		background: transparent;
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
		padding-bottom: 64px;
	}
	.home-hero {
		position: relative;
		z-index: 2;
		width: min(760px, calc(100% - 32px));
		margin: 44px auto 0;
		text-align: center;
		display: flex;
		flex-direction: column;
		align-items: center;
	}
	.home-hero h1 {
		font-size: clamp(2.25rem, 4.6vw, 4rem);
		margin: 0;
	}
	.home-sub {
		margin: 18px 0 0;
		max-width: 580px;
		font-size: clamp(1rem, 1.3vw, 1.125rem);
		line-height: 1.55;
		color: var(--lg-text-2);
		text-shadow: var(--lg-text-shadow-hero);
	}
	.home-ctas {
		display: flex;
		flex-wrap: wrap;
		justify-content: center;
		gap: 14px;
		margin-top: 28px;
	}
	.home-ctas .lg-pill-primary,
	.home-ctas .lg-pill-glass {
		padding: 0 22px;
		font-size: 14px;
	}
	.home-stats {
		list-style: none;
		margin: 24px 0 0;
		padding: 0;
		display: flex;
		flex-wrap: wrap;
		justify-content: center;
		gap: 12px 32px;
	}
	.home-stat {
		display: inline-flex;
		align-items: baseline;
		gap: 6px;
	}
	.home-stat strong {
		font-size: 18px;
		font-weight: 600;
		color: var(--lg-text-1);
	}
	.home-stat span {
		font-size: 13.5px;
		color: var(--lg-text-muted);
	}
	.home-bento {
		margin-top: 52px;
		display: grid;
		grid-template-columns: minmax(0, 724px) minmax(0, 432px);
		gap: 24px;
		align-items: stretch;
	}
	.showcase {
		min-width: 0;
	}
	.home-cards {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 18px;
	}
	.home-card-wrap {
		min-width: 0;
	}
	.home-card {
		min-height: 282px;
		justify-content: space-between;
		padding: 18px 18px 16px;
		gap: 10px;
		transition: transform var(--lg-dur-med) var(--lg-ease-spring),
			box-shadow var(--lg-dur-med) var(--lg-ease-spring);
	}
	.home-card-top {
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.contour-box {
		width: 100%;
		height: 64px;
		color: var(--lg-contour);
		flex: none;
	}
	.contour-box svg {
		width: 100%;
		height: 100%;
		display: block;
	}
	.home-card-meta {
		display: flex;
		flex-direction: column;
		gap: 6px;
		margin-top: 4px;
	}
	.home-card-title {
		margin: 0;
		font-size: 19px;
		font-weight: 600;
		line-height: 1.18;
		letter-spacing: -0.02em;
		color: var(--lg-text-1);
	}
	.home-card-sub {
		margin: 0;
		font-size: 12.5px;
		line-height: 1.38;
		color: var(--lg-text-muted);
	}
	.home-card-foot,
	.card-cta {
		margin-top: auto;
		padding-top: 12px;
		border-top: 1px solid var(--lg-divider);
		display: flex;
		justify-content: space-between;
		align-items: center;
		font-size: 13px;
		font-weight: 600;
		color: var(--lg-text-1);
	}
	.home-evidence {
		min-height: 282px;
		border-radius: var(--lg-radius-drawer);
		padding: 22px 24px 20px;
		display: flex;
		flex-direction: column;
		justify-content: space-between;
		gap: 12px;
		background: var(--lg-glass-drawer-fill);
	}
	.ev-top {
		display: flex;
		justify-content: space-between;
		align-items: flex-start;
		gap: 10px;
	}
	.ev-lake {
		margin: 0;
		font-size: 21px;
		font-weight: 600;
		letter-spacing: -0.02em;
		color: var(--lg-text-1);
	}
	.ev-meta {
		margin: 3px 0 0;
		font-size: 12.5px;
		color: var(--lg-text-muted);
	}
	.ev-quote {
		margin: 0;
		font-size: 14px;
		line-height: 1.5;
		color: var(--lg-text-2);
		padding: 12px 14px;
		border-radius: var(--lg-radius-sm);
		background: var(--lg-glass-inset-bg);
	}
	.ev-cite {
		margin: 0;
		font-size: 12px;
		color: var(--lg-text-muted);
	}
	.ev-actions {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 10px;
	}
	.ev-actions .lg-pill-primary,
	.ev-actions .lg-pill-glass {
		padding: 0 12px;
		font-size: 13px;
		width: 100%;
	}
	.below-fold {
		margin-top: 64px;
		content-visibility: auto;
		contain-intrinsic-size: auto 560px;
	}
	.cards-extra {
		margin-bottom: 34px;
	}
	.twin-strip {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 8px 20px;
		padding: 16px 20px;
		border-radius: var(--lg-radius-card);
	}
	.twin-strip-head h2 {
		margin: 0;
		font-size: 18px;
	}
	.twin-strip-summary {
		margin: 0;
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 2px 4px;
		font-size: 13px;
		color: var(--lg-text-2);
	}
	.twin-strip-summary a {
		display: inline-flex;
		align-items: center;
		min-height: 44px;
		padding: 0 12px;
		color: var(--lg-text-1);
		text-decoration: none;
		border-radius: 9999px;
		background: var(--lg-glass-inset-bg);
		font-size: 12.5px;
	}
	.twin-strip-summary a:hover {
		background: var(--lg-glass-row-hover);
	}
	.twin-sep {
		color: var(--lg-text-muted);
	}
	.twin-strip-all {
		min-height: 44px;
		display: inline-flex;
		align-items: center;
		margin-left: auto;
		font-size: 13px;
		color: var(--lg-text-1);
	}
	.paths {
		display: flex;
		flex-wrap: wrap;
		gap: 4px 18px;
		margin: 14px 0 0;
		font-size: 13px;
	}
	.paths .nv-link {
		min-height: 44px;
		display: inline-flex;
		align-items: center;
		gap: 6px;
		text-decoration: none;
		color: var(--lg-text-1);
	}
	.paths .nv-link:hover {
		text-decoration: underline;
	}
	.section-head {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		align-items: flex-end;
		gap: 4px 14px;
		margin-bottom: 14px;
	}
	.section-head h2 {
		font-size: clamp(1.5rem, 2.4vw, 2rem);
		margin: 6px 0 0;
	}
	.section-note {
		max-width: 46ch;
		flex: 1 1 240px;
		margin: 0;
		font-size: 13px;
		line-height: 1.5;
		color: var(--lg-text-2);
	}
	.state-note {
		margin: 12px 0 0;
		padding: 14px;
		border: 1px dashed var(--lg-divider);
		border-radius: 14px;
		font-size: 14px;
		color: var(--lg-text-2);
	}
	.state-note.error {
		color: var(--lg-badge-con-fg);
		background: var(--lg-conflict-card-bg);
		border-color: var(--lg-badge-con-rim);
	}
	.skeleton {
		pointer-events: none;
	}
	.skeleton span {
		display: block;
		height: 18px;
		border-radius: 10px;
		background: var(--lg-glass-inset-bg);
	}
	.map-section {
		position: relative;
		z-index: 2;
		margin-top: 52px;
		content-visibility: auto;
		contain-intrinsic-size: auto 640px;
	}
	.map-frame {
		position: relative;
		border-radius: var(--lg-radius-card);
		overflow: hidden;
	}
	/* Height-matched glass skeleton: identical box to .atlas.embedded so the
	   lazy MapLibre import causes zero CLS. */
	.map-skeleton {
		position: relative;
		height: clamp(340px, 49vh, 470px);
		display: flex;
		align-items: center;
		justify-content: center;
		gap: 12px;
		padding: 20px;
		border-radius: inherit;
		background: var(--lg-glass-fill);
		color: var(--lg-text-2);
	}
	.map-skeleton-pill {
		position: absolute;
		left: 14px;
		top: 14px;
		width: min(330px, calc(100% - 28px));
		height: 150px;
		border-radius: var(--lg-radius-card);
		background: var(--lg-glass-drawer-fill);
		box-shadow: var(--lg-shadow);
	}
	.map-skeleton--error {
		flex-wrap: wrap;
		text-align: center;
	}
	.map-frame :global(.atlas.embedded) {
		height: clamp(340px, 49vh, 470px);
	}
	.proof {
		margin-top: 0;
		padding-top: clamp(44px, 5vw, 72px);
		content-visibility: auto;
		contain-intrinsic-size: auto 460px;
	}
	.proof h2 {
		font-size: clamp(1.9rem, 3vw, 2.7rem);
		margin: 8px 0 24px;
	}
	.proof-grid {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 16px;
	}
	.proof-card {
		padding: 22px;
		border-radius: var(--lg-radius-card);
	}
	.proof-icon {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 36px;
		height: 36px;
		margin-bottom: 10px;
		border-radius: 50%;
		color: var(--lg-text-1);
		background: var(--lg-glass-inset-bg);
	}
	.proof-card h3 {
		font-family: var(--lg-font-display);
		font-size: 1.3rem;
		font-weight: 400;
		margin: 0 0 6px;
		color: var(--lg-text-1);
	}
	.proof-card p {
		margin: 0;
		font-size: 14px;
		line-height: 1.6;
		color: var(--lg-text-2);
	}
	@media (max-width: 1040px) {
		.home-bento {
			grid-template-columns: 1fr;
		}
	}
	@media (max-width: 720px) {
		.home-cards,
		.proof-grid {
			grid-template-columns: 1fr;
		}
		.home-bento {
			margin-top: 28px;
			gap: 14px;
		}
		.home-hero {
			margin-top: 20px;
		}
		.home-ctas {
			width: 100%;
			flex-direction: column;
		}
		.home-ctas a {
			width: 100%;
		}
		.home-evidence {
			padding: 20px;
		}
		.twin-strip-all {
			margin-left: 0;
		}
		.map-frame :global(.atlas.embedded),
		.map-skeleton {
			height: 60dvh;
			min-height: 360px;
		}
	}
	@media (max-width: 640px) {
		.home-cards {
			grid-template-columns: 1fr;
			gap: 12px;
		}
		.home-card {
			min-height: 206px;
		}
		.ev-actions {
			grid-template-columns: 1fr;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.home-card {
			transition: none;
		}
		.home-card:hover {
			transform: none;
		}
	}
	@media (forced-colors: active) {
		.home-card,
		.proof-card,
		.map-frame,
		.home-evidence {
			background: Canvas;
			color: CanvasText;
			border: 2px solid ButtonText;
		}
	}
</style>
