<script lang="ts">
	import { onMount } from 'svelte';
	import { CircleCheck, Grid2x2, Info, TriangleAlert } from '@lucide/svelte';
	import { DESIGN_ICONS } from '$lib/icons';
	import {
		TWIN_ARCHETYPES,
		loadTwinCatalog,
		twinArchetypeLabel,
		twinArchetypePluralLabel,
		twinRepresentationLabelFor,
		type TwinArchetype,
		type TwinCatalog
	} from '$lib/twinSchema';
	import {
		catalogBathymetryLabel,
		catalogDepthDivergenceLabel,
		catalogEvidenceBadgeLabel,
		catalogEvidenceStatus,
		catalogObservationCountLabel,
		catalogProvenanceLabel,
		fmtNumber
	} from '$lib/twinEvidence';
	import { parseTwinArchetypeFilter } from '$lib/twinRoutes';
	import { layerLabel } from '$lib/copy';
	import { dictionaryFor, formatInteger, formatMessage, locale } from '$lib/i18n';

	/**
	 * `/ikiz` discovery index: reads the static `/twin/manifest.json` catalog
	 * once on mount and lists every generated lake twin with its honest
	 * bathymetry/entity/provenance summary. An optional `?archetype=` query
	 * (lake|reservoir|wetland|river|sea) pre-selects that filter tab; unknown
	 * values fail closed to all twins. No runtime API or external network
	 * calls; links route to `/ikiz/[id]`.
	 */
	const messages = $derived(dictionaryFor($locale));
	let catalog = $state<TwinCatalog | null>(null);
	let loading = $state(true);
	let errorMessage = $state('');
	let activeFilter = $state<'all' | TwinArchetype>('all');
	let loadSeq = 0;

	const catalogCounts = $derived.by(() => {
		const counts: Record<TwinArchetype, number> = {
			lake: 0,
			reservoir: 0,
			wetland: 0,
			river: 0,
			sea: 0
		};
		for (const lake of catalog?.lakes ?? []) {
			const archetype = (lake.archetype ?? 'lake') as TwinArchetype;
			counts[archetype] = (counts[archetype] ?? 0) + 1;
		}
		return counts;
	});
	const visibleLakes = $derived(
		catalog
			? activeFilter === 'all'
				? catalog.lakes
				: catalog.lakes.filter((lake) => (lake.archetype ?? 'lake') === activeFilter)
			: []
	);
	const ARCHETYPE_ICONS = DESIGN_ICONS.archetypes;
	const filterTabs = $derived([
		{ id: 'all' as const, label: `${messages['map.all']} (${formatInteger(catalog?.lakes.length ?? 0, $locale)})`, icon: Grid2x2 },
		...TWIN_ARCHETYPES.map((archetype) => ({
			id: archetype,
			label: `${twinArchetypePluralLabel(archetype, $locale)} (${formatInteger(catalogCounts[archetype], $locale)})`,
			icon: ARCHETYPE_ICONS[archetype]
		}))
	]);

	async function loadCatalog(): Promise<void> {
		const seq = ++loadSeq;
		loading = true;
		errorMessage = '';
		try {
			const loaded = await loadTwinCatalog();
			if (seq !== loadSeq) return;
			catalog = loaded;
		} catch (error) {
			if (seq !== loadSeq) return;
			errorMessage =
				error instanceof Error ? error.message : messages['lake.catalogError'];
		} finally {
			if (seq === loadSeq) loading = false;
		}
	}

	onMount(() => {
		const requested = parseTwinArchetypeFilter(
			new URLSearchParams(window.location.search).get('archetype')
		);
		if (requested) activeFilter = requested;
		void loadCatalog();
	});
</script>

<svelte:head>
	<title>{messages['doc.twins.title']}</title>
	<meta
		name="description"
		content={messages['doc.twins.description']}
	/>
</svelte:head>

<main
	class="catalog-page nv-root lg-page"
	data-testid="twin-catalog-page"
	data-load-state={loading ? 'loading' : errorMessage ? 'error' : 'ready'}
