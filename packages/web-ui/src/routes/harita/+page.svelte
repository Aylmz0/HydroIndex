<script lang="ts">
	import { dictionaryFor, locale } from '$lib/i18n';
	const messages = $derived(dictionaryFor($locale));
	import Atlas from '$lib/Atlas.svelte';
</script>

<svelte:head>
	<title>{messages['doc.map.title']}</title>
</svelte:head>

<Atlas />
