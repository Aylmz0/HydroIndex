<script lang="ts">
	import { technicalDetailsInitialState } from '$lib/copy';
	import { dictionaryFor, locale } from '$lib/i18n';
	import { ChevronDown } from '@lucide/svelte';
	import type { Snippet } from 'svelte';

	/**
	 * Collapsible-by-default "Teknik & Kanıt Detayları" disclosure for the full
	 * evidence chain, confidence, contradiction details and dataset licenses.
	 * Native <details>/<summary> gives keyboard and screen-reader semantics;
	 * aria-expanded mirrors the open state. Content is rendered only while open,
	 * so the collapsed DOM contains no raw technical tokens.
	 */
	const messages = $derived(dictionaryFor($locale));
	let {
		children,
		summary,
		testid = 'technical-details'
	}: {
		children: Snippet;
		summary?: string;
		testid?: string;
	} = $props();

	let open = $state(technicalDetailsInitialState().open);
</script>

<details class="tech-details" data-testid={testid} bind:open>
	<summary class="tech-summary" aria-expanded={open}>
		<span>{summary ?? messages['technical.title']}</span>
		<span class="tech-chevron" class:open aria-hidden="true">
			<ChevronDown size={16} strokeWidth={1.75} />
		</span>
	</summary>
	{#if open}
		<div class="tech-body" data-testid="{testid}-body">
			{@render children()}
		</div>
	{/if}
</details>

<style>
	.tech-details {
		margin: 12px 0;
		border: 1px solid var(--fx-border-soft, rgba(191, 224, 220, 0.22));
		border-radius: var(--nv-radius-md, 10px);
		background-color: var(--nv-surface, #0b2026);
		background-image: var(--fx-gradient-panel, linear-gradient(180deg, #0f2a30, #08191f));
		color: var(--nv-text, #e8f1ef);
		box-shadow: var(--fx-shadow-card, 0 10px 28px rgba(0, 0, 0, 0.28));
		transition: border-color var(--nv-return-ms, 300ms) ease;
	}
	.tech-details[open] {
		border-color: rgba(244, 216, 162, 0.42);
	}
	.tech-summary {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		min-height: 44px;
		padding: 10px 14px;
		cursor: pointer;
		font-family: var(--nv-font-mono, ui-monospace, monospace);
		font-size: 13px;
		letter-spacing: 0.02em;
		color: var(--nv-text, #e8f1ef);
		list-style: none;
	}
	.tech-summary::-webkit-details-marker {
		display: none;
	}
	.tech-summary:hover {
		color: var(--nv-bio, #bfe0dc);
	}
	.tech-summary:focus-visible {
		outline: 2px solid var(--nv-focus, #58bec0);
		outline-offset: 2px;
		box-shadow: 0 0 0 4px var(--nv-focus-contrast, rgba(88, 190, 192, 0.25));
	}
	.tech-chevron {
		flex: none;
		display: inline-flex;
		align-items: center;
		color: var(--nv-gold, #d8b36a);
		transition: transform var(--nv-return-ms, 300ms) var(--fx-ease, ease);
	}
	.tech-chevron.open {
		transform: rotate(180deg);
	}
	@media (prefers-reduced-motion: reduce) {
		.tech-details,
		.tech-chevron {
			transition: none;
		}
	}
	.tech-body {
		max-height: min(68vh, 560px);
		overflow-y: auto;
		-webkit-overflow-scrolling: touch;
		padding: 4px 14px 14px;
		border-top: 1px solid var(--nv-border, rgba(191, 224, 220, 0.22));
		font-size: 13px;
		line-height: 1.5;
	}
	@media (max-width: 640px) {
		.tech-body {
			max-height: 60vh;
		}
	}

	/* ---- Liquid Glass v4 technical disclosure overrides ---- */
	.tech-details {
		background: var(--lg-glass-fill);
		border: 1px solid var(--lg-divider);
		border-radius: 18px;
		box-shadow: var(--lg-shadow);
	}
	.tech-summary {
		min-height: 44px;
		font-family: var(--lg-font-body);
		color: var(--lg-text-1);
	}
</style>
