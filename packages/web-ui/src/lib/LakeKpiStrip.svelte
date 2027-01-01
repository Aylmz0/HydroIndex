<script lang="ts">
	import { onMount } from 'svelte';
	import {
		Activity,
		FileText,
		Layers,
		Ruler,
		TriangleExclamationPoint
	} from '@lucide/svelte';
	import {
		fetchBodyObservationRows,
		fetchConflicts,
		fetchEntityEvidenceBundle,
		type ConflictsResponse,
		type DrawerRequest,
		type EvidenceRow,
		type LakeData
	} from '$lib/data';
	import { formatCount } from '$lib/ux';
	import {
		dictionaryFor,
		formatDecimal,
		formatInteger,
		formatMessage,
		locale
	} from '$lib/i18n';

	/**
	 * KPI strip for `/sular/[id]` (G2-5, Gate 1 §3.2): 4–6 evidence-linked
	 * cards replacing dense stacked tables. Every value comes from the real
	 * API; a missing/corroboration-less depth is labelled honestly and each
	 * card opens the evidence drawer (never an averaged KPI).
	 */
	const messages = $derived(dictionaryFor($locale));
	let {
		bodyId,
		lake,
		lakeName,
		onEvidence
	}: {
		bodyId: number;
		lake: LakeData;
		lakeName: string;
		onEvidence: (req: DrawerRequest) => void;
	} = $props();

	let conflicts = $state<ConflictsResponse | null>(null);
	let conflictsLoading = $state(true);
	let conflictsFailed = $state(false);
	let busy = $state<string | null>(null);

	const uniqueEntities = $derived.by(() => {
		const seen = new Set<string>();
		return lake.entities.filter((entity) => {
			if (seen.has(entity.key)) return false;
			seen.add(entity.key);
			return true;
		});
	});

	const depthLabel = $derived(
		lake.maxDepthCorroborated && lake.maxDepthM != null
			? `${formatDecimal(lake.maxDepthM, $locale, { maximumFractionDigits: 2 })} m`
			: messages['common.notInRecord']
	);
	const depthNote = $derived(
		lake.maxDepthCorroborated && lake.maxDepthM != null
			? formatMessage('kpi.depthNoteCorroborated', $locale, {
					count: formatInteger(lake.maxDepthEvidenceCount ?? 1, $locale)
				})
			: lake.maxDepthM != null
				? messages['kpi.depthNoteSingle']
				: messages['kpi.depthNoteMissing']
	);

	const conflictGroups = $derived(conflicts?.conflicts ?? []);
	const conflictCount = $derived(conflicts?.total_count ?? 0);
	const conflictReturned = $derived(
		conflicts?.returned_count ?? conflicts?.conflicts?.length ?? 0
	);
	const conflictTruncated = $derived(
		conflicts?.truncated ?? (conflictCount > conflictReturned && conflicts != null)
	);
	const conflictRowCount = $derived.by(() => {
		let n = 0;
		for (const group of conflictGroups) n += group.values?.length ?? 0;
		return n;
	});
	const canonicalEntityCount = $derived(
		lake.canonicalEntityCount > 0 ? lake.canonicalEntityCount : uniqueEntities.length
	);

	onMount(() => {
		let alive = true;
		void (async () => {
			try {
				const data = await fetchConflicts(bodyId, 50);
				if (alive) conflicts = data;
			} catch {
				if (alive) conflictsFailed = true;
			} finally {
				if (alive) conflictsLoading = false;
			}
		})();
		return () => {
			alive = false;
		};
	});

	async function openDepth(): Promise<void> {
		const evidence = lake.maxDepthEvidence;
		if (evidence?.measurement_id != null) {
			onEvidence({
				kind: 'measurement',
				id: evidence.measurement_id,
				title: formatMessage('kpi.depthTitle', $locale, { name: lakeName })
			});
			return;
		}
		onEvidence({
			kind: 'rows',
			title: formatMessage('kpi.depthRowsTitle', $locale, { name: lakeName }),
			rows: evidence ? [evidence] : [],
			note: evidence
				? lake.maxDepthCorroborated
					? messages['kpi.depthRowCorroborated']
					: messages['kpi.depthRowSingle']
				: messages['kpi.depthRowMissing']
		});
	}

	async function openObservations(): Promise<void> {
		busy = 'observations';
		const rows = await fetchBodyObservationRows(bodyId, 20, $locale);
		busy = null;
		onEvidence({
			kind: 'rows',
			title: formatMessage('kpi.observationsTitle', $locale, { name: lakeName }),
			rows,
			note:
				rows.length === 0
					? formatMessage('kpi.observationsDrawerEmpty', $locale, {
							count: formatCount(lake.observationCount, $locale)
						})
					: formatMessage('kpi.observationsDrawer', $locale, {
							count: formatCount(lake.observationCount, $locale),
							shown: rows.length
						})
		});
	}

	function openPapers(): void {
		const rows: EvidenceRow[] = lake.papers.map((paper) => ({
			paper_id: paper.paper_id,
			title: paper.title ?? undefined,
			year_label: paper.year != null ? formatMessage('kpi.papersRowYear', $locale, { year: paper.year }) : undefined,
			doi: paper.doi ?? null,
			doi_url: paper.doi_url ?? null,
			pdf_url: paper.pdf_url ?? null,
			dergipark_url: paper.dergipark_url ?? null,
			source: 'DergiPark',
			source_label: 'DergiPark',
			value_label: messages['kpi.papersRowValue']
		}));
		onEvidence({
			kind: 'rows',
			title: formatMessage('kpi.papersTitle', $locale, { name: lakeName }),
			rows,
			note: formatMessage('kpi.papersNoteDrawer', $locale, {
				count: formatCount(lake.paperCount, $locale),
				shown: rows.length
			})
		});
	}

	async function openHabitat(): Promise<void> {
		busy = 'habitat';
		const top = uniqueEntities.filter((e) => (e.evidence_count ?? 0) > 0).slice(0, 3);
		const results = await Promise.allSettled(
			top.map((entity) => fetchEntityEvidenceBundle(bodyId, entity.key, 4, $locale))
		);
		busy = null;
		const mainRows: EvidenceRow[] = [];
		const absenceRows: EvidenceRow[] = [];
		const weakRows: EvidenceRow[] = [];
		let failedCount = 0;
		for (const result of results) {
			if (result.status === 'rejected') {
				failedCount += 1;
				continue;
			}
			const bundle = result.value;
			if (bundle.isEnv) mainRows.push(...bundle.items);
			else mainRows.push(...bundle.presence);
			absenceRows.push(...bundle.otherMentions);
			weakRows.push(...bundle.weakLinks);
			mainRows.push(...bundle.occurrences);
		}
		onEvidence({
			kind: 'rows',
			title: formatMessage('kpi.habitatTitle', $locale, { name: lakeName }),
			rows: mainRows,
			note: formatMessage('kpi.habitatDrawer', $locale, {
				total: canonicalEntityCount,
				shown: uniqueEntities.length,
				overflow:
					lake.overflowCount > 0
						? formatMessage('kpi.habitatOverflowDrawer', $locale, { count: lake.overflowCount })
						: '',
				top: top.length,
				failed: failedCount > 0 ? formatMessage('kpi.habitatFailed', $locale, { count: failedCount }) : ''
			}),
			sections: [
				{
					label: messages['kpi.absenceLabel'],
					note: messages['kpi.absenceNote'],
					rows: absenceRows
				},
				{
					label: messages['kpi.weakLabel'],
					note: messages['kpi.weakNote'],
					rows: weakRows
				}
			].filter((section) => section.rows.length > 0)
		});
	}

	function openConflicts(): void {
		if (conflictsFailed) {
			onEvidence({
				kind: 'rows',
				title: formatMessage('kpi.conflictsTitle', $locale, { name: lakeName }),
				rows: [],
				note: messages['kpi.conflictsFailedNote']
			});
			return;
		}
		const note = conflictsLoading
			? messages['kpi.conflictsLoadingNote']
			: conflictCount > 0
				? conflictTruncated
					? formatMessage('kpi.conflictsTruncatedNote', $locale, {
							total: conflictCount,
							returned: conflictReturned,
							rows: formatCount(conflictRowCount, $locale)
						})
					: formatMessage('kpi.conflictsRowsNoteDrawer', $locale, {
							total: conflictCount,
							rows: formatCount(conflictRowCount, $locale)
						})
				: messages['kpi.conflictsEmptyNote'];
		onEvidence({
			kind: 'conflicts',
			title: formatMessage('kpi.conflictsTitle', $locale, { name: lakeName }),
			groups: conflictGroups,
			totalCount: conflictCount,
			returnedCount: conflictReturned,
			truncated: conflictTruncated,
			note
		});
	}
