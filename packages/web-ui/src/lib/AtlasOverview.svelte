<script lang="ts">
	import { onMount } from 'svelte';
	import { Activity, Boxes, Layers } from '@lucide/svelte';
	import { DESIGN_ICONS } from '$lib/icons';
	import {
		fetchCoverage,
		fetchGlobalEvidence,
		fetchObservationRows,
		fetchOverview,
		propertyLabel,
		typeLabel,
		waterBodyName,
		basinName,
		type CoverageResponse,
		type DrawerRequest,
		type OverviewResponse
	} from '$lib/data';
	import {
		dictionaryFor,
		formatDecimal,
		formatInteger,
		formatMessage,
		locale,
		tIn
	} from '$lib/i18n';
	import EvidenceDrawer from '$lib/EvidenceDrawer.svelte';
	import { loadDefaultTwinCatalog, waterBodyDefaultHref } from '$lib/twinRoutes';

	/**
	 * Atlas overview (issue #50; issue #113 twin default): KPI cards with year sparklines and coverage
	 * indicators, a lake x property coverage/source-density heatmap and a
	 * quick-compare entry. Counts are evidence-gated query totals; clicking a
	 * card or heatmap cell opens the provenance drawer with real source rows.
	 * No value is averaged across sources, and an empty cell stays empty.
	 */
	const messages = $derived(dictionaryFor($locale));
	const GitCompareArrows = DESIGN_ICONS.compare_and_controls.compare;
	const MapIcon = DESIGN_ICONS.navigation.atlas_map;
	const Ruler = DESIGN_ICONS.evidence_drawer.depth_ruler;
	const Sparkles = DESIGN_ICONS.evidence_drawer.sparkles_highlight;
	const TriangleExclamationPoint = DESIGN_ICONS.evidence_drawer.contradiction;
	let overview = $state<OverviewResponse | null>(null);
	let coverage = $state<CoverageResponse | null>(null);
	let loading = $state(true);
	let failed = $state(false);
	let drawerRequest = $state<DrawerRequest | null>(null);
	let selected = $state<number[]>([]);
	let twinIds = $state<ReadonlySet<number>>(new Set());
	let maxDepthById = $state<ReadonlyMap<number, number | null>>(new Map());

	function openDrawer(req: DrawerRequest): void {
		drawerRequest = req;
	}

	function toggleBody(id: number): void {
		if (selected.includes(id)) selected = selected.filter((x) => x !== id);
		else if (selected.length < 6) selected = [...selected, id];
	}

	onMount(() => {
		void loadDefaultTwinCatalog().then((catalog) => {
			if (!catalog) return;
			twinIds = new Set(catalog.lakes.map((lake) => lake.water_body_id));
			maxDepthById = new Map(
				catalog.lakes.map((lake) => [lake.water_body_id, lake.max_depth_m ?? null])
			);
		});
		void (async () => {
			try {
				const [o, c] = await Promise.all([fetchOverview(), fetchCoverage(16)]);
				overview = o;
				coverage = c;
			} catch {
				failed = true;
			} finally {
				loading = false;
			}
		})();
	});

	const fmt = (n: number | null | undefined): string =>
		n == null ? '—' : formatInteger(n, $locale);

	const fmtDepth = (id: number): string => {
		const depth = maxDepthById.get(id);
		if (depth == null || !Number.isFinite(depth)) return '—';
		return `${formatDecimal(depth, $locale, { maximumFractionDigits: 2 })} m`;
	};

	const yearly = $derived(overview?.yearly_observation_counts ?? []);
	const spark = $derived.by(() => {
		const pts = yearly.filter((y) => y.count > 0);
		if (pts.length < 2) return null;
		const max = Math.max(...pts.map((y) => y.count));
		const min = Math.min(...pts.map((y) => y.count));
		const span = Math.max(1, pts.length - 1);
		const y = (v: number): number => 34 - ((v - min) / Math.max(1, max - min)) * 28;
		return {
			points: pts.map((p, i) => `${(i / span) * 100},${y(p.count)}`).join(' '),
			first: pts[0].year,
			last: pts[pts.length - 1].year,
			peak: max
		};
	});

	const maxPropertyCount = $derived(
		Math.max(1, ...(overview?.by_property ?? []).map((p) => p.n))
	);

	const cellMap = $derived.by(() => {
		const map = new Map<string, NonNullable<CoverageResponse['cells']>[number]>();
		for (const c of coverage?.cells ?? []) map.set(`${c.water_body_id}:${c.property_key}`, c);
		return map;
	});
	const maxCellN = $derived(Math.max(1, ...(coverage?.cells ?? []).map((c) => c.n)));

	const basinRows = $derived.by(() => {
		const groups = new Map<string, number>();
		for (const body of coverage?.bodies ?? []) {
			const key = body.basin?.trim() ? basinName(body.basin, $locale) : tIn($locale, 'overview.basinMissing');
			groups.set(key, (groups.get(key) ?? 0) + (body.observation_count ?? 0));
		}
		const rows = [...groups.entries()]
			.map(([name, count]) => ({ name, count }))
			.sort((a, b) => b.count - a.count)
			.slice(0, 6);
		const max = Math.max(1, ...rows.map((row) => row.count));
		return rows.map((row) => ({ ...row, width: Math.max(4, Math.round((row.count / max) * 92)) }));
	});
	const flagshipRows = $derived.by(() => {
		const bodies = [...(coverage?.bodies ?? [])]
			.sort((a, b) => (b.observation_count ?? 0) - (a.observation_count ?? 0))
			.slice(0, 6);
		return bodies.map((body) => ({
			...body,
			conflicts: (coverage?.cells ?? [])
				.filter((cell) => cell.water_body_id === body.id)
				.reduce((sum, cell) => sum + cell.contradiction_groups, 0)
		}));
	});

	function heat(n: number): string {
		if (n <= 0) return 'rgba(88, 190, 192, 0.04)';
		// Cap the teal wash at 0.45 so --nv-text (5.39:1) and --nv-text-2
		// (4.73:1) still clear WCAG AA on the densest cell.
		const t = Math.log1p(n) / Math.log1p(maxCellN);
		return `rgba(88, 190, 192, ${(0.08 + t * 0.37).toFixed(3)})`;
	}
	function deep(n: number): boolean {
		return n > 0 && Math.log1p(n) / Math.log1p(maxCellN) > 0.58;
	}

	async function openCell(bodyId: number, bodyName: string, property: string): Promise<void> {
		const cell = cellMap.get(`${bodyId}:${property}`);
		const rows = await fetchObservationRows(bodyId, property, 20, $locale);
		const conflictText = cell
			? cell.contradiction_groups > 0
				? formatMessage('overview.cellConflictNote', $locale, { count: cell.contradiction_groups })
				: tIn($locale, 'overview.cellNoConflict')
			: '';
		const note = cell
			? `${formatMessage('overview.cellNote', $locale, {
					observations: formatInteger(cell.n, $locale),
					papers: formatInteger(cell.n_papers, $locale),
					conflicts: conflictText
				})}${cell.first_year ? ` · ${cell.first_year}–${cell.last_year ?? '?'}` : ''}. ${tIn($locale, 'overview.cellRowsLimit')}`
			: tIn($locale, 'overview.cellNoRecord');
		openDrawer({
			kind: 'rows',
			title: `${bodyName} · ${propertyLabel(property, $locale)}`,
			rows,
			note
		});
	}

	async function openProperty(property: string, n: number, nPapers: number): Promise<void> {
		const rows = await fetchGlobalEvidence(20, property, $locale);
		openDrawer({
			kind: 'rows',
			title: formatMessage('overview.propTitle', $locale, { property: propertyLabel(property, $locale) }),
			rows,
			note: formatMessage('overview.propNote', $locale, {
				count: formatInteger(n, $locale),
				papers: formatInteger(nPapers, $locale)
			})
		});
	}
