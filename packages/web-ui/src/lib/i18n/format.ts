/**
 * Locale-aware numeric formatters (TR `tr-TR` vs EN `en-US`).
 *
 * Pure module: callers pass the active locale explicitly, so Node tests can
 * assert exact separator/unit output without DOM or store state. Non-finite
 * inputs fail loud instead of leaking `NaN` or `∞` into visitor copy.
 */

import { LOCALE_TAGS, parseLocale, type Locale } from './dictionary.ts';

export interface DecimalFormatOptions {
	readonly minimumFractionDigits?: number;
	readonly maximumFractionDigits?: number;
}

export interface UnitFormatOptions extends DecimalFormatOptions {}

export const UNIT_TOKENS = ['m', 'km', 'ha', 'degC', 'km2', 'm3', 'mgL', 'ugL'] as const;
export type UnitToken = (typeof UNIT_TOKENS)[number];

const INTL_UNITS: Partial<Record<UnitToken, string>> = {
	m: 'meter',
	km: 'kilometer',
	ha: 'hectare',
	degC: 'celsius'
};

const LITERAL_UNIT_SUFFIXES: Partial<Record<UnitToken, string>> = {
	km2: ' km²',
	m3: ' m³',
	mgL: ' mg/L',
	ugL: ' µg/L'
};

function assertFinite(value: number, label: string): void {
	if (typeof value !== 'number' || !Number.isFinite(value)) {
		throw new RangeError(`${label}: expected a finite number, received ${String(value)}`);
	}
}

function assertFractionDigits(options: DecimalFormatOptions): void {
	const min = options.minimumFractionDigits ?? 0;
	const max = options.maximumFractionDigits ?? 2;
	if (!Number.isInteger(min) || min < 0 || min > 20) {
		throw new RangeError(`minimumFractionDigits out of range: ${String(min)}`);
	}
	if (!Number.isInteger(max) || max < 0 || max > 20) {
		throw new RangeError(`maximumFractionDigits out of range: ${String(max)}`);
	}
	if (min > max) {
		throw new RangeError(`minimumFractionDigits (${min}) exceeds maximumFractionDigits (${max})`);
	}
}

function numberFormat(locale: Locale, options: Intl.NumberFormatOptions): Intl.NumberFormat {
	return new Intl.NumberFormat(LOCALE_TAGS[parseLocale(locale)], options);
}

/** Grouped integer, e.g. `1.234` (TR) vs `1,234` (EN); fractions are rounded to 0 digits. */
export function formatInteger(value: number, locale: Locale): string {
	assertFinite(value, 'formatInteger');
	return numberFormat(locale, { maximumFractionDigits: 0 }).format(value);
}

/** Locale decimal separator, e.g. `13,5` (TR) vs `13.5` (EN). */
export function formatDecimal(
	value: number,
	locale: Locale,
	options: DecimalFormatOptions = {}
): string {
	assertFinite(value, 'formatDecimal');
	assertFractionDigits(options);
	const minimumFractionDigits = options.minimumFractionDigits ?? 0;
	const maximumFractionDigits = options.maximumFractionDigits ?? 2;
	return numberFormat(locale, {
		minimumFractionDigits,
		maximumFractionDigits,
		useGrouping: true
	}).format(value);
}

/** Percent formatted from a ratio (0.452 -> `%45,2` TR / `45.2%` EN). */
export function formatPercent(
	value: number,
	locale: Locale,
	options: DecimalFormatOptions = {}
): string {
	assertFinite(value, 'formatPercent');
	assertFractionDigits(options);
	const minimumFractionDigits = options.minimumFractionDigits ?? 0;
	const maximumFractionDigits = options.maximumFractionDigits ?? 1;
	if (minimumFractionDigits > maximumFractionDigits) {
		throw new RangeError(
			`minimumFractionDigits (${minimumFractionDigits}) exceeds maximumFractionDigits (${maximumFractionDigits})`
		);
	}
	return numberFormat(locale, {
		style: 'percent',
		minimumFractionDigits,
		maximumFractionDigits,
		useGrouping: true
	}).format(value);
}

/** Number with a physical unit symbol (Intl single units + explicit compound prefixes). */
export function formatUnit(
	value: number,
	unit: UnitToken,
	locale: Locale,
	options: UnitFormatOptions = {}
): string {
	assertFinite(value, 'formatUnit');
	if (!Object.prototype.hasOwnProperty.call(INTL_UNITS, unit) && !Object.prototype.hasOwnProperty.call(LITERAL_UNIT_SUFFIXES, unit)) {
		throw new RangeError(`unknown unit token: ${String(unit)}`);
	}
	const intlUnit = INTL_UNITS[unit];
	if (intlUnit !== undefined) {
		assertFractionDigits(options);
		const minimumFractionDigits = options.minimumFractionDigits ?? 0;
		const maximumFractionDigits = options.maximumFractionDigits ?? 2;
		if (minimumFractionDigits > maximumFractionDigits) {
			throw new RangeError(
				`minimumFractionDigits (${minimumFractionDigits}) exceeds maximumFractionDigits (${maximumFractionDigits})`
			);
		}
		return numberFormat(locale, {
			style: 'unit',
			unit: intlUnit,
			unitDisplay: 'short',
			minimumFractionDigits,
			maximumFractionDigits,
			useGrouping: true
		}).format(value);
	}
	const suffix = LITERAL_UNIT_SUFFIXES[unit];
	if (suffix === undefined) throw new RangeError(`unknown unit token: ${String(unit)}`);
	return `${formatDecimal(value, locale, options)}${suffix}`;
}
