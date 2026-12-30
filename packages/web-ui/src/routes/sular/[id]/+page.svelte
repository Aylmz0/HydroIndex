<script lang="ts">
	import { onMount } from 'svelte';
	import { resolveDepthAxis, type DepthAxisModel } from '$lib/depth';
	import {
		fetchCatalog,
		fetchLake,
		propertyLabel,
		typeLabel,
		type DrawerRequest,
		type EvidenceRow,
		type LakeData
	} from '$lib/data';
	import { evidenceArticleHref, evidencePdfHref, isExternalEvidenceHref } from '$lib/evidence';
	import TechnicalDetails from '$lib/TechnicalDetails.svelte';
	import { extractionMethodLabel } from '$lib/copy';
	import type { Catalog } from '$lib/catalog';
	import EvidenceDrawer from '$lib/EvidenceDrawer.svelte';
	import LakeKpiStrip from '$lib/LakeKpiStrip.svelte';
	import LakeCharts from '$lib/LakeCharts.svelte';
	import HabitatGuide from '$lib/HabitatGuide.svelte';
	import { loadTwinIdSet } from '$lib/twinRoutes';

	const bodyId =
		typeof window !== 'undefined'
			? Number(window.location.pathname.match(/\/sular\/(\d+)/)?.[1] ?? '1')
			: 1;

	let lake = $state<LakeData | null>(null);
	let catalog = $state<Catalog | null>(null);
	let catalogError = $state(false);
	let loadError = $state(false);
	let notFound = $state(false);
	let drawerRequest = $state<DrawerRequest | null>(null);
	let loadSeq = 0;
	let twinIds = $state<ReadonlySet<number> | null>(null);
	const hasTwin = $derived(twinIds?.has(bodyId) ?? false);

	const lakeName = $derived(lake?.body.name_tr ?? `Su kütlesi ${bodyId}`);
	const snapshotHash = $derived(lake?.snapshotHash ?? '');
	const heroKicker = $derived(
		`${lake?.body.type ? typeLabel(lake.body.type).toLocaleUpperCase('tr-TR') : 'SU KÜTLESİ'}${lake?.body.basin ? ` · ${lake.body.basin.toLocaleUpperCase('tr-TR')}` : ''}`
	);
	const techEvidenceRows = $derived.by<EvidenceRow[]>(() => {
		if (!lake) return [];
		const rows: EvidenceRow[] = [];
		if (lake.maxDepthEvidence) rows.push(lake.maxDepthEvidence);
		for (const obs of lake.observations.slice(0, 20)) {
			rows.push({
				paper_id: obs.paper_id,
				page_no: obs.page_no ?? undefined,
				quote_span: obs.quote_span ?? undefined,
				extraction_method: obs.extraction_method ?? undefined,
				confidence: obs.confidence ?? undefined,
				value_label:
					obs.value_si != null
						? `${propertyLabel(obs.property_key)}: ${obs.value_si} ${obs.unit_si ?? ''}`.trim()
						: propertyLabel(obs.property_key)
			});
		}
		return rows;
	});

	const axis: DepthAxisModel = $derived(
		resolveDepthAxis({
			archetype: catalog?.scene_archetype ?? lake?.body.type ?? null,
			type: lake?.body.type ?? null,
			maxDepthM: lake?.maxDepthM ?? null,
			maxDepthCorroborated: lake?.maxDepthCorroborated ?? false,
			maxDepthEvidenceCount: lake?.maxDepthEvidenceCount ?? null,
			maxDepthEvidence: lake?.maxDepthEvidence
		})
	);
	const depthEvidence = $derived.by(() => {
		const ev = lake?.maxDepthEvidence ?? axis.evidence;
		if (!ev) return null;
		const evRecord = ev as {
			evidence_link?: string | null;
			value_label?: string;
			paper_id?: number | null;
			measurement_id?: number | null;
			page_no?: number | null;
			extraction_method?: string | null;
			pdf_url?: string | null;
			dergipark_url?: string | null;
		};
		const href = evidenceArticleHref(evRecord) ?? evidencePdfHref(evRecord) ?? null;
		const label = [
			evRecord.value_label,
			evRecord.paper_id != null ? `Makale ${evRecord.paper_id}` : null,
			evRecord.page_no != null ? `Sayfa ${evRecord.page_no}` : null,
			evRecord.extraction_method ? extractionMethodLabel(evRecord.extraction_method) : null
		]
			.filter(Boolean)
			.join(' · ');
		return href ? { href, label } : null;
	});

	function openDrawer(req: DrawerRequest): void {
		drawerRequest = req;
	}

	async function loadAll(): Promise<void> {
		const seq = ++loadSeq;
		loadError = false;
		notFound = false;
		catalogError = false;
		try {
			const data = await fetchLake(bodyId);
			if (seq === loadSeq) lake = data;
		} catch (error) {
			if (seq !== loadSeq) return;
			loadError = true;
			notFound = error instanceof Error && error.message.includes('404');
		}
		try {
			const data = await fetchCatalog(bodyId);
			if (seq === loadSeq) catalog = data;
		} catch {
			if (seq === loadSeq) catalogError = true;
		}
	}

	onMount(() => {
		void loadAll();
		void loadTwinIdSet().then((ids) => {
			twinIds = ids;
		});
	});