</script>

<main class="overview nv-root lg-page" data-testid="atlas-overview">
	<header class="atlas-head masthead">
		<p class="lg-kicker">{messages['overview.kicker']}</p>
		<h1 class="lg-display">{messages['overview.title']}</h1>
		<p class="lede">
			{messages['overview.lede']}
		</p>
		<nav class="nav" aria-label={messages['overview.navAria']}>
			<a class="lg-pill-glass" href="/ikiz"><Boxes size={14} strokeWidth={1.75} aria-hidden="true" /><span class="lg-sheen" aria-hidden="true"></span><span>{messages['map.navTwins']}</span></a>
			<a class="lg-pill-glass" href="/harita"><MapIcon size={14} strokeWidth={1.75} aria-hidden="true" /><span class="lg-sheen" aria-hidden="true"></span><span>{messages['nav.map']}</span></a>
			<a class="lg-pill-glass" href="/karsilastir"><GitCompareArrows size={14} strokeWidth={1.75} aria-hidden="true" /><span class="lg-sheen" aria-hidden="true"></span><span>{messages['map.navCompare']}</span></a>
		</nav>
	</header>

	{#if loading}
		<p role="status" class="state">{messages['overview.loading']}</p>
	{:else if failed}
		<p role="alert" class="state">{messages['overview.failed']}</p>
	{:else if overview}
		<section aria-labelledby="kpi-h">
			<h2 id="kpi-h" class="sr-only">{messages['overview.kpiAria']}</h2>
			<div class="kpis">
				<button
					type="button"
					class="lg-kpi-card lg-surface kpi"
					data-testid="kpi-observations"
					onclick={async () => {
						const rows = await fetchGlobalEvidence(20, '', $locale);
						openDrawer({
							kind: 'rows',
							title: messages['overview.observationsTitle'],
							rows,
							note: formatMessage('overview.observationsNote', $locale, {
								count: fmt(overview?.counts?.observations)
							})
						});
					}}
				>
					<span class="lg-sheen" aria-hidden="true"></span>
					<span class="lg-kpi-label kpi-label"
						><Activity size={14} strokeWidth={1.75} aria-hidden="true" />{messages['overview.observationsLabel']}</span
					>
					<span class="lg-kpi-value kpi-value tabular" data-testid="kpi-observations-value"
						>{fmt(overview?.counts?.observations)}</span
					>
					{#if spark}
						<svg class="spark" viewBox="0 0 100 38" preserveAspectRatio="none" aria-hidden="true">
							<polyline points={spark.points} />
						</svg>
						<span class="lg-kpi-note kpi-note tabular"
							>{formatMessage('overview.yearlyPeak', $locale, { from: spark.first, to: spark.last, peak: fmt(spark.peak) })}</span
						>
					{:else}
						<span class="lg-kpi-note kpi-note">{messages['overview.noYearlySeries']}</span>
					{/if}
					<span class="kpi-cta">{messages['overview.openEvidenceRows']}</span>
				</button>

				<button
					type="button"
					class="lg-kpi-card lg-surface kpi"
					data-testid="kpi-dated"
					onclick={async () => {
						const rows = await fetchGlobalEvidence(20, '', $locale);
						openDrawer({
							kind: 'rows',
							title: messages['overview.datedTitle'],
							rows,
							note: formatMessage('overview.datedNote', $locale, {
								dated: fmt(overview?.counts?.dated_observations),
								total: fmt(overview?.counts?.observations)
							})
						});
					}}
				>
					<span class="lg-sheen" aria-hidden="true"></span>
					<span class="lg-kpi-label kpi-label"
						><Ruler size={14} strokeWidth={1.75} aria-hidden="true" />{messages['overview.datedLabel']}</span
					>
					<span class="lg-kpi-value kpi-value tabular">{fmt(overview?.counts?.dated_observations)}</span>
					<span class="coverage-bar" aria-hidden="true">
						<span
							style="width:{Math.min(
								100,
								((overview?.counts?.dated_observations ?? 0) /
									Math.max(1, overview?.counts?.observations ?? 1)) *
									100
							).toFixed(1)}%"
						></span>
					</span>
					<span class="lg-kpi-note kpi-note tabular"
						>{formatMessage('overview.coverage', $locale, {
							percent: (
								((overview?.counts?.dated_observations ?? 0) /
									Math.max(1, overview?.counts?.observations ?? 1)) *
								100
							).toFixed(0)
						})}</span>
					>
					<span class="kpi-cta">{messages['overview.openEvidenceRows']}</span>
				</button>

				<button
					type="button"
					class="lg-kpi-card lg-surface kpi"
					data-testid="kpi-contradictions"
					onclick={async () => {
						const rows = await fetchGlobalEvidence(20, '', $locale);
						openDrawer({
							kind: 'rows',
							title: messages['overview.conflictsTitle'],
							rows,
							note: formatMessage('overview.conflictsNote', $locale, {
								count: fmt(overview?.counts?.contradiction_groups)
							})
						});
					}}
				>
					<span class="lg-sheen" aria-hidden="true"></span>
					<span class="lg-kpi-label kpi-label"
						><TriangleExclamationPoint size={14} strokeWidth={1.75} aria-hidden="true" />{messages['overview.conflictsLabel']}</span
					>
					<span class="lg-kpi-value kpi-value tabular conflict"
						>{fmt(overview?.counts?.contradiction_groups)}</span
					>
					<span class="lg-kpi-note kpi-note">{messages['overview.conflictNote']}</span>
					<span class="kpi-cta">{messages['overview.openConflictRows']}</span>
				</button>

				<button
					type="button"
					class="lg-kpi-card lg-surface kpi"
					data-testid="kpi-bodies"
					onclick={async () => {
						const rows = await fetchGlobalEvidence(20, '', $locale);
						openDrawer({
							kind: 'rows',
							title: messages['overview.bodiesTitle'],
							rows,
							note: formatMessage('overview.bodiesNote', $locale, {
								bodies: fmt(overview?.counts?.water_bodies),
								articles: fmt(overview?.counts?.articles),
								limits: fmt(overview?.counts?.regulatory_limits)
							})
						});
					}}
				>
					<span class="lg-sheen" aria-hidden="true"></span>
					<span class="lg-kpi-label kpi-label"
						><Layers size={14} strokeWidth={1.75} aria-hidden="true" />{messages['overview.bodiesLabel']}</span
					>
					<span class="lg-kpi-value kpi-value tabular"
						>{fmt(overview?.counts?.water_bodies)} <span class="slash">/</span>
						{fmt(overview?.counts?.articles)}</span
					>
					<span class="lg-kpi-note kpi-note tabular"
						>{formatMessage('overview.regulatoryNote', $locale, { count: fmt(overview?.counts?.regulatory_limits) })}</span
					>
					<span class="kpi-cta">{messages['overview.openSourceRows']}</span>
				</button>
			</div>
		</section>

		<section class="atlas-split" aria-label={messages['overview.splitAria']}>
			<article class="panel lg-surface">
				<h2>{messages['overview.basinTitle']}</h2>
				<p class="panel-sub">{messages['overview.basinSub']}</p>
				<div class="basin-list">
					{#each basinRows as row (row.name)}
						<div class="basin-row">
							<span class="basin-name">{row.name}</span>
							<span class="atlas-bar" aria-hidden="true"><span style="width:{row.width}%"></span></span>
							<span class="lg-mono basin-count">{fmt(row.count)}</span>
						</div>
					{:else}
						<p class="state">{messages['overview.basinEmpty']}</p>
					{/each}
				</div>
			</article>
			<article class="panel lg-surface">
				<h2>{messages['overview.flagshipTitle']}</h2>
				<div class="table-wrap">
					<table class="lg-table">
						<thead>
							<tr><th>{messages['overview.colBody']}</th><th>{messages['overview.colType']}</th><th>{messages['overview.colDepth']}</th><th>{messages['overview.colObservations']}</th><th>{messages['overview.colStatus']}</th><th></th></tr>
						</thead>
						<tbody>
							{#each flagshipRows as body (body.id)}
								<tr>
									<td><strong class="cell-strong">{waterBodyName(body, $locale)}</strong></td>
									<td>{typeLabel(body.type, $locale)}</td>
									<td class="lg-mono" data-testid="atlas-flagship-depth-{body.id}">{fmtDepth(body.id)}</td>
									<td class="lg-mono">{fmt(body.observation_count ?? 0)}</td>
									<td>
										{#if body.conflicts > 0}
											<span class="lg-badge lg-badge--con">{messages['common.conflict']}</span>
										{:else}
											<span class="lg-badge lg-badge--obs">{messages['common.observationBadge']}</span>
										{/if}
									</td>
									<td><a class="lg-pill-glass quick-link" href={waterBodyDefaultHref(body.id, twinIds)}><span class="lg-sheen" aria-hidden="true"></span><span>{messages['overview.inspect']}</span></a></td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			</article>
		</section>

		<section aria-labelledby="cov-h" class="block">
			<h2 id="cov-h">{messages['overview.coverageTitle']}</h2>
			<p class="lede small">
				{messages['overview.coverageLede']}
			</p>
			{#if coverage && coverage.bodies && coverage.bodies.length}
				<div class="matrix-wrap">
					<table class="matrix">
						<caption class="sr-only">{messages['overview.coverageCaption']}</caption>
						<thead>
							<tr>
								<th scope="col">{messages['overview.colBody']}</th>
								{#each coverage.properties ?? [] as prop (prop)}
									<th scope="col">{propertyLabel(prop, $locale)}</th>
								{/each}
							</tr>
						</thead>
						<tbody>
							{#each coverage.bodies as body (body.id)}
								<tr>
									<th scope="row">
										<a href={waterBodyDefaultHref(body.id, twinIds)}>{waterBodyName(body, $locale)}</a>
										<span class="note tabular">{formatMessage('common.rowMany', $locale, { count: fmt(body.observation_count) })}</span>
									</th>
									{#each coverage.properties ?? [] as prop (prop)}
										{@const cell = cellMap.get(`${body.id}:${prop}`)}
										<td>
											{#if cell}
												<button
													type="button"
													class="cell"
													class:deep={deep(cell.n)}
													data-testid="coverage-cell-{body.id}-{prop}"
													style="background:{heat(cell.n)}"
													aria-label={formatMessage('overview.cellAria', $locale, { body: waterBodyName(body, $locale), property: propertyLabel(prop, $locale), observations: cell.n, papers: cell.n_papers, conflicts: cell.contradiction_groups > 0 ? formatMessage('overview.cellConflictSuffix', $locale, { count: cell.contradiction_groups }) : '' })}
													onclick={() => void openCell(body.id, waterBodyName(body, $locale), prop)}
												>
													<span class="tabular">{cell.n}</span>
													<span class="cell-sub tabular">{formatMessage('overview.cellSub', $locale, { count: formatInteger(cell.n_papers, $locale) })}</span>
													{#if cell.contradiction_groups > 0}
														<span class="conflict-badge" aria-hidden="true"
															><TriangleExclamationPoint size={11} strokeWidth={2} />{cell.contradiction_groups}</span
														>
													{/if}
												</button>
											{:else}
												<span class="cell empty-cell" aria-label={formatMessage('overview.cellEmptyAria', $locale, { body: waterBodyName(body, $locale), property: propertyLabel(prop, $locale) })}>—</span>
											{/if}
										</td>
									{/each}
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{:else}
				<p class="state">{messages['overview.coverageEmpty']}</p>
			{/if}
		</section>

		<section aria-labelledby="prop-h" class="block">
			<h2 id="prop-h">{messages['overview.propsTitle']}</h2>
			{#if (overview.by_property ?? []).length}
				<ul class="prop-list">
					{#each overview.by_property ?? [] as p (p.property_key)}
						<li>
							<button
								type="button"
								class="prop-row"
								aria-label={formatMessage('overview.propAria', $locale, { property: propertyLabel(p.property_key, $locale), observations: p.n, papers: p.n_papers })}
								onclick={() => void openProperty(p.property_key, p.n, p.n_papers)}
							>
								<span class="prop-name">{propertyLabel(p.property_key, $locale)}</span>
								<span class="prop-bar" aria-hidden="true">
									<span style="width:{((p.n / maxPropertyCount) * 100).toFixed(1)}%"></span>
								</span>
								<span class="prop-count tabular">{formatMessage('overview.propCount', $locale, { rows: fmt(p.n), papers: fmt(p.n_papers) })}</span>
							</button>
						</li>
					{/each}
				</ul>
			{:else}
				<p class="state">{messages['overview.propsEmpty']}</p>
			{/if}
		</section>

		<section aria-labelledby="cmp-h" class="block">
			<h2 id="cmp-h">{messages['overview.compareTitle']}</h2>
			<p class="lede small">
				{messages['overview.compareLede']}
			</p>
			<ul class="pick-list" aria-label={messages['overview.pickAria']}>
				{#each (coverage?.bodies ?? []).slice(0, 12) as body (body.id)}
					<li>
						<label class="pick" class:on={selected.includes(body.id)}>
							<input
								type="checkbox"
								checked={selected.includes(body.id)}
								onchange={() => toggleBody(body.id)}
							/>
							<span>{waterBodyName(body, $locale)}</span>
							<span class="note tabular">{formatMessage('common.rowMany', $locale, { count: fmt(body.observation_count) })}</span>
						</label>
					</li>
				{/each}
			</ul>
			<p class="cmp-actions">
				<a
					class="primary"
					class:disabled={selected.length < 2}
					href={selected.length >= 2 ? `/karsilastir?ids=${selected.join(',')}` : '/karsilastir'}
					aria-disabled={selected.length < 2}
					onclick={(e) => {
						if (selected.length < 2) e.preventDefault();
					}}
					>{formatMessage('overview.goCompare', $locale, { count: selected.length })}</a
				>
				<a href="/karsilastir">{messages['overview.allCompare']}</a>
			</p>
		</section>
	{:else}
		<p class="state">{messages['overview.empty']}</p>
	{/if}

	<EvidenceDrawer request={drawerRequest} onClose={() => (drawerRequest = null)} />
</main>

<style>
	.overview {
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
		margin-bottom: 22px;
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
		font-size: clamp(30px, 5vw, 44px);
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
		max-width: 72ch;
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
	.nav a,
	.cmp-actions a {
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
	.nav a:hover,
	.cmp-actions a:hover {
		border-color: var(--nv-bio);
		color: var(--nv-gold);
		background: var(--nv-surface-2);
	}
	.nav a:focus-visible,
	.cmp-actions a:focus-visible,
	.kpi:focus-visible,
	.cell:focus-visible,
	.prop-row:focus-visible,
	.pick input:focus-visible {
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
	.block {
		margin-top: 32px;
	}
	.kpis {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
		gap: 12px;
	}
	.kpi {
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		gap: 5px;
		min-height: 44px;
		padding: 16px 16px 14px;
		border: 1px solid var(--fx-border-soft, var(--nv-border));
		border-radius: var(--nv-radius-lg, 16px);
		background-color: var(--nv-surface);
		background-image: var(--fx-gradient-surface, linear-gradient(160deg, #12343a, #0a2026));
		color: var(--nv-text);
		font: inherit;
		text-align: left;
		cursor: pointer;
		box-shadow: var(--fx-shadow-card, 0 10px 28px rgba(0, 0, 0, 0.28));
		transition:
			border-color var(--nv-return-ms) var(--fx-ease, ease),
			box-shadow var(--nv-return-ms) var(--fx-ease, ease),
			transform var(--nv-return-ms) var(--fx-ease, ease);
	}
	.kpi:hover {
		border-color: var(--nv-bio);
		box-shadow: var(--fx-shadow-card-hover, 0 16px 36px rgba(0, 0, 0, 0.38));
		transform: translateY(-2px);
	}
	.kpi-label {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		font-family: var(--nv-font-mono);
		font-size: 10px;
		letter-spacing: 0.1em;
		text-transform: uppercase;
		color: var(--nv-gold);
	}
	.kpi-label :global(svg) {
		color: var(--nv-bio);
		flex: none;
	}
	.kpi-value {
		font-family: var(--nv-font-display);
		font-size: 34px;
		font-weight: 500;
		line-height: 1.1;
		color: var(--nv-text);
	}
	.kpi-value.conflict {
		color: var(--nv-danger-accent);
	}
	.slash {
		color: var(--nv-text-2);
		font-size: 22px;
	}
	.spark {
		width: 100%;
		height: 38px;
		margin-top: 2px;
	}
	.spark polyline {
		fill: none;
		stroke: var(--nv-teal);
		stroke-width: 1.6;
		vector-effect: non-scaling-stroke;
	}
	.kpi-note {
		font-size: 11px;
		color: var(--nv-text-2);
		line-height: 1.4;
	}
	.kpi-cta {
		font-size: 10.5px;
		color: var(--nv-bio);
		margin-top: 2px;
	}
	.tabular {
		font-family: var(--nv-font-mono);
		font-variant-numeric: tabular-nums;
	}
	.coverage-bar {
		display: block;
		width: 100%;
		height: 8px;
		background: rgba(191, 224, 220, 0.14);
		border-radius: 1px;
		overflow: hidden;
	}
	.coverage-bar span {
		display: block;
		height: 100%;
		background: var(--nv-teal);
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
		min-width: 760px;
		font-size: 12px;
		color: var(--nv-text);
	}
	.matrix th,
	.matrix td {
		border: 1px solid var(--nv-border);
		padding: 3px;
		text-align: left;
		vertical-align: middle;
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
		color: var(--nv-text);
	}
	.matrix tbody th a {
		color: inherit;
		text-decoration: none;
		display: inline-flex;
		align-items: center;
		min-height: 44px;
		min-width: 44px;
	}
	.matrix tbody th a:hover {
		text-decoration: underline;
		color: var(--nv-bio);
	}
	.matrix tbody th .note {
		display: block;
		font-size: 10px;
		font-weight: 400;
		color: var(--nv-text-2);
	}
	.cell {
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		gap: 1px;
		width: 100%;
		min-height: 44px;
		border: none;
		border-radius: 1px;
		padding: 5px 7px;
		font: inherit;
		color: var(--nv-text);
		text-align: left;
		cursor: pointer;
	}
	.cell > .tabular {
		font-size: 13px;
		font-weight: 600;
		color: var(--nv-text);
	}
	.cell-sub {
		font-size: 9.5px;
		color: var(--nv-text-2);
	}
	.empty-cell {
		display: grid;
		place-items: center;
		background: rgba(88, 190, 192, 0.04);
		color: var(--nv-text-muted);
		border: 1px dashed var(--nv-border);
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
	.prop-list {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.prop-row {
		display: grid;
		grid-template-columns: minmax(120px, 180px) 1fr auto;
		align-items: center;
		gap: 10px;
		width: 100%;
		min-height: 44px;
		padding: 6px 10px;
		border: 1px solid var(--nv-border);
		border-radius: var(--nv-radius-sm);
		background: var(--nv-surface);
		color: var(--nv-text);
		font: inherit;
		font-size: 13px;
		text-align: left;
		cursor: pointer;
	}
	.prop-row:hover {
		border-color: var(--nv-bio);
	}
	.prop-name {
		font-weight: 600;
	}
	.prop-bar {
		display: block;
		height: 10px;
		background: rgba(191, 224, 220, 0.12);
		border-radius: 1px;
		overflow: hidden;
	}
	.prop-bar span {
		display: block;
		height: 100%;
		background: var(--nv-teal);
	}
	.prop-count {
		font-size: 11px;
		color: var(--nv-text-2);
		white-space: nowrap;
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
		padding: 6px 12px;
		border: 1px solid var(--nv-border-strong);
		border-radius: var(--nv-radius-pill);
		background: var(--nv-surface);
		color: var(--nv-text);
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
		box-shadow: inset 0 0 0 1px rgba(191, 224, 220, 0.16);
	}
	.pick input {
		width: 24px;
		height: 24px;
		accent-color: var(--nv-teal);
	}
	.pick .note {
		font-size: 10.5px;
		color: var(--nv-text-2);
	}
	.cmp-actions {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
		margin: 10px 0 0;
	}
	.cmp-actions a.primary {
		background: var(--nv-bio);
		color: var(--nv-text-on-accent);
		border-color: var(--nv-bio);
		font-weight: 600;
	}
	.cmp-actions a.disabled {
		opacity: 0.45;
		cursor: not-allowed;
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
		.overview {
			padding: 18px 12px 48px;
		}
		.masthead {
			padding: 16px 14px 14px;
		}
		.masthead h1 {
			font-size: clamp(1.9rem, 9vw, 2.5rem);
		}
		.kpi {
			padding: 14px;
		}
		.prop-row {
			grid-template-columns: 1fr auto;
		}
		.prop-bar {
			grid-column: 1 / -1;
			order: 3;
		}
		.nav {
			gap: 6px;
		}
		.nav a {
			flex: 1 1 auto;
			justify-content: center;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.kpi,
		.kpi:hover,
		.pick,
		.nav a,
		.cmp-actions a {
			transition: none;
			transform: none;
		}
	}
	@media (forced-colors: active) {
		.masthead,
		.kpi {
			background: Canvas;
			color: CanvasText;
			border: 2px solid ButtonText;
		}
	}

	/* ---- Liquid Glass v4 surface overrides ---- */
	.overview.nv-root {
		max-width: var(--lg-container-max);
		background: transparent;
		background-image: none;
		color: var(--lg-text-1);
		padding-inline: var(--lg-gutter);
	}
	.overview .masthead,
	.overview .kpi,
	.overview .state,
	.overview .matrix-wrap,
	.overview .prop-row,
	.overview .pick {
		background: var(--lg-glass-fill);
		border: 1px solid var(--lg-divider);
		border-radius: var(--lg-radius-card);
		box-shadow: var(--lg-shadow);
		color: var(--lg-text-1);
	}
	.overview .masthead { padding: 26px 28px 22px; border-radius: var(--lg-radius-card); }
	.overview .kpi { border-radius: var(--lg-radius-card); }
	.overview .kpis { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; }
	.overview .nav a,
	.overview .cmp-actions a {
		font-family: var(--lg-font-body);
		border-color: var(--lg-divider);
		background: var(--lg-cta-secondary-bg);
		color: var(--lg-cta-secondary-fg);
	}
	.overview .cmp-actions a.primary,
	.overview .pick.on {
		background: var(--lg-cta-primary-bg);
		color: var(--lg-cta-primary-fg);
		border-color: transparent;
	}
	.overview h1, .overview h2 { font-family: var(--lg-font-display); font-weight: 400; }
	.overview .lede { max-width: 65ch; }
	@media (max-width: 900px) { .overview .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
	@media (max-width: 640px) { .overview.nv-root { padding-inline: var(--lg-gutter-mobile); } .overview .kpis { grid-template-columns: 1fr; } }


	.sr-only {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip: rect(0 0 0 0);
		white-space: nowrap;
	}
	/* ---- Liquid Glass v4 full-suite overview ---- */
	.overview {
		max-width: 1180px;
		padding: calc(var(--lg-nav-clearance)) 0 64px;
		background: transparent;
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
	}
	.overview .atlas-head {
		text-align: center;
		max-width: 720px;
		margin: 4px auto 16px;
		padding: 0;
		border: 0;
		background: transparent;
		box-shadow: none;
		overflow: visible;
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 6px;
	}
	.overview .atlas-head h1 {
		font-size: clamp(2rem, 3.6vw, 2.85rem);
		margin: 0;
	}
	.overview .atlas-head .lede {
		margin: 0;
		font-size: 14.5px;
		line-height: 1.48;
		color: var(--lg-text-2);
	}
	.overview .nav {
		display: flex;
		flex-wrap: wrap;
		justify-content: center;
		gap: 8px;
		margin-top: 8px;
	}
	.overview .nav a {
		min-height: 44px;
		padding: 0 14px;
		font-family: var(--lg-font-body);
		font-size: 12px;
		text-decoration: none;
	}
	.overview .kpis {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 14px;
		margin-bottom: 16px;
	}
	.overview .kpi {
		min-height: 114px;
		padding: 14px 16px;
		gap: 6px;
		justify-content: space-between;
		border: 0;
		background: var(--lg-glass-fill);
		color: var(--lg-text-1);
	}
	.overview .kpi .kpi-label {
		font-family: var(--lg-font-mono);
		font-size: 10.5px;
		letter-spacing: 0.08em;
		color: var(--lg-text-muted);
	}
	.overview .kpi .kpi-label :global(svg) { color: var(--lg-text-muted); }
	.overview .kpi .kpi-value {
		font-family: var(--lg-font-display);
		font-size: 30px;
		font-weight: 400;
		letter-spacing: -0.02em;
		line-height: 1.08;
	}
	.overview .kpi .kpi-value.conflict { color: var(--lg-text-1); }
	.overview .kpi .kpi-note { font-size: 12px; color: var(--lg-text-2); }
	.overview .kpi .kpi-cta { display: none; }
	.overview .spark { height: 26px; }
	.overview .spark polyline { stroke: var(--lg-chart-line); }
	.overview .coverage-bar,
	.overview .atlas-bar {
		display: block;
		height: 7px;
		border-radius: 9999px;
		background: rgba(255, 255, 255, 0.16);
		overflow: hidden;
	}
	.overview .coverage-bar > span,
	.overview .atlas-bar > span {
		display: block;
		height: 100%;
		border-radius: 9999px;
		background: var(--lg-chart-line);
	}
	.overview .atlas-split {
		display: grid;
		grid-template-columns: minmax(0, 0.82fr) minmax(0, 1.18fr);
		gap: 16px;
		align-items: stretch;
		margin-bottom: 16px;
	}
	.overview .panel {
		border-radius: var(--lg-radius-card);
		padding: 18px 20px;
		background: var(--lg-glass-fill);
		border: 0;
		box-shadow: var(--lg-shadow);
		display: flex;
		flex-direction: column;
		gap: 10px;
		color: var(--lg-text-1);
	}
	.overview .panel h2 {
		margin: 0;
		font-family: var(--lg-font-body);
		font-size: 17px;
		font-weight: 600;
		color: var(--lg-text-1);
	}
	.overview .panel-sub {
		margin: 0;
		font-size: 12.5px;
		color: var(--lg-text-muted);
	}
	.overview .basin-list {
		display: flex;
		flex-direction: column;
		gap: 14px;
		margin-top: 6px;
	}
	.overview .basin-row {
		display: grid;
		grid-template-columns: 126px minmax(0, 1fr) 62px;
		align-items: center;
		gap: 12px;
		font-size: 13px;
		color: var(--lg-text-2);
	}
	.overview .basin-name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
	.overview .basin-count { text-align: right; font-size: 12px; }
	.overview .table-wrap {
		border: 0;
		background: transparent;
		border-radius: 0;
		overflow-x: auto;
	}
	.overview .lg-table {
		width: 100%;
		border-collapse: collapse;
		font-size: 13px;
		color: var(--lg-text-2);
	}
	.overview .lg-table th {
		text-align: left;
		padding: 8px 10px;
		font-family: var(--lg-font-mono);
		font-size: 10.5px;
		letter-spacing: 0.06em;
		text-transform: uppercase;
		color: var(--lg-text-muted);
		border-bottom: 1px solid var(--lg-divider);
	}
	.overview .lg-table td {
		padding: 7px 10px;
		border-bottom: 1px solid rgba(255, 255, 255, 0.09);
		vertical-align: middle;
	}
	.overview .lg-table tbody tr:last-child td { border-bottom: 0; }
	.overview .cell-strong { color: var(--lg-text-1); }
	.overview .quick-link {
		min-height: 44px;
		padding: 0 12px;
		font-size: 12px;
		text-decoration: none;
	}
	.overview .block { margin-top: 16px; }
	.overview .block > h2 {
		margin: 0 0 8px;
		font-family: var(--lg-font-body);
		font-size: 18px;
		font-weight: 600;
	}
	.overview .block > .lede {
		margin: 0 0 10px;
		font-size: 12.5px;
		color: var(--lg-text-muted);
	}
	.overview .matrix-wrap {
		border: 1px solid var(--lg-divider);
		background: var(--lg-glass-fill);
		border-radius: var(--lg-radius-card);
		backdrop-filter: blur(var(--lg-blur)) saturate(var(--lg-saturate)) brightness(var(--lg-brightness));
		-webkit-backdrop-filter: blur(var(--lg-blur)) saturate(var(--lg-saturate)) brightness(var(--lg-brightness));
		box-shadow: var(--lg-shadow);
		overflow-x: auto;
	}
	.overview .matrix th,
	.overview .matrix td { border-color: var(--lg-divider); color: var(--lg-text-2); }
	.overview .matrix thead th { color: var(--lg-text-muted); }
	.overview .matrix tbody th a { color: var(--lg-text-1); }
	.overview .prop-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
	.overview .prop-row {
		width: 100%;
		min-height: 44px;
		display: grid;
		grid-template-columns: 180px minmax(0, 1fr) auto;
		gap: 12px;
		align-items: center;
		padding: 8px 12px;
		border: 0;
		border-radius: var(--lg-radius-sm);
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-1);
		text-align: left;
		cursor: pointer;
	}
	.overview .prop-bar { height: 7px; border-radius: 9999px; background: rgba(255,255,255,0.16); overflow: hidden; }
	.overview .prop-bar > span { display: block; height: 100%; background: var(--lg-chart-line); border-radius: 9999px; }
	.overview .pick-list { list-style: none; margin: 10px 0; padding: 0; display: flex; flex-wrap: wrap; gap: 8px; }
	.overview .pick {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		min-height: 44px;
		padding: 6px 13px;
		border: 0;
		border-radius: var(--lg-radius-pill);
		background: var(--lg-glass-sec-fill);
		color: var(--lg-text-1);
		font-size: 13px;
		cursor: pointer;
	}
	.overview .pick.on { background: var(--lg-pill-active-bg); color: var(--lg-pill-active-fg); font-weight: 600; }
	.overview .cmp-actions { display: flex; flex-wrap: wrap; gap: 10px; margin: 10px 0 0; }
	.overview .cmp-actions a {
		min-height: 44px;
		padding: 0 16px;
		font-family: var(--lg-font-body);
		font-size: 12.5px;
		text-decoration: none;
	}
	.overview .cmp-actions a.primary { background: var(--lg-cta-primary-bg); color: var(--lg-cta-primary-fg); }
	.overview .state {
		border: 1px dashed var(--lg-divider);
		padding: 16px;
		font-size: 13px;
		color: var(--lg-text-2);
		background: var(--lg-glass-inset-bg);
		border-radius: var(--lg-radius-md);
	}
	@media (max-width: 980px) {
		.overview .kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
		.overview .atlas-split { grid-template-columns: 1fr; }
	}
	@media (max-width: 640px) {
		.overview .kpis { grid-template-columns: 1fr; }
	}

</style>
