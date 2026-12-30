/**
 * Pure semantic Lucide slug map mirroring `design-system-v3.json` `icons.map`
 * (62 semantic mappings, 60 unique slugs). Kept free of Svelte imports so Node
 * unit tests can verify the map against the delivered JSON at the boundary.
 */

export const DESIGN_ICON_SLUGS = {
	navigation: {
		home: 'compass',
		atlas_map: 'map',
		catalog: 'layers',
		guide: 'book-open',
		search: 'search',
		close: 'x',
		expand: 'maximize-2',
		drawer_toggle: 'panel-right',
		chevron_down: 'chevron-down',
		chevron_up: 'chevron-up',
		chevron_right: 'chevron-right',
		external_source: 'external-link',
		theme_dark: 'moon',
		theme_light: 'sun'
	},
	archetypes: {
		lake: 'droplets',
		reservoir: 'dam',
		wetland: 'sprout',
		river: 'waves',
		sea: 'anchor'
	},
	seasons: {
		ilkbahar: 'flower-2',
		yaz: 'sun',
		sonbahar: 'leaf',
		kis: 'snowflake'
	},
	climate_weather: {
		clear: 'sun',
		partly_cloudy: 'cloud-sun',
		overcast: 'cloud',
		breeze: 'wind',
		mist_fog: 'cloud-fog',
		rain: 'cloud-rain',
		temperature: 'thermometer',
		snow_ridge: 'mountain-snow'
	},
	wildlife_habitat: {
		flora_forest: 'trees',
		flora_pine: 'tree-pine',
		geology_peak: 'mountain',
		underwater_fish: 'fish',
		bird: 'bird',
		migratory_feather: 'feather',
		turtle_amphibian: 'turtle',
		benthic_shell: 'shell'
	},
	evidence_drawer: {
		observed: 'shield-check',
		verified_badge: 'badge-check',
		contradiction: 'triangle-alert',
		alert_circle: 'circle-alert',
		simulated_context: 'info',
		citation_check: 'circle-check',
		depth_ruler: 'ruler',
		date_window: 'calendar',
		sparkles_highlight: 'sparkles'
	},
	compare_and_controls: {
		compare: 'git-compare-arrows',
		split_view: 'columns-2',
		swap: 'arrow-left-right',
		scale_balance: 'scale',
		filters: 'sliders-horizontal',
		funnel: 'funnel',
		list_filter: 'list-filter',
		visibility_on: 'eye',
		visibility_off: 'eye-off',
		reset_view: 'rotate-ccw',
		map_pin: 'map-pin',
		compass_heading: 'navigation',
		zoom_in: 'zoom-in',
		zoom_out: 'zoom-out'
	}
} as const;