</script>

<svelte:head>
	<title>{lakeName} — Veri, grafikler ve habitat rehberi — HydroIndex</title>
</svelte:head>

<main
	class="detail-root nv-root lg-page"
	data-testid="lake-page"
	data-lake-id={bodyId}
	data-depth-band={axis.mode === 'flow_cross_section' ? 'flow' : axis.nominal ? 'nominal' : 'scaled'}
	data-depth={axis.mode === 'flow_cross_section'
		? null
		: Math.round(axis.maxDepthM ?? 0)}
	data-axis-mode={axis.mode}
	data-depth-regime={axis.mode}
>
	{#if loadError}
		<div class="load-error" role="alert" data-testid="load-error">
			{#if notFound}
				<p>Bu su kütlesi kayıtta yok (404). <a href="/harita">Haritaya dön</a></p>
			{:else}
				<p>Veri servisi yanıt vermedi — tekrar dene.</p>
				<button type="button" class="retry-btn lg-pill-primary" data-testid="load-retry" onclick={() => void loadAll()}>
					Tekrar dene
				</button>
			{/if}
		</div>
	{/if}

	<div class="lg-container dossier-wrap">
		<section class="dossier-hero lg-surface" data-testid="lake-hero" aria-labelledby="lake-hero-title">
			<div class="hero-left">
				<a class="hero-crumb" href="/harita">
					<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12 19-7-7 7-7"/><path d="M19 12H5"/></svg>
					<span>Harita · {lake?.body.basin ?? 'Türkiye'}</span>
				</a>
				<h1 id="lake-hero-title" class="hero-title lg-display" data-testid="lake-title">{lakeName}</h1>
				<p class="hero-summary" data-testid="lake-summary">
					{lake?.body.basin ? `${lake.body.basin} · ` : ''}{#if lake}
						{typeLabel(lake.body.type)}
					{:else}
						Su kütlesi
					{/if}{#if axis.mode === 'flow_cross_section'}
						· Akış kesiti (yüzde bantları)
					{:else if axis.nominal}
						· Derinlik kaydı yok (gösterim ekseni)
					{:else if axis.maxDepthM != null}
						· Kanıtlı en derin {Math.round(axis.maxDepthM * 10) / 10} m
					{/if}
				</p>
				<div class="hero-pills">
					{#if axis.deepestBadgeTr}
						<span class="lg-badge lg-badge--con" data-testid="deepest-badge">{axis.deepestBadgeTr}</span>
					{:else}
						<span data-testid="deepest-badge"></span>
					{/if}
					<span class="hero-bands lg-tabular" data-testid="depth-bands">
						<span data-testid="band-K1">K1 {axis.bands.K1.label}</span>
						<span data-testid="band-K2">K2 {axis.bands.K2.label}</span>
						<span data-testid="band-K3">K3 {axis.bands.K3.label}</span>
					</span>
				</div>
				<p class="hero-note" data-testid="axis-note">{axis.axisNoteTr}</p>
				{#if depthEvidence}
					<p class="hero-evidence">
						<a
							class="hero-evidence-link"
							href={depthEvidence.href}
							data-testid="depth-evidence-link"
							target={isExternalEvidenceHref(depthEvidence.href) ? '_blank' : undefined}
							rel={isExternalEvidenceHref(depthEvidence.href) ? 'noopener noreferrer' : undefined}
						>
							Kanıt: {depthEvidence.label || 'en derin ölçüm'}
						</a>
					</p>
				{/if}
			</div>
			<div class="hero-actions">
				{#if hasTwin}
					<a
						class="lg-pill-primary hero-action"
						href="/ikiz/{bodyId}"
						data-testid="scene-twin-link"
						aria-label="{lakeName} dijital ikizini aç"
					>
						<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/></svg>
						<span>Dijital ikizi aç →</span>
					</a>
				{/if}
				<a
					class="lg-pill-glass hero-action"
					href="/karsilastir?ids={bodyId}"
					data-testid="hero-compare-link"
					aria-label="{lakeName} su kütlesini karşılaştırma görünümüne taşı"
				>
					<span class="lg-sheen" aria-hidden="true"></span>
					<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="18" cy="18" r="3"/><circle cx="6" cy="6" r="3"/><path d="M13 6h3a2 2 0 0 1 2 2v7"/><path d="M11 18H8a2 2 0 0 1-2-2V9"/></svg>
					<span>Karşılaştır →</span>
				</a>
				<button
					type="button"
					class="lg-pill-glass hero-action"
					onclick={() =>
						openDrawer({
							kind: 'rows',
							title: `${lakeName} · Kanıt Zinciri`,
							rows: techEvidenceRows,
							note: 'Değerler ortalanmaz veya birleştirilmez; her kaynak kendi alıntı, sayfa ve yöntemiyle ayrı satırdır.'
						})}
				>
					<span class="lg-sheen" aria-hidden="true"></span>
					<span>Kanıt Zinciri ({techEvidenceRows.length})</span>
				</button>
				<a class="lg-pill-glass hero-action" href="#veri" data-testid="veri-jump-link">
					<span class="lg-sheen" aria-hidden="true"></span>
					<span>Veri ve kanıt ↓</span>
				</a>
			</div>
			{#if !lake && !loadError}
				<p class="hero-loading" role="status">Su kütlesi verisi yükleniyor…</p>
			{/if}
		</section>

		<section
			class="lake-data nv-root"
			id="veri"
			data-testid="lake-data"
			aria-labelledby="lake-data-h"
		>
			{#if lake}
				<div class="data-inner">
					<header class="data-head">
						<div>
							<p class="lg-kicker">VERİ, GRAFİKLER VE HABİTAT REHBERİ</p>
							<h2 id="lake-data-h" class="lg-display" data-testid="lake-data-heading">
								Veri, grafikler ve habitat rehberi
							</h2>
						</div>
						<p class="data-actions">
							<a
								class="lg-pill-glass compare-link"
								href="/karsilastir?ids={bodyId}"
								data-testid="compare-link"
								aria-label="{lakeName} su kütlesini karşılaştırma görünümüne taşır"
							><span class="lg-sheen" aria-hidden="true"></span><span>Karşılaştır →</span></a
							>
							{#if hasTwin}
								<a
									class="lg-pill-glass compare-link twin-link"
									href="/ikiz/{bodyId}"
									data-testid="twin-link"
									aria-label="{lakeName} dijital ikiz teraslı kesit dioramasını açar"
								><span class="lg-sheen" aria-hidden="true"></span><span>Dijital ikizi aç →</span></a
								>
							{/if}
						</p>
					</header>
					<p class="data-lede sr-only">
						{lakeName} için kanıtlı göstergeler, etkileşimli zamansal/derinlik grafikleri ve
						katman filtreli Canlı &amp; Habitat Rehberi. Her sayı kanıt çekmecesine açılır;
						çelişen kaynaklar ortalanmaz, eksik değerler dürüstçe boş kalır.
					</p>
					{#if snapshotHash}
						<p class="snapshot sr-only">Veri sürümü {snapshotHash}</p>
					{/if}
					{#if catalogError}
						<p class="empty-note" role="status" data-testid="catalog-error">
							Habitat kataloğu yüklenemedi; aşağıdaki varlık listesi /habitat uç noktasından
							gelir.
						</p>
					{/if}

					<LakeKpiStrip {bodyId} {lake} {lakeName} onEvidence={openDrawer} />

					<LakeCharts {bodyId} {lakeName} aggregates={lake.aggregates} onEvidence={openDrawer} />

					<div class="lower-row">
						<HabitatGuide
							{bodyId}
							{lakeName}
							entities={lake.entities}
							overflowCount={lake.overflowCount}
							onEvidence={openDrawer}
						/>

						<TechnicalDetails testid="lake-technical-details">
							<h3 class="tech-heading">Kanıt zinciri</h3>
							{#if techEvidenceRows.length > 0}
								<div class="tech-evidence-list" data-testid="lake-technical-evidence">
									{#each techEvidenceRows as row, i (i)}
										<article class="mini-evidence" data-testid="lake-technical-evidence-row">
											<p><strong>Makale:</strong> {row.paper_id ?? 'Kayıtta yok'}</p>
											<p><strong>Sayfa:</strong> {row.page_no ?? 'Kayıtta yok'}</p>
											<p>
												<strong>Çıkarım yöntemi:</strong>
												{row.extraction_method ? extractionMethodLabel(row.extraction_method) : 'Kayıtta yok'}
											</p>
											{#if row.confidence != null}
												<p><strong>Güven:</strong> {row.confidence}</p>
											{/if}
											{#if row.value_label}
												<p>{row.value_label}</p>
											{/if}
											{#if row.quote_span}
												<p><strong>Alıntı:</strong></p>
												<blockquote>“{row.quote_span}”</blockquote>
											{:else}
												<p><strong>Alıntı:</strong> kayıtta yok.</p>
											{/if}
										</article>
									{/each}
								</div>
							{:else}
								<p>Bu su kütlesi için kanıt satırı kayıtta yok.</p>
							{/if}
						</TechnicalDetails>
					</div>
				</div>
			{:else if !loadError}
				<div class="data-inner">
					<p class="data-loading" role="status">Su kütlesi verisi yükleniyor…</p>
				</div>
			{/if}
		</section>
	</div>

	<EvidenceDrawer request={drawerRequest} onClose={() => (drawerRequest = null)} />
</main>

<style>
	.detail-root {
		position: relative;
		font-family: var(--lg-font-body);
		color: var(--lg-text-1);
		background: transparent;
	}
	.load-error {
		position: fixed;
		left: 16px;
		bottom: 16px;
		z-index: 70;
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 10px;
		font-family: var(--lg-font-mono);
		font-size: 12px;
		color: var(--lg-conflict-text-1);
		background: var(--lg-conflict-card-bg);
		border-radius: var(--lg-radius-md);
		padding: 10px 12px;
	}
	.load-error p {
		margin: 0;
	}
	.load-error a {
		color: var(--lg-text-1);
		text-decoration: underline;
	}
	.dossier-wrap {
		padding-top: 0;
	}
	.dossier-hero {
		border-radius: var(--lg-radius-drawer);
		padding: 22px 26px;
		background: var(--lg-glass-drawer-fill);
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		align-items: center;
		gap: 16px 24px;
		margin-bottom: 16px;
	}
	.hero-left {
		display: flex;
		flex-direction: column;
		gap: 6px;
		max-width: 680px;
		min-width: 0;
	}
	.hero-crumb {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		min-height: 44px;
		font-size: 12.5px;
		color: var(--lg-text-muted);
		text-decoration: none;
	}
	.hero-crumb:hover {
		color: var(--lg-text-1);
	}
	.hero-title {
		margin: 0;
		font-family: var(--lg-font-display);
		font-size: clamp(2rem, 3.6vw, 2.9rem);
		font-weight: 400;
		letter-spacing: -0.025em;
		line-height: 1.05;
		color: var(--lg-text-1);
		overflow-wrap: anywhere;
	}
	.hero-summary {
		margin: 0;
		font-size: 13px;
		line-height: 1.45;
		color: var(--lg-text-2);
	}
	.hero-pills {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
		align-items: center;
	}
	.hero-bands {
		display: inline-flex;
		flex-wrap: wrap;
		gap: 4px 12px;
		font-family: var(--lg-font-mono);
		font-size: 11px;
		color: var(--lg-text-muted);
	}
	.hero-note {
		margin: 0;
		font-size: 11.5px;
		line-height: 1.4;
		color: var(--lg-text-muted);
	}
	.hero-evidence {
		margin: 0;
		font-size: 12px;
	}
	.hero-evidence-link {
		display: inline-flex;
		align-items: center;
		min-height: 44px;
		color: var(--lg-text-1);
		text-decoration: underline;
		text-underline-offset: 3px;
	}
	.hero-actions {
		display: flex;
		flex-wrap: wrap;
		gap: 10px;
		align-items: center;
	}
	.hero-actions .hero-action {
		padding: 0 16px;
		font-size: 13px;
	}
	.hero-loading {
		margin: 0;
		font-family: var(--lg-font-mono);
		font-size: 13px;
		color: var(--lg-text-2);
	}
	.lake-data {
		position: relative;
		z-index: 12;
		background: transparent;
		color: var(--lg-text-1);
		padding: 0 0 64px;
	}
	.data-inner {
		max-width: var(--lg-container-max);
		margin: 0 auto;
	}
	.data-head {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		align-items: center;
		gap: 8px 16px;
		margin-bottom: 12px;
	}
	.data-head .lg-kicker {
		margin: 0 0 2px;
	}
	.data-head h2 {
		font-size: 18px;
		margin: 0;
	}
	.data-actions {
		margin: 0;
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
	}
	.compare-link {
		padding: 0 14px;
		font-size: 12.5px;
		text-decoration: none;
	}
	.empty-note {
		margin: 10px 0;
		border: 1px dashed var(--lg-divider);
		padding: 12px;
		border-radius: var(--lg-radius-sm);
		font-size: 13.5px;
		color: var(--lg-text-2);
	}
	.data-loading {
		margin: 0 auto;
		font-family: var(--lg-font-mono);
		font-size: 13px;
		color: var(--lg-text-2);
	}
	.lower-row {
		display: grid;
		grid-template-columns: minmax(0, 1.3fr) minmax(0, 0.7fr);
		gap: 16px;
		align-items: start;
	}
	.tech-heading {
		margin: 8px 0;
		font-family: var(--lg-font-display);
		font-size: 1rem;
		font-weight: 400;
	}
	.tech-evidence-list {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
		gap: 10px;
	}
	.mini-evidence {
		padding: 10px;
		border-radius: var(--lg-radius-sm);
		background: var(--lg-glass-inset-bg);
	}
	.mini-evidence p {
		margin: 2px 0;
	}
	.mini-evidence blockquote {
		margin: 6px 0 0;
		padding-left: 8px;
		border-left: 2px solid var(--lg-chart-line);
	}
	@media (max-width: 1024px) {
		.lower-row {
			grid-template-columns: 1fr;
		}
	}
	@media (max-width: 640px) {
		.dossier-hero {
			padding: 16px;
		}
		.hero-actions {
			width: 100%;
		}
		.hero-actions .hero-action {
			flex: 1 1 auto;
		}
		.lake-data {
			padding-bottom: 48px;
		}
	}
	@media (forced-colors: active) {
		.dossier-hero,
		.lake-data,
		.load-error {
			background: Canvas;
			color: CanvasText;
		}
	}
</style>
