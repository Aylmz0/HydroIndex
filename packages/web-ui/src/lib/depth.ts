/**
 * Scientific depth-axis model for `/sular/[id]` (issue #47, G2-1 API fields).
 *
 * Resolves whether a water body has a corroborated metric depth, a labelled
 * nominal display axis, or a flow cross-section. No profile is invented when
 * `depth_m` is NULL or uncorroborated; values are never averaged.
 */
import { formatDecimal } from './i18n/format.ts';
import { formatMessage, tIn, type Locale } from './i18n/dictionary.ts';

export const NOMINAL_ABSENT_DEPTH_M = 10;

export type ResolvedDepthAxisMode = 'scaled_corroborated' | 'nominal_absent' | 'flow_cross_section';

export interface DepthEvidenceLike {
	measurement_id?: number | null;
	paper_id?: number | null;
	page_no?: number | null;
	quote_span?: string | null;
	extraction_method?: string | null;
	confidence?: number | null;
	value_si?: number | null;
	unit_si?: string | null;
	evidence_link?: string | null;
}

export interface DepthBandRange {
	min: number;
	max: number;
}

export interface DepthAxisBand {
	range: DepthBandRange;
	label: string;
}

export interface DepthAxisModel {
	mode: ResolvedDepthAxisMode;
	metrical: boolean;
	nominal: boolean;
	corroborated: boolean;
	/** Display axis maximum: corroborated D for scaled, 10 for nominal, null for flow. */
	maxDepthM: number | null;
	/** Real corroborated depth when it exists (even for flow/wetland badge). */
	corroboratedDepthM: number | null;
	evidenceCount: number | null;
	evidence: DepthEvidenceLike | null;
	bands: { K1: DepthAxisBand; K2: DepthAxisBand; K3: DepthAxisBand };
	/** Short honest axis note shown in the detail hero. */
	axisNoteTr: string;
	/** Separate wetland/river badge only when a corroborated depth exists. */
	deepestBadgeTr: string | null;
	fallbackDepthM: number | null;
}

export interface DepthAxisInput {
	archetype?: string | null;
	type?: string | null;
	maxDepthM?: number | null;
	maxDepthCorroborated?: boolean;
	maxDepthEvidenceCount?: number | null;
	maxDepthEvidence?: DepthEvidenceLike | null;
}

function fmtDepth(value: number, locale: Locale = 'tr'): string {
	const rounded = Math.round(value * 10) / 10;
	return formatDecimal(rounded, locale, { maximumFractionDigits: 1 });
}

function finitePositive(value: unknown): number | null {
	return typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null;
}

function depthBand(range: DepthBandRange, label: string): DepthAxisBand {
	return { range, label };
}

function isFlowArchetype(archetype: string | null | undefined, type: string | null | undefined): boolean {
	const a = (archetype ?? '').toLowerCase();
	const t = (type ?? '').toLowerCase();
	return a === 'river' || a === 'wetland' || t === 'river' || t === 'wetland';
}

/**
 * Resolve the Gate 1 §2.3 depth regime from the G2-1 API fields.
 * - river/wetland → flow_cross_section (percent bands, never a metre axis);
 * - corroborated D > 0 → scaled_corroborated with 0.25/0.65/1.0·D bands;
 * - otherwise → nominal_absent with a fixed 10 m display axis.
 * Never invents a measured profile when depth_m is NULL or uncorroborated.
 */
export function resolveDepthAxis(input: DepthAxisInput, locale: Locale = 'tr'): DepthAxisModel {
	const evidence = input.maxDepthEvidence ?? null;
	const evidenceCount =
		typeof input.maxDepthEvidenceCount === 'number' && Number.isFinite(input.maxDepthEvidenceCount)
			? input.maxDepthEvidenceCount
			: null;
	const rawD = finitePositive(input.maxDepthM);
	const corroborated = Boolean(input.maxDepthCorroborated) && rawD !== null;
	const corroboratedDepthM = corroborated ? rawD : null;

	if (isFlowArchetype(input.archetype, input.type)) {
		const bands = {
			K1: depthBand({ min: 0, max: 25 }, formatMessage('depth.flowBand', locale, { min: 0, max: 25 })),
			K2: depthBand({ min: 25, max: 65 }, formatMessage('depth.flowBand', locale, { min: 25, max: 65 })),
			K3: depthBand({ min: 65, max: 100 }, formatMessage('depth.flowBand', locale, { min: 65, max: 100 }))
		};
		const badge =
			corroboratedDepthM !== null
				? formatMessage('depth.deepestBadge', locale, { depth: fmtDepth(corroboratedDepthM, locale) })
				: null;
		return {
			mode: 'flow_cross_section',
			metrical: false,
			nominal: false,
			corroborated,
			maxDepthM: null,
			corroboratedDepthM,
			evidenceCount,
			evidence,
			bands,
			axisNoteTr: tIn(locale, 'depth.flowNote'),
			deepestBadgeTr: badge,
			fallbackDepthM: !corroborated && rawD !== null ? rawD : null
		};
	}

	if (corroborated) {
		const d = corroboratedDepthM as number;
		const k1 = d * 0.25;
		const k2 = d * 0.65;
		const dText = fmtDepth(d, locale);
		const k1Text = fmtDepth(k1, locale);
		const k2Text = fmtDepth(k2, locale);
		const bands = {
			K1: depthBand({ min: 0, max: k1 }, formatMessage('depth.scaledBand', locale, { min: '0', max: k1Text, factor: '0.25', depth: dText })),
			K2: depthBand({ min: k1, max: k2 }, formatMessage('depth.scaledBand', locale, { min: k1Text, max: k2Text, factor: '0.25–0.65', depth: dText })),
			K3: depthBand({ min: k2, max: d }, formatMessage('depth.scaledBand', locale, { min: k2Text, max: dText, factor: '0.65–1.0', depth: dText }))
		};
		return {
			mode: 'scaled_corroborated',
			metrical: true,
			nominal: false,
			corroborated: true,
			maxDepthM: d,
			corroboratedDepthM: d,
			evidenceCount,
			evidence,
			bands,
			axisNoteTr: formatMessage('depth.scaledNote', locale, { depth: dText }),
			deepestBadgeTr: null,
			fallbackDepthM: null
		};
	}

	const d = NOMINAL_ABSENT_DEPTH_M;
	const k1 = d * 0.25;
	const k2 = d * 0.65;
	const label = tIn(locale, 'depth.nominalLabel');
	const bands = {
		K1: depthBand({ min: 0, max: k1 }, formatMessage('depth.nominalBand', locale, { min: '0', max: fmtDepth(k1, locale), label })),
		K2: depthBand({ min: k1, max: k2 }, formatMessage('depth.nominalBand', locale, { min: fmtDepth(k1, locale), max: fmtDepth(k2, locale), label })),
		K3: depthBand({ min: k2, max: d }, formatMessage('depth.nominalBand', locale, { min: fmtDepth(k2, locale), max: fmtDepth(d, locale), label }))
	};
	return {
		mode: 'nominal_absent',
		metrical: false,
		nominal: true,
		corroborated: false,
		maxDepthM: d,
		corroboratedDepthM: null,
		evidenceCount,
		evidence,
		bands,
		axisNoteTr: tIn(locale, 'depth.nominalNote'),
		deepestBadgeTr: null,
		fallbackDepthM: rawD
	};
}
