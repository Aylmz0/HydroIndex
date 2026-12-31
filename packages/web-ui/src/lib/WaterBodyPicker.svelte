<script lang="ts">
	import { onMount } from 'svelte';
	import { MapPin, Search } from '@lucide/svelte';
	import { fetchWaterBodies, type WaterBody } from '$lib/data';
	import { basinName, typeLabel, waterBodyName } from '$lib/data';
	import { dictionaryFor, locale } from '$lib/i18n';
	import { loadTwinIdSet, waterBodyDefaultHref } from '$lib/twinRoutes';

	/**
	 * Bounded quick water-body picker for the shared nav (Gate 1 §3.1; issue
	 * #113). Debounced query → `/api/v1/water-bodies?q=&limit=8`,
	 * combobox/listbox keyboard pattern (↑/↓/Enter/Escape), 44px targets,
	 * honest empty/error states. Selection routes through the shared
	 * twin-default helper to `/ikiz/{id}` or `/sular/{id}` fallback.
	 */
	let query = $state('');
	let open = $state(false);
	let activeIndex = $state(-1);
	let items = $state<WaterBody[]>([]);
	let status = $state<'idle' | 'loading' | 'ok' | 'empty' | 'error'>('idle');
	let rootEl = $state<HTMLDivElement | null>(null);
	let inputEl = $state<HTMLInputElement | null>(null);
	let timer: ReturnType<typeof setTimeout> | undefined;
	let seq = 0;

	const messages = $derived(dictionaryFor($locale));
	const listboxId = 'wb-picker-listbox';
	const activeId = $derived(
		activeIndex >= 0 && activeIndex < items.length ? `wb-option-${items[activeIndex].id}` : undefined
	);

	async function runSearch(q: string): Promise<void> {
		const current = ++seq;
		status = 'loading';
		try {
			const data = await fetchWaterBodies(q, 8);
			if (current !== seq) return;
			items = data.items ?? [];
			status = items.length ? 'ok' : 'empty';
			activeIndex = -1;
		} catch {
			if (current !== seq) return;
			items = [];
			status = 'error';
			activeIndex = -1;
		}
	}

	function scheduleSearch(): void {
		clearTimeout(timer);
		open = true;
		status = 'loading';
		const q = query;
		timer = setTimeout(() => void runSearch(q), 220);
	}

	async function select(body: WaterBody): Promise<void> {
		open = false;
		activeIndex = -1;
		const twinIds = await loadTwinIdSet();
		window.location.href = waterBodyDefaultHref(body.id, twinIds);
	}

	function onKeydown(event: KeyboardEvent): void {
		if (event.key === 'ArrowDown') {
			event.preventDefault();
			if (!open) {
				open = true;
				if (status === 'idle') void runSearch(query);
				return;
			}
			if (!items.length) return;
			activeIndex = activeIndex < 0 ? 0 : (activeIndex + 1) % items.length;
		} else if (event.key === 'ArrowUp') {
			event.preventDefault();
			if (!open) {
				open = true;
				if (status === 'idle') void runSearch(query);
				return;
			}
			if (!items.length) return;
			activeIndex = activeIndex <= 0 ? items.length - 1 : activeIndex - 1;
		} else if (event.key === 'Enter') {
			if (open && activeIndex >= 0 && items[activeIndex]) {
				event.preventDefault();
				void select(items[activeIndex]);
			}
		} else if (event.key === 'Escape') {
			if (open) {
				event.preventDefault();
				event.stopPropagation();
				open = false;
				activeIndex = -1;
			}
		}
	}

	function onFocus(): void {
		if (status === 'idle') {
			open = true;
			void runSearch(query);
		} else {
			open = true;
		}
	}

	function onDocumentPointer(event: PointerEvent): void {
		if (!rootEl) return;
		const target = event.target as Node | null;
		if (target && !rootEl.contains(target)) {
			open = false;
			activeIndex = -1;
		}
	}

	onMount(() => {
		void loadTwinIdSet();
		document.addEventListener('pointerdown', onDocumentPointer);
		return () => {
			clearTimeout(timer);
			document.removeEventListener('pointerdown', onDocumentPointer);
		};
	});
</script>

