<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import { ArrowLeft, CircleCheck } from '@lucide/svelte';
	import { DESIGN_ICONS } from '$lib/icons';
	import {
		propertyLabel,
		cachedArticleLinks,
		fetchEntityEvidenceBundle,
		fetchProvenance,
		observationToEvidence,
		resolveArticleLinks,
		type ArticleLinks,
		type DrawerRequest,
		type EntityEvidenceBundle,
		type EvidenceRow,
		type Observation,
		type ProvenanceResponse
	} from '$lib/data';
	import {
		evidenceArticleHref,
		evidenceArticleLinkLabel,
		evidencePdfHref,
		evidenceSourceLabel,
		groupEvidenceRowsByProperty,
		highlightParts,
		isExternalEvidenceHref,
		parseEvidenceHref,
		summarizeConflictRows,
		withConflictStatus
	} from '$lib/evidence';
	import TechnicalDetails from '$lib/TechnicalDetails.svelte';
	import { entityKindLabel, entityZoneLabel, extractionMethodLabel } from '$lib/copy';
	import {
		dictionaryFor,
		formatDecimal,
		formatMessage,
		locale,
		tIn,
		type DictionaryKey
	} from '$lib/i18n';

	/**
	 * Nocturne Vitrine Evidence Drawer (G2-6): right-side glass panel
	 * (`.nv-drawer`, solid #0B2026 fallback, no runtime blur) with the full
	 * evidence chain (paper_id, page_no, highlighted quote_span,
	 * extraction_method, year/unit/confidence, source label and PDF/article
	 * links). Contradictions render side by side in a separate amber
	 * `.nv-contradiction` box with "N kaynak · M uyumlu · K çelişkili"
	 * counters per property scope (property_key + unit_si); values are never
	 * averaged or merged. Absence/lab records and
	 * weak same_paper links stay in their own labeled panels. Focus is trapped,
	 * Escape closes and focus returns to the opener; body scroll is restored.
	 */
	let { request, onClose }: { request: DrawerRequest | null; onClose: () => void } = $props();

	const messages = $derived(dictionaryFor($locale));
	const TriangleExclamationPoint = DESIGN_ICONS.evidence_drawer.contradiction;
	const X = DESIGN_ICONS.navigation.close;
	const MAX_GROUPS_RENDER = 20;
	const MAX_ROWS_RENDER = 8;

	let drawerEl = $state<HTMLDivElement | null>(null);
	let headingEl = $state<HTMLHeadingElement | null>(null);
	let closeBtn = $state<HTMLButtonElement | null>(null);
	let scrollEl = $state<HTMLDivElement | null>(null);

	let activeId = $state<number | null>(null);
	let provenance = $state<ProvenanceResponse | null>(null);
	let loading = $state(false);
	let failed = $state(false);
	let retryTick = $state(0);

	let entityBundle = $state<EntityEvidenceBundle | null>(null);
	let entityLoading = $state(false);
	let entityFailed = $state(false);
	let entityEmpty = $state(false);
	let articleLinks = $state<Record<number, ArticleLinks | null>>({});
	const linkRequests = new Set<number>();

	let wasOpen = false;
	let trigger: HTMLElement | null = null;
	let scrollLocked = false;
	let savedHtmlOverflow = '';
	let savedBodyOverflow = '';
	let provSeq = 0;
	let entitySeq = 0;

	const title = $derived(request?.title ?? messages['drawer.titleFallback']);
	const hasConflict = $derived(
		request?.kind === 'conflicts' ||
			(request?.kind === 'rows' && request.conflict === true) ||
			(provenance?.peers?.some((peer) => peer.relation === 'conflict') ?? false)
	);
	const statusBadge = $derived(
		hasConflict
			? { modifier: 'contradiction', label: messages['drawer.statusConflict'] }
			: request?.kind === 'rows' && /senaryo|bağlam|model|scenario|context|model/i.test(request.title ?? '')
				? { modifier: 'simulated', label: messages['drawer.statusSimulated'] }
				: { modifier: 'observed', label: messages['drawer.statusObserved'] }
	);

	function lockScroll(): void {
		if (scrollLocked || typeof document === 'undefined') return;
		const html = document.documentElement;
		savedHtmlOverflow = html.style.overflow;
		savedBodyOverflow = document.body.style.overflow;
		html.style.overflow = 'hidden';
		document.body.style.overflow = 'hidden';
		scrollLocked = true;
	}

	function unlockScroll(): void {
		if (!scrollLocked || typeof document === 'undefined') return;
		document.documentElement.style.overflow = savedHtmlOverflow;
		document.body.style.overflow = savedBodyOverflow;
		scrollLocked = false;
	}

	// Store the opener when the drawer transitions closed->open; restore it on close.
	$effect(() => {
		const open = request !== null;
		if (open === wasOpen) return;
		if (open) {
			wasOpen = true;
			trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null;
			lockScroll();
			requestAnimationFrame(() => headingEl?.focus());
		} else {
			wasOpen = false;
			unlockScroll();
			const opener = trigger;
			trigger = null;
			requestAnimationFrame(() => {
				if (opener && opener.isConnected) opener.focus({ preventScroll: true });
			});
		}
	});

	// Reset view state whenever a new request arrives (including nested measurement navigation).
	$effect(() => {
		const req = request;
		provenance = null;
		failed = false;
		loading = false;
		entityBundle = null;
		entityFailed = false;
		entityEmpty = false;
		entityLoading = false;
		if (req?.kind === 'measurement') activeId = req.id;
		else activeId = null;
	});

	// Fetch the selected measurement provenance or entity evidence bundle.
	$effect(() => {
		const id = activeId;
		const req = request;
		const tick = retryTick;
		void tick;
		if (!req) return;
		let alive = true;
		if (id != null) {
			const seq = ++provSeq;
			loading = true;
			failed = false;
			provenance = null;
			fetchProvenance(id)
				.then((data) => {
					if (alive && seq === provSeq) provenance = data;
				})
				.catch(() => {
					if (alive && seq === provSeq) failed = true;
				})
				.finally(() => {
					if (alive && seq === provSeq) loading = false;
				});
			return () => {
				alive = false;
			};
		}
		if (req.kind === 'entity') {
			const seq = ++entitySeq;
			entityLoading = true;
			entityFailed = false;
			entityEmpty = false;
			entityBundle = null;
			fetchEntityEvidenceBundle(req.bodyId, req.entityKey, 12, $locale)
				.then((bundle) => {
					if (alive && seq === entitySeq) entityBundle = bundle;
				})
				.catch((error: unknown) => {
					if (!alive || seq !== entitySeq) return;
					if (
						error &&
						typeof error === 'object' &&
						'status' in error &&
						(error as { status?: number }).status === 404
					) {
						entityEmpty = true;
					} else {
						entityFailed = true;
					}
				})
				.finally(() => {
					if (alive && seq === entitySeq) entityLoading = false;
				});
			return () => {
				alive = false;
			};
		}
		return;
	});

	function close(): void {
		activeId = null;
		onClose();
	}

	function backToList(): void {
		activeId = null;
		provenance = null;
		failed = false;
		loading = false;
		requestAnimationFrame(() => scrollEl?.scrollTo({ top: 0 }));
	}

	function openMeasurement(id: number): void {
		activeId = id;
		requestAnimationFrame(() => scrollEl?.scrollTo({ top: 0 }));
	}

	function retry(): void {
		retryTick += 1;
	}

	function trapFocus(event: KeyboardEvent): void {
		const root = drawerEl;
		if (!root) return;
		const items = Array.from(
			root.querySelectorAll<HTMLElement>(
				'button:not([disabled]),a[href],input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])'
			)
		).filter((el) => el.getAttribute('aria-hidden') !== 'true' && el.offsetParent !== null);
		if (items.length === 0) {
			event.preventDefault();
			root.focus();
			return;
		}
		const active = document.activeElement as HTMLElement | null;
		const index = active ? items.indexOf(active) : -1;
		if (event.shiftKey) {
			if (index <= 0) {
				event.preventDefault();
				items[items.length - 1].focus();
			}
		} else if (index === -1 || index === items.length - 1) {
			event.preventDefault();
			items[0].focus();
		}
	}

	onMount(() => {
		const onKey = (event: KeyboardEvent): void => {
			if (!request) return;
			if (event.key === 'Escape') {
				event.preventDefault();
				event.stopPropagation();
				close();
				return;
			}
			if (event.key === 'Tab') trapFocus(event);
		};
		window.addEventListener('keydown', onKey, { capture: true });
		return () => window.removeEventListener('keydown', onKey, { capture: true });
	});

	onDestroy(() => {
		unlockScroll();
	});

	function withResolvedLinks(row: EvidenceRow): EvidenceRow {
		const paperId = row.paper_id;
		if (paperId == null) return row;
		const links = articleLinks[paperId] ?? cachedArticleLinks(paperId);
		if (!links) return row;
		return {
			...row,
			pdf_url: row.pdf_url ?? links.pdf_url,
			dergipark_url: row.dergipark_url ?? links.dergipark_url,
			doi_url: row.doi_url ?? links.doi_url
		};
	}

	function fmt(value: number | string | null | undefined): string {
		if (value == null || value === '') return messages['common.missingValue'];
		if (typeof value === 'string') return value;
		return Number.isInteger(value)
			? formatDecimal(value, $locale, { maximumFractionDigits: 0 })
			: formatDecimal(value, $locale, { maximumFractionDigits: 2 });
	}

	function rowKey(row: EvidenceRow, index: number): string {
		return String(row.measurement_id ?? `${row.paper_id ?? 'x'}-${row.page_no ?? 'x'}-${index}`);
	}

	// --- Measurement provenance derived view ---
	const measurement = $derived(provenance?.measurement ?? null);
	const mainRow = $derived.by<EvidenceRow | null>(() => {
		const m = measurement;
		if (!m) return null;
		const row = observationToEvidence(m as Observation, $locale);
		return {
			...row,
			title: provenance?.article?.title ?? row.title,
			year_label:
				provenance?.article?.year != null
					? formatMessage('kpi.papersRowYear', $locale, { year: provenance.article.year })
					: row.year_label,
			doi: provenance?.article?.doi ?? row.doi,
			doi_url: row.doi_url ?? provenance?.article?.doi_url ?? null,
			pdf_url: row.pdf_url ?? provenance?.article?.pdf_url ?? null,
			dergipark_url: row.dergipark_url ?? provenance?.article?.dergipark_url ?? null
		};
	});
	const peerRows = $derived.by<EvidenceRow[]>(() =>
		(provenance?.peers ?? []).map((peer) => observationToEvidence(peer as Observation, $locale))
	);
	const allGroupRows = $derived.by<EvidenceRow[]>(() =>
		mainRow ? [mainRow, ...peerRows] : peerRows
	);
	const groupSummary = $derived(summarizeConflictRows(allGroupRows));
	const groupStatusRows = $derived(withConflictStatus(allGroupRows));
	const conflictCards = $derived(
		groupStatusRows.filter((item) => item.status === 'conflict').map((item) => item.row)
	);
	const compatiblePeers = $derived.by<EvidenceRow[]>(() =>
		groupStatusRows
			.filter(
				(item) =>
					item.status === 'compatible' &&
					(item.row.measurement_id ?? null) !== (mainRow?.measurement_id ?? 'main')
			)
			.map((item) => item.row)
	);
	const mainStatus = $derived.by<'compatible' | 'conflict' | undefined>(() => {
		if (activeId == null) return undefined;
		const hit = groupStatusRows.find((item) => item.row.measurement_id === activeId);
		return hit?.status;
	});

	// --- Entity bundle derived view ---
	const entityMainRows = $derived.by<EvidenceRow[]>(() => {
		if (!entityBundle) return [];
		return entityBundle.isEnv ? entityBundle.items : entityBundle.presence;
	});
	const entityPropertyGroups = $derived(groupEvidenceRowsByProperty(entityMainRows));
	const entityHasMultipleProperties = $derived(
		new Set(entityMainRows.map((row) => row.property_key ?? null)).size > 1
	);
	const entityHasAnyRows = $derived.by(() => {
		const b = entityBundle;
		if (!b) return false;
		return (
			b.items.length + b.presence.length + b.otherMentions.length + b.weakLinks.length + b.occurrences.length >
			0
		);
	});

	// --- Rows request conflict view ---
	const rowsConflictStatus = $derived.by(() => {
		if (!request || request.kind !== 'rows' || !request.conflict) return [];
		return withConflictStatus(request.rows);
	});
	const rowsConflictSummary = $derived.by(() => {
		if (!request || request.kind !== 'rows') return { total: 0, compatible: 0, conflict: 0 };
		return summarizeConflictRows(request.rows);
	});

	// --- Conflicts request derived view ---
	const conflictGroups = $derived.by(() => {
		if (!request || request.kind !== 'conflicts') return [];
		return request.groups.slice(0, MAX_GROUPS_RENDER).map((group, groupIndex) => {
			const rows = (group.values ?? []).map((item) => observationToEvidence(item, $locale));
			const statusRows = withConflictStatus(rows);
			return {
				group,
				groupIndex,
				rows,
				statusRows: statusRows.slice(0, MAX_ROWS_RENDER),
				summary: summarizeConflictRows(rows)
			};
		});
	});
	const conflictsTotalGroups = $derived(
		request && request.kind === 'conflicts' ? request.totalCount : 0
	);
	const conflictsReturnedGroups = $derived(
		request && request.kind === 'conflicts' ? request.returnedCount : 0
	);
	const conflictsTruncated = $derived(
		request && request.kind === 'conflicts' ? request.truncated : false
	);
	const conflictGroupsRendered = $derived(conflictGroups.length);

	$effect(() => {
		// Keep the scroll container at the top when the request identity changes.
		void request;
		scrollEl?.scrollTo({ top: 0 });
	});

	// Lazily batch-resolve /api/v1/articles/links for twin/static rows that
	// carry only paper_id + page_no; results are cached in memory.
	$effect(() => {
		const ids = new Set<number>();
		const addRow = (row: EvidenceRow | null | undefined): void => {
			if (row?.paper_id != null && Number.isInteger(row.paper_id)) ids.add(row.paper_id);
		};
		if (activeId != null) {
			addRow(mainRow);
			for (const peer of peerRows) addRow(peer);
		} else if (request?.kind === 'rows') {
			for (const row of request.rows) addRow(row);
			for (const section of request.sections ?? []) for (const row of section.rows) addRow(row);
		} else if (request?.kind === 'conflicts') {
			for (const group of request.groups) {
				for (const value of group.values ?? []) addRow(value as EvidenceRow);
			}
		} else if (request?.kind === 'entity' && entityBundle) {
			for (const group of [
				entityBundle.items,
				entityBundle.presence,
				entityBundle.otherMentions,
				entityBundle.weakLinks,
				entityBundle.occurrences
			]) {
				for (const row of group) addRow(row);
			}
		}
		const missing = [...ids].filter((id) => !(id in articleLinks) && !linkRequests.has(id));
		if (missing.length === 0) return;
		for (const id of missing) linkRequests.add(id);
		void resolveArticleLinks(missing).then((resolved) => {
			const patch: Record<number, ArticleLinks | null> = {};
			for (const id of missing) {
				patch[id] = resolved.get(id) ?? cachedArticleLinks(id);
				linkRequests.delete(id);
			}
			articleLinks = { ...articleLinks, ...patch };
		});
	});
