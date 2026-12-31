<script lang="ts">
	import { dictionaryFor, locale } from '$lib/i18n';
	const messages = $derived(dictionaryFor($locale));
	import AtlasOverview from '$lib/AtlasOverview.svelte';
</script>

<svelte:head>
	<title>{messages['doc.atlas.title']}</title>
</svelte:head>

<AtlasOverview />
