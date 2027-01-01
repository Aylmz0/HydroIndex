<script lang="ts">
	import { onMount } from 'svelte';
	import '$lib/tokens-nocturne-vitrine.css';
	import '$lib/tokens-liquid-glass-v4.css';
	import '$lib/flagship.css';
	import '$lib/design-system-v3.css';
	import '$lib/liquid-glass.css';
	import '$lib/twin-affordance.css';
	import '../app.css';
	import GlobalNav from '$lib/GlobalNav.svelte';
	import { initDesignSystem } from '$lib/designSystemStore';
	import { dictionaryFor, locale } from '$lib/i18n';
	const messages = $derived(dictionaryFor($locale));
	let { children } = $props();
	let backdropEl = $state<HTMLDivElement | null>(null);

	onMount(() => {
		void initDesignSystem();
		const syncVisibility = (): void => {
			backdropEl?.classList.toggle('is-paused', document.visibilityState !== 'visible');
		};
		syncVisibility();
		document.addEventListener('visibilitychange', syncVisibility);
		return () => document.removeEventListener('visibilitychange', syncVisibility);
	});
</script>

<div class="lg-backdrop" bind:this={backdropEl} aria-hidden="true">
	<div class="lg-caustic-top"></div>
	<div class="lg-plume lg-plume--1"></div>
	<div class="lg-plume lg-plume--2"></div>
	<div class="lg-plume lg-plume--3"></div>
	<div class="lg-plume lg-plume--4"></div>
	<div
		class="lg-bokeh"
		style="left:calc(11% - 8px);top:calc(28% - 8px);width:46px;height:46px;animation-delay:-2s;"
	></div>
	<div
		class="lg-bokeh"
		style="left:calc(29% - 5px);top:calc(62% - 5px);width:28px;height:28px;animation-delay:-7s;"
	></div>
	<div
		class="lg-bokeh"
		style="left:calc(76% - 6px);top:calc(22% - 6px);width:36px;height:36px;animation-delay:-4s;"
	></div>
	<div
		class="lg-bokeh"
		style="left:calc(88% - 5px);top:calc(58% - 5px);width:30px;height:30px;animation-delay:-10s;"
	></div>
	<div
		class="lg-bokeh"
		style="left:calc(60% - 4px);top:calc(42% - 4px);width:21px;height:21px;animation-delay:-5s;"
	></div>
</div>
<a class="skip-link" href="#icerik">{messages['layout.skip']}</a>
<GlobalNav />
<div id="icerik" class="app-shell" tabindex="-1">
	{@render children()}
</div>
