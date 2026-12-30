/**
 * Reactive Svelte 5 locale store (`tr` default | `en`) with localStorage
 * persistence and `document.documentElement.lang` synchronization.
 *
 * Built on `svelte/store` so it works both inside Svelte 5 components
 * (`$locale`) and in Node's native TypeScript test runner. No DOM is touched
 * at import time; browser APIs are resolved lazily in `initLocale()` /
 * `setLocale()` and every persistence call takes an injectable environment
 * seam for tests.
 */

import { derived, get, writable } from 'svelte/store';
import {
	DEFAULT_LOCALE,
	LOCALE_TAGS,
	parseLocale,
	tIn,
	type DictionaryKey,
	type Locale
} from './dictionary.ts';

export const LOCALE_STORAGE_KEY = 'hydroindex.locale';

export interface LocaleStorage {
	getItem(key: string): string | null;
	setItem(key: string, value: string): void;
}

export interface LocaleDocument {
	documentElement: { lang: string };
}

export interface LocaleEnvironment {
	readonly storage?: LocaleStorage | null;
	readonly document?: LocaleDocument | null;
}

export class LocaleStorageError extends Error {
	readonly operation: 'read' | 'write';
	constructor(operation: 'read' | 'write', cause: unknown) {
		super(`locale storage ${operation} failed: ${cause instanceof Error ? cause.message : String(cause)}`);
		this.name = 'LocaleStorageError';
		this.operation = operation;
		this.cause = cause;
	}
}

/** Current locale store; default TR so SSR/static HTML matches `<html lang="tr">`. */
export const locale = writable<Locale>(DEFAULT_LOCALE);

/** BCP-47 tag for the active locale (`tr-TR` / `en-US`). */
export const localeTag = derived(locale, (value) => LOCALE_TAGS[value]);

function browserEnvironment(): LocaleEnvironment {
	const documentRef: LocaleDocument | null = typeof document !== 'undefined' ? document : null;
	const storageRef: LocaleStorage | null = typeof localStorage !== 'undefined' ? localStorage : null;
	return { storage: storageRef, document: documentRef };
}

function resolveEnvironment(explicit?: LocaleEnvironment): LocaleEnvironment {
	return explicit ?? browserEnvironment();
}

function readStorageValue(storage: LocaleStorage | null | undefined): string | null {
	if (!storage) return null;
	try {
		return storage.getItem(LOCALE_STORAGE_KEY);
	} catch (error) {
		throw new LocaleStorageError('read', error);
	}
}

function writeStorageValue(storage: LocaleStorage | null | undefined, value: Locale): void {
	if (!storage) return;
	try {
		storage.setItem(LOCALE_STORAGE_KEY, value);
	} catch (error) {
		throw new LocaleStorageError('write', error);
	}
}

function syncDocumentLang(documentRef: LocaleDocument | null | undefined, value: Locale): void {
	if (!documentRef) return;
	documentRef.documentElement.lang = value;
}

/**
 * Read persisted locale (or default), sync `<html lang>`, and publish it on
 * the store. Unknown stored values throw `UnknownLocaleError`.
 */
export function initLocale(env?: LocaleEnvironment): Locale {
	const resolved = resolveEnvironment(env);
	const raw = readStorageValue(resolved.storage);
	const value = raw === null ? DEFAULT_LOCALE : parseLocale(raw);
	syncDocumentLang(resolved.document, value);
	locale.set(value);
	return value;
}

/**
 * Validate, persist and apply the next locale. Unknown locale values throw
 * `UnknownLocaleError`; storage failures throw `LocaleStorageError` instead of
 * silently dropping persistence.
 */
export function setLocale(next: Locale, env?: LocaleEnvironment): Locale {
	const canonical = parseLocale(next);
	const resolved = resolveEnvironment(env);
	writeStorageValue(resolved.storage, canonical);
	syncDocumentLang(resolved.document, canonical);
	locale.set(canonical);
	return canonical;
}

/**
 * Translate a typed dictionary key. Pass `localeOverride` (e.g. `$locale`) in
 * Svelte templates to make the call explicitly reactive; when omitted it uses
 * the current store value.
 */
export function t(key: DictionaryKey, localeOverride?: Locale): string {
	return tIn(localeOverride ?? get(locale), key);
}
