<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import { Diamond, TriangleExclamationPoint } from '@lucide/svelte';
	import {
		depthPointToEvidence,
		fetchDepthProfile,
		fetchTemporal,
		propertyLabel,
		temporalPointToEvidence,
		TREND_PROPERTIES,
		type Aggregate,
		type DepthPoint,
		type DrawerRequest,
		type TemporalPoint,
		type TemporalResponse,
		type DepthProfileResponse
	} from '$lib/data';
	import {
		dictionaryFor,
		formatDecimal,
		formatMessage,
		locale,
		type DictionaryKey
	} from '$lib/i18n';
	import type { Locale } from '$lib/i18n';
	import { isOutlierValue } from '$lib/evidence';
	import { buildPropQuery, pointReadout, queryParam } from '$lib/ux';

	/**
	 * Clean interactive detail charts (G2-5, Gate 1 §3.2): temporal trend and
	 * depth profile over existing bounded endpoints. Every point is a real
	 * evidence <button>; conflicting same-year values stay separate amber
	 * diamond markers (never averaged). Presentation threshold bands are
	 * labelled as such; depth points exist only with a proven depth link
	 * (no inferred depth). Each figure ships a semantic expandable table.
	 */
	let {
		bodyId,
		lakeName,
		aggregates,
		onEvidence
	}: {
		bodyId: number;
		lakeName: string;
		aggregates: Aggregate[];
		onEvidence: (req: DrawerRequest) => void;
	} = $props();

	const messages = $derived(dictionaryFor($locale));
	const trendOptions = $derived.by(() => {
		const present = aggregates
			.map((a) => a.property_key)
			.filter((p) => (TREND_PROPERTIES as readonly string[]).includes(p));
		const opts = present.length ? [...new Set(present)] : [...TREND_PROPERTIES];
		return opts;
	});
	const depthOptions = $derived(trendOptions);

	let trendProperty = $state('temperature');
	let fromYear = $state<number | undefined>(undefined);
	let toYear = $state<number | undefined>(undefined);
	let trend = $state<TemporalResponse | null>(null);
	let trendLoading = $state(false);
	let trendFailed = $state(false);
	let trendSeq = 0;
	let trendAbort: AbortController | null = null;

	let depthProperty = $state('temperature');
	let depthBand = $state('all');
	/** Hover/focus readouts shown before a point is clicked (never averaged). */
	let trendReadout = $state('');
	let depthReadout = $state('');
	// Measured plot boxes drive target-size-safe point clustering.
	let trendPlotW = $state(0);
	let trendPlotH = $state(0);
	let depthPlotW = $state(0);
	let depthPlotH = $state(0);
	let depthData = $state<DepthProfileResponse | null>(null);
	let depthLoading = $state(false);
	let depthFailed = $state(false);
	let depthSeq = 0;
	let depthAbort: AbortController | null = null;

	function isAbortError(error: unknown): boolean {
		return error instanceof DOMException
			? error.name === 'AbortError'
			: error instanceof Error && error.name === 'AbortError';
	}

	async function loadTrend(): Promise<void> {
		const seq = ++trendSeq;
		trendAbort?.abort();
		const ctrl = new AbortController();
		trendAbort = ctrl;
		trendLoading = true;
		trendFailed = false;
		if (fromYear != null && toYear != null && fromYear > toYear) {
			trend = null;
			trendLoading = false;
			return;
		}
		try {
			const data = await fetchTemporal(bodyId, trendProperty, fromYear, toYear, ctrl.signal);
			if (seq !== trendSeq) return;
			trend = data;
		} catch (error) {
			if (seq !== trendSeq || isAbortError(error)) return;
			trend = null;
			trendFailed = true;
		} finally {
			if (seq === trendSeq) trendLoading = false;
		}
	}

	async function loadDepth(): Promise<void> {
		const seq = ++depthSeq;
		depthAbort?.abort();
		const ctrl = new AbortController();
		depthAbort = ctrl;
		depthLoading = true;
		depthFailed = false;
		try {
			const data = await fetchDepthProfile(bodyId, depthProperty, ctrl.signal);
			if (seq !== depthSeq) return;
			depthData = data;
		} catch (error) {
			if (seq !== depthSeq || isAbortError(error)) return;
			depthData = null;
			depthFailed = true;
		} finally {
			if (seq === depthSeq) depthLoading = false;
		}
	}

	onDestroy(() => {
		trendSeq += 1;
		depthSeq += 1;
		trendAbort?.abort();
		depthAbort?.abort();
	});

	let urlReady = $state(false);

	onMount(() => {
		const present = new Set(aggregates.map((a) => a.property_key));
		const first =
			TREND_PROPERTIES.find((p) => present.has(p)) ??
			(aggregates.find((a) => (TREND_PROPERTIES as readonly string[]).includes(a.property_key))
				?.property_key ?? null);
		const requested = queryParam(window.location.search, 'prop');
		if (requested && trendOptions.includes(requested)) {
			trendProperty = requested;
			depthProperty = requested;
		} else if (first) {
			trendProperty = first;
			depthProperty = first;
		}
		urlReady = true;
	});

	// Bookmarkable view state: ?prop= mirrors the active chart property.
	$effect(() => {
		if (!urlReady || typeof window === 'undefined') return;
		const basePath = `/sular/${bodyId}`;
		// A late effect run after SvelteKit navigation away must never rewrite the
		// destination route's URL with this lake's query string.
		if (window.location.pathname !== basePath) return;
		const prop = trendProperty;
		const next = `${basePath}${buildPropQuery(prop)}`;
		if (`${window.location.pathname}${window.location.search}` !== next) {
			// Preserve SvelteKit's history state so browser Back restores the route.
			window.history.replaceState(window.history.state, '', next);
		}
	});

	$effect(() => {
		if (trendOptions.length && !trendOptions.includes(trendProperty)) trendProperty = trendOptions[0];
	});
	$effect(() => {
		void trendProperty;
		void fromYear;
		void toYear;
		if (bodyId) void loadTrend();
	});
	$effect(() => {
		void depthProperty;
		if (bodyId) void loadDepth();
	});

	function openPoint(p: TemporalPoint): void {
		onEvidence({
			kind: 'measurement',
			id: p.id,
			title: formatMessage('charts.pointTitleYear', $locale, {
				lake: lakeName,
				property: propertyLabel(p.property_key, $locale),
				value: fmt(p.value_si),
				unit: p.unit_si ?? '',
				year: p.year
			})
		});
	}

	function openDepthPoint(p: DepthPoint): void {
		onEvidence({
			kind: 'measurement',
			id: p.id,
			title: formatMessage('charts.pointTitleDepth', $locale, {
				lake: lakeName,
				property: propertyLabel(p.property_key, $locale),
				value: fmt(p.value_si),
				unit: p.unit_si ?? '',
				depth: fmt(p.depth_m)
			})
		});
	}

	function openConflictPoints(points: TemporalPoint[]): void {
		const rows = points.map((p) => temporalPointToEvidence(p, $locale));
		onEvidence({
			kind: 'rows',
			title: formatMessage('charts.conflictTitle', $locale, { lake: lakeName }),
			rows,
			conflict: true,
			note: formatMessage('charts.conflictNote', $locale, { count: points.length })
		});
	}

	const fmt = (n: number | null | undefined): string =>
		n == null
			? '—'
			: Number.isInteger(n)
				? formatDecimal(n, $locale, { maximumFractionDigits: 0 })
				: formatDecimal(n, $locale, { maximumFractionDigits: 2 });

	function showTemporalReadout(p: TemporalPoint): void {
		trendReadout = pointReadout(propertyLabel(p.property_key, $locale), p.value_si, p.unit_si, String(p.year), {
			conflict: Boolean(p.is_conflict),
			outlier: true
		}, $locale);
	}
	function showDepthReadout(p: DepthPoint): void {
		depthReadout = pointReadout(
			propertyLabel(p.property_key, $locale),
			p.value_si,
			p.unit_si,
			formatMessage('charts.pointDepth', $locale, { depth: fmt(p.depth_m) }),
			{ conflict: Boolean(p.is_conflict), outlier: true },
			$locale
		);
	}
	function clearReadout(kind: 'trend' | 'depth'): void {
		if (kind === 'trend') trendReadout = '';
		else depthReadout = '';
	}

	// --- Target-size-safe point clustering (WCAG 2.2 AA 2.5.8) ---
	// Overlapping 44px point targets are grouped under one representative
	// target. Every grouped member stays in the data table and in the
	// representative's readout and drawer; values are never averaged.
	interface PointCluster<T> {
		rep: T;
		members: T[];
		x: number;
		y: number;
		conflict: boolean;
	}
	const MIN_TARGET_PX = 44;
	function clusterPoints<T>(
		points: T[],
		pos: (p: T) => { x: number; y: number },
		isConflict: (p: T) => boolean,
		plotW: number,
		plotH: number
	): PointCluster<T>[] {
		const thrX = plotW > 0 ? (MIN_TARGET_PX / plotW) * 100 : 13;
		const thrY = plotH > 0 ? (MIN_TARGET_PX / plotH) * 100 : 22;
		const out: PointCluster<T>[] = [];
		for (const p of points) {
			const { x, y } = pos(p);
			const hit = out.find((c) =>
				c.members.some((m) => {
					const q = pos(m);
					return Math.abs(q.x - x) < thrX && Math.abs(q.y - y) < thrY;
				})
			);
			if (hit) {
				hit.members.push(p);
				hit.conflict ||= isConflict(p);
			} else {
				out.push({ rep: p, members: [p], x, y, conflict: isConflict(p) });
			}
		}
		return out;
	}
	function showTemporalClusterReadout(c: PointCluster<TemporalPoint>): void {
		const lines = c.members
			.slice(0, 4)
			.map((p) =>
				pointReadout(propertyLabel(p.property_key, $locale), p.value_si, p.unit_si, String(p.year), {
					conflict: Boolean(p.is_conflict)
				}, $locale)
			);
		trendReadout =
			lines.join(' · ') +
			(c.members.length > 4 ? formatMessage('charts.moreClusterRecords', $locale, { count: c.members.length - 4 }) : '');
	}
	function showDepthClusterReadout(c: PointCluster<DepthPoint>): void {
		const lines = c.members
			.slice(0, 4)
			.map((p) =>
				pointReadout(
					propertyLabel(p.property_key, $locale),
					p.value_si,
					p.unit_si,
					formatMessage('charts.pointDepth', $locale, { depth: fmt(p.depth_m) }),
					{ conflict: Boolean(p.is_conflict) },
					$locale
				)
			);
		depthReadout =
			lines.join(' · ') +
			(c.members.length > 4 ? formatMessage('charts.moreClusterRecords', $locale, { count: c.members.length - 4 }) : '');
	}
	function temporalClusterLabel(c: PointCluster<TemporalPoint>): string {
		if (c.members.length === 1) {
			const p = c.members[0];
			return formatMessage('charts.clusterSingleAria', $locale, {
				property: propertyLabel(p.property_key, $locale),
				value: fmt(p.value_si),
				unit: p.unit_si ?? '',
				position: String(p.year),
				conflict: p.is_conflict ? messages['charts.clusterConflict'] : ''
			});
		}
		const shown = c.members.slice(0, 4).map((p) => `${fmt(p.value_si)} ${p.unit_si ?? ''} (${p.year})`);
		return formatMessage('charts.clusterAria', $locale, {
			count: c.members.length,
			shown: shown.join('; '),
			more: c.members.length > 4 ? '; …' : ''
		});
	}
	function depthClusterLabel(c: PointCluster<DepthPoint>): string {
		if (c.members.length === 1) {
			const p = c.members[0];
			return formatMessage('charts.clusterSingleAria', $locale, {
				property: propertyLabel(p.property_key, $locale),
				value: fmt(p.value_si),
				unit: p.unit_si ?? '',
				position: formatMessage('charts.pointDepth', $locale, { depth: fmt(p.depth_m) }),
				conflict: p.is_conflict ? messages['charts.clusterConflict'] : ''
			});
		}
		const shown = c.members
			.slice(0, 4)
			.map((p) => `${fmt(p.value_si)} ${p.unit_si ?? ''} (${fmt(p.depth_m)} m)`);
		return formatMessage('charts.clusterAria', $locale, {
			count: c.members.length,
			shown: shown.join('; '),
			more: c.members.length > 4 ? '; …' : ''
		});
	}
	function openTemporalCluster(c: PointCluster<TemporalPoint>): void {
		if (c.members.length === 1) {
			openPoint(c.members[0]);
			return;
		}
		onEvidence({
			kind: 'rows',
			title: formatMessage('charts.clusterTitle', $locale, { lake: lakeName, count: c.members.length }),
			rows: c.members.map((p) => temporalPointToEvidence(p, $locale)),
			conflict: c.conflict,
			note: formatMessage('charts.clusterNote', $locale, { count: c.members.length })
		});
	}
	function openDepthCluster(c: PointCluster<DepthPoint>): void {
		if (c.members.length === 1) {
			openDepthPoint(c.members[0]);
			return;
		}
		onEvidence({
			kind: 'rows',
			title: formatMessage('charts.clusterDepthTitle', $locale, { lake: lakeName, count: c.members.length }),
			rows: c.members.map((p) => depthPointToEvidence(p, $locale)),
			conflict: c.conflict,
			note: formatMessage('charts.clusterNote', $locale, { count: c.members.length })
		});
	}

	// --- Temporal scales (first facet = most points) ---
	const facet = $derived.by(() => {
		const groups = trend?.groups ?? [];
		return [...groups].sort((a, b) => b.points.length - a.points.length)[0] ?? null;
	});
	const conflictCount = $derived(
		(facet?.points ?? []).filter((p) => p.is_conflict).length
	);
	const temporalOutliers = $derived.by(() => {
		const pts = facet?.points ?? [];
		return pts.filter((p) => isOutlierValue(facet?.property_key, p.value_si));
	});
	const temporalInRange = $derived.by(() => {
		const pts = facet?.points ?? [];
		const inRange = pts.filter((p) => !isOutlierValue(facet?.property_key, p.value_si));
		return inRange.length > 0 ? inRange : pts;
	});
	const hasTemporalOutliers = $derived(
		temporalOutliers.length > 0 && temporalInRange.length < (facet?.points ?? []).length
	);
	const tDomain = $derived.by(() => {
		const pts = temporalInRange;
		if (!pts.length) return null;
		const years = pts.map((p) => p.year);
		const vals = pts.map((p) => p.value_si);
		const yMin = Math.min(...vals);
		const yMax = Math.max(...vals);
		const pad = (yMax - yMin) * 0.08 || 1;
		return {
			xMin: Math.min(...years),
			xMax: Math.max(...years),
			yMin: yMin - pad,
			yMax: yMax + pad
		};
	});
	const tX = (year: number): number => {
		if (!tDomain) return 50;
		const span = Math.max(1, tDomain.xMax - tDomain.xMin);
		return 6 + ((year - tDomain.xMin) / span) * 88;
	};
	const tY = (v: number): number => {
		if (!tDomain) return 50;
		const span = tDomain.yMax - tDomain.yMin;
		return 92 - ((v - tDomain.yMin) / span) * 84;
	};
	const tPointY = (p: TemporalPoint): number => {
		if (!hasTemporalOutliers) return tY(p.value_si);
		if (!isOutlierValue(facet?.property_key, p.value_si)) return tY(p.value_si);
		if (!tDomain) return 50;
		return p.value_si > tDomain.yMax ? 5 : 95;
	};
	const band = $derived.by(() => {
		const b = (trend?.threshold_bands ?? []).find(
			(x) => x.property_key === facet?.property_key && x.unit_si === (facet?.unit_si ?? '')
		);
		return b ?? null;
	});
	const linePoints = $derived.by(() => {
		const pts = [...temporalInRange].sort((a, b) => a.year - b.year || a.id - b.id);
		return pts.map((p) => `${tX(p.year)},${tY(p.value_si)}`).join(' ');
	});

	// --- Depth scales ---
	const dPointsAll = $derived(depthData?.points ?? []);
	const dPoints = $derived(
		depthBand === 'all' ? dPointsAll : dPointsAll.filter((p) => p.depth_band === depthBand)
	);
	const depthOutliers = $derived(
		dPoints.filter((p) => isOutlierValue(depthProperty, p.value_si))
	);
	const depthInRange = $derived.by(() => {
		const inRange = dPoints.filter((p) => !isOutlierValue(depthProperty, p.value_si));
		return inRange.length > 0 ? inRange : dPoints;
	});
	const hasDepthOutliers = $derived(
		depthOutliers.length > 0 && depthInRange.length < dPoints.length
	);
	const dDomain = $derived.by(() => {
		const pts = depthInRange;
		if (!pts.length) return null;
		const vals = pts.map((p) => p.value_si);
		const depths = dPoints.map((p) => p.depth_m);
		const vMin = Math.min(...vals);
		const vMax = Math.max(...vals);
		const vPad = (vMax - vMin) * 0.1 || 1;
		return { vMin: vMin - vPad, vMax: vMax + vPad, dMax: Math.max(30, ...depths) };
	});
	const dX = (v: number): number => {
		if (!dDomain) return 50;
		return 6 + ((v - dDomain.vMin) / (dDomain.vMax - dDomain.vMin)) * 88;
	};
	const dPointX = (p: DepthPoint): number => {
		if (!hasDepthOutliers || !isOutlierValue(depthProperty, p.value_si)) return dX(p.value_si);
		if (!dDomain) return 50;
		return p.value_si > dDomain.vMax ? 94 : 6;
	};
	const dY = (d: number): number => {
		if (!dDomain) return 50;
		return 4 + (d / dDomain.dMax) * 92;
	};

	const temporalClusters = $derived(
		clusterPoints(
			(facet?.points ?? []).filter(
				(p) => !(hasTemporalOutliers && isOutlierValue(facet?.property_key, p.value_si))
			),
			(p) => ({ x: tX(p.year), y: tPointY(p) }),
			(p) => Boolean(p.is_conflict),
			trendPlotW,
			trendPlotH
		)
	);
	const depthClusters = $derived(
		clusterPoints(
			dPoints.filter((p) => !(hasDepthOutliers && isOutlierValue(depthProperty, p.value_si))),
			(p) => ({ x: dPointX(p), y: dY(p.depth_m) }),
			(p) => Boolean(p.is_conflict),
			depthPlotW,
			depthPlotH
		)
	);
	const DEPTH_BAND_KEYS: Record<string, DictionaryKey> = {
		epilimnion_araligi: 'charts.depthEpilimnion',
		orta_derinlik: 'charts.depthMiddle',
		hipolimnion_araligi: 'charts.depthHypolimnion'
	};
	function depthBandText(p: DepthPoint): string {
		const key = p.depth_band ? DEPTH_BAND_KEYS[p.depth_band] : undefined;
		return key ? messages[key] : (p.depth_band_label ?? '—');
	}
