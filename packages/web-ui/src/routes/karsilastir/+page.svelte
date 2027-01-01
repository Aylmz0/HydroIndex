<script lang="ts">
	import { dictionaryFor, locale } from '$lib/i18n';
	const messages = $derived(dictionaryFor($locale));
	import AtlasCompare from '$lib/AtlasCompare.svelte';
</script>

<svelte:head>
	<title>{messages['doc.compare.title']}</title>
</svelte:head>

<AtlasCompare />
