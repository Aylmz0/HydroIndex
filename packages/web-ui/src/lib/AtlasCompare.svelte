<script lang="ts">
	import { onMount } from 'svelte';
	import { Boxes, ChartNoAxesColumn } from '@lucide/svelte';
	import { DESIGN_ICONS } from '$lib/icons';
	import {
		fetchAtlasCompare,
		fetchCoverage,
		fetchObservationRows,
		propertyLabel,
		TREND_PROPERTIES,
		waterBodyName,
		type AtlasCompareResponse,
		type CoverageResponse,
		type DrawerRequest
	} from '$lib/data';
	import {
		dictionaryFor,
		formatDecimal,
		formatInteger,
		formatMessage,
		locale
	} from '$lib/i18n';
	import EvidenceDrawer from '$lib/EvidenceDrawer.svelte';
	import { buildCompareQuery, parseIdList, queryParam } from '$lib/ux';
	import { loadTwinIdSet, waterBodyDefaultHref } from '$lib/twinRoutes';

	/**
	 * Multi-lake comparison (issue #50; issue #113 twin default): normalized observation-count
	 * indicator bars, per-unit min-max range bars (never an average),
	 * yearly count sparklines, source-density coverage and contradiction
	 * badges. Every bar/badge opens the provenance drawer with real rows.
	 * The whole view is bookmarkable: `?ids=…&prop=…` mirrors the selection
	 * and the active parameter.
	 */
	const messages = $derived(dictionaryFor($locale));
	const MapIcon = DESIGN_ICONS.navigation.atlas_map;
	const Sparkles = DESIGN_ICONS.evidence_drawer.sparkles_highlight;
	const TriangleExclamationPoint = DESIGN_ICONS.evidence_drawer.contradiction;
	let coverage = $state<CoverageResponse | null>(null);
	let selectedIds = $state<number[]>([]);
	let property = $state<string>('temperature');
	let byProp = $state<Record<string, AtlasCompareResponse>>({});
	let loading = $state(true);
	let compareLoading = $state(false);
	let failed = $state(false);
	let drawerRequest = $state<DrawerRequest | null>(null);
	let requestSeq = 0;
	let urlReady = $state(false);
	let twinIds = $state<ReadonlySet<number>>(new Set());

	function openDrawer(req: DrawerRequest): void {
		drawerRequest = req;
	}

	onMount(() => {
		void loadTwinIdSet().then((ids) => {
			twinIds = ids;
		});
		void (async () => {
			try {
				const cov = await fetchCoverage(24);
				coverage = cov;
				const known = new Set((cov.bodies ?? []).map((b) => b.id));
				const search = window.location.search;
				const fromUrl = parseIdList(queryParam(search, 'ids')).filter((id) => known.has(id));
				if (fromUrl.length >= 1) {
					selectedIds = fromUrl;
				} else {
					selectedIds = (cov.bodies ?? [])
						.filter((b) => (b.observation_count ?? 0) > 0)
						.slice(0, 3)
						.map((b) => b.id);
				}
				const requestedProp = queryParam(search, 'prop');
				if (requestedProp && (TREND_PROPERTIES as readonly string[]).includes(requestedProp)) {
					property = requestedProp;
				}
			} catch {
				failed = true;
			} finally {
				loading = false;
				urlReady = true;
			}
		})();
	});

	// Bookmarkable view state: keep ?ids=…&prop=… in sync without history spam.
	$effect(() => {
		if (!urlReady || typeof window === 'undefined') return;
		// Never rewrite another route's URL if this effect runs during navigation.
		if (window.location.pathname !== '/karsilastir') return;
		const next = `/karsilastir${buildCompareQuery(selectedIds, property)}`;
		if (`${window.location.pathname}${window.location.search}` !== next) {
			// Preserve SvelteKit's history state so browser Back restores the route.
			window.history.replaceState(window.history.state, '', next);
		}
	});

	$effect(() => {
		const ids = selectedIds;
		if (ids.length < 2) {
			byProp = {};
			return;
		}
		const seq = ++requestSeq;
		compareLoading = true;
		void (async () => {
			try {
				const entries = await Promise.all(
					TREND_PROPERTIES.map(
						async (p) => [p, await fetchAtlasCompare(ids, p)] as const
					)
				);
				if (seq === requestSeq) byProp = Object.fromEntries(entries);
			} catch {
				if (seq === requestSeq) byProp = {};
			} finally {
				if (seq === requestSeq) compareLoading = false;
			}
		})();
	});

	function toggleBody(id: number): void {
		if (selectedIds.includes(id)) {
			selectedIds = selectedIds.filter((x) => x !== id);
		} else if (selectedIds.length < 6) {
			selectedIds = [...selectedIds, id];
		}
	}

	const fmt = (n: number | null | undefined): string =>
		n == null
			? '—'
			: Number.isInteger(n)
				? formatInteger(n, $locale)
				: formatDecimal(n, $locale, { maximumFractionDigits: 2 });

	const bodyName = (id: number): string => {
		const body = coverage?.bodies?.find((b) => b.id === id);
		return body
			? waterBodyName(body, $locale)
			: formatMessage('lake.waterBodyFallback', $locale, { id });
	};

	const current = $derived(byProp[property] ?? null);
	const currentBodies = $derived(current?.bodies ?? []);

	const cellMap = $derived.by(() => {
		const map = new Map<string, NonNullable<CoverageResponse['cells']>[number]>();
		for (const c of coverage?.cells ?? []) map.set(`${c.water_body_id}:${c.property_key}`, c);
		return map;
	});

	/** Global [min,max] per unit across selected bodies for the current property. */
	const unitScales = $derived.by(() => {
		const scales: Record<string, { lo: number; hi: number }> = {};
		for (const b of currentBodies) {
			for (const f of b.facets) {
				if (f.min_value == null || f.max_value == null) continue;
				const s = scales[f.unit_si];
				if (!s) scales[f.unit_si] = { lo: f.min_value, hi: f.max_value };
				else {
					s.lo = Math.min(s.lo, f.min_value);
					s.hi = Math.max(s.hi, f.max_value);
				}
			}
		}
		return scales;
	});

	function barLeft(unit: string, min: number | null): number {
		const s = unitScales[unit];
		if (!s || min == null) return 0;
		const span = Math.max(1e-9, s.hi - s.lo);
		return Math.max(0, Math.min(100, ((min - s.lo) / span) * 100));
	}
	function barWidth(unit: string, min: number | null, max: number | null): number {
		const s = unitScales[unit];
		if (!s || min == null || max == null) return 0;
		const span = Math.max(1e-9, s.hi - s.lo);
		return Math.max(2, Math.min(100, ((max - min) / span) * 100));
	}

	function sparkPoints(years: { year: number; count: number }[]): string | null {
		const pts = years.filter((y) => y.count > 0).sort((a, b) => a.year - b.year);
		if (pts.length < 2) return null;
		const max = Math.max(...pts.map((y) => y.count));
		const xMin = pts[0].year;
		const xMax = pts[pts.length - 1].year;
		const span = Math.max(1, xMax - xMin);
		return pts
			.map(
				(p) =>
					`${(((p.year - xMin) / span) * 100).toFixed(1)},${(34 - (p.count / max) * 28).toFixed(1)}`
			)
			.join(' ');
	}

	/** Observation-count indicator matrix cell for body x property. */
	function indicator(prop: string, id: number): { n: number; papers: number; conflicts: number } {
		const found = byProp[prop]?.bodies?.find((b) => b.id === id);
		const facets = found?.facets ?? [];
		return {
			n: facets.reduce((a, f) => a + f.n, 0),
			papers: facets.reduce((a, f) => a + f.n_papers, 0),
			conflicts: facets.reduce((a, f) => a + f.contradiction_groups, 0)
		};
	}
	function maxIndicator(prop: string): number {
		return Math.max(1, ...selectedIds.map((id) => indicator(prop, id).n));
	}

	async function openRows(
		bodyId: number,
		prop: string,
		note: string,
		titlePrefix = ''
	): Promise<void> {
		const rows = await fetchObservationRows(bodyId, prop, 20, $locale);
		openDrawer({
			kind: 'rows',
			title: `${titlePrefix}${bodyName(bodyId)} · ${propertyLabel(prop, $locale)}`,
			rows,
			note
		});
	}
