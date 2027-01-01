/**
 * Shared contract for the /ikiz/[id] Atlas v4 interactive affordances.
 *
 * Encodes the zone interaction spec into typed constants so the Svelte
 * stage, tooltip, hotspot pins and tests share one source of truth.
 * Pure and DOM-free.
 */

import {
	buildBathymetryRequest,
	buildGeologyRequest,
	buildTerrainRequest,
	buildWaterRequest
} from './twinEvidence.ts';
import type { TwinBundle, TwinWorkshopEntity } from './twinSchema.ts';
import { tIn, type DictionaryKey, type Locale } from './i18n/dictionary.ts';

export const TWIN_ZONE_IDS = [
	'water_surface',
	'terrain_contour',
	'geological_cutaway',
	'bathymetry_slice'
] as const;
export type TwinZoneId = (typeof TWIN_ZONE_IDS)[number];

export interface TwinZoneSpec {
	label_tr: string;
	layer_button_id: string;
	tooltip_badge_tr: string;
	hover_tint_light: string;
	hover_tint_dark: string;
	emissive_intensity_idle: number;
	emissive_intensity_hover: number;
	transition_ms: number;
}

export const TWIN_ZONE_SPEC: Record<TwinZoneId, TwinZoneSpec> = {
	water_surface: {
		label_tr: tIn('tr', 'affordance.zone.water_surface'),
		layer_button_id: 'layer-water',
		tooltip_badge_tr: tIn('tr', 'affordance.tooltip.water_surface'),
		hover_tint_light: '#7CE4F0',
		hover_tint_dark: '#58BEC0',
		emissive_intensity_idle: 0.0,
		emissive_intensity_hover: 0.22,
		transition_ms: 180
	},
	terrain_contour: {
		label_tr: tIn('tr', 'affordance.zone.terrain_contour'),
		layer_button_id: 'layer-terrain',
		tooltip_badge_tr: tIn('tr', 'affordance.tooltip.terrain_contour'),
		hover_tint_light: '#B8F5FA',
		hover_tint_dark: '#7CE4F0',
		emissive_intensity_idle: 0.0,
		emissive_intensity_hover: 0.16,
		transition_ms: 180
	},
	geological_cutaway: {
		label_tr: tIn('tr', 'affordance.zone.geological_cutaway'),
		layer_button_id: 'layer-cutaway',
		tooltip_badge_tr: tIn('tr', 'affordance.tooltip.geological_cutaway'),
		hover_tint_light: '#E2C59B',
		hover_tint_dark: '#E2C59B',
		emissive_intensity_idle: 0.0,
		emissive_intensity_hover: 0.18,
		transition_ms: 180
	},
	bathymetry_slice: {
		label_tr: tIn('tr', 'affordance.zone.bathymetry_slice'),
		layer_button_id: 'layer-slice',
		tooltip_badge_tr: tIn('tr', 'affordance.tooltip.bathymetry_slice'),
		hover_tint_light: '#7CE4F0',
		hover_tint_dark: '#7CE4F0',
		emissive_intensity_idle: 0.0,
		emissive_intensity_hover: 0.18,
		transition_ms: 180
	}
};

export const TWIN_HALO_SPEC = {
	inner_color: '#7CE4F0',
	outer_color: '#58BEC0',
	pulse_scale_min: 0.96,
	pulse_scale_max: 1.08,
	pulse_period_ms: 1800,
	opacity_min: 0.55,
	opacity_max: 0.92,
	reduced_motion_static_scale: 1.02,
	reduced_motion_static_opacity: 0.86
} as const;

export const TWIN_GESTURE_COPY = {
	desktop: tIn('tr', 'affordance.gesture.desktop'),
	touch: tIn('tr', 'affordance.gesture.touch'),
	toggle_label: tIn('tr', 'affordance.gesture.toggle'),
	action_label: tIn('tr', 'affordance.gesture.action')
} as const;

export function twinZoneLabel(zone: TwinZoneId, locale: Locale = 'tr'): string {
	return tIn(locale, `affordance.zone.${zone}` as DictionaryKey);
}

export function twinZoneTooltip(zone: TwinZoneId, locale: Locale = 'tr'): string {
	return tIn(locale, `affordance.tooltip.${zone}` as DictionaryKey);
}

export function twinGestureCopy(locale: Locale = 'tr'): {
	desktop: string;
	touch: string;
	toggle_label: string;
	action_label: string;
} {
	return {
		desktop: tIn(locale, 'affordance.gesture.desktop'),
		touch: tIn(locale, 'affordance.gesture.touch'),
		toggle_label: tIn(locale, 'affordance.gesture.toggle'),
		action_label: tIn(locale, 'affordance.gesture.action')
	};
}

/** CSS background-position for one v4 workshop entity, or null for legacy rows. */
export function twinSpritePosition(
	entity: TwinWorkshopEntity | null | undefined
): string | null {
	return entity?.css_bg_pos_pct?.value ?? null;
}

/** Real distinct source count for one canonical entity from bundle evidence ids + provenance ids. */
export function twinEntitySourceCount(bundle: TwinBundle, canonicalId: string): number {
	const ids = new Set<string>();
	for (const item of bundle.entities.items) {
		if (item.canonical_id !== canonicalId) continue;
		for (const id of item.evidence_gate?.evidence_ids ?? []) ids.add(id);
		for (const id of item.provenance_ids ?? []) ids.add(id);
	}
	return ids.size;
}

/** Real evidence-row count for one clickable layer zone (same rows the drawer opens). */
export function twinZoneSourceCount(bundle: TwinBundle, zone: TwinZoneId): number {
	const request =
		zone === 'water_surface'
			? buildWaterRequest(bundle)
			: zone === 'terrain_contour'
				? buildTerrainRequest(bundle)
				: zone === 'geological_cutaway'
					? buildGeologyRequest(bundle)
					: buildBathymetryRequest(bundle);
	return request.kind === 'rows' ? request.rows.length : 0;
}