</script>

{#snippet rowCard(row: EvidenceRow, status: 'compatible' | 'conflict' | undefined)}
	{@const resolvedRow = withResolvedLinks(row)}
	{@const pdfHref = evidencePdfHref(resolvedRow)}
	{@const articleHref = evidenceArticleHref(resolvedRow)}
	{@const articleLabel = evidenceArticleLinkLabel(resolvedRow, $locale)}
	{@const doiHref = parseEvidenceHref(resolvedRow.doi_url)}
	{@const sourceLabel = evidenceSourceLabel(row)}
	<article
		class="ev-card"
		class:ev-card--conflict={status === 'conflict'}
		class:ev-card--compatible={status === 'compatible'}
		class:lg-conflict-card={status === 'conflict'}
		class:ok-card={status === 'compatible'}
		data-testid="evidence-row"
		data-source={sourceLabel}
		data-status={status ?? 'plain'}
	>
		<header class="ev-card__head">
			<span class="source-chip" class:source-chip--gbif={sourceLabel === 'GBIF'}>{sourceLabel}</span>
			{#if row.value_label}
				<span class="ev-value">{row.value_label}</span>
			{/if}
			{#if status === 'conflict'}
				<span class="relation-badge relation-badge--conflict" role="img" aria-label={messages['drawer.relationConflict']}
					><TriangleExclamationPoint size={12} strokeWidth={1.9} aria-hidden="true" /> {messages['drawer.relationConflict']}</span
				>
			{:else if status === 'compatible'}
				<span class="relation-badge relation-badge--compatible" role="img" aria-label={messages['drawer.relationCompatible']}
					><CircleCheck size={12} strokeWidth={1.9} aria-hidden="true" /> {messages['drawer.relationCompatible']}</span
				>
			{/if}
		</header>

		{#if row.title}
			<p class="ev-title">{row.title}</p>
		{/if}

		<TechnicalDetails testid="row-technical-details">
			{#if row.provenance_note}
				<dl class="nv-meta-grid ev-meta">
					<div>
						<dt>{messages['drawer.sourceType']}</dt>
						<dd>{sourceLabel}</dd>
					</div>
					<div>
						<dt>{messages['drawer.technicalRecord']}</dt>
						<dd class="nv-mono" data-testid="provenance-note">{row.provenance_note}</dd>
					</div>
				</dl>
			{:else}
				<dl class="nv-meta-grid ev-meta">
					<div>
						<dt>{messages['drawer.colArticle']}</dt>
						<dd class="nv-mono" data-testid="evidence-paper-id">{row.paper_id ?? messages['common.notInRecord']}</dd>
					</div>
					<div>
						<dt>{messages['drawer.colPage']}</dt>
						<dd class="nv-mono" data-testid="evidence-page-no">{row.page_no ?? messages['common.notInRecord']}</dd>
					</div>
					<div>
						<dt>{messages['drawer.colMethod']}</dt>
						<dd
							class="nv-mono"
							data-testid="evidence-extraction-method"
							data-raw-method={row.extraction_method ?? ''}
							>{row.extraction_method ? extractionMethodLabel(row.extraction_method, $locale) : messages['common.notInRecord']}</dd
						>
					</div>
					{#if row.year_label}
						<div>
							<dt>{messages['drawer.colYear']}</dt>
							<dd class="nv-mono">{row.year_label}</dd>
						</div>
					{/if}
					{#if row.confidence != null}
						<div>
							<dt>{messages['drawer.colConfidence']}</dt>
							<dd class="nv-mono">{fmt(row.confidence)}</dd>
						</div>
					{/if}
					{#if resolvedRow.doi}
						<div>
							<dt>DOI</dt>
							<dd class="ev-doi">
								{#if doiHref}<a class="nv-link" href={doiHref} target="_blank" rel="noopener noreferrer">{resolvedRow.doi}</a>{:else}{resolvedRow.doi}{/if}
							</dd>
						</div>
					{/if}
				</dl>
				{#if row.quote_span}
					{@const parts = highlightParts(row.quote_span, row.highlight)}
					<p class="quote-field-label nv-mono">{messages['drawer.colQuote']}</p>
					{#if parts}
						<blockquote class="nv-quote ev-quote">
							“{parts[0]}<mark>{parts[1]}</mark>{parts[2]}”
						</blockquote>
					{:else}
						<blockquote class="nv-quote ev-quote">“{row.quote_span}”</blockquote>
					{/if}
				{:else}
					<p class="ev-missing">{messages['drawer.quoteMissing']}</p>
				{/if}
			{/if}
		</TechnicalDetails>

		<div class="ev-links">
			{#if pdfHref}
				<a
					class="ev-action ev-action--primary lg-btn lg-btn-primary"
					href={pdfHref}
					data-testid="evidence-pdf-link"
					target={isExternalEvidenceHref(pdfHref) ? '_blank' : undefined}
					rel={isExternalEvidenceHref(pdfHref) ? 'noopener noreferrer' : undefined}
					>{messages['drawer.viewArticle']}</a
				>
			{:else if row.paper_id != null}
				<span class="ev-missing">{messages['drawer.articleFileMissing']}</span>
			{/if}
			{#if articleHref}
				<a
					class="ev-action ev-action--secondary lg-btn lg-btn-secondary"
					href={articleHref}
					data-testid="evidence-article-link"
					target={isExternalEvidenceHref(articleHref) ? '_blank' : undefined}
					rel={isExternalEvidenceHref(articleHref) ? 'noopener noreferrer' : undefined}
					>{articleLabel}</a
				>
			{/if}
			{#if row.measurement_id != null && activeId !== row.measurement_id}
				<button
					type="button"
					class="ev-action ev-action--button"
					onclick={() => openMeasurement(row.measurement_id as number)}
					>{messages['drawer.openFullChain']}</button
				>
			{/if}
		</div>
	</article>
{/snippet}

{#snippet conflictRowsBlock(rows: EvidenceRow[], summary: { total: number; compatible: number; conflict: number }, statuses: Array<{ row: EvidenceRow; status: 'compatible' | 'conflict' }>, label: string)}
	<section class="nv-contradiction" aria-label={label} data-testid="contradiction-box">
		<header class="nv-contradiction__head">
			<span class="contradiction-title"
				><span class="glyph-icon" role="img" aria-label={messages['drawer.relationConflict']}
					><TriangleExclamationPoint size={13} strokeWidth={1.9} aria-hidden="true" /></span
				> {label}</span
			>
			<span class="contradiction-summary" data-testid="conflict-summary"
				>{formatMessage('drawer.contradictionSummary', $locale, { total: summary.total, compatible: summary.compatible, conflict: summary.conflict })}</span
			>
		</header>
		<p>{messages['drawer.contradictionNote']}</p>
		<div class="peer-grid">
			{#each statuses as item, i (rowKey(item.row, i))}
				{#if item.status === 'conflict'}
					{@render rowCard(item.row, 'conflict')}
				{/if}
			{/each}
		</div>
		{#if rows.length > statuses.length}
			<p class="nv-contradiction__more">
				{formatMessage('drawer.showingFirstRows', $locale, { shown: statuses.length, total: rows.length })}
			</p>
		{/if}
	</section>
{/snippet}

{#if request}
	<button
		type="button"
		class="nv-drawer-scrim evidence-scrim"
		tabindex="-1"
		aria-label={messages['drawer.closeScrimAria']}
		data-testid="evidence-scrim"
		onclick={close}
	></button>
	<div
		class="nv-drawer evidence-drawer lg-drawer lg-surface nv-root"
		bind:this={drawerEl}
		data-testid="evidence-drawer"
		role="dialog"
		aria-modal="true"
		aria-labelledby="evidence-drawer-title"
		tabindex="-1"
	>
		<header class="nv-drawer__head drawer-head">
			<span class="drawer-handle" aria-hidden="true"></span>
			<div class="drawer-head__copy">
				<p class="nv-caps drawer-kicker">{messages['drawer.kicker']}</p>
				<span class="lg-badge lg-badge--{statusBadge.modifier}" data-testid="evidence-status-badge">{statusBadge.label}</span>
				<p class="nv-drawer__sub drawer-chain">
					{messages['drawer.subtitle']}
				</p>
				{#if request.kind === 'rows' && request.sprite}
					<div class="drawer-specimen-head" data-testid="drawer-specimen-head">
						<span class="tt-thumb">
							<span
								class="twin-sprite twin-sprite--48"
								style={`background-position: ${request.sprite.bgPos};`}
								aria-hidden="true"
							></span>
						</span>
						<div class="tt-meta">
							<span class="tt-name">{request.sprite.name}</span>
							{#if request.sprite.badge}
								<span class="tt-badge-row"><span class="tt-tag">{request.sprite.badge}</span></span>
							{/if}
						</div>
					</div>
				{/if}
			</div>
			<button
				type="button"
				class="close-btn"
				bind:this={closeBtn}
				aria-label={messages['drawer.closeAria']}
				data-testid="evidence-drawer-close"
				onclick={close}><X size={20} strokeWidth={1.75} aria-hidden="true" /></button
			>
		</header>

		<div class="drawer-scroll lg-drawer-body" bind:this={scrollEl} data-testid="evidence-drawer-scroll">
			{#if activeId != null && request.kind !== 'measurement'}
				<button type="button" class="back-btn" onclick={backToList} data-testid="drawer-back">
					<ArrowLeft size={14} strokeWidth={1.75} aria-hidden="true" /> {messages['drawer.backToList']}
				</button>
			{/if}

			{#if activeId != null}
				<p class="nv-caps drawer-section-kicker">
					{request.kind === 'entity' && request.entityKind
						? entityKindLabel(request.entityKind, $locale)
						: messages['drawer.kickerEvidenceRecord']}
				</p>
			{:else if request.kind === 'entity'}
				<p class="nv-caps drawer-section-kicker">
					{entityKindLabel(request.entityKind, $locale)}{#if request.entityZone}
						· {entityZoneLabel(request.entityZone, $locale)}{/if}
				</p>
			{:else if request.kind === 'conflicts'}
				<p class="nv-caps drawer-section-kicker">{messages['drawer.kickerConflicts']}</p>
			{:else if request.kind === 'rows' && request.conflict}
				<p class="nv-caps drawer-section-kicker">{messages['drawer.kickerConflictSources']}</p>
			{:else}
				<p class="nv-caps drawer-section-kicker">{messages['drawer.kickerRows']}</p>
			{/if}

			<h2 id="evidence-drawer-title" class="nv-drawer__title" tabindex="-1" bind:this={headingEl}>
				{title}
			</h2>

			{#if activeId != null}
				{#if loading}
					<p class="drawer-state" role="status">{messages['drawer.loadingRow']}</p>
				{:else if failed}
					<div class="drawer-error" role="alert">
						<p>{messages['drawer.rowFailed']}</p>
						<button type="button" class="ev-action ev-action--button" onclick={retry}>{messages['drawer.retry']}</button>
					</div>
				{:else if mainRow}
					<div class="main-card">
						{@render rowCard(mainRow, mainStatus)}
					</div>

					{#if provenance?.depth_evidence}
						<section class="depth-link" aria-label={messages['drawer.depthLinkAria']}>
							<p class="nv-caps">{messages['drawer.depthLinkTitle']}</p>
							<p class="nv-mono depth-link__value">
								{formatMessage('drawer.depthLinkLine', $locale, {
									value: fmt(provenance.depth_evidence.value_si),
									unit: provenance.depth_evidence.unit_si ?? 'm',
									page: provenance.depth_evidence.page_no ?? '—'
								})}
							</p>
							{#if provenance.depth_evidence.quote_span}
								<blockquote class="nv-quote ev-quote">“{provenance.depth_evidence.quote_span}”</blockquote>
							{/if}
						</section>
					{/if}

					{#if allGroupRows.length > 1}
						{#if conflictCards.length > 0}
							<section class="nv-contradiction" aria-label={messages['drawer.kickerConflictSources']} data-testid="contradiction-box">
								<header class="nv-contradiction__head">
									<span class="contradiction-title"
										><span class="glyph-icon" role="img" aria-label={messages['drawer.relationConflict']}
											><TriangleExclamationPoint size={13} strokeWidth={1.9} aria-hidden="true" /></span
										> {messages['drawer.conflictSourcesUpper']}</span
									>
									<span class="contradiction-summary" data-testid="conflict-summary"
										>{formatMessage('drawer.contradictionSummary', $locale, { total: groupSummary.total, compatible: groupSummary.compatible, conflict: groupSummary.conflict })}</span
									>
								</header>
								<p>{messages['drawer.contradictionNote']}</p>
								<div class="peer-grid">
									{#each groupStatusRows as item, i (rowKey(item.row, i))}
										{#if item.status === 'conflict'}
											{@render rowCard(item.row, 'conflict')}
										{/if}
									{/each}
								</div>
								{#if provenance?.peers_truncated}
									<p class="nv-contradiction__more">
										{messages['drawer.peersTruncated']}
									</p>
								{/if}
							</section>
						{/if}

						{#if compatiblePeers.length > 0}
							<section class="peer-section" aria-label={messages['drawer.compatibleSources']} data-testid="compatible-sources">
								<h3 class="nv-caps">{messages['drawer.compatibleSources']}</h3>
								<div class="row-list">
									{#each compatiblePeers as row, i (rowKey(row, i))}
										{@render rowCard(row, 'compatible')}
									{/each}
								</div>
							</section>
						{/if}
					{:else}
						<p class="drawer-note" data-testid="no-peers-note">
							{messages['drawer.noPeers']}
						</p>
					{/if}

					{#if provenance?.data_snapshot_hash}
						<p class="drawer-snapshot nv-mono">{formatMessage('drawer.snapshot', $locale, { hash: provenance.data_snapshot_hash })}</p>
					{/if}
				{:else}
					<p class="drawer-state" role="status">{messages['drawer.rowMissing']}</p>
				{/if}
			{:else if request.kind === 'entity'}
				{#if entityLoading}
					<p class="drawer-state" role="status">{messages['drawer.entityLoading']}</p>
				{:else if entityFailed}
					<div class="drawer-error" role="alert">
						<p>{messages['drawer.entityFailed']}</p>
						<button type="button" class="ev-action ev-action--button" onclick={retry}>{messages['drawer.retry']}</button>
					</div>
				{:else if entityEmpty || (entityBundle && !entityHasAnyRows)}
					<p class="drawer-empty" data-testid="drawer-empty">
						{messages['drawer.entityEmpty']}
					</p>
					{#if request.note}<p class="drawer-note">{request.note}</p>{/if}
				{:else if entityBundle}
					{#if request.note}<p class="drawer-note">{request.note}</p>{/if}
					{#if entityBundle.sourceLabels.length > 0}
						<p class="source-line nv-mono">
							{formatMessage('drawer.sourceLine', $locale, { sources: entityBundle.sourceLabels.join(' · ') })}
						</p>
					{/if}

					{#if entityBundle.isEnv}
						{#if !entityHasMultipleProperties && entityBundle.conflictCount != null && entityBundle.conflictCount > 0}
							<p class="drawer-warning nv-mono">
								{formatMessage('drawer.envConflictWarning', $locale, { sources: entityBundle.sourceCount ?? '—', conflicts: entityBundle.conflictCount })}
							</p>
						{/if}
						{#each entityPropertyGroups as group (group.key)}
							<section
								class="env-property-section"
								data-testid="env-property-section"
								data-property={group.propertyKey ?? ''}
								aria-label={formatMessage('drawer.propertySectionAria', $locale, { property: propertyLabel(group.propertyKey, $locale), unit: group.unitSi ? formatMessage('drawer.propertySuffix', $locale, { unit: group.unitSi }) : '' })}
							>
								{#if entityHasMultipleProperties}
									<h3 class="nv-caps env-property-title">
										{propertyLabel(group.propertyKey, $locale)}{#if group.unitSi} ({group.unitSi}){/if}
									</h3>
								{/if}
								{#if group.summary.conflict > 0}
									{@render conflictRowsBlock(
										group.rows,
										group.summary,
										group.statusRows,
										messages['drawer.conflictSourcesUpper']
									)}
									{#if group.statusRows.some((item) => item.status === 'compatible')}
										<section class="peer-section" aria-label={messages['drawer.compatibleSources']} data-testid="compatible-sources">
											<h3 class="nv-caps">{messages['drawer.compatibleSources']}</h3>
											<div class="row-list">
												{#each group.statusRows.filter((item) => item.status === 'compatible') as item, i (rowKey(item.row, i))}
													{@render rowCard(item.row, 'compatible')}
												{/each}
											</div>
										</section>
									{/if}
								{:else}
									{#if entityHasMultipleProperties}
										<p class="env-property-summary nv-mono" data-testid="property-summary">
											{formatMessage('drawer.propertySummary', $locale, { total: group.summary.total, compatible: group.summary.compatible, conflict: group.summary.conflict })}
										</p>
									{/if}
									<div class="row-list" aria-label={messages['drawer.envRowsAria']}>
										{#each group.rows as row, i (rowKey(row, i))}
											{@render rowCard(row, undefined)}
										{/each}
									</div>
								{/if}
							</section>
						{/each}
					{:else}
						{#if entityBundle.presence.length > 0}
							<section class="evidence-section" aria-label={messages['drawer.presenceSectionAria']}>
								<h3 class="nv-caps">{messages['drawer.presenceTitle']}</h3>
								<div class="row-list">
									{#each entityBundle.presence as row, i (rowKey(row, i))}
										{@render rowCard(row, undefined)}
									{/each}
								</div>
							</section>
						{/if}

						{#if entityBundle.occurrences.length > 0}
							<section class="evidence-section" aria-label={messages['drawer.gbifAria']} data-testid="gbif-occurrences">
								<h3 class="nv-caps">{messages['drawer.gbifTitle']}</h3>
								<p class="panel-note">
									{messages['drawer.gbifNote']}
								</p>
								<div class="row-list">
									{#each entityBundle.occurrences as row, i (rowKey(row, i))}
										{@render rowCard(row, undefined)}
									{/each}
								</div>
							</section>
						{/if}

						{#if entityBundle.otherMentions.length > 0}
							<section
								class="nv-separated-panel"
								aria-label={messages['drawer.absenceAria']}
								data-testid="absence-lab-panel"
							>
								<h3 class="nv-caps">{messages['drawer.absenceTitle']}</h3>
								<p class="panel-note">
									{messages['drawer.absenceNote']}
								</p>
								<div class="row-list">
									{#each entityBundle.otherMentions as row, i (rowKey(row, i))}
										{@render rowCard(row, undefined)}
									{/each}
								</div>
							</section>
						{/if}

						{#if entityBundle.weakLinks.length > 0}
							<section
								class="nv-separated-panel"
								aria-label={messages['drawer.weakAria']}
								data-testid="weak-links-panel"
							>
								<h3 class="nv-caps">{messages['drawer.weakTitle']}</h3>
								<p class="panel-note">
									{messages['drawer.weakNote']}
								</p>
								<div class="row-list">
									{#each entityBundle.weakLinks as row, i (rowKey(row, i))}
										{@render rowCard(row, undefined)}
									{/each}
								</div>
							</section>
						{/if}
					{/if}

					{#if entityBundle.truncated}
						<p class="drawer-note" data-testid="drawer-truncated">
							{messages['drawer.truncated'].replace('{remaining}', entityBundle.remainingCount != null ? formatMessage('drawer.truncatedRemaining', $locale, { count: entityBundle.remainingCount }) : '')}
						</p>
					{/if}
					{#if entityBundle.snapshotHash}
						<p class="drawer-snapshot nv-mono">{formatMessage('drawer.snapshot', $locale, { hash: entityBundle.snapshotHash })}</p>
					{/if}
				{/if}
			{:else if request.kind === 'conflicts'}
				{#if request.note}<p class="drawer-note">{request.note}</p>{/if}
				{#if conflictsTruncated}
					<p class="drawer-warning nv-mono" data-testid="conflicts-capped-note">
						{formatMessage('drawer.conflictsCapped', $locale, { total: conflictsTotalGroups, returned: conflictsReturnedGroups, shown: conflictGroupsRendered })}
					</p>
				{:else if conflictGroupsRendered < conflictsReturnedGroups}
					<p class="drawer-note" data-testid="conflicts-render-cap">
						{formatMessage('drawer.conflictsRenderCap', $locale, { returned: conflictsReturnedGroups, shown: conflictGroupsRendered })}
					</p>
				{/if}

				{#if conflictGroups.length === 0}
					<p class="drawer-empty" data-testid="drawer-empty">
						{messages['drawer.conflictsEmpty']}
					</p>
				{:else}
					{#each conflictGroups as entry (entry.groupIndex)}
						{@const groupRows = entry.rows}
						<section
							class="nv-contradiction conflict-group"
							aria-label={formatMessage('drawer.conflictGroupAria', $locale, { property: propertyLabel(entry.group.property_key, $locale) })}
							data-testid="conflict-group-{entry.groupIndex}"
						>
							<header class="nv-contradiction__head">
								<span class="contradiction-title">
									<span class="glyph-icon" role="img" aria-label={messages['drawer.relationConflict']}
										><TriangleExclamationPoint size={13} strokeWidth={1.9} aria-hidden="true" /></span
									>
									{propertyLabel(entry.group.property_key, $locale)}{#if entry.group.unit_si}
										· {entry.group.unit_si}{/if}{#if entry.group.time_start}
										· {entry.group.time_start}{/if}
								</span>
								<span class="contradiction-summary" data-testid="conflict-summary">
									{formatMessage('drawer.contradictionSummary', $locale, { total: entry.summary.total, compatible: entry.summary.compatible, conflict: entry.summary.conflict })}
								</span>
							</header>
							<p>{messages['drawer.contradictionNote']}</p>
							{#if entry.group.n_rows > groupRows.length}
								<p class="nv-contradiction__more">
									{formatMessage('drawer.conflictGroupRows', $locale, { total: entry.group.n_rows, shown: groupRows.length })}
								</p>
							{/if}
							<div class="peer-grid">
								{#each entry.statusRows as item, i (rowKey(item.row, i))}
									{@render rowCard(item.row, item.status)}
								{/each}
							</div>
							{#if groupRows.length > entry.statusRows.length}
								<p class="nv-contradiction__more">
									{formatMessage('drawer.moreRowsFirst', $locale, { shown: entry.statusRows.length, total: groupRows.length })}
								</p>
							{/if}
						</section>
					{/each}
				{/if}
			{:else if request.kind === 'rows'}
				{#if request.note}<p class="drawer-note">{request.note}</p>{/if}
				{#if request.rows.length === 0}
					<p class="drawer-empty" data-testid="drawer-empty">
						{messages['drawer.rowsEmpty']}
					</p>
				{:else if request.conflict}
					{@render conflictRowsBlock(request.rows, rowsConflictSummary, rowsConflictStatus, messages['drawer.conflictSourcesUpper'])}
					{#if rowsConflictStatus.some((item) => item.status === 'compatible')}
						<section class="peer-section" aria-label={messages['drawer.compatibleSources']} data-testid="compatible-sources">
							<h3 class="nv-caps">{messages['drawer.compatibleSources']}</h3>
							<div class="row-list">
								{#each rowsConflictStatus.filter((item) => item.status === 'compatible') as item, i (rowKey(item.row, i))}
									{@render rowCard(item.row, 'compatible')}
								{/each}
							</div>
						</section>
					{/if}
				{:else}
					<div class="row-list" aria-label={messages['drawer.rowsAria']}>
						{#each request.rows as row, i (rowKey(row, i))}
							{@render rowCard(row, undefined)}
						{/each}
					</div>
				{/if}

				{#each request.sections ?? [] as section (section.label)}
					<section
						class="nv-separated-panel"
						aria-label={section.label}
						data-testid="separate-panel-{section.label}"
					>
						<h3 class="nv-caps">{section.label}</h3>
						{#if section.note}<p class="panel-note">{section.note}</p>{/if}
						{#if section.rows.length === 0}
							<p class="drawer-note">{messages['drawer.sectionEmpty']}</p>
						{:else}
							<div class="row-list">
								{#each section.rows as row, i (rowKey(row, i))}
									{@render rowCard(row, undefined)}
								{/each}
							</div>
						{/if}
					</section>
				{/each}
			{:else}
				<p class="drawer-state" role="status">{messages['drawer.preparing']}</p>
			{/if}
		</div>
	</div>
{/if}

<style>
	.evidence-scrim {
		position: fixed;
		inset: 0;
		z-index: var(--lg-z-drawer-scrim);
		background: var(--lg-scrim-bg);
		backdrop-filter: blur(4px);
		-webkit-backdrop-filter: blur(4px);
		border: 0;
		cursor: pointer;
	}
	.evidence-drawer {
		position: fixed;
		top: var(--lg-nav-clearance);
		right: 24px;
		bottom: 20px;
		z-index: var(--lg-z-drawer);
		width: min(456px, calc(100vw - 40px));
		border-radius: var(--lg-radius-drawer);
		padding: 20px 22px;
		display: flex;
		flex-direction: column;
		gap: 14px;
		background: var(--lg-glass-drawer-fill);
		animation: lg-drawer-in 340ms var(--lg-ease-spring) both;
		overflow: hidden;
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
	}
	.drawer-head {
		display: flex;
		justify-content: space-between;
		align-items: flex-start;
		gap: 12px;
		flex: none;
		position: static;
		background: transparent;
		border: 0;
		padding: 0;
	}
	.drawer-head .drawer-handle {
		display: none;
	}
	.drawer-head__copy {
		min-width: 0;
	}
	.drawer-kicker {
		margin: 0 4px 4px 0;
		display: inline-block;
	}
	.drawer-chain {
		margin: 4px 0 0;
		font-size: 12px;
		color: var(--lg-text-muted);
	}
	.close-btn {
		width: 44px;
		height: 44px;
		min-width: 44px;
		min-height: 44px;
		flex: none;
		border: 0;
		border-radius: var(--lg-radius-pill);
		display: inline-flex;
		align-items: center;
		justify-content: center;
		background: var(--lg-icon-bg);
		color: var(--lg-icon-fg);
		box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.3);
		cursor: pointer;
	}
	.close-btn:hover {
		background: rgba(255, 255, 255, 0.24);
	}
	.drawer-scroll {
		display: flex;
		flex-direction: column;
		gap: 12px;
		overflow-y: auto;
		flex: 1 1 auto;
		min-height: 0;
		padding-right: 2px;
	}
	.drawer-scroll > * {
		flex: 0 0 auto;
	}
	.nv-drawer__title {
		margin: 2px 0 0;
		font-family: var(--lg-font-display);
		font-size: 24px;
		font-weight: 400;
		letter-spacing: -0.02em;
		line-height: 1.12;
		color: var(--lg-text-1);
		outline: none;
	}
	.drawer-section-kicker {
		margin: 0;
	}
	.drawer-note,
	.drawer-state,
	.drawer-empty,
	.drawer-warning,
	.drawer-snapshot,
	.source-line,
	.panel-note,
	.env-property-summary {
		margin: 0;
		font-size: 12.5px;
		line-height: 1.45;
		color: var(--lg-text-muted);
	}
	.drawer-warning {
		color: var(--lg-conflict-text-2);
		background: var(--lg-conflict-card-bg);
		padding: 10px 12px;
		border-radius: var(--lg-radius-sm);
	}
	.drawer-error {
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		gap: 8px;
		padding: 12px;
		border-radius: var(--lg-radius-md);
		background: var(--lg-conflict-card-bg);
		color: var(--lg-conflict-text-2);
	}
	.drawer-error p {
		margin: 0;
	}
	.back-btn {
		align-self: flex-start;
		min-height: 44px;
		padding: 0 12px;
		border: 0;
		border-radius: var(--lg-radius-pill);
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-1);
		font: inherit;
		font-size: 12.5px;
		font-weight: 600;
		display: inline-flex;
		align-items: center;
		gap: 6px;
		cursor: pointer;
	}
	.main-card,
	.row-list,
	.peer-section,
	.evidence-section,
	.nv-separated-panel,
	.env-property-section {
		display: flex;
		flex-direction: column;
		gap: 10px;
	}
	.nv-separated-panel {
		padding: 12px;
		border-radius: var(--lg-radius-md);
		background: var(--lg-glass-inset-bg);
	}
	.ev-card {
		position: relative;
		display: flex;
		flex-direction: column;
		gap: 10px;
		padding: 14px 16px;
		border-radius: var(--lg-radius-md);
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-1);
	}
	.ev-card--compatible {
		background: var(--lg-glass-inset-bg);
	}
	.ev-card--conflict,
	.ev-card.lg-conflict-card {
		background: var(--lg-conflict-card-bg);
		color: var(--lg-conflict-text-1);
		box-shadow: inset 0 1px 0 rgba(255, 228, 192, 0.34);
	}
	.ev-card__head {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 6px;
	}
	.source-chip {
		display: inline-flex;
		align-items: center;
		padding: 3px 8px;
		border-radius: var(--lg-radius-pill);
		font-family: var(--lg-font-mono);
		font-size: 10px;
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-2);
	}
	.ev-card--conflict .source-chip {
		background: rgba(66, 34, 13, 0.5);
		color: var(--lg-conflict-text-2);
	}
	.ev-value {
		font-family: var(--lg-font-display);
		font-size: 18px;
		font-weight: 600;
		line-height: 1.2;
		color: var(--lg-text-1);
	}
	.ev-card--conflict .ev-value {
		color: var(--lg-conflict-text-1);
	}
	.relation-badge {
		display: inline-flex;
		align-items: center;
		gap: 4px;
		padding: 3px 8px;
		border-radius: var(--lg-radius-pill);
		font-size: 10.5px;
		font-weight: 600;
	}
	.relation-badge--conflict {
		background: var(--lg-badge-con-bg);
		color: var(--lg-badge-con-fg);
	}
	.relation-badge--compatible {
		background: var(--lg-badge-obs-bg);
		color: var(--lg-badge-obs-fg);
	}
	.ev-title {
		margin: 0;
		font-size: 13px;
		line-height: 1.4;
		color: var(--lg-text-2);
	}
	.ev-card--conflict .ev-title {
		color: var(--lg-conflict-text-2);
	}
	.nv-meta-grid {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 8px 12px;
		margin: 0;
		padding-top: 8px;
		border-top: 1px solid var(--lg-divider);
	}
	.ev-card--conflict .nv-meta-grid {
		border-top-color: rgba(255, 220, 178, 0.2);
	}
	.nv-meta-grid dt {
		font-family: var(--lg-font-mono);
		font-size: 10px;
		letter-spacing: 0.06em;
		text-transform: none;
		color: var(--lg-text-muted);
	}
	.nv-meta-grid dd {
		margin: 2px 0 0;
		font-size: 12px;
		color: var(--lg-text-2);
		overflow-wrap: anywhere;
	}
	.ev-card--conflict .nv-meta-grid dt,
	.ev-card--conflict .nv-meta-grid dd {
		color: var(--lg-conflict-text-2);
	}
	.ev-quote,
	.nv-quote {
		margin: 0;
		padding: 10px 12px;
		border-radius: var(--lg-radius-sm);
		border-left: 2px solid var(--lg-chart-line);
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-2);
		font-family: var(--lg-font-body);
		font-size: 13px;
		line-height: 1.48;
	}
	.ev-card--conflict .ev-quote,
	.ev-card--conflict .nv-quote {
		background: rgba(66, 34, 13, 0.5);
		border-left-color: var(--lg-conflict-card-rim);
		color: var(--lg-conflict-text-2);
	}
	.ev-quote mark,
	.nv-quote mark {
		background: transparent;
		color: var(--lg-text-1);
		border-bottom: 2px solid var(--lg-chart-line);
	}
	.quote-field-label {
		margin: 0;
		font-size: 10px;
		letter-spacing: 0.08em;
		text-transform: none;
		color: var(--lg-text-muted);
	}
	.ev-doi a,
	.nv-link {
		color: var(--lg-text-1);
		text-decoration: underline;
		text-underline-offset: 3px;
	}
	.ev-missing {
		margin: 0;
		font-size: 12px;
		color: var(--lg-text-muted);
	}
	.ev-links {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 8px;
		margin-top: 4px;
	}
	.ev-action {
		min-height: 44px;
		min-width: 44px;
		padding: 0 12px;
		border: 0;
		border-radius: var(--lg-radius-pill);
		display: inline-flex;
		align-items: center;
		justify-content: center;
		gap: 6px;
		font-family: var(--lg-font-body);
		font-size: 12.5px;
		font-weight: 600;
		line-height: 1.1;
		text-decoration: none;
		cursor: pointer;
		white-space: nowrap;
	}
	.ev-action--primary {
		background: var(--lg-cta-primary-bg);
		color: var(--lg-cta-primary-fg);
		box-shadow: var(--lg-cta-primary-shadow);
	}
	.ev-action--secondary {
		background: var(--lg-glass-sec-fill);
		color: var(--lg-text-1);
		/* Parent .lg-drawer.lg-surface already runs the backdrop blur (issue #145: no nested blur). */
		box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.5), 0 10px 24px rgba(2, 24, 38, 0.2);
	}
	.ev-card--conflict .ev-action--secondary {
		color: var(--lg-conflict-text-1);
	}
	.ev-action--button {
		background: var(--lg-glass-inset-bg);
		color: var(--lg-text-1);
	}
	.ev-action:hover {
		transform: translate3d(0, -1px, 0);
	}
	.nv-contradiction,
	.conflict-group {
		margin: 0;
		padding: 14px 16px;
		border-radius: var(--lg-radius-md);
		background: var(--lg-conflict-card-bg);
		color: var(--lg-conflict-text-1);
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.nv-contradiction__head {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		align-items: center;
		gap: 6px 12px;
		font-family: var(--lg-font-mono);
		font-size: 11px;
		color: var(--lg-conflict-text-2);
	}
	.contradiction-title {
		display: inline-flex;
		align-items: center;
		gap: 5px;
		font-weight: 600;
		color: var(--lg-conflict-text-1);
	}
	.contradiction-summary {
		font-family: var(--lg-font-mono);
		font-size: 11px;
		color: var(--lg-conflict-text-2);
	}
	.nv-contradiction p,
	.nv-contradiction__more {
		margin: 0;
		font-size: 12.5px;
		line-height: 1.45;
		color: var(--lg-conflict-text-2);
	}
	.glyph-icon {
		display: inline-flex;
		align-items: center;
	}
	.peer-grid {
		display: grid;
		grid-template-columns: 1fr;
		gap: 10px;
	}
	.env-property-title {
		margin: 0;
	}
	.depth-link {
		padding: 12px;
		border-radius: var(--lg-radius-md);
		background: var(--lg-glass-inset-bg);
	}
	.depth-link__value {
		margin: 4px 0;
		font-size: 12px;
		color: var(--lg-text-2);
	}
	@media (max-width: 640px) {
		.evidence-drawer {
			top: var(--lg-nav-clearance);
			left: 10px;
			right: 10px;
			bottom: 10px;
			width: auto;
			padding: 16px;
		}
		.ev-links {
			grid-template-columns: 1fr;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.evidence-drawer {
			animation: none !important;
		}
		.ev-action:hover {
			transform: none;
		}
	}
	@media (prefers-reduced-transparency: reduce) {
		.evidence-drawer,
		.ev-action--secondary {
			background: var(--lg-glass-solid-fallback);
			backdrop-filter: none;
			-webkit-backdrop-filter: none;
		}
	}
	@media (forced-colors: active) {
		.evidence-drawer,
		.ev-card,
		.nv-contradiction {
			background: Canvas;
			color: CanvasText;
			border: 2px solid ButtonText;
		}
	}
</style>