>
	<div class="lg-container">
		<header class="catalog-header ikiz-hero">
			<p class="lg-kicker">{messages['twins.kicker']} · {formatInteger(catalog?.lakes.length ?? 52, $locale)} {messages['twins.waterBodies']}</p>
			<h1 class="lg-display" data-testid="twin-catalog-title">{messages['twins.title']}</h1>
			<p class="catalog-lede">
				{messages['twins.lede']}
			</p>
			{#if catalog}
				<p class="catalog-count nv-mono" data-testid="twin-catalog-count">
					{formatMessage('twins.count', $locale, { count: formatInteger(catalog.lakes.length, $locale) })}
				</p>
			{/if}
			<p class="sr-only">{messages['twins.descriptionSr']}</p>
		</header>

		{#if loading}
			<p class="catalog-state" role="status" data-testid="twin-catalog-loading">
				{messages['twins.loading']}
			</p>
		{:else if errorMessage}
			<section class="catalog-state-card" role="alert" data-testid="twin-catalog-error">
				<h2>{messages['twins.loadError']}</h2>
				<p class="nv-mono">{errorMessage}</p>
				<button type="button" class="lg-pill-primary catalog-retry" onclick={() => void loadCatalog()}>
					{messages['home.retry']}
				</button>
			</section>
		{:else if catalog}
			<section aria-labelledby="twin-catalog-list-h" data-testid="twin-catalog-section">
				<div class="ikiz-dock-wrap">
					<div
						class="lg-filter-dock lg-surface"
						role="group"
						aria-label={messages['twins.filterAria']}
						data-testid="twin-catalog-filters"
					>
						{#each filterTabs as tab (tab.id)}
							{@const TabIcon = tab.icon}
							<button
								type="button"
								class="lg-pill-glass catalog-filter"
								class:is-active={activeFilter === tab.id}
								class:active={activeFilter === tab.id}
								aria-pressed={activeFilter === tab.id}
								data-testid="twin-catalog-filter-{tab.id}"
								onclick={() => (activeFilter = tab.id)}
							>
								<span class="lg-sheen" aria-hidden="true"></span>
								<TabIcon size={14} strokeWidth={1.75} aria-hidden="true" /><span>{tab.label}</span>
							</button>
						{/each}
					</div>
				</div>
				<h2 id="twin-catalog-list-h" class="sr-only">
					{activeFilter === 'all'
						? messages['twins.allTwins']
						: twinArchetypePluralLabel(activeFilter, $locale)} ({formatInteger(visibleLakes.length, $locale)})
				</h2>
				<ul class="catalog-list ikiz-grid" data-testid="twin-catalog-list">
					{#each visibleLakes as lake (lake.water_body_id)}
						{@const archetype = (lake.archetype ?? 'lake') as TwinArchetype}
						{@const representationLabel =
							twinRepresentationLabelFor(lake.representation_mode, $locale)}
						{@const evidenceStatus = catalogEvidenceStatus(lake)}
						<li>
							<a
								class="lg-glass-card lg-surface ikiz-card catalog-card catalog-card--{archetype}"
								href="/ikiz/{lake.water_body_id}"
								data-testid="twin-catalog-link-{lake.water_body_id}"
								aria-label={formatMessage('twins.openAria', $locale, { name: lake.name, archetype: twinArchetypeLabel(archetype, $locale), representation: representationLabel })}
							>
								<span class="lg-sheen" aria-hidden="true"></span>
								<div class="ikiz-card-main">
									<div class="ikiz-head catalog-card-head">
										<span
											class="lg-badge catalog-badge catalog-badge--status {evidenceStatus === 'contradiction'
												? 'lg-badge--con'
												: evidenceStatus === 'model'
													? 'lg-badge--sim'
													: 'lg-badge--obs'}"
											data-testid="twin-catalog-evidence-{lake.water_body_id}"
										>
											{#if evidenceStatus === 'contradiction'}
												<TriangleAlert size={12} strokeWidth={2} aria-hidden="true" />
											{:else if evidenceStatus === 'model'}
												<Info size={12} strokeWidth={2} aria-hidden="true" />
											{:else}
												<CircleCheck size={12} strokeWidth={2.1} aria-hidden="true" />
											{/if}
											<span>{catalogEvidenceBadgeLabel(lake, $locale)}</span>
										</span>
										<span
											class="lg-mono catalog-card-observations"
											data-testid="twin-catalog-observations-{lake.water_body_id}"
											>{catalogObservationCountLabel(lake, $locale)}</span
										>
									</div>
									<div class="ikiz-contour catalog-contour">
										<svg viewBox="0 0 240 68" fill="none" preserveAspectRatio="none" aria-hidden="true">
											{#if lake.water_body_id % 3 === 0}
												<path d="M-8 50 C40 16, 98 60, 152 24 C194 -2, 224 40, 250 20" stroke="currentColor" stroke-width="1" opacity="0.30" />
												<path d="M-8 60 C44 30, 106 66, 160 36 C198 14, 228 48, 250 34" stroke="currentColor" stroke-width="0.9" opacity="0.20" />
												<ellipse cx="132" cy="34" rx="54" ry="15" stroke="currentColor" stroke-width="0.9" opacity="0.22" />
											{:else if lake.water_body_id % 3 === 1}
												<ellipse cx="120" cy="35" rx="86" ry="22" stroke="currentColor" stroke-width="0.95" opacity="0.26" />
												<ellipse cx="120" cy="35" rx="58" ry="15" stroke="currentColor" stroke-width="0.9" opacity="0.20" />
												<ellipse cx="120" cy="35" rx="32" ry="8" stroke="currentColor" stroke-width="0.85" opacity="0.15" />
												<path d="M-8 14 C68 4, 174 20, 248 10" stroke="currentColor" stroke-width="0.8" opacity="0.15" />
											{:else}
												<path d="M-8 38 C54 34, 118 46, 176 36 C208 30, 232 38, 248 34" stroke="currentColor" stroke-width="1" opacity="0.28" />
												<path d="M-8 50 C58 48, 128 56, 190 48 C218 44, 238 50, 248 48" stroke="currentColor" stroke-width="0.9" opacity="0.19" />
												<path d="M-8 24 C66 20, 134 30, 196 22 C222 18, 238 24, 248 22" stroke="currentColor" stroke-width="0.8" opacity="0.15" />
											{/if}
										</svg>
									</div>
									<h3 class="ikiz-name">{lake.name}</h3>
									<p class="ikiz-basin">
										<span class="lg-badge lg-badge--sim catalog-badge catalog-badge--archetype" data-testid="twin-catalog-archetype-{lake.water_body_id}"
											>{twinArchetypeLabel(archetype, $locale)}</span
										>
										· <span class="lg-mono" data-testid="twin-catalog-representation-{lake.water_body_id}">{representationLabel}</span>
										· {formatMessage('twins.entityMarkers', $locale, { count: fmtNumber(lake.entity_count) })}
									</p>
									<span class="sr-only" data-testid="twin-catalog-entities-{lake.water_body_id}">{formatMessage('twins.entityMarkers', $locale, { count: fmtNumber(lake.entity_count) })}</span>
									{#if lake.depth_divergence_flagged && lake.depth_divergence}
										<p
											class="catalog-card-divergence lg-conflict-note"
											data-testid="twin-catalog-divergence-{lake.water_body_id}"
										>
											{catalogDepthDivergenceLabel(lake, $locale)}
										</p>
									{/if}
									<details class="catalog-card-details">
										<summary>{messages['twins.detailsSummary']}</summary>
										<span class="catalog-card-row">
											<span class="catalog-card-label">{messages['twins.evidenceLabel']}</span>
											<span class="catalog-card-value">{catalogProvenanceLabel(lake, $locale)}</span>
										</span>
										<span class="catalog-card-row">
											<span class="catalog-card-label">{messages['twins.layersLabel']}</span>
											<span class="catalog-card-value">{formatMessage('twins.layersValue', $locale, { count: lake.provenance_layers.length, layers: lake.provenance_layers.length > 0 ? lake.provenance_layers.map((layer) => layerLabel(layer, $locale)).join(' · ') : messages['common.missingValue'] })}</span>
										</span>
									</details>
								</div>
								<div class="ikiz-metrics catalog-summary">
									<div>
										<span class="ikiz-kv-label">{messages['twins.depthLabel']}</span>
										<span class="ikiz-kv-val" data-testid="twin-catalog-bathymetry-{lake.water_body_id}">{catalogBathymetryLabel(lake, $locale)}</span>
									</div>
									<span class="ikiz-cta catalog-card-cta" aria-hidden="true"><span>{messages['twins.openTwin']}</span></span>
								</div>
							</a>
						</li>
					{/each}
				</ul>
			</section>
		{/if}
	</div>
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
	.catalog-page {
		min-height: 100dvh;
		background: transparent;
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
		padding-bottom: 64px;
	}
	.ikiz-hero {
		text-align: center;
		max-width: 720px;
		margin: 18px auto 20px;
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 10px;
	}
	.ikiz-hero h1 {
		font-size: clamp(2rem, 3.8vw, 3.1rem);
		margin: 0;
	}
	.catalog-lede {
		margin: 0;
		font-size: 15.5px;
		line-height: 1.5;
		color: var(--lg-text-2);
	}
	.catalog-count {
		margin: 0;
		font-size: 11.5px;
		color: var(--lg-text-muted);
	}
	.ikiz-dock-wrap {
		display: flex;
		justify-content: center;
		margin-bottom: 22px;
	}
	.catalog-filters {
		max-width: 100%;
	}
	.catalog-filter {
		min-width: 44px;
		min-height: 44px;
		padding: 0 16px;
		font-size: 13px;
	}
	.catalog-card-row {
		border-radius: var(--lg-radius-sm);
	}
	.ikiz-card {
		background: var(--lg-glass-nav-fill);
	}
	.catalog-filter :global(svg) {
		flex: none;
	}
	.ikiz-grid,
	.catalog-list {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 18px;
	}
	.catalog-list li {
		min-width: 0;
		/* Issue #145: 52 simultaneous glass cards only paint when near the
		   viewport; intrinsic size keeps the scrollbar stable. */
		content-visibility: auto;
		contain-intrinsic-size: auto 248px;
	}
	.ikiz-card {
		min-height: 236px;
		justify-content: space-between;
		padding: 18px 20px 16px;
		height: 100%;
	}
	.ikiz-card-main {
		display: flex;
		flex-direction: column;
		gap: 2px;
		min-width: 0;
	}
	.ikiz-head {
		display: flex;
		justify-content: space-between;
		align-items: center;
		gap: 8px;
	}
	.catalog-card-id,
	.catalog-card-observations {
		font-size: 11px;
		color: var(--lg-text-muted);
		white-space: nowrap;
	}
	.ikiz-contour {
		width: 100%;
		height: 50px;
		color: var(--lg-contour);
		margin-top: 8px;
	}
	.ikiz-contour svg {
		width: 100%;
		height: 100%;
		display: block;
	}
	.ikiz-name {
		margin: 0;
		font-size: 20px;
		font-weight: 600;
		letter-spacing: -0.02em;
		line-height: 1.18;
		color: var(--lg-text-1);
	}
	.ikiz-basin {
		margin: 2px 0 0;
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 5px;
		font-size: 12.5px;
		color: var(--lg-text-muted);
	}
	.catalog-card-divergence {
		margin: 8px 0 0;
		padding: 10px 12px;
		font-size: 11.5px;
		line-height: 1.4;
	}
	.catalog-card-details {
		margin-top: 6px;
		font-size: 12px;
		color: var(--lg-text-2);
	}
	.catalog-card-details summary {
		min-height: 44px;
		display: flex;
		align-items: center;
		cursor: pointer;
		color: var(--lg-text-muted);
	}
	.catalog-card-row {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		margin-top: 4px;
	}
	.catalog-card-label {
		color: var(--lg-text-muted);
		font-size: 11px;
		letter-spacing: 0.04em;
		text-transform: uppercase;
	}
	.catalog-card-value {
		color: var(--lg-text-2);
		overflow-wrap: anywhere;
	}
	.ikiz-metrics {
		margin-top: auto;
		padding-top: 12px;
		border-top: 1px solid var(--lg-divider);
		display: flex;
		justify-content: space-between;
		align-items: flex-end;
		gap: 10px;
	}
	.ikiz-kv-label {
		font-family: var(--lg-font-mono);
		font-size: 10px;
		letter-spacing: 0.08em;
		color: var(--lg-text-muted);
		display: block;
	}
	.ikiz-kv-val {
		font-family: var(--lg-font-mono);
		font-size: 14px;
		font-weight: 600;
		color: var(--lg-text-1);
	}
	.ikiz-cta {
		display: inline-flex;
		align-items: center;
		gap: 5px;
		font-size: 13px;
		font-weight: 600;
		color: var(--lg-text-1);
		white-space: nowrap;
	}
	.catalog-state {
		padding: 18px;
		border-radius: var(--lg-radius-md);
		background: var(--lg-glass-fill);
		color: var(--lg-text-2);
	}
	.catalog-state-card {
		padding: 18px;
		border-radius: var(--lg-radius-md);
		background: var(--lg-conflict-card-bg);
		color: var(--lg-conflict-text-2);
	}
	.catalog-state-card h2 {
		margin: 0 0 8px;
		font-family: var(--lg-font-display);
		font-weight: 400;
	}
	@media (max-width: 980px) {
		.ikiz-grid,
		.catalog-list {
			grid-template-columns: repeat(2, minmax(0, 1fr));
		}
	}
	@media (max-width: 640px) {
		.ikiz-grid,
		.catalog-list {
			grid-template-columns: 1fr;
		}
		.ikiz-hero h1 {
			font-size: 2.2rem;
		}
		.catalog-filter {
			padding: 0 12px;
			font-size: 12px;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.ikiz-card:hover {
			transform: none;
		}
	}
	@media (forced-colors: active) {
		.ikiz-card {
			background: Canvas;
			color: CanvasText;
			border: 2px solid ButtonText;
		}
	}
</style>
