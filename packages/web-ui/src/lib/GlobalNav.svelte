<script lang="ts">
	import { onMount } from 'svelte';
	import { afterNavigate } from '$app/navigation';
	import WaterBodyPicker from '$lib/WaterBodyPicker.svelte';
	import { designSystemState, setDesignTheme } from '$lib/designSystemStore';
	import { DESIGN_ICONS } from '$lib/icons';

	/**
	 * Floating Liquid Glass full-suite pill navbar (route blueprints):
	 * 1120x52 desktop glass pill, subtle translucent active pill, clean
	 * text links (Keşfet, İkizler, Harita, Karşılaştır, Atlas), circular
	 * quick-picker and 1-click Sunlit Aqua / Deep Sapphire theme toggle.
	 * At 390px the picker moves to a full-width second row so all five
	 * links stay visible and reachable with >=44px targets.
	 */
	const LINKS = [
		{ href: '/', label: 'Keşfet' },
		{ href: '/ikiz', label: 'İkizler' },
		{ href: '/harita', label: 'Harita' },
		{ href: '/karsilastir', label: 'Karşılaştır' },
		{ href: '/atlas', label: 'Atlas' }
	] as const;
	const BrandIcon = DESIGN_ICONS.archetypes.lake;

	let pathname = $state('/');
	const theme = $derived($designSystemState.theme);
	const isDark = $derived(theme === 'deep-sapphire');
	const ThemeIcon = $derived(
		isDark ? DESIGN_ICONS.navigation.theme_light : DESIGN_ICONS.navigation.theme_dark
	);

	function isActive(href: string): boolean {
		if (href === '/') return pathname === '/';
		return pathname === href || pathname.startsWith(`${href}/`);
	}

	function toggleTheme(): void {
		setDesignTheme(isDark ? 'sunlit-aqua' : 'deep-sapphire');
	}

	onMount(() => {
		pathname = window.location.pathname;
	});

	afterNavigate((navigation) => {
		pathname = navigation.to?.url.pathname ?? window.location.pathname;
	});

	$effect(() => {
		if (typeof document === 'undefined') return;
		document.documentElement.dataset.route = pathname.startsWith('/harita') ? 'harita' : '';
	});
</script>

<header class="lg-nav-wrap global-nav" data-testid="global-nav" data-theme={theme}>
	<div class="lg-nav lg-surface">
		<a class="lg-nav-brand nav-brand" href="/" aria-label="HydroIndex ana sayfa">
			<BrandIcon size={17} strokeWidth={1.75} aria-hidden="true" />
			<span class="brand-word">HydroIndex</span>
		</a>
		<nav class="lg-nav-links nav-links" aria-label="Ana gezinme">
			{#each LINKS as link (link.href)}
				<a
					href={link.href}
					class="lg-nav-link"
					class:is-active={isActive(link.href)}
					class:active={isActive(link.href)}
					aria-current={isActive(link.href) ? 'page' : undefined}
					data-testid="nav-link-{link.href === '/' ? 'kesfet' : link.href.slice(1)}"
				>
					<span class="nav-link-label">{link.label}</span>
				</a>
			{/each}
		</nav>
		<div class="lg-nav-tools nav-tools">
			<WaterBodyPicker />
			<button
				type="button"
				class="lg-icon-pill theme-toggle"
				data-testid="theme-toggle"
				aria-label={isDark ? 'Açık temaya geç (Sunlit Aqua)' : 'Koyu temaya geç (Deep Sapphire)'}
				aria-pressed={isDark}
				title={isDark ? 'Açık tema' : 'Koyu tema'}
				onclick={toggleTheme}
			>
				<ThemeIcon size={16} strokeWidth={1.75} aria-hidden="true" />
			</button>
		</div>
	</div>
</header>

<style>
	.global-nav {
		color: var(--lg-text-1);
		font-family: var(--lg-font-body);
		font-size: 13.5px;
	}
	.nav-brand {
		color: var(--lg-text-1);
		text-decoration: none;
		gap: 8px;
		padding-inline: 2px;
	}
	.brand-word {
		display: inline-block;
	}
	.nav-links a {
		text-decoration: none;
	}
	.theme-toggle {
		border: 0;
		cursor: pointer;
	}
	@media (max-width: 720px) {
		.lg-nav {
			gap: 4px;
		}
		.lg-nav-links {
			justify-content: center;
		}
		.lg-nav-link {
			min-width: 44px;
			padding: 0 8px;
			font-size: 12px;
		}
	}
	@media (max-width: 480px) {
		.global-nav {
			top: 12px;
		}
		.lg-nav {
			display: grid;
			grid-template-columns: 44px minmax(0, 1fr) 44px;
			grid-template-areas:
				'brand links tools'
				'picker picker picker';
			align-items: center;
			gap: 4px;
			width: calc(100% - 8px);
			height: auto;
			min-height: 96px;
			padding: 4px;
			border-radius: 26px;
		}
		.lg-nav-brand {
			grid-area: brand;
			justify-content: center;
			min-width: 44px;
			min-height: 44px;
			padding: 0;
		}
		.lg-nav-brand span.brand-word {
			display: none;
		}
		.lg-nav-links {
			grid-area: links;
			display: flex;
			align-items: center;
			justify-content: space-between;
			gap: 1px;
			overflow: visible;
			padding-right: 0;
			-webkit-mask-image: none;
			mask-image: none;
		}
		.lg-nav-link {
			flex: 0 1 auto;
			min-width: 44px;
			min-height: 44px;
			padding: 0 4px;
			font-size: 11px;
			line-height: 1.05;
			white-space: nowrap;
		}
		.lg-nav-tools {
			display: contents;
		}
		.lg-nav-tools :global(.picker) {
			grid-area: picker;
		}
		.theme-toggle {
			grid-area: tools;
			justify-self: end;
		}
	}
	@media (forced-colors: active) {
		.lg-nav {
			background: Canvas;
			color: CanvasText;
			border: 2px solid ButtonText;
		}
		.lg-nav-link.is-active {
			outline: 2px solid Highlight;
		}
	}
</style>
