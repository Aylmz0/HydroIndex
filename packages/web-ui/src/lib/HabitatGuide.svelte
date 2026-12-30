<script lang="ts">
	import { type DrawerRequest, type HabitatEntity } from '$lib/data';
	import {
		HABITAT_FILTERS,
		filterGuideEntities,
		type HabitatLayerFilter
	} from '$lib/ux';
	import { entityKindLabel, entityZoneLabel, hasBannedJargon } from '$lib/copy';

	/**
	 * Layer-filtered Canlı & Habitat Rehberi (G2-5, Gate 1 §3.2): card grid
	 * over the real `/habitat` entities only. Filter chips map API zones to
	 * K0/K1/K2/K3 + measurements + unproven; cards open the shared evidence
	 * drawer through entityEvidence mapping. Empty/sparse/overflow states are
	 * explicit; no invented taxa are rendered.
	 */
	let {
		bodyId,
		lakeName,
		entities,
		overflowCount = 0,
		onEvidence
	}: {
		bodyId: number;
		lakeName: string;
		entities: HabitatEntity[];
		overflowCount?: number;
		onEvidence: (req: DrawerRequest) => void;
	} = $props();

	let filter = $state<HabitatLayerFilter>('all');

	const uniqueEntities = $derived.by(() => {
		const seen = new Set<string>();
		return entities.filter((entity) => {
			if (seen.has(entity.key)) return false;
			seen.add(entity.key);
			return true;
		});
	});
	const visible = $derived(filterGuideEntities(uniqueEntities, filter));
	const counts = $derived.by(() => {
		const map = new Map<HabitatLayerFilter, number>();
		for (const chip of HABITAT_FILTERS) {
			map.set(chip.id, filterGuideEntities(uniqueEntities, chip.id).length);
		}
		return map;
	});

	function openEntity(entity: HabitatEntity): void {
		onEvidence({
			kind: 'entity',
			bodyId,
			entityKey: entity.key,
			title: `${entity.name_tr} — habitat kanıtı`,
			entityKind: entity.kind,
			entityZone: entity.zone,
			note: `Habitat öğesi (${entityKindLabel(entity.kind)}, ${entityZoneLabel(entity.zone)}) · ${lakeName}. Kanıt zinciri makale, sayfa, alıntı ve çıkarım yöntemini teknik detaylarda taşır; değerler kaynaklar arası ortalanmaz.`
		});
	}
</script>

