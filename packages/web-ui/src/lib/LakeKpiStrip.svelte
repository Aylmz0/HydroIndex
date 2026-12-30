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
	import { formatCountTr } from '$lib/ux';

	/**
	 * KPI strip for `/sular/[id]` (G2-5, Gate 1 §3.2): 4–6 evidence-linked
	 * cards replacing dense stacked tables. Every value comes from the real
	 * API; a missing/corroboration-less depth is labelled honestly and each
	 * card opens the evidence drawer (never an averaged KPI).
	 */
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

	const fmt = (n: number | null | undefined): string =>
		n == null ? '—' : Number.isInteger(n) ? String(n) : String(Math.round(n * 100) / 100);

	const depthLabel = $derived(
		lake.maxDepthCorroborated && lake.maxDepthM != null
			? `${lake.maxDepthM.toLocaleString('tr-TR', { maximumFractionDigits: 2 })} m`
			: 'Kayıtta yok'
	);
	const depthNote = $derived(
		lake.maxDepthCorroborated && lake.maxDepthM != null
			? `${lake.maxDepthEvidenceCount ?? 1} kanıt satırı · ölçekli eksen`
			: lake.maxDepthM != null
				? 'Kanıtlanmamış tekil değer — eksen gösterim amaçlı'
				: 'Derinlik kaydı yok — eksen gösterim amaçlı'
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
				title: `${lakeName} · en derin kanıtlı ölçüm`
			});
			return;
		}
		onEvidence({
			kind: 'rows',
			title: `${lakeName} · derinlik kaydı`,
			rows: evidence ? [evidence] : [],
			note: evidence
				? lake.maxDepthCorroborated
					? 'En derin kanıtlı ölçümün kanıt satırı; değer kaynaklar arası ortalanmaz.'
					: 'Tekil derinlik kaydı; en az iki kanıt satırıyla doğrulanmadığı için eksen metrik değildir. Varsayılan derinlik üretilmez.'
				: 'Bu su kütlesi için derinlik kanıt satırı kayıtta yok; varsayılan derinlik üretilmez.'
		});
	}

	async function openObservations(): Promise<void> {
		busy = 'observations';
		const rows = await fetchBodyObservationRows(bodyId, 20);
		busy = null;
		onEvidence({
			kind: 'rows',
			title: `${lakeName} · gözlem satırları`,
			rows,
			note:
				rows.length === 0
					? `${formatCountTr(lake.observationCount)} gözlem satırı kayıtlı; ilk kanıt satırları alınamadı veya kayıtta yok. Değerler ortalanmaz.`
					: `${formatCountTr(lake.observationCount)} gözlem satırı. İlk ${rows.length} kanıt satırı listelenir; değerler ortalanmaz.`
		});
	}

	function openPapers(): void {
		const rows: EvidenceRow[] = lake.papers.map((paper) => ({
			paper_id: paper.paper_id,
			title: paper.title ?? undefined,
			year_label: paper.year != null ? `yayın yılı ${paper.year}` : undefined,
			doi: paper.doi ?? null,
			doi_url: paper.doi_url ?? null,
			pdf_url: paper.pdf_url ?? null,
			dergipark_url: paper.dergipark_url ?? null,
			source: 'DergiPark',
			source_label: 'DergiPark',
			value_label: 'Kaynak makale'
		}));
		onEvidence({
			kind: 'rows',
			title: `${lakeName} · kaynak makaleler`,
			rows,
			note: `${formatCountTr(lake.paperCount)} bağlı kaynak makale; ilk ${rows.length} satır listelenir. DOI kaydı yoksa uydurulmaz.`
		});
	}

	async function openHabitat(): Promise<void> {
		busy = 'habitat';
		const top = uniqueEntities.filter((e) => (e.evidence_count ?? 0) > 0).slice(0, 3);
		const results = await Promise.allSettled(
			top.map((entity) => fetchEntityEvidenceBundle(bodyId, entity.key, 4))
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
			title: `${lakeName} · kanıtlı habitat öğeleri`,
			rows: mainRows,
			note: `${canonicalEntityCount} tekil kanıtlı öğe (görünür sayfa ${uniqueEntities.length})${
				lake.overflowCount > 0 ? ` · +${lake.overflowCount} kanıt satırı liste sınırı dışında` : ''
			}. İlk ${top.length} öğenin kanıt satırları listelenir${
				failedCount > 0 ? `; ${failedCount} öğenin kanıtı alınamadı` : ''
			}; değerler ortalanmaz.`,
			sections: [
				{
					label: 'Yokluk / laboratuvar kayıtları',
					note: 'Değer veya ölçüm değildir; yalnız bu ayrı panelde durur.',
					rows: absenceRows
				},
				{
					label: 'Zayıf aynı-makale bağlantıları',
					note: 'Aynı sayfa bağı kurulu değildir; kanıt değeri zayıftır.',
					rows: weakRows
				}
			].filter((section) => section.rows.length > 0)
		});
	}

	function openConflicts(): void {
		if (conflictsFailed) {
			onEvidence({
				kind: 'rows',
				title: `${lakeName} · çelişkili kaynaklar`,
				rows: [],
				note: 'Çelişki verisi yüklenemedi; değer veya kaynak satırı uydurulmaz.'
			});
			return;
		}
		const note = conflictsLoading
			? 'Çelişki grupları taranıyor; henüz liste yok.'
			: conflictCount > 0
				? conflictTruncated
					? `${conflictCount} çelişkili grup kayıtlı; liste sınırıyla ilk ${conflictReturned} grup alındı (${formatCountTr(conflictRowCount)} kaynak satırı bu pencerede). Değerler ortalanmaz; her kaynak ayrı satırdır.`
					: `${conflictCount} çelişkili grup · ${formatCountTr(conflictRowCount)} kaynak satırı. Değerler ortalanmaz; her kaynak ayrı satırdır.`
				: 'Bu su kütlesi için çelişkili değer grubu kaydı yok.';
		onEvidence({
			kind: 'conflicts',
			title: `${lakeName} · çelişkili kaynaklar`,
			groups: conflictGroups,
			totalCount: conflictCount,
			returnedCount: conflictReturned,
			truncated: conflictTruncated,
			note
		});
	}