</script>

<div class="charts-row">
<section class="viz lg-chart-card lg-surface" aria-labelledby="viz-temporal-h">
	<h2 id="viz-temporal-h" class="nv-display" data-testid="temporal-heading">{messages['charts.temporalTitle']}</h2>
	<p class="lede">
		{formatMessage('charts.temporalLede', $locale, { lake: lakeName })}
	</p>
	<div class="controls">
		<label for="trend-property">{messages['charts.parameter']}</label>
		<select id="trend-property" bind:value={trendProperty} data-testid="trend-property-select">
			{#each trendOptions as p (p)}
				<option value={p}>{propertyLabel(p, $locale)}</option>
			{/each}
		</select>
		<label for="trend-from">{messages['charts.fromYear']}</label>
		<input
			id="trend-from"
			type="number"
			min="1900"
			max="2199"
			placeholder="—"
			bind:value={fromYear}
			data-testid="trend-from-year"
		/>
		<label for="trend-to">{messages['charts.toYear']}</label>
		<input
			id="trend-to"
			type="number"
			min="1900"
			max="2199"
			placeholder="—"
			bind:value={toYear}
			data-testid="trend-to-year"
		/>
		{#if fromYear != null && toYear != null && fromYear > toYear}
			<p class="note alert" role="alert">{messages['charts.yearRangeError']}</p>
		{/if}
		{#if trend?.undated_count}
			<p class="note" role="status">
				{formatMessage('charts.undatedNote', $locale, { count: trend.undated_count })}
			</p>
		{/if}
	</div>

	{#if trendLoading}<p class="state" role="status">{messages['charts.temporalLoading']}</p>
	{:else if trendFailed}<p class="state error" role="alert">{messages['charts.temporalFailed']}</p>
	{:else if !facet || facet.points.length === 0}
		<p class="empty" data-testid="temporal-empty">
			{messages['charts.temporalEmpty']}
		</p>
	{:else}
		<figure class="chart" aria-label={formatMessage('charts.temporalFigureAria', $locale, { property: propertyLabel(facet.property_key, $locale) })}>
			<figcaption>
				{formatMessage('charts.temporalCaption', $locale, {
					property: propertyLabel(facet.property_key, $locale),
					unit: facet.unit_si || messages['common.unitless'],
					from: tDomain?.xMin ?? '',
					to: tDomain?.xMax ?? '',
					count: facet.points.length
				})}
				{#if band}{messages['charts.bandNote']}{/if}
				{#if hasTemporalOutliers}
					<span class="outlier-chip" data-testid="temporal-outlier-badge" title={messages['charts.outlierTitle']}>
						<TriangleExclamationPoint size={11} strokeWidth={1.9} aria-hidden="true" /> {formatMessage('charts.outlierCount', $locale, { count: temporalOutliers.length })}
					</span>
				{/if}
				{#if conflictCount > 0}
					<button
						type="button"
						class="conflict-chip"
						data-testid="temporal-conflict-badge"
						aria-label={formatMessage('charts.conflictAria', $locale, { count: conflictCount })}
						onclick={() => openConflictPoints((facet?.points ?? []).filter((p) => p.is_conflict))}
						><Diamond size={11} strokeWidth={1.9} aria-hidden="true" /> {formatMessage('charts.conflictCount', $locale, { count: conflictCount })}</button
					>
				{/if}
				{#if hasTemporalOutliers}
					<span class="outlier-note" data-testid="temporal-outlier-note">
						{formatMessage('charts.temporalOutlierNote', $locale, { count: temporalOutliers.length })}
					</span>
				{/if}
			</figcaption>
			<div
				class="plot"
				data-testid="temporal-plot"
				bind:clientWidth={trendPlotW}
				bind:clientHeight={trendPlotH}
			>
				<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
					{#if band && tDomain}
						<rect
							x="4"
							width="92"
							y={band.upper != null ? tY(band.upper) : 4}
							height={(band.upper != null ? tY(band.lower ?? tDomain.yMin) : tY(band.lower ?? tDomain.yMin)) - (band.upper != null ? tY(band.upper) : 4)}
							class="band"
						/>
					{/if}
					<polyline points={linePoints} class="trend-line" />
				</svg>
				{#if band}<span class="band-label">{formatMessage('charts.bandLabel', $locale, { range: `${fmt(band.lower)}${band.upper != null ? `–${fmt(band.upper)}` : '+'}` })}</span>{/if}
				{#each temporalClusters as c (c.rep.id)}
					<button
						type="button"
						class="pt"
						class:conflict={c.conflict}
						class:cluster={c.members.length > 1}
						style="left:{c.x}%;top:{c.y}%"
						aria-label={temporalClusterLabel(c)}
						data-testid="temporal-point-{c.rep.id}"
						data-cluster={c.members.length > 1 ? String(c.members.length) : undefined}
						onclick={() => openTemporalCluster(c)}
						onmouseenter={() => showTemporalClusterReadout(c)}
						onfocus={() => showTemporalClusterReadout(c)}
						onmouseleave={() => clearReadout('trend')}
						onblur={() => clearReadout('trend')}
					><span aria-hidden="true"></span>{#if c.members.length > 1}<b class="cluster-n" aria-hidden="true">{c.members.length}</b>{/if}</button>
					{#each c.members.slice(1) as p (p.id)}
						<span
							class="pt-cluster-mark"
							class:conflict={p.is_conflict}
							style="left:{tX(p.year)}%;top:{tPointY(p)}%"
							aria-hidden="true"
						></span>
					{/each}
				{/each}
				{#if hasTemporalOutliers}
					{#each temporalOutliers as p (p.id)}
						<span
							class="pt-marker outlier"
							class:conflict={p.is_conflict}
							style="left:{tX(p.year)}%;top:{tPointY(p)}%"
							aria-hidden="true"
						><span></span></span>
					{/each}
				{/if}
				<span class="axis axis-x-min tabular">{tDomain?.xMin}</span>
				<span class="axis axis-x-max tabular">{tDomain?.xMax}</span>
				<span class="axis axis-y-max tabular">{fmt(tDomain?.yMax)}</span>
				<span class="axis axis-y-min tabular">{fmt(tDomain?.yMin)}</span>
			</div>
			<p class="point-readout" data-testid="temporal-readout" aria-live="polite">
				{trendReadout || messages['charts.temporalReadoutPlaceholder']}
			</p>
			{#if hasTemporalOutliers}
				<div class="outlier-strip" data-testid="temporal-outlier-strip" role="group" aria-label={messages['charts.outlierStripTitle']}>
					<p class="outlier-strip__title nv-mono">{messages['charts.outlierStripTitle']}</p>
					<div class="outlier-strip__list">
						{#each temporalOutliers as p (p.id)}
							<button
								type="button"
								class="outlier-btn"
								class:conflict={p.is_conflict}
								data-testid="temporal-point-{p.id}"
								data-outlier="true"
								aria-label={formatMessage('charts.outlierButtonAria', $locale, {
									property: propertyLabel(p.property_key, $locale),
									value: fmt(p.value_si),
									unit: p.unit_si ?? '',
									year: p.year,
									conflict: p.is_conflict ? messages['charts.clusterConflict'] : ''
								})}
								onclick={() => openPoint(p)}
								onmouseenter={() => showTemporalReadout(p)}
								onfocus={() => showTemporalReadout(p)}
								onmouseleave={() => clearReadout('trend')}
								onblur={() => clearReadout('trend')}
							><Diamond size={10} strokeWidth={2} aria-hidden="true" /> {fmt(p.value_si)} {p.unit_si ?? ''} · {p.year}</button>
						{/each}
					</div>
				</div>
			{/if}
			<p class="legend note">
				<span class="sw dot"></span> {messages['charts.legendSource']} ·
				<span class="sw diamond"></span> {messages['charts.legendConflict']}
			</p>
		</figure>

		<details class="table-wrap">
			<summary>{formatMessage('charts.dataTable', $locale, { count: facet.points.length })}</summary>
			<table>
				<caption>{formatMessage('charts.tableCaption', $locale, { lake: lakeName, property: propertyLabel(facet.property_key, $locale) })}</caption>
				<thead><tr><th scope="col">{messages['charts.colYear']}</th><th scope="col">{messages['charts.colValue']}</th><th scope="col">{messages['charts.colStatus']}</th><th scope="col">{messages['charts.colArticle']}</th><th scope="col">{messages['charts.colPage']}</th><th scope="col">{messages['charts.colEvidence']}</th></tr></thead>
				<tbody>
					{#each facet.points.slice(0, 60) as p (p.id)}
						<tr>
							<td class="tabular">{p.year}</td>
							<td class="tabular">{fmt(p.value_si)} {p.unit_si ?? ''}</td>
							<td>
								{[p.is_conflict ? messages['charts.statusConflict'] : '', isOutlierValue(facet.property_key, p.value_si) ? messages['charts.statusOutlier'] : '']
									.filter(Boolean)
									.join(' · ') || '—'}
							</td>
							<td class="tabular">{formatMessage('charts.articleN', $locale, { id: p.paper_id })}</td>
							<td class="tabular">{p.page_no ?? '—'}</td>
							<td><button type="button" class="cell-btn" onclick={() => openPoint(p)} aria-label={messages['charts.openEvidenceAria']}>{messages['charts.evidence']}</button></td>
						</tr>
					{/each}
				</tbody>
			</table>
			{#if facet.points.length > 60}<p class="note">{formatMessage('charts.tableLimitNote', $locale, { total: trend?.total_count ?? '' })}</p>{/if}
		</details>
	{/if}
</section>

<section class="viz depth lg-chart-card lg-surface" aria-labelledby="viz-depth-h">
	<h2 id="viz-depth-h" class="nv-display" data-testid="depth-heading">{messages['charts.depthTitle']}</h2>
	<p class="lede">
		{messages['charts.depthLede']}
	</p>
	<div class="controls">
		<label for="depth-property">{messages['charts.parameter']}</label>
		<select id="depth-property" bind:value={depthProperty} data-testid="depth-property-select">
			{#each depthOptions as p (p)}
				<option value={p}>{propertyLabel(p, $locale)}</option>
			{/each}
		</select>
		<label for="depth-band">{messages['charts.depthBandLabel']}</label>
		<select id="depth-band" bind:value={depthBand} data-testid="depth-band-select">
			<option value="all">{messages['charts.depthAll']}</option>
			<option value="epilimnion_araligi">{messages['charts.depthEpilimnion']}</option>
			<option value="orta_derinlik">{messages['charts.depthMiddle']}</option>
			<option value="hipolimnion_araligi">{messages['charts.depthHypolimnion']}</option>
		</select>
		{#if depthData}
			<p class="note">
				{messages['charts.depthNote1']}
			</p>
			<p class="note">
				{messages['charts.depthNote2']}
			</p>
		{/if}
	</div>

	{#if depthLoading}<p class="state" role="status">{messages['charts.depthLoading']}</p>
	{:else if depthFailed}<p class="state error" role="alert">{messages['charts.depthFailed']}</p>
	{:else if dPoints.length === 0}
		<p class="empty" data-testid="depth-empty">
			{#if depthBand !== 'all' && dPointsAll.length > 0}
				{messages['charts.depthEmptyBand']}
			{:else}
				{messages['charts.depthEmpty']}
			{/if}
			{#if depthData?.excluded_over_1000m_count}
				{formatMessage('charts.depthExcluded', $locale, { count: depthData.excluded_over_1000m_count })}
			{/if}
		</p>
	{:else}
		<figure class="chart" aria-label={formatMessage('charts.depthFigureAria', $locale, { property: propertyLabel(depthProperty, $locale) })}>
			<figcaption>
				{formatMessage('charts.depthCaption', $locale, { property: propertyLabel(depthProperty, $locale) })}
				{#if depthOutliers.length > 0}
					<span class="outlier-chip" data-testid="depth-outlier-badge"
						><TriangleExclamationPoint size={11} strokeWidth={1.9} aria-hidden="true" /> {formatMessage('charts.outlierCount', $locale, { count: depthOutliers.length })}</span
					>
				{/if}
				{#if hasDepthOutliers}
					<span class="outlier-note">
						{messages['charts.depthOutlierNote']}
					</span>
				{/if}
			</figcaption>
			<div
				class="plot"
				data-testid="depth-plot"
				bind:clientWidth={depthPlotW}
				bind:clientHeight={depthPlotH}
			>
				<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
					<rect x="0" width="100" y="0" height={dY(10)} class="zone zone-a" />
					<rect x="0" width="100" y={dY(10)} height={dY(30) - dY(10)} class="zone zone-b" />
					<rect x="0" width="100" y={dY(30)} height={100 - dY(30)} class="zone zone-c" />
				</svg>
				<span class="zone-label" style="top:2%">{messages['charts.depthEpilimnion']}</span>
				<span class="zone-label" style="top:{(dY(10) + dY(30)) / 2}%">{messages['charts.depthMiddle']}</span>
				<span class="zone-label" style="top:{(dY(30) + 100) / 2}%">{messages['charts.depthHypolimnion']}</span>
				{#each depthClusters as c (c.rep.id)}
					<button
						type="button"
						class="pt"
						class:conflict={c.conflict}
						class:cluster={c.members.length > 1}
						style="left:{c.x}%;top:{c.y}%"
						aria-label={depthClusterLabel(c)}
						data-testid="depth-point-{c.rep.id}"
						data-conflict={c.conflict ? 'true' : undefined}
						data-cluster={c.members.length > 1 ? String(c.members.length) : undefined}
						onclick={() => openDepthCluster(c)}
						onmouseenter={() => showDepthClusterReadout(c)}
						onfocus={() => showDepthClusterReadout(c)}
						onmouseleave={() => clearReadout('depth')}
						onblur={() => clearReadout('depth')}
					><span aria-hidden="true"></span>{#if c.members.length > 1}<b class="cluster-n" aria-hidden="true">{c.members.length}</b>{/if}</button>
					{#each c.members.slice(1) as p (p.id)}
						<span
							class="pt-cluster-mark"
							class:conflict={p.is_conflict}
							style="left:{dPointX(p)}%;top:{dY(p.depth_m)}%"
							aria-hidden="true"
						></span>
					{/each}
				{/each}
				{#if hasDepthOutliers}
					{#each depthOutliers as p (p.id)}
						<span
							class="pt-marker outlier"
							class:conflict={p.is_conflict}
							style="left:{dPointX(p)}%;top:{dY(p.depth_m)}%"
							aria-hidden="true"
						><span></span></span>
					{/each}
				{/if}
				<span class="axis axis-x-min tabular">{fmt(dDomain?.vMin)}</span>
				<span class="axis axis-x-max tabular">{fmt(dDomain?.vMax)}</span>
				<span class="axis axis-y-min tabular">0 m</span>
				<span class="axis axis-y-max tabular bottom">{fmt(dDomain?.dMax)} m</span>
			</div>
			<p class="point-readout" data-testid="depth-readout" aria-live="polite">
				{depthReadout || messages['charts.depthReadoutPlaceholder']}
			</p>
			{#if hasDepthOutliers}
				<div class="outlier-strip" data-testid="depth-outlier-strip" role="group" aria-label={messages['charts.depthOutlierStripAria']}>
					<p class="outlier-strip__title nv-mono">{messages['charts.outlierStripTitle']}</p>
					<div class="outlier-strip__list">
						{#each depthOutliers as p (p.id)}
							<button
								type="button"
								class="outlier-btn"
								class:conflict={p.is_conflict}
								data-testid="depth-point-{p.id}"
								data-outlier="true"
								data-conflict={p.is_conflict ? 'true' : undefined}
								aria-label={formatMessage('charts.depthOutlierButtonAria', $locale, {
									depth: fmt(p.depth_m),
									property: propertyLabel(p.property_key, $locale),
									value: fmt(p.value_si),
									unit: p.unit_si ?? '',
									conflict: p.is_conflict ? messages['charts.clusterConflict'] : ''
								})}
								onclick={() => openDepthPoint(p)}
								onmouseenter={() => showDepthReadout(p)}
								onfocus={() => showDepthReadout(p)}
								onmouseleave={() => clearReadout('depth')}
								onblur={() => clearReadout('depth')}
							><Diamond size={10} strokeWidth={2} aria-hidden="true" /> {fmt(p.value_si)} {p.unit_si ?? ''} · {fmt(p.depth_m)} m</button>
						{/each}
					</div>
				</div>
			{/if}
		</figure>
		<details class="table-wrap">
			<summary>{formatMessage('charts.depthTable', $locale, { count: dPoints.length })}</summary>
			<table>
				<caption>{formatMessage('charts.depthTableCaption', $locale, { lake: lakeName })}</caption>
				<thead><tr><th scope="col">{messages['charts.colDepth']}</th><th scope="col">{messages['charts.colValue']}</th><th scope="col">{messages['charts.colBand']}</th><th scope="col">{messages['charts.colYear']}</th><th scope="col">{messages['charts.colStatus']}</th><th scope="col">{messages['charts.colEvidence']}</th></tr></thead>
				<tbody>
					{#each dPoints.slice(0, 60) as p (p.id)}
						<tr>
							<td class="tabular">{fmt(p.depth_m)}</td>
							<td class="tabular">{fmt(p.value_si)} {p.unit_si ?? ''}</td>
							<td>{depthBandText(p)}</td>
							<td class="tabular">{p.time_start ?? '—'}</td>
							<td>
								{[p.is_conflict ? messages['charts.statusConflict'] : '', isOutlierValue(depthProperty, p.value_si) ? messages['charts.statusOutlier'] : '']
									.filter(Boolean)
									.join(' · ') || '—'}
							</td>
							<td><button type="button" class="cell-btn" onclick={() => openDepthPoint(p)} aria-label={messages['charts.openEvidenceAria']}>{messages['charts.evidence']}</button></td>
						</tr>
					{/each}
				</tbody>
			</table>
		</details>
	{/if}
</section>
</div>

<style>
	.viz {
		font-family: var(--nv-font-body);
		margin: 0 0 28px;
		padding: 18px 18px 20px;
		background-color: var(--nv-surface);
		background-image: linear-gradient(180deg, rgba(18, 52, 58, 0.35), rgba(10, 32, 38, 0.96));
		border: 1px solid var(--nv-border);
		border-radius: var(--nv-radius-md);
	}
	.viz h2 {
		font-size: clamp(1.5rem, 2.4vw, 2rem);
		margin: 0 0 8px;
	}
	.lede {
		font-size: 14px;
		line-height: 1.55;
		max-width: 76ch;
		color: var(--nv-text-2);
		margin: 0 0 12px;
	}
	.controls {
		display: flex;
		flex-wrap: wrap;
		gap: 8px 12px;
		align-items: center;
		margin: 10px 0 14px;
	}
	.controls label {
		font-family: var(--nv-font-mono);
		font-size: 11px;
		letter-spacing: 0.06em;
		text-transform: uppercase;
		color: var(--nv-text-2);
	}
	.controls select,
	.controls input {
		min-height: 44px;
		font: inherit;
		font-size: 14px;
		padding: 6px 10px;
		border: 1px solid var(--nv-border-strong);
		border-radius: var(--nv-radius-sm);
		background: var(--nv-bg);
		color: var(--nv-text);
	}
	.controls select:focus-visible,
	.controls input:focus-visible,
	.cell-btn:focus-visible,
	summary:focus-visible {
		outline: 2px solid var(--nv-focus);
		outline-offset: 2px;
		box-shadow: 0 0 0 4px var(--nv-focus-contrast);
	}
	.note {
		font-size: 12px;
		color: var(--nv-text-2);
		margin: 2px 0;
	}
	.note.alert,
	.state.error {
		color: var(--nv-danger-text);
		background: var(--nv-danger-bg);
		border: 1px solid var(--nv-danger-border);
		border-radius: var(--nv-radius-sm);
		padding: 8px 10px;
	}
	.state {
		font-family: var(--nv-font-mono);
		font-size: 12px;
		color: var(--nv-text-2);
		margin: 8px 0;
	}
	.empty {
		border: 1px dashed var(--nv-border-strong);
		border-radius: var(--nv-radius-sm);
		padding: 16px;
		font-size: 14px;
		line-height: 1.55;
		color: var(--nv-text-2);
		background: rgba(6, 23, 28, 0.55);
	}
	.tabular {
		font-family: var(--nv-font-mono);
		font-variant-numeric: tabular-nums;
		font-size: 11px;
	}
	.chart {
		margin: 0 0 12px;
	}
	.chart figcaption {
		font-size: 12.5px;
		line-height: 1.55;
		color: var(--nv-text-2);
		margin-bottom: 8px;
	}
	.conflict-chip {
		display: inline-flex;
		align-items: center;
		min-height: 44px;
		margin-left: 6px;
		padding: 2px 10px;
		font: inherit;
		font-family: var(--nv-font-mono);
		font-size: 10.5px;
		color: var(--nv-danger-accent);
		background: var(--nv-danger-bg);
		border: 1px solid var(--nv-danger-border);
		border-radius: var(--nv-radius-pill);
		cursor: pointer;
	}
	.conflict-chip:hover {
		background: var(--nv-danger-border);
		color: var(--nv-danger-bg);
	}
	.conflict-chip:focus-visible {
		outline: 2px solid var(--nv-focus);
		outline-offset: 2px;
		box-shadow: 0 0 0 4px var(--nv-focus-contrast);
	}
	.outlier-chip {
		display: inline-flex;
		align-items: center;
		margin-left: 6px;
		padding: 2px 8px;
		font-family: var(--nv-font-mono);
		font-size: 10.5px;
		color: var(--nv-gold);
		background: var(--nv-surface-2);
		border: 1px solid var(--nv-border-amber);
		border-radius: var(--nv-radius-pill);
	}
	.outlier-note {
		display: inline-block;
		margin-left: 6px;
		font-size: 11.5px;
		color: var(--nv-text-2);
	}
	.plot {
		position: relative;
		height: 290px;
		border: 1px solid var(--nv-border);
		border-radius: var(--nv-radius-sm);
		background: var(--nv-bg);
		overflow: hidden;
	}
	.plot svg {
		position: absolute;
		inset: 0;
		width: 100%;
		height: 100%;
	}
	.point-readout {
		margin: 8px 0 0;
		padding: 6px 10px;
		min-height: 32px;
		font-family: var(--nv-font-mono);
		font-size: 11px;
		line-height: 1.45;
		color: var(--nv-text-2);
		background: rgba(6, 23, 28, 0.72);
		border: 1px solid var(--nv-border);
		border-radius: var(--nv-radius-sm);
		overflow-wrap: anywhere;
	}
	.band {
		fill: rgba(88, 190, 192, 0.13);
	}
	.band-label {
		position: absolute;
		left: 8px;
		top: 6px;
		font-family: var(--nv-font-mono);
		font-size: 10px;
		color: var(--nv-text-2);
		background: rgba(6, 23, 28, 0.88);
		border: 1px solid var(--nv-border);
		border-radius: var(--nv-radius-sm);
		padding: 1px 6px;
	}
	.trend-line {
		fill: none;
		stroke: var(--nv-teal);
		stroke-width: 0.35;
		vector-effect: non-scaling-stroke;
	}
	.zone-a { fill: rgba(88, 190, 192, 0.16); }
	.zone-b { fill: rgba(18, 52, 58, 0.5); }
	.zone-c { fill: rgba(6, 23, 28, 0.75); }
	.zone-label {
		position: absolute;
		left: 10px;
		transform: translateY(-50%);
		font-family: var(--nv-font-mono);
		font-size: 10px;
		letter-spacing: 0.05em;
		color: var(--nv-text-2);
		pointer-events: none;
	}
	.pt {
		position: absolute;
		width: 44px;
		height: 44px;
		min-width: 44px;
		min-height: 44px;
		transform: translate(-50%, -50%);
		border: none;
		background: transparent;
		cursor: pointer;
		display: grid;
		place-items: center;
		z-index: 2;
		padding: 0;
	}
	.pt span {
		width: 12px;
		height: 12px;
		border-radius: 50%;
		background: var(--nv-bio);
		border: 2px solid var(--nv-bg);
		box-shadow: 0 0 0 1px var(--nv-border-strong);
	}
	.pt.conflict span {
		border-radius: 2px;
		transform: rotate(45deg);
		background: var(--nv-amber);
		border-color: var(--nv-bg);
		box-shadow: 0 0 0 1px var(--nv-danger-border);
	}
	.pt-marker {
		position: absolute;
		width: 14px;
		height: 14px;
		transform: translate(-50%, -50%);
		display: grid;
		place-items: center;
		pointer-events: none;
		z-index: 1;
	}
	.pt-marker span {
		width: 14px;
		height: 14px;
		border-radius: 2px;
		background: transparent;
		border: 2px solid var(--nv-gold);
		box-shadow: 0 0 0 1px var(--nv-bg);
	}
	.pt-marker.conflict span {
		transform: rotate(45deg);
		background: var(--nv-amber);
		border-color: var(--nv-gold);
	}
	.pt.cluster {
		z-index: 3;
	}
	.pt-cluster-mark {
		position: absolute;
		width: 10px;
		height: 10px;
		transform: translate(-50%, -50%);
		border-radius: 50%;
		background: var(--nv-bio);
		border: 1px solid var(--nv-bg);
		opacity: 0.85;
		pointer-events: none;
		z-index: 1;
	}
	.pt-cluster-mark.conflict {
		border-radius: 2px;
		transform: translate(-50%, -50%) rotate(45deg);
		background: var(--nv-amber);
	}
	.cluster-n {
		position: absolute;
		top: -2px;
		right: -2px;
		min-width: 16px;
		height: 16px;
		padding: 0 3px;
		font-family: var(--nv-font-mono);
		font-size: 9px;
		line-height: 14px;
		text-align: center;
		color: var(--nv-text-on-accent);
		background: var(--nv-gold);
		border-radius: 999px;
		border: 1px solid var(--nv-bg);
	}
	.outlier-strip {
		margin: 10px 0 8px;
		padding: 8px 10px;
		border: 1px solid var(--nv-border-amber);
		border-radius: var(--nv-radius-sm);
		background: var(--nv-surface);
	}
	.outlier-strip__title {
		margin: 0 0 6px;
		font-size: 10.5px;
		color: var(--nv-gold);
	}
	.outlier-strip__list {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		max-height: 140px;
		overflow-y: auto;
		overscroll-behavior: contain;
	}
	.outlier-btn {
		display: inline-flex;
		align-items: center;
		gap: 5px;
		min-height: 44px;
		padding: 6px 10px;
		font-family: var(--nv-font-mono);
		font-size: 11px;
		color: var(--nv-text);
		background: var(--nv-bg);
		border: 1px solid var(--nv-border-strong);
		border-radius: var(--nv-radius-sm);
		cursor: pointer;
	}
	.outlier-btn:hover {
		border-color: var(--nv-gold);
		color: var(--nv-gold);
	}
	.outlier-btn.conflict {
		border-color: var(--nv-danger-border);
		color: var(--nv-danger-accent);
		background: var(--nv-danger-bg);
	}
	.outlier-btn:focus-visible {
		outline: 2px solid var(--nv-focus);
		outline-offset: 2px;
		box-shadow: 0 0 0 4px var(--nv-focus-contrast);
	}
	.pt:hover span,
	.pt:focus-visible span {
		background: var(--nv-gold);
	}
	.pt:focus-visible {
		outline: 2px solid var(--nv-focus);
		outline-offset: 2px;
		border-radius: 50%;
		box-shadow: 0 0 0 4px var(--nv-focus-contrast);
	}
	.axis {
		position: absolute;
		font-family: var(--nv-font-mono);
		font-size: 10.5px;
		color: var(--nv-text-2);
		pointer-events: none;
	}
	.axis-x-min { left: 8px; bottom: 6px; }
	.axis-x-max { right: 8px; bottom: 6px; }
	.axis-y-max { left: 8px; top: 6px; }
	.axis-y-min { left: 8px; bottom: 24px; }
	.axis-y-max.bottom { top: auto; bottom: 24px; }
	.legend .sw {
		display: inline-block;
		width: 10px;
		height: 10px;
		background: var(--nv-bio);
		border-radius: 50%;
		vertical-align: -1px;
		margin: 0 2px;
	}
	.legend .sw.diamond {
		border-radius: 2px;
		transform: rotate(45deg);
		background: var(--nv-amber);
	}
	.table-wrap {
		margin-top: 8px;
		border: 1px solid var(--nv-border);
		border-radius: var(--nv-radius-sm);
		background: rgba(6, 23, 28, 0.55);
		overflow-x: auto;
	}
	.table-wrap summary {
		cursor: pointer;
		min-height: 44px;
		display: flex;
		align-items: center;
		padding: 6px 12px;
		font-family: var(--nv-font-mono);
		font-size: 11px;
		letter-spacing: 0.04em;
		color: var(--nv-bio);
	}
	table {
		border-collapse: collapse;
		width: 100%;
		font-size: 12.5px;
		color: var(--nv-text-2);
	}
	caption {
		text-align: left;
		font-size: 12px;
		padding: 6px 10px;
		color: var(--nv-text-2);
	}
	th, td {
		border-top: 1px solid var(--nv-border);
		padding: 6px 8px;
		text-align: left;
	}
	th {
		font-family: var(--nv-font-mono);
		font-size: 10.5px;
		letter-spacing: 0.05em;
		text-transform: uppercase;
		color: var(--nv-text);
	}
	td.tabular { font-size: 11.5px; }
	.cell-btn {
		min-height: 44px;
		min-width: 44px;
		border: 1px solid var(--nv-border-strong);
		border-radius: var(--nv-radius-sm);
		background: transparent;
		color: var(--nv-bio);
		font: inherit;
		font-size: 12px;
		cursor: pointer;
		padding: 4px 10px;
	}
	.cell-btn:hover {
		background: var(--nv-bio);
		color: var(--nv-bg);
	}
	@media (max-width: 640px) {
		.viz {
			padding: 14px 12px 16px;
		}
		.plot {
			height: 240px;
		}
		.controls select,
		.controls input {
			flex: 1 1 140px;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.pt span,
		.cell-btn {
			transition: none;
		}
	}
	@media (forced-colors: active) {
		.viz,
		.plot,
		.empty,
		.table-wrap {
			background: Canvas;
			color: CanvasText;
			border: 2px solid ButtonText;
		}
		.pt span {
			border-color: CanvasText;
		}
		.pt.conflict span {
			background: Highlight;
		}
	}

	/* ---- Liquid Glass v4 surface overrides ---- */
	.viz {
		background: var(--lg-glass-fill);
		border: 1px solid var(--lg-divider);
		border-radius: var(--lg-radius-card);
		box-shadow: var(--lg-shadow);
		padding: 24px;
	}
	.viz h2 { font-family: var(--lg-font-display); font-weight: 400; }
	.viz .controls select,
	.viz .controls input {
		background: var(--lg-glass-solid-fallback);
		border-color: var(--lg-divider);
		border-radius: 14px;
		color: var(--lg-text-1);
	}
	.viz .plot {
		background: rgba(4, 27, 42, 0.36);
		border-color: var(--lg-divider);
		border-radius: 18px;
	}
	.viz .point-readout,
	.viz .band-label {
		background: var(--lg-glass-solid-fallback);
		border-color: var(--lg-divider);
		border-radius: 12px;
	}
	.viz .empty { background: var(--lg-glass-solid-fallback); border-radius: 16px; }
	.viz .table-wrap { border-radius: 16px; }

	/* ---- Liquid Glass v4 full-suite chart cards ---- */
	.charts-row {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 16px;
		margin-bottom: 16px;
		align-items: start;
	}
	.viz {
		margin: 0;
		padding: 20px 22px;
		background: var(--lg-glass-fill);
		border-radius: var(--lg-radius-card);
		display: flex;
		flex-direction: column;
		gap: 12px;
		color: var(--lg-text-1);
	}
	.viz h2 {
		font-size: 16px;
		font-family: var(--lg-font-body);
		font-weight: 600;
		letter-spacing: 0;
		color: var(--lg-text-1);
		margin: 0;
	}
	.viz .lede {
		font-size: 12px;
		line-height: 1.45;
		color: var(--lg-text-muted);
		margin: 0;
		max-width: none;
	}
	.viz .controls {
		margin: 0;
		gap: 6px 8px;
	}
	.viz .controls label {
		font-family: var(--lg-font-body);
		font-size: 10.5px;
		letter-spacing: 0.04em;
		color: var(--lg-text-muted);
	}
	.viz .controls select,
	.viz .controls input {
		min-height: 44px;
		background: var(--lg-glass-inset-bg);
		border: 0;
		border-radius: var(--lg-radius-pill);
		font-size: 12px;
		padding: 0 12px;
		color: var(--lg-text-1);
	}
	.viz .chart {
		margin: 0;
	}
	.viz .chart figcaption {
		font-size: 11.5px;
		line-height: 1.45;
		color: var(--lg-text-muted);
		margin-bottom: 6px;
	}
	.viz .plot {
		height: 186px;
		border: 0;
		border-radius: var(--lg-radius-md);
		background: rgba(4, 27, 42, 0.28);
	}
	.viz .trend-line {
		stroke: var(--lg-chart-line);
	}
	.viz .band {
		fill: var(--lg-chart-area);
	}
	.viz .zone-a { fill: var(--lg-chart-area); }
	.viz .zone-b { fill: rgba(4, 27, 42, 0.2); }
	.viz .zone-c { fill: rgba(4, 27, 42, 0.38); }
	.viz .pt span {
		background: var(--lg-chart-line);
		border-color: var(--lg-bg-solid);
	}
	.viz .pt.conflict span {
		background: var(--lg-chart-conflict);
	}
	.viz .point-readout {
		background: var(--lg-glass-inset-bg);
		border: 0;
		border-radius: var(--lg-radius-sm);
		color: var(--lg-text-muted);
	}
	.viz .note,
	.viz .state,
	.viz .empty {
		font-size: 11.5px;
		color: var(--lg-text-muted);
	}
	.viz .table-wrap {
		border: 0;
		background: var(--lg-glass-inset-bg);
		border-radius: var(--lg-radius-md);
	}
	.viz .table-wrap summary {
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
		font-size: 12px;
	}
	.viz table {
		color: var(--lg-text-2);
	}
	.viz th,
	.viz td {
		border-top: 1px solid var(--lg-divider);
	}
	.viz th { color: var(--lg-text-muted); }
	.viz .cell-btn {
		border: 0;
		border-radius: var(--lg-radius-pill);
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-1);
	}
	.viz .conflict-chip {
		border: 0;
		background: var(--lg-badge-con-bg);
		color: var(--lg-badge-con-fg);
		border-radius: var(--lg-radius-pill);
	}
	.viz .outlier-chip {
		color: var(--lg-conflict-text-2);
		background: var(--lg-conflict-card-bg);
		border: 0;
	}
	@media (max-width: 1024px) {
		.charts-row {
			grid-template-columns: 1fr;
		}
	}
	@media (max-width: 640px) {
		.viz {
			padding: 14px;
		}
		.viz .plot {
			height: 220px;
		}
	}

</style>