</script>

<section class="kpi-strip kpi-row" data-testid="kpi-strip" aria-label={messages['kpi.aria']}>
	<button
		type="button"
		class="lg-kpi-card lg-surface kpi-card"
		data-testid="kpi-depth"
		onclick={() => void openDepth()}
	>
		<span class="lg-sheen" aria-hidden="true"></span>
		<span class="lg-kpi-label kpi-label"><Ruler size={12} strokeWidth={1.75} aria-hidden="true" />{messages['kpi.depthLabel']}</span>
		<span class="lg-kpi-value kpi-value">{depthLabel}</span>
		<span class="lg-kpi-note kpi-note">{depthNote}</span>
	</button>

	<button
		type="button"
		class="lg-kpi-card lg-surface kpi-card"
		data-testid="kpi-observations"
		onclick={() => void openObservations()}
	>
		<span class="lg-sheen" aria-hidden="true"></span>
		<span class="lg-kpi-label kpi-label"><Activity size={12} strokeWidth={1.75} aria-hidden="true" />{messages['kpi.observationsLabel']}</span>
		<span class="lg-kpi-value kpi-value">{busy === 'observations' ? '…' : formatCount(lake.observationCount, $locale)}</span>
		<span class="lg-kpi-note kpi-note">{formatMessage('kpi.observationsNote', $locale, { count: lake.aggregates.length })}</span>
	</button>

	<button
		type="button"
		class="lg-kpi-card lg-surface kpi-card"
		data-testid="kpi-papers"
		onclick={() => openPapers()}
	>
		<span class="lg-sheen" aria-hidden="true"></span>
		<span class="lg-kpi-label kpi-label"><FileText size={12} strokeWidth={1.75} aria-hidden="true" />{messages['kpi.papersLabel']}</span>
		<span class="lg-kpi-value kpi-value">{formatCount(lake.paperCount, $locale)}</span>
		<span class="lg-kpi-note kpi-note">{messages['kpi.papersNote']}</span>
	</button>

	<button
		type="button"
		class="lg-kpi-card lg-surface kpi-card"
		data-testid="kpi-habitat"
		onclick={() => void openHabitat()}
	>
		<span class="lg-sheen" aria-hidden="true"></span>
		<span class="lg-kpi-label kpi-label"><Layers size={12} strokeWidth={1.75} aria-hidden="true" />{messages['kpi.habitatLabel']}</span>
		<span class="lg-kpi-value kpi-value">{busy === 'habitat' ? '…' : canonicalEntityCount}</span>
		<span class="lg-kpi-note kpi-note">
			{formatMessage('kpi.habitatNote', $locale, {
				shown: uniqueEntities.length,
				overflow: lake.overflowCount > 0 ? formatMessage('kpi.habitatOverflow', $locale, { count: lake.overflowCount }) : ''
			})}
		</span>
	</button>

	<button
		type="button"
		class="lg-kpi-card lg-surface kpi-card"
		class:has-conflict={conflictCount > 0}
		data-testid="kpi-conflicts"
		onclick={() => openConflicts()}
	>
		<span class="lg-sheen" aria-hidden="true"></span>
		<span class="lg-kpi-label kpi-label">
			<TriangleExclamationPoint size={12} strokeWidth={1.75} aria-hidden="true" />
			{messages['kpi.conflictsLabel']}
			{#if conflictTruncated}
				<span class="capped-badge">{messages['common.capped']}</span>
			{/if}
		</span>
		<span class="lg-kpi-value kpi-value">
			{#if conflictsLoading}…{:else if conflictsFailed}—{:else}{conflictCount}{/if}
		</span>
		<span class="lg-kpi-note kpi-note">
			{#if conflictsLoading}
				{messages['kpi.conflictsScanning']}
			{:else if conflictsFailed}
				{messages['kpi.conflictsFailed']}
			{:else if conflictCount > 0}
				{#if conflictTruncated}
					{formatMessage('kpi.conflictsCountNote', $locale, { returned: conflictReturned, total: conflictCount })}
				{:else}
					{formatMessage('kpi.conflictsRowsNote', $locale, { count: formatCount(conflictRowCount, $locale) })}
				{/if}
			{:else}
				{messages['kpi.conflictsNone']}
			{/if}
		</span>
		{#if conflictCount > 0}
			<span class="lg-badge lg-badge--con conflict-badge" role="img" aria-label={messages['kpi.conflictsBadgeAria']}>{messages['common.notAveraged']}</span>
		{/if}
	</button>
</section>

<style>
	.kpi-strip {
		display: grid;
		grid-template-columns: repeat(5, minmax(0, 1fr));
		gap: 12px;
		margin-bottom: 16px;
	}
	.kpi-card {
		min-height: 106px;
		height: 100%;
		justify-content: space-between;
		padding: 16px 18px;
		text-align: left;
		font: inherit;
		cursor: pointer;
	}
	.kpi-card.has-conflict {
		box-shadow: var(--lg-shadow), inset 0 0 0 1px var(--lg-badge-con-rim);
	}
	.kpi-label {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 6px;
	}
	.kpi-label :global(svg) {
		flex: none;
		color: var(--lg-text-muted);
	}
	.capped-badge {
		font-size: 9px;
		padding: 1px 6px;
		border-radius: var(--lg-radius-pill);
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-muted);
		letter-spacing: 0.04em;
	}
	.kpi-value {
		font-family: var(--lg-font-display);
		font-size: clamp(1.35rem, 2.2vw, 1.9rem);
		line-height: 1.08;
	}
	.kpi-note {
		font-size: 12px;
		line-height: 1.4;
	}
	.conflict-badge {
		font-size: 10px;
		padding: 3px 8px;
		align-self: flex-start;
	}
	@media (max-width: 1024px) {
		.kpi-strip {
			grid-template-columns: repeat(3, minmax(0, 1fr));
		}
	}
	@media (max-width: 640px) {
		.kpi-strip {
			grid-template-columns: repeat(2, minmax(0, 1fr));
			gap: 10px;
		}
		.kpi-card {
			min-height: 96px;
			padding: 12px;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.kpi-card,
		.kpi-card:hover {
			transition: none;
			transform: none;
		}
	}
	@media (forced-colors: active) {
		.kpi-card {
			background: Canvas;
			color: CanvasText;
			border: 2px solid ButtonText;
		}
	}
</style>