</script>

<section class="kpi-strip kpi-row" data-testid="kpi-strip" aria-label="Kanıtlı göstergeler">
	<button
		type="button"
		class="lg-kpi-card lg-surface kpi-card"
		data-testid="kpi-depth"
		onclick={() => void openDepth()}
	>
		<span class="lg-sheen" aria-hidden="true"></span>
		<span class="lg-kpi-label kpi-label"><Ruler size={12} strokeWidth={1.75} aria-hidden="true" />En derin kanıtlı ölçüm</span>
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
		<span class="lg-kpi-label kpi-label"><Activity size={12} strokeWidth={1.75} aria-hidden="true" />Gözlem satırı</span>
		<span class="lg-kpi-value kpi-value">{busy === 'observations' ? '…' : formatCountTr(lake.observationCount)}</span>
		<span class="lg-kpi-note kpi-note">{lake.aggregates.length} parametre · filtrelenmiş ölçüm sayımı</span>
	</button>

	<button
		type="button"
		class="lg-kpi-card lg-surface kpi-card"
		data-testid="kpi-papers"
		onclick={() => openPapers()}
	>
		<span class="lg-sheen" aria-hidden="true"></span>
		<span class="lg-kpi-label kpi-label"><FileText size={12} strokeWidth={1.75} aria-hidden="true" />Kaynak makale</span>
		<span class="lg-kpi-value kpi-value">{formatCountTr(lake.paperCount)}</span>
		<span class="lg-kpi-note kpi-note">bu su kütlesine bağlı kanıt makaleleri</span>
	</button>

	<button
		type="button"
		class="lg-kpi-card lg-surface kpi-card"
		data-testid="kpi-habitat"
		onclick={() => void openHabitat()}
	>
		<span class="lg-sheen" aria-hidden="true"></span>
		<span class="lg-kpi-label kpi-label"><Layers size={12} strokeWidth={1.75} aria-hidden="true" />Kanıtlı habitat öğesi</span>
		<span class="lg-kpi-value kpi-value">{busy === 'habitat' ? '…' : canonicalEntityCount}</span>
		<span class="lg-kpi-note kpi-note">
			katalogda tekil öğe · görünür sayfa {uniqueEntities.length}{lake.overflowCount > 0
				? ` · +${lake.overflowCount} kanıt satırı liste dışı`
				: ''}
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
			Çelişkili gruplar
			{#if conflictTruncated}
				<span class="capped-badge">sınırlı</span>
			{/if}
		</span>
		<span class="lg-kpi-value kpi-value">
			{#if conflictsLoading}…{:else if conflictsFailed}—{:else}{conflictCount}{/if}
		</span>
		<span class="lg-kpi-note kpi-note">
			{#if conflictsLoading}
				çelişki grupları taranıyor…
			{:else if conflictsFailed}
				çelişki verisi yüklenemedi — değer uydurulmaz
			{:else if conflictCount > 0}
				{#if conflictTruncated}
					{conflictReturned}/{conflictCount} grup listelendi (sınır) · değerler ortalanmaz
				{:else}
					{formatCountTr(conflictRowCount)} kaynak satırı · değerler ortalanmaz
				{/if}
			{:else}
				çelişen değer kaydı yok
			{/if}
		</span>
		{#if conflictCount > 0}
			<span class="lg-badge lg-badge--con conflict-badge" role="img" aria-label="çelişkili kaynak">Ortalanmaz</span>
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
