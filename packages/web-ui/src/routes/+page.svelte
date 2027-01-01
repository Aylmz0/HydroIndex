<script lang="ts">
	import HomeDiscover from '$lib/HomeDiscover.svelte';
	import { dictionaryFor, locale } from '$lib/i18n';
	const messages = $derived(dictionaryFor($locale));
</script>

<svelte:head>
	<title>{messages['doc.home.title']}</title>
	<meta
		name="description"
		content={messages['doc.home.description']}
	/>
</svelte:head>

<HomeDiscover />