<div class="picker" bind:this={rootEl}>
	<form
		class="picker-form"
		role="search"
		aria-label={messages['picker.searchAria']}
		onsubmit={(event) => {
			event.preventDefault();
			const chosen = activeIndex >= 0 ? items[activeIndex] : items[0];
			if (chosen) void select(chosen);
			else if (status === 'idle') void runSearch(query);
		}}
	>
		<label class="sr-only" for="wb-picker-input">{messages['picker.label']}</label>
		<input
			id="wb-picker-input"
			bind:this={inputEl}
			bind:value={query}
			type="search"
			role="combobox"
			autocomplete="off"
			spellcheck="false"
			placeholder={messages['picker.placeholder']}
			aria-label={messages['picker.label']}
			aria-expanded={open}
			aria-controls={listboxId}
			aria-autocomplete="list"
			aria-activedescendant={open ? activeId : undefined}
			onfocus={onFocus}
			oninput={scheduleSearch}
			onkeydown={onKeydown}
		/>
		<span class="picker-icon" aria-hidden="true">
			<Search size={16} strokeWidth={1.75} />
		</span>
	</form>

	{#if open}
		<div class="picker-pop" data-testid="wb-picker-pop">
			{#if status === 'loading'}
				<p class="picker-status" role="status">{messages['picker.loading']}</p>
			{:else if status === 'error'}
				<p class="picker-status picker-error" role="alert">
					{messages['picker.error']}
					<button
						type="button"
						class="picker-retry"
						data-testid="wb-picker-retry"
						onclick={() => void runSearch(query)}
					>{messages['home.retry']}</button>
				</p>
			{:else if status === 'empty'}
				<p class="picker-status" role="status">{messages['picker.empty']}</p>
			{/if}
			<ul id={listboxId} class="picker-list" role="listbox" aria-label={messages['picker.resultsAria']} tabindex="0">
				{#each items as body, i (body.id)}
					<li role="presentation" class:active={i === activeIndex}>
						<button
							type="button"
							id="wb-option-{body.id}"
							role="option"
							aria-selected={i === activeIndex}
							class="picker-option"
							tabindex="-1"
							data-testid="wb-picker-option-{body.id}"
							onclick={() => void select(body)}
						>
							<span class="option-name">
								<MapPin size={14} strokeWidth={1.75} aria-hidden="true" />
								{waterBodyName(body, $locale)}
							</span>
							<span class="option-meta">{typeLabel(body.type, $locale)}{body.basin ? ` · ${basinName(body.basin, $locale)}` : ''}</span>
						</button>
					</li>
				{/each}
			</ul>
		</div>
	{/if}
</div>

<style>
	.picker {
		position: relative;
		margin-left: 0;
		min-width: 0;
		flex: 0 0 auto;
	}
	.picker-form {
		position: relative;
		display: flex;
		align-items: center;
	}
	.picker input {
		width: 44px;
		height: 44px;
		min-height: 44px;
		padding: 0 0 0 0;
		font-family: var(--lg-font-body);
		font-size: 13.5px;
		color: transparent;
		background: var(--lg-icon-bg);
		border: 0;
		border-radius: 9999px;
		box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.26);
		outline: none;
		cursor: pointer;
		transition: width 180ms var(--lg-ease), padding 180ms var(--lg-ease), background-color 180ms var(--lg-ease);
	}
	.picker input:hover {
		background: rgba(255, 255, 255, 0.2);
	}
	.picker input::placeholder {
		color: transparent;
		opacity: 1;
	}
	.picker input:focus,
	.picker:focus-within input {
		width: 240px;
		padding: 0 14px 0 36px;
		color: var(--lg-text-1);
		background: var(--lg-glass-solid-fallback);
		cursor: text;
		outline: var(--lg-focus-width) solid var(--lg-focus-ring);
		outline-offset: var(--lg-focus-offset);
	}
	.picker input:focus::placeholder,
	.picker:focus-within input::placeholder {
		color: var(--lg-text-muted);
	}
	.picker-icon {
		position: absolute;
		left: 14px;
		display: inline-flex;
		align-items: center;
		color: var(--lg-icon-fg);
		pointer-events: none;
	}
	.picker-list:focus-visible {
		outline: 2px solid var(--lg-focus-ring);
		outline-offset: -2px;
	}
	.picker-pop {
		position: absolute;
		top: calc(100% + 14px);
		right: 0;
		z-index: 90;
		width: min(400px, calc(100vw - 32px));
		max-height: min(58vh, 440px);
		overflow-y: auto;
		overscroll-behavior: contain;
		background: var(--lg-glass-drawer-fill);
		backdrop-filter: blur(var(--lg-blur)) saturate(var(--lg-saturate)) brightness(var(--lg-brightness));
		-webkit-backdrop-filter: blur(var(--lg-blur)) saturate(var(--lg-saturate)) brightness(var(--lg-brightness));
		color: var(--lg-text-1);
		border: 1px solid var(--lg-divider);
		border-radius: 22px;
		box-shadow: var(--lg-shadow);
		animation: picker-pop-in var(--lg-dur-med) var(--lg-ease) both;
	}
	@keyframes picker-pop-in {
		from { opacity: 0; transform: translateY(-4px); }
		to { opacity: 1; transform: translateY(0); }
	}
	.picker-status {
		margin: 0;
		padding: 12px 16px;
		font-family: var(--lg-font-body);
		font-size: 12.5px;
		color: var(--lg-text-2);
		border-bottom: 1px solid var(--lg-divider);
	}
	.picker-error {
		color: var(--lg-badge-con-fg);
		background: rgba(53, 33, 19, 0.36);
	}
	.picker-retry {
		display: inline-flex;
		align-items: center;
		min-height: 44px;
		margin-left: 8px;
		padding: 6px 12px;
		font-family: var(--lg-font-body);
		font-size: 12px;
		color: var(--lg-badge-con-fg);
		background: transparent;
		border: 1px solid rgba(253, 227, 200, 0.4);
		border-radius: 9999px;
		cursor: pointer;
	}
	.picker-retry:hover {
		background: rgba(253, 227, 200, 0.16);
	}
	.picker-retry:focus-visible {
		outline: var(--lg-focus-width) solid var(--lg-focus-ring);
		outline-offset: var(--lg-focus-offset);
	}
	.picker-list {
		list-style: none;
		margin: 0;
		padding: 6px;
		display: flex;
		flex-direction: column;
		gap: 2px;
	}
	.picker-option {
		width: 100%;
		min-height: 44px;
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		justify-content: center;
		gap: 1px;
		padding: 8px 12px;
		border: 1px solid transparent;
		border-radius: 14px;
		background: transparent;
		color: var(--lg-text-1);
		font: inherit;
		text-align: left;
		cursor: pointer;
	}
	.picker-option:hover,
	.picker-list li.active .picker-option {
		background: rgba(255, 255, 255, 0.12);
		border-color: var(--lg-divider);
	}
	.picker-option[aria-selected='true'] {
		outline: 1px solid var(--lg-divider);
	}
	.picker-option:focus-visible {
		outline: 2px solid var(--lg-focus-ring);
		outline-offset: -2px;
	}
	.option-name {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		font-size: 13.5px;
		font-weight: 600;
		color: var(--lg-text-1);
	}
	.option-name :global(svg) {
		flex: none;
		color: var(--lg-text-2);
	}
	.option-meta {
		font-family: var(--lg-font-body);
		font-size: 11.5px;
		color: var(--lg-text-muted);
	}
	.sr-only {
		position: absolute;
		width: 1px;
		height: 1px;
		overflow: hidden;
		clip: rect(0 0 0 0);
		white-space: nowrap;
	}
	@media (max-width: 720px) {
		.picker input:focus,
		.picker:focus-within input {
			width: min(240px, 42vw);
		}
		.picker-pop {
			position: fixed;
			top: calc(var(--nav-total, 76px) + 8px);
			left: 12px;
			right: 12px;
			width: auto;
		}
	}
	@media (max-width: 480px) {
		.picker {
			width: 100%;
			margin-left: 0;
		}
		.picker-form {
			width: 100%;
		}
		.picker input,
		.picker input:focus,
		.picker:focus-within input {
			width: 100%;
			height: 44px;
			min-height: 44px;
			padding: 0 14px 0 36px;
			color: var(--lg-text-1);
			background: var(--lg-glass-inset-bg);
			cursor: text;
		}
		.picker input::placeholder {
			color: var(--lg-text-muted);
		}
		.picker-icon {
			top: 50%;
			transform: translateY(-50%);
		}
		.picker-pop {
			position: fixed;
			top: calc(var(--nav-total, 124px) + 8px);
			left: 8px;
			right: 8px;
			width: auto;
		}
	}
	@media (prefers-reduced-motion: reduce) {
		.picker-pop { animation: none; }
		.picker input { transition: none; }
	}
	@media (prefers-reduced-transparency: reduce) {
		.picker-pop { background: var(--lg-glass-solid-fallback); backdrop-filter: none; -webkit-backdrop-filter: none; }
	}
</style>