<section class="guide habitat-panel lg-surface" data-testid="habitat-guide" aria-labelledby="habitat-guide-h">
	<div class="guide-head hab-head">
		<div>
			<p class="lg-kicker">Canlı &amp; Habitat Rehberi</p>
			<h2 id="habitat-guide-h" class="chart-title">Habitat Rehberi</h2>
		</div>
		<p class="guide-note sr-only">
			Kartlar yalnız API’nin döndürdüğü kanıtlı varlıklardan gelir; uydurma takson veya
			habitat öğesi çizilmez. Karta tıklamak kanıt çekmecesini açar.
		</p>
	</div>

	<div class="filters hab-tabs" role="group" aria-label="Katman ve bölge filtresi">
		{#each HABITAT_FILTERS as chip (chip.id)}
			<button
				type="button"
				class="lg-pill-glass filter-chip"
				class:is-active={filter === chip.id}
				class:active={filter === chip.id}
				aria-pressed={filter === chip.id}
				data-testid="habitat-filter-{chip.id}"
				onclick={() => (filter = chip.id)}
			>
				<span class="lg-sheen" aria-hidden="true"></span>
				<span>{chip.label}</span>
				<span class="chip-count lg-mono">{counts.get(chip.id) ?? 0}</span>
			</button>
		{/each}
	</div>

	{#if filter === 'K1' || filter === 'K2'}
		<p class="layer-note">
			Pelajik zon K1–K2 bandındadır; aynı kanıtlı pelajik öğe iki katman filtresinde de
			görünür. Bölge kanıtı olmayan öğe bu filtreye girmez.
		</p>
	{/if}

	{#if uniqueEntities.length === 0}
		<p class="empty" data-testid="habitat-empty">
			Bu su kütlesi için kanıtlı habitat öğesi kayıtta yok; ölçüm satırları kanıtlıdır.
			Uydurma tür çizilmez.
		</p>
	{:else if visible.length === 0}
		<p class="empty" data-testid="habitat-filter-empty">
			Bu filtrede kanıtlı varlık yok — uydurma tür veya habitat öğesi çizilmez.
		</p>
	{:else}
		<ul class="cards hab-cards" aria-label="Kanıtlı habitat öğeleri">
			{#each visible as entity (entity.key)}
				<li>
					<button
						type="button"
						class="guide-card hab-item"
						data-testid="habitat-card-{entity.key}"
						data-kind={entity.kind}
						data-zone={entity.zone}
						onclick={() => openEntity(entity)}
					>
						<span class="card-badges">
							<span class="lg-badge lg-badge--sim badge">{entityKindLabel(entity.kind)}</span>
							<span class="lg-badge lg-badge--obs badge zone">{entityZoneLabel(entity.zone)}</span>
							{#if entity.sparse}
								<span class="lg-badge lg-badge--con badge sparse">seyrek</span>
							{/if}
						</span>
						<span class="card-name">{entity.name_tr}</span>
						{#if entity.scientific_name && !hasBannedJargon(entity.scientific_name)}
							<span class="card-latin">{entity.scientific_name}</span>
						{:else if entity.badge_label && !hasBannedJargon(entity.badge_label)}
							<span class="card-latin">{entity.badge_label}</span>
						{/if}
						<span class="card-meta lg-mono">
							{#if entity.evidence_count != null}
								{entity.evidence_count > 0
									? `${entity.evidence_count} kanıt satırı`
									: 'kanıt satırı kayıtta yok'}
							{:else}
								kanıt sayısı API’de yok
							{/if}
						</span>
						{#if entity.sparse}
							<span class="sparse-note">Seyrek veri (&lt;10 gözlem) — temkinli okuyun.</span>
						{/if}
						<span class="card-cta">Kanıtı aç →</span>
					</button>
				</li>
			{/each}
		</ul>
	{/if}

	{#if overflowCount > 0}
		<p class="overflow" data-testid="habitat-overflow">
			İlk 150 kanıtlı satır gösteriliyor; +{overflowCount} daha var (API sınırı 150). Tam
			liste sayfalanarak getirilir; kesilen kayıtlar uydurulmaz.
		</p>
	{/if}
</section>

<style>
	.guide {
		border-radius: var(--lg-radius-card);
		padding: 18px 20px;
		background: var(--lg-glass-fill);
		display: flex;
		flex-direction: column;
		gap: 12px;
		color: var(--lg-text-1);
	}
	.guide-head {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		align-items: center;
		gap: 10px;
	}
	.guide-head .lg-kicker {
		margin: 0 0 2px;
	}
	.chart-title {
		margin: 0;
		font-size: 18px;
		font-weight: 600;
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
		letter-spacing: 0;
	}
	.filters {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
	.filter-chip {
		min-width: 44px;
		min-height: 44px;
		padding: 0 13px;
		font-size: 12.5px;
	}
	.chip-count {
		font-size: 10.5px;
		opacity: 0.82;
	}
	.layer-note {
		margin: 0;
		font-size: 12px;
		color: var(--lg-text-muted);
	}
	.cards {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 12px;
	}
	.cards li {
		min-width: 0;
	}
	.guide-card,
	.hab-item {
		width: 100%;
		height: 100%;
		min-height: 44px;
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		gap: 5px;
		padding: 13px 14px;
		text-align: left;
		font: inherit;
		color: var(--lg-text-1);
		background: var(--lg-glass-inset-bg);
		border: 0;
		border-radius: var(--lg-radius-md);
		cursor: pointer;
		transition: background-color var(--lg-dur-fast) ease, transform var(--lg-dur-fast) var(--lg-ease-spring);
	}
	.guide-card:hover {
		background: var(--lg-glass-row-hover);
		transform: translate3d(0, -1px, 0);
	}
	.card-badges {
		display: flex;
		flex-wrap: wrap;
		gap: 4px;
	}
	.badge {
		font-size: 10px;
		padding: 3px 7px;
	}
	.card-name {
		font-size: 14.5px;
		font-weight: 600;
		line-height: 1.2;
		color: var(--lg-text-1);
	}
	.card-latin {
		font-size: 12px;
		font-style: italic;
		color: var(--lg-text-muted);
		overflow-wrap: anywhere;
	}
	.card-meta {
		font-size: 11px;
		color: var(--lg-text-muted);
	}
	.sparse-note {
		font-size: 11px;
		color: var(--lg-conflict-text-2);
		background: var(--lg-conflict-card-bg);
		padding: 4px 6px;
		border-radius: var(--lg-radius-sm);
	}
	.card-cta {
		margin-top: auto;
		padding-top: 6px;
		font-size: 11px;
		font-weight: 600;
		color: var(--lg-text-1);
	}
	.empty,
	.overflow {
		margin: 0;
		padding: 14px;
		font-size: 13px;
		line-height: 1.5;
		color: var(--lg-text-2);
		border-radius: var(--lg-radius-md);
		background: var(--lg-glass-inset-bg);
	}
	@media (max-width: 1024px) {
		.cards {
			grid-template-columns: repeat(2, minmax(0, 1fr));
		}
	}
	@media (max-width: 640px) {
		.guide {
			padding: 14px;
		}
		.cards {
			grid-template-columns: 1fr;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.guide-card,
		.filter-chip {
			transition: none;
		}
		.guide-card:hover {
			transform: none;
		}
	}
	@media (forced-colors: active) {
		.guide,
		.guide-card,
		.filter-chip,
		.badge {
			background: Canvas;
			color: CanvasText;
			border: 2px solid ButtonText;
		}
		.filter-chip.is-active {
			outline: 3px solid Highlight;
		}
	}
</style>