</script>

<main class="compare nv-root lg-page" data-testid="atlas-compare">
	<header class="cmp-head masthead">
		<p class="lg-kicker">{messages['compare.kicker']}</p>
		<h1 class="lg-display">{messages['compare.title']}</h1>
		<p class="lede">
			{messages['compare.lede']}
		</p>
		<nav class="nav" aria-label={messages['compare.navAria']}>
			<a class="lg-pill-glass" href="/ikiz"><Boxes size={14} strokeWidth={1.75} aria-hidden="true" /><span class="lg-sheen" aria-hidden="true"></span><span>{messages['map.navTwins']}</span></a>
			<a class="lg-pill-glass" href="/harita"><MapIcon size={14} strokeWidth={1.75} aria-hidden="true" /><span class="lg-sheen" aria-hidden="true"></span><span>{messages['nav.map']}</span></a>
			<a class="lg-pill-glass" href="/atlas"><ChartNoAxesColumn size={14} strokeWidth={1.75} aria-hidden="true" /><span class="lg-sheen" aria-hidden="true"></span><span>{messages['map.navOverview']}</span></a>
		</nav>
	</header>

	{#if loading}
		<p role="status" class="state">{messages['compare.loading']}</p>
	{:else if failed}
		<p role="alert" class="state">{messages['compare.failed']}</p>
	{:else}
		<section aria-labelledby="pick-h" class="cmp-selector lg-surface">
			<h2 id="pick-h" class="sr-only">{messages['compare.pickTitle']}</h2>
			<p class="lede small sr-only">{messages['compare.pickLede']}</p>
			<ul class="pick-list" aria-label={messages['compare.pickAria']}>
				{#each (coverage?.bodies ?? []).slice(0, 6) as body (body.id)}
					<li>
						<button
							type="button"
							class="pick"
							class:on={selectedIds.includes(body.id)}
							aria-pressed={selectedIds.includes(body.id)}
							disabled={!selectedIds.includes(body.id) && selectedIds.length >= 6}
							data-testid="compare-body-{body.id}"
							onclick={() => toggleBody(body.id)}
						>
							<span>{waterBodyName(body, $locale)}</span>
							<span class="note tabular">{formatMessage('common.rowMany', $locale, { count: formatInteger(body.observation_count ?? 0, $locale) })}</span>
						</button>
					</li>
				{/each}
			</ul>
			{#if selectedIds.length < 2}
				<p class="state" data-testid="compare-min-note">{messages['compare.minNote']}</p>
			{/if}
		</section>

		<section aria-labelledby="param-h" class="param-row">
			<h2 id="param-h" class="sr-only">{messages['compare.paramTitle']}</h2>
			<label class="sr-only" for="compute-property">{messages['compare.paramLabel']}</label>
			<select id="compute-property" bind:value={property} data-testid="compare-property-select">
				{#each TREND_PROPERTIES as p (p)}
					<option value={p}>{propertyLabel(p, $locale)}</option>
				{/each}
			</select>
		</section>

		{#if selectedIds.length >= 2}
			<section aria-labelledby="range-h" class="range-section">
				<h2 id="range-h" class="range-heading">{formatMessage('compare.rangeHeading', $locale, { property: propertyLabel(property, $locale) })}</h2>
				{#if compareLoading}
					<p role="status">{messages['compare.rangesLoading']}</p>
				{:else if currentBodies.length === 0}
					<p class="state" data-testid="compare-empty">{messages['compare.empty']}</p>
				{:else}
					<p class="lede small">
						{messages['compare.rangeLede']}
					</p>
					<ul class="range-list">
						{#each currentBodies as b (b.id)}
							<li class="range-card lg-glass-card lg-surface cmp-card" data-testid="compare-body-{b.id}">
								<div class="range-head">
									<a class="lake-link" href={waterBodyDefaultHref(b.id, twinIds)}>{bodyName(b.id)}</a>
									{#if b.yearly_counts.length >= 2}
										<svg class="spark" viewBox="0 0 100 36" preserveAspectRatio="none" aria-hidden="true">
											<polyline points={sparkPoints(b.yearly_counts) ?? ''} />
										</svg>
										<span class="note tabular spark-note"
											>{b.yearly_counts[0].year}–{b.yearly_counts[b.yearly_counts.length - 1].year}
											· {messages['compare.observationCountNote']}</span
										>
									{:else}
										<span class="note">{messages['compare.noDatedSeries']}</span>
									{/if}
								</div>
								{#if b.facets.length === 0}
									<p class="empty-line" data-testid="compare-empty-{b.id}">
										{formatMessage('compare.noFacet', $locale, { property: propertyLabel(property, $locale) })}
									</p>
								{:else}
									<ul class="facets">
										{#each b.facets as f (f.unit_si)}
											<li class="facet">
												<div class="facet-meta">
													<span class="tabular strong">{fmt(f.min_value)}–{fmt(f.max_value)} {f.unit_si || messages['common.unitless']}</span>
													<span class="note tabular"
														>{formatMessage('compare.facetMeta', $locale, {
															observations: formatInteger(f.n, $locale),
															papers: formatInteger(f.n_papers, $locale),
															values: formatInteger(f.n_distinct_values, $locale)
														})}
														{f.first_year ? ` · ${f.first_year}–${f.last_year ?? '?'}` : ''}</span
													>
													{#if f.contradiction_groups > 0}
														<button
															type="button"
															class="badge conflict"
															data-testid="compare-conflict-{b.id}-{f.unit_si || 'none'}"
															aria-label={formatMessage('compare.conflictAria', $locale, { body: waterBodyName(b, $locale), property: propertyLabel(property, $locale), count: f.contradiction_groups })}
															onclick={() =>
																void openRows(
																	b.id,
																	property,
																	formatMessage('compare.conflictNote', $locale, { count: f.contradiction_groups }),
																	messages['compare.conflictPrefix']
																)}
														>
															<TriangleExclamationPoint size={12} strokeWidth={2} aria-hidden="true" />
															{formatMessage('compare.conflictCount', $locale, { count: f.contradiction_groups })}
														</button>
													{:else}
														<span class="badge">{messages['compare.noConflict']}</span>
													{/if}
												</div>
												<button
													type="button"
													class="range-track"
													data-testid="compare-range-{b.id}-{f.unit_si || 'none'}"
													aria-label={formatMessage('compare.rangeAria', $locale, { body: waterBodyName(b, $locale), property: propertyLabel(property, $locale), min: fmt(f.min_value), max: fmt(f.max_value), unit: f.unit_si, observations: f.n, papers: f.n_papers })}
													onclick={() =>
														void openRows(
															b.id,
															property,
															formatMessage('compare.rangeNote', $locale, { observations: f.n, papers: f.n_papers, min: fmt(f.min_value), max: fmt(f.max_value), unit: f.unit_si })
														)}
												>
													<span
														class="range-bar"
														style="left:{barLeft(f.unit_si, f.min_value).toFixed(1)}%;width:{barWidth(
															f.unit_si,
															f.min_value,
															f.max_value
														).toFixed(1)}%"
													></span>
												</button>
											</li>
										{/each}
									</ul>
								{/if}
							</li>
						{/each}
					</ul>
				{/if}
			</section>

			<section aria-labelledby="matrix-h" class="cmp-matrix lg-surface">
				<h2 id="matrix-h">{messages['compare.matrixTitle']}</h2>
				<p class="lede small">
					{messages['compare.matrixLede']}
				</p>
				<div class="matrix-wrap">
					<table class="matrix">
						<caption class="sr-only">{messages['compare.matrixCaption']}</caption>
						<thead>
							<tr>
								<th scope="col">{messages['compare.colBody']}</th>
								{#each TREND_PROPERTIES as p (p)}
									<th scope="col">{propertyLabel(p, $locale)}</th>
								{/each}
							</tr>
						</thead>
						<tbody>
							{#each selectedIds as id (id)}
								<tr>
									<th scope="row"><a href={waterBodyDefaultHref(id, twinIds)}>{bodyName(id)}</a></th>
									{#each TREND_PROPERTIES as p (p)}
										{@const cell = indicator(p, id)}
										<td>
											{#if cell.n > 0}
												<button
													type="button"
													class="ind-cell"
													data-testid="compare-cell-{id}-{p}"
													aria-label={formatMessage('compare.cellAria', $locale, { body: bodyName(id), property: propertyLabel(p, $locale), observations: cell.n, papers: cell.papers, conflicts: cell.conflicts > 0 ? formatMessage('compare.cellConflictSuffix', $locale, { count: cell.conflicts }) : '' })}
													onclick={() =>
														void openRows(
															id,
															p,
															formatMessage('compare.cellNote', $locale, { observations: cell.n, papers: cell.papers, conflicts: cell.conflicts > 0 ? formatMessage('compare.cellConflictNote', $locale, { count: cell.conflicts }) : '' })
														)}
												>
													<span class="ind-bar" aria-hidden="true">
														<span style="width:{((cell.n / maxIndicator(p)) * 100).toFixed(1)}%"></span>
													</span>
													<span class="tabular ind-n">{cell.n} · {cell.papers}k</span>
													{#if cell.conflicts > 0}
														<span class="conflict-badge" aria-hidden="true"
															><TriangleExclamationPoint size={11} strokeWidth={2} />{cell.conflicts}</span
														>
													{/if}
												</button>
											{:else}
												<span class="empty-cell" aria-label={formatMessage('compare.cellEmptyAria', $locale, { body: bodyName(id), property: propertyLabel(p, $locale) })}>—</span>
											{/if}
										</td>
									{/each}
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
				<p class="note">{messages['compare.matrixNote']}</p>
			</section>
		{/if}
	{/if}

	<EvidenceDrawer request={drawerRequest} onClose={() => (drawerRequest = null)} />
</main>

<style>
	.compare {
		max-width: 1120px;
		margin: 0 auto;
		padding: 28px 20px 64px;
		font-family: var(--nv-font-body);
		color: var(--nv-text);
		background-color: var(--nv-bg);
		background-image: radial-gradient(80% 42% at 50% 0%, rgba(18, 52, 58, 0.48), transparent 72%);
		min-height: 100dvh;
	}
	.masthead {
		position: relative;
		margin-bottom: 18px;
		padding: 20px 22px 18px;
		border: 1px solid var(--fx-border-soft, var(--nv-border));
		border-radius: var(--nv-radius-lg, 16px);
		background-color: var(--nv-surface);
		background-image: var(--fx-gradient-hero, linear-gradient(180deg, #081c22, #06171c));
		box-shadow: var(--fx-shadow-card, 0 10px 28px rgba(0, 0, 0, 0.28));
		overflow: hidden;
	}
	h1 {
		font-family: var(--nv-font-display);
		font-size: clamp(28px, 5vw, 44px);
		font-weight: 500;
		letter-spacing: -0.02em;
		margin: 4px 0 6px;
		color: var(--nv-text);
	}
	h2 {
		font-family: var(--nv-font-display);
		font-size: clamp(20px, 2.6vw, 26px);
		font-weight: 500;
		margin: 0 0 8px;
		color: var(--nv-text);
	}
	.lede {
		font-size: 15px;
		line-height: 1.55;
		max-width: 74ch;
		margin: 0 0 10px;
		color: var(--nv-text-2);
	}
	.lede.small {
		font-size: 13px;
	}
	.nav {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
		margin: 12px 0 0;
	}
	.nav a {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		min-height: 44px;
		padding: 8px 14px;
		border: 1px solid var(--nv-border-strong);
		border-radius: var(--nv-radius-pill);
		font-family: var(--nv-font-mono);
		font-size: 12px;
		color: var(--nv-bio);
		text-decoration: none;
		background: rgba(6, 23, 28, 0.62);
		transition:
			border-color var(--nv-return-ms) ease,
			background-color var(--nv-return-ms) ease,
			color var(--nv-return-ms) ease;
	}
	.nav a:hover {
		border-color: var(--nv-bio);
		color: var(--nv-gold);
		background: var(--nv-surface-2);
	}
	.nav a:focus-visible,
	.pick:focus-visible,
	.range-track:focus-visible,
	.badge:focus-visible,
	.ind-cell:focus-visible,
	select:focus-visible {
		outline: 2px solid var(--nv-focus);
		outline-offset: 2px;
		box-shadow: 0 0 0 4px var(--nv-focus-contrast);
	}
	.state {
		border: 1px dashed var(--nv-border-strong);
		padding: 16px;
		font-size: 14px;
		color: var(--nv-text-2);
		background: var(--nv-surface);
		border-radius: var(--nv-radius-sm);
	}
	.pick-list {
		list-style: none;
		margin: 10px 0;
		padding: 0;
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
	}
	.pick {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		min-height: 44px;
		padding: 6px 13px;
		border: 1px solid var(--nv-border-strong);
		border-radius: var(--nv-radius-pill);
		background: var(--nv-surface);
		color: var(--nv-text);
		font: inherit;
		font-size: 13px;
		cursor: pointer;
		transition:
			border-color var(--nv-return-ms) ease,
			background-color var(--nv-return-ms) ease;
	}
	.pick:hover {
		border-color: var(--nv-bio);
	}
	.pick.on {
		border-color: var(--nv-bio);
		background: rgba(191, 224, 220, 0.14);
		font-weight: 600;
		box-shadow: inset 0 0 0 1px rgba(191, 224, 220, 0.16);
	}
	.pick:disabled {
		opacity: 0.45;
		cursor: not-allowed;
	}
	.pick .note {
		font-family: var(--nv-font-mono);
		font-size: 10.5px;
		color: var(--nv-text-2);
		font-weight: 400;
	}
	select {
		min-height: 44px;
		min-width: min(100%, 220px);
		font: inherit;
		font-size: 14px;
		padding: 8px 12px;
		border: 1px solid var(--nv-border-strong);
		border-radius: var(--nv-radius-sm);
		background: var(--nv-surface);
		color: var(--nv-text);
	}
	.range-list {
		list-style: none;
		margin: 12px 0 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 12px;
	}
	.range-card {
		border: 1px solid var(--fx-border-soft, var(--nv-border));
		border-radius: var(--nv-radius-lg, 16px);
		background-color: var(--nv-surface);
		background-image: var(--fx-gradient-panel, linear-gradient(180deg, #0f2a30, #08191f));
		box-shadow: var(--fx-shadow-card, 0 10px 28px rgba(0, 0, 0, 0.28));
		padding: 14px 16px;
	}
	.range-head {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 8px 12px;
		margin-bottom: 8px;
	}
	.lake-link {
		display: inline-flex;
		align-items: center;
		font-weight: 600;
		font-size: 16px;
		color: var(--nv-link);
		text-decoration: none;
		min-height: 44px;
		min-width: 44px;
	}
	.lake-link:hover {
		color: var(--nv-link-hover);
		text-decoration: underline;
	}
	.spark {
		width: 120px;
		height: 32px;
	}
	.spark polyline {
		fill: none;
		stroke: var(--nv-teal);
		stroke-width: 1.6;
		vector-effect: non-scaling-stroke;
	}
	.spark-note {
		font-size: 10px;
	}
	.facets {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 10px;
	}
	.facet-meta {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 6px 10px;
		margin-bottom: 5px;
	}
	.strong {
		font-size: 14px;
		font-weight: 600;
		color: var(--nv-text);
	}
	.note {
		font-size: 11px;
		color: var(--nv-text-2);
	}
	.badge {
		display: inline-flex;
		align-items: center;
		gap: 4px;
		min-height: 24px;
		font-family: var(--nv-font-mono);
		font-size: 10px;
		border: 1px solid var(--nv-border-strong);
		border-radius: 999px;
		padding: 2px 8px;
		color: var(--nv-text-2);
		background: transparent;
	}
	.badge.conflict {
		min-height: 44px;
		padding: 6px 11px;
		border-color: var(--nv-danger-border);
		color: var(--nv-danger-accent);
		background: var(--nv-danger-bg);
		font-weight: 600;
		cursor: pointer;
		transition:
			border-color var(--nv-return-ms) ease,
			background-color var(--nv-return-ms) ease;
	}
	.badge.conflict:hover {
		border-color: var(--nv-gold);
		background: var(--nv-danger-bg-2);
	}
	.range-track {
		position: relative;
		display: block;
		width: 100%;
		height: 44px;
		min-height: 44px;
		border: 1px solid var(--nv-border);
		border-radius: var(--nv-radius-sm);
		background: repeating-linear-gradient(
			to right,
			rgba(191, 224, 220, 0.08) 0,
			rgba(191, 224, 220, 0.08) 1px,
			transparent 1px,
			transparent 10%
		);
		cursor: pointer;
		padding: 0;
		transition: border-color var(--nv-return-ms) ease;
	}
	.range-track:hover {
		border-color: var(--nv-bio);
	}
	.range-bar {
		position: absolute;
		top: 12px;
		bottom: 12px;
		background: rgba(88, 190, 192, 0.86);
		border-radius: 3px;
		box-shadow: 0 0 10px rgba(88, 190, 192, 0.18);
	}
	.empty-line {
		font-size: 13px;
		margin: 4px 0 0;
		color: var(--nv-text-2);
	}
	.matrix-wrap {
		overflow-x: auto;
		border: 1px solid var(--nv-border);
		background: var(--nv-surface);
		border-radius: var(--nv-radius-sm);
	}
	.matrix {
		border-collapse: collapse;
		width: 100%;
		min-width: 860px;
		font-size: 12px;
		color: var(--nv-text);
	}
	.matrix th,
	.matrix td {
		border: 1px solid var(--nv-border);
		padding: 3px;
		text-align: left;
	}
	.matrix thead th {
		font-size: 10.5px;
		font-weight: 600;
		color: var(--nv-gold);
		padding: 8px 6px;
		white-space: nowrap;
	}
	.matrix tbody th {
		padding: 6px 8px;
		font-weight: 600;
		white-space: nowrap;
	}
	.matrix tbody th a {
		display: inline-flex;
		align-items: center;
		min-height: 44px;
		min-width: 44px;
		color: var(--nv-text);
		text-decoration: none;
	}
	.matrix tbody th a:hover {
		color: var(--nv-bio);
		text-decoration: underline;
	}
	.ind-cell {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 4px 6px;
		width: 100%;
		min-width: 44px;
		min-height: 44px;
		border: none;
		background: transparent;
		color: var(--nv-text);
		font: inherit;
		padding: 4px 6px;
		cursor: pointer;
		text-align: left;
	}
	.ind-cell:hover {
		background: rgba(88, 190, 192, 0.1);
	}
	.ind-bar {
		display: block;
		width: 100%;
		height: 8px;
		background: rgba(191, 224, 220, 0.12);
		border-radius: 1px;
		overflow: hidden;
	}
	.ind-bar span {
		display: block;
		height: 100%;
		background: var(--nv-teal);
	}
	.ind-n {
		font-size: 10.5px;
		color: var(--nv-text-2);
	}
	.empty-cell {
		display: grid;
		place-items: center;
		min-height: 44px;
		color: var(--nv-text-muted);
	}
	.conflict-badge {
		display: inline-flex;
		align-items: center;
		gap: 2px;
		font-family: var(--nv-font-mono);
		font-size: 9.5px;
		font-weight: 600;
		color: var(--nv-danger-accent);
		background: var(--nv-danger-bg);
		border: 1px solid var(--nv-danger-border);
		border-radius: 999px;
		padding: 1px 5px;
	}
	.tabular {
		font-family: var(--nv-font-mono);
		font-variant-numeric: tabular-nums;
	}
	.sr-only {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip: rect(0 0 0 0);
		white-space: nowrap;
	}
	@media (max-width: 640px) {
		.compare {
			padding: 18px 12px 48px;
		}
		.masthead {
			padding: 16px 14px 14px;
		}
		.masthead h1 {
			font-size: clamp(1.8rem, 8.6vw, 2.4rem);
		}
		.nav {
			gap: 6px;
		}
		.nav a {
			flex: 1 1 auto;
			justify-content: center;
		}
		.range-card {
			padding: 12px;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.nav a,
		.pick,
		.badge.conflict,
		.range-track {
			transition: none;
		}
	}
	@media (forced-colors: active) {
		.masthead,
		.range-card {
			background: Canvas;
			color: CanvasText;
			border: 2px solid ButtonText;
		}
	}

	/* ---- Liquid Glass v4 surface overrides ---- */
	.compare.nv-root {
		max-width: var(--lg-container-max);
		background: transparent;
		background-image: none;
		color: var(--lg-text-1);
		padding-inline: var(--lg-gutter);
	}
	.compare .masthead,
	.compare .state,
	.compare .range-card,
	.compare .pick,
	.compare select,
	.compare .matrix-wrap {
		background: var(--lg-glass-fill);
		border: 1px solid var(--lg-divider);
		border-radius: var(--lg-radius-card);
		box-shadow: var(--lg-shadow);
		color: var(--lg-text-1);
	}
	.compare .masthead { padding: 26px 28px 22px; }
	.compare .range-list {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 16px;
		align-items: start;
	}
	.compare .range-card { padding: 18px; }
	.compare .nav a {
		font-family: var(--lg-font-body);
		border-color: var(--lg-divider);
		background: var(--lg-cta-secondary-bg);
		color: var(--lg-cta-secondary-fg);
	}
	.compare .pick.on {
		background: var(--lg-cta-primary-bg);
		color: var(--lg-cta-primary-fg);
		border-color: transparent;
	}
	.compare h1, .compare h2 { font-family: var(--lg-font-display); font-weight: 400; }
	.compare .lede { max-width: 65ch; }
	@media (max-width: 900px) { .compare .range-list { grid-template-columns: 1fr; } }
	@media (max-width: 640px) { .compare.nv-root { padding-inline: var(--lg-gutter-mobile); } }

	/* ---- Liquid Glass v4 full-suite comparison ---- */
	.sr-only {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip: rect(0 0 0 0);
		white-space: nowrap;
	}
	.compare {
		max-width: 1180px;
		padding: calc(var(--lg-nav-clearance)) 0 64px;
		background: transparent;
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
	}
	.compare .masthead {
		text-align: center;
		max-width: 720px;
		margin: 16px auto 18px;
		padding: 0;
		border: 0;
		background: transparent;
		box-shadow: none;
		overflow: visible;
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 8px;
	}
	.compare .masthead h1 {
		font-size: clamp(2rem, 3.8vw, 3.1rem);
		margin: 0;
	}
	.compare .masthead .lede {
		margin: 0;
		font-size: 15.5px;
		line-height: 1.5;
		color: var(--lg-text-2);
	}
	.compare .nav {
		display: flex;
		flex-wrap: wrap;
		justify-content: center;
		gap: 8px;
		margin-top: 4px;
	}
	.compare .nav a {
		min-height: 44px;
		padding: 0 14px;
		font-family: var(--lg-font-body);
		font-size: 12px;
		text-decoration: none;
	}
	.compare .cmp-selector {
		display: flex;
		flex-wrap: wrap;
		justify-content: center;
		align-items: center;
		gap: 8px;
		margin-bottom: 14px;
		padding: 8px 12px;
		border-radius: var(--lg-radius-pill);
		background: var(--lg-glass-nav-fill);
	}
	.compare .cmp-selector .pick-list {
		justify-content: center;
		margin: 0;
	}
	.compare .pick {
		min-height: 44px;
		padding: 0 15px;
		border: 0;
		border-radius: var(--lg-radius-pill);
		background: var(--lg-glass-sec-fill);
		color: var(--lg-text-1);
		font-size: 13px;
		font-weight: 600;
		cursor: pointer;
		display: inline-flex;
		align-items: center;
		gap: 6px;
		box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.4), 0 10px 24px rgba(2, 24, 38, 0.2);
		/* Parent .cmp-selector.lg-surface already blurs; no nested backdrop-filter. */
	}
	.compare .pick.on {
		background: var(--lg-pill-active-bg);
		color: var(--lg-pill-active-fg);
		box-shadow: inset 0 1px 0 #ffffff, 0 8px 22px rgba(2, 24, 38, 0.24);
	}
	.compare .pick .note {
		font-family: var(--lg-font-mono);
		font-size: 10px;
		color: inherit;
		opacity: 0.78;
		font-weight: 500;
	}
	.compare .pick:disabled { opacity: 0.45; cursor: not-allowed; }
	.compare .param-row {
		display: flex;
		justify-content: center;
		margin: 0 0 16px;
	}
	.compare .param-row select {
		min-height: 44px;
		min-width: min(100%, 240px);
		padding: 0 16px;
		border: 0;
		border-radius: var(--lg-radius-pill);
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
		font-size: 13px;
	}
	.compare .param-row select option { color: #052c3e; }
	.compare .range-section { margin: 0 0 16px; }
	.compare .range-heading {
		margin: 0 0 8px;
		font-family: var(--lg-font-body);
		font-size: 16px;
		font-weight: 600;
	}
	.compare .range-section > .lede.small,
	.compare .cmp-matrix > .lede.small {
		font-size: 12px;
		line-height: 1.45;
		margin: 0 0 10px;
		color: var(--lg-text-muted);
	}
	.compare .range-list {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 18px;
		margin: 0;
		align-items: stretch;
	}
	.compare .range-card {
		padding: 20px;
		border: 0;
		border-radius: var(--lg-radius-card);
		background: var(--lg-glass-fill);
		color: var(--lg-text-1);
		display: flex;
		flex-direction: column;
		gap: 10px;
		min-height: 220px;
		height: 100%;
	}
	.compare .range-head {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 8px 10px;
		margin-bottom: 2px;
	}
	.compare .lake-link {
		font-family: var(--lg-font-body);
		font-size: 21px;
		font-weight: 600;
		color: var(--lg-text-1);
		text-decoration: none;
		min-height: 44px;
		display: inline-flex;
		align-items: center;
	}
	.compare .spark polyline { stroke: var(--lg-chart-line); }
	.compare .note { color: var(--lg-text-muted); font-size: 11px; }
	.compare .facets { gap: 12px; }
	.compare .strong { color: var(--lg-text-1); font-family: var(--lg-font-mono); font-size: 13px; }
	.compare .badge {
		border: 0;
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-2);
	}
	.compare .badge.conflict {
		background: var(--lg-badge-con-bg);
		color: var(--lg-badge-con-fg);
		min-height: 44px;
	}
	.compare .range-track {
		border: 0;
		background: transparent;
		border-radius: 9999px;
		height: 44px;
		min-height: 44px;
		padding: 0;
	}
	.compare .range-track::before {
		content: '';
		position: absolute;
		left: 0;
		right: 0;
		top: 17px;
		height: 10px;
		border-radius: 9999px;
		background: rgba(255, 255, 255, 0.16);
	}
	.compare .range-bar {
		top: 17px;
		bottom: auto;
		height: 10px;
		border-radius: 9999px;
		background: var(--lg-chart-line);
		box-shadow: none;
	}
	.compare .cmp-matrix {
		padding: 18px 22px;
		border-radius: var(--lg-radius-card);
		background: var(--lg-glass-fill);
		color: var(--lg-text-1);
	}
	.compare .cmp-matrix h2 {
		margin: 0 0 10px;
		font-family: var(--lg-font-body);
		font-size: 17px;
		font-weight: 600;
	}
	.compare .matrix-wrap {
		overflow-x: auto;
		border: 0;
		background: transparent;
	}
	.compare .matrix {
		border-collapse: collapse;
		min-width: 760px;
		width: 100%;
		font-size: 12.5px;
		color: var(--lg-text-2);
	}
	.compare .matrix th,
	.compare .matrix td {
		border: 0;
		border-bottom: 1px solid var(--lg-divider);
		padding: 8px 10px;
		text-align: left;
	}
	.compare .matrix thead th {
		font-family: var(--lg-font-mono);
		font-size: 10.5px;
		letter-spacing: 0.06em;
		text-transform: uppercase;
		color: var(--lg-text-muted);
		border-bottom: 1px solid var(--lg-divider);
	}
	.compare .matrix tbody th a { color: var(--lg-text-1); text-decoration: none; }
	.compare .ind-cell {
		min-height: 44px;
		width: 100%;
		border: 0;
		border-radius: var(--lg-radius-sm);
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-1);
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 6px;
		padding: 6px 8px;
		cursor: pointer;
	}
	.compare .ind-bar {
		width: 54px;
		height: 6px;
		border-radius: 9999px;
		background: rgba(255,255,255,0.16);
		overflow: hidden;
	}
	.compare .ind-bar > span { display: block; height: 100%; background: var(--lg-chart-line); border-radius: 9999px; }
	.compare .state {
		border: 1px dashed var(--lg-divider);
		padding: 16px;
		font-size: 13px;
		color: var(--lg-text-2);
		background: var(--lg-glass-inset-bg);
		border-radius: var(--lg-radius-md);
	}
	@media (max-width: 980px) {
		.compare .range-list { grid-template-columns: 1fr; }
		.compare .cmp-selector { border-radius: 22px; }
	}

</style>
