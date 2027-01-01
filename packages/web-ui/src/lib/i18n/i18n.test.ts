/**
 * Zero-dependency Node tests for the E3a TR/EN i18n foundation.
 * Run with:
 *   node --test src/lib/i18n/i18n.test.ts
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { get } from 'svelte/store';
import {
	ARCHETYPE_TOKENS,
	CLIMATE_ZONE_TOKENS,
	DEFAULT_LOCALE,
	DEPTH_BAND_TOKENS,
	EN_DICTIONARY,
	ENTITY_KIND_TOKENS,
	ENTITY_TR,
	ENTITY_EN,
	GUILD_TOKENS,
	HABITAT_LAYER_TOKENS,
	HABITAT_ZONE_TOKENS,
	LOCALES,
	PROVENANCE_KIND_TOKENS,
	PROVENANCE_LAYER_TOKENS,
	SEASON_TOKENS,
	TR_DICTIONARY,
	WATER_OPTICS_TOKENS,
	WATER_PRESET_TOKENS,
	UnknownEntityIdError,
	UnknownI18nKeyError,
	UnknownI18nTokenError,
	UnknownLocaleError,
	archetypeLabel,
	climateZoneLabel,
	depthBandLabel,
	dictionaryFor,
	entityKindLabel,
	entityName,
	entityShortDescription,
	entityTranslation,
	formatDecimal,
	formatInteger,
	formatMessage,
	formatPercent,
	formatUnit,
	WORKSPACE_UI,
	guildLabel,
	habitatLayerLabel,
	habitatZoneLabel,
	initLocale,
	locale,
	localeTag,
	parseLocale,
	provenanceKindLabel,
	provenanceLayerLabel,
	seasonLabel,
	setLocale,
	t,
	tIn,
	waterOpticsLabel,
	waterPresetLabel,
	type CanonicalEntityId,
	type DictionaryKey,
	type Locale,
	type LocaleDocument,
	type LocaleStorage
} from './index.ts';
import { LocaleStorageError, LOCALE_STORAGE_KEY } from './store.ts';
import { findBannedJargon } from '../copy.ts';

const staticDir = new URL('../../../static/', import.meta.url);
const atlas = JSON.parse(
	readFileSync(new URL('entity-workshop/entity-atlas-v4.json', staticDir), 'utf8')
) as { entities: Array<{ id: string; name_tr: string; short_desc_tr: string }> };
const SNAKE_CASE = /\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b/;

function fakeEnv(initial: Record<string, string> = {}) {
	const data = new Map<string, string>(Object.entries(initial));
	const writes: Array<[string, string]> = [];
	const storage: LocaleStorage = {
		getItem(key) {
			return data.has(key) ? (data.get(key) ?? null) : null;
		},
		setItem(key, value) {
			data.set(key, value);
			writes.push([key, value]);
		}
	};
	const doc: LocaleDocument = { documentElement: { lang: 'tr' } };
	return { data, writes, storage, doc };
}

test('TR default and 100% key parity: zero missing keys, zero empty strings', () => {
	assert.equal(DEFAULT_LOCALE, 'tr');
	assert.deepEqual([...LOCALES], ['tr', 'en']);
	const trKeys = Object.keys(TR_DICTIONARY).sort();
	const enKeys = Object.keys(EN_DICTIONARY).sort();
	assert.equal(trKeys.length, enKeys.length);
	assert.deepEqual(enKeys, trKeys);
	for (const localeName of LOCALES) {
		const dictionary = dictionaryFor(localeName);
		for (const [key, value] of Object.entries(dictionary)) {
			assert.equal(typeof value, 'string', `${localeName}.${key} must be a string`);
			assert.ok(value.trim().length > 0, `${localeName}.${key} must be non-empty`);
			assert.equal(tIn(localeName, key as DictionaryKey), value);
		}
	}
});

test('unknown locale and key fail loudly, never return raw tokens', () => {
	assert.equal(parseLocale('tr'), 'tr');
	assert.equal(parseLocale('en'), 'en');
	assert.throws(() => parseLocale('de'), UnknownLocaleError);
	assert.throws(() => parseLocale(null), UnknownLocaleError);
	assert.throws(() => dictionaryFor('fr' as Locale), UnknownLocaleError);
	assert.throws(() => tIn('tr', 'nav.missing' as DictionaryKey), UnknownI18nKeyError);
	assert.throws(() => tIn('en', 'nav.missing' as DictionaryKey), UnknownI18nKeyError);
});

test('all 64 Workshop entities match entity-atlas-v4.json and have clean EN translations', () => {
	const atlasIds = atlas.entities.map((entity) => entity.id);
	assert.equal(atlasIds.length, 64);
	const uniqueIds = new Set(atlasIds);
	assert.equal(uniqueIds.size, 64);
	assert.deepEqual(Object.keys(ENTITY_TR).sort(), [...uniqueIds].sort());
	assert.deepEqual(Object.keys(ENTITY_EN).sort(), [...uniqueIds].sort());
	for (const raw of atlas.entities) {
		const id = raw.id as CanonicalEntityId;
		const tr = entityTranslation(id, 'tr');
		const en = entityTranslation(id, 'en');
		assert.equal(tr.name, raw.name_tr, `${id} TR name must match atlas JSON`);
		assert.equal(tr.shortDescription, raw.short_desc_tr, `${id} TR description must match atlas JSON`);
		assert.ok(en.name.trim().length > 0, `${id} EN name must be non-empty`);
		assert.ok(en.shortDescription.trim().length > 0, `${id} EN description must be non-empty`);
		assert.equal(SNAKE_CASE.test(en.name), false, `${id} EN name leaks snake_case: ${en.name}`);
		assert.equal(
			SNAKE_CASE.test(en.shortDescription),
			false,
			`${id} EN description leaks snake_case: ${en.shortDescription}`
		);
		assert.equal(entityName(id, 'en'), en.name);
		assert.equal(entityShortDescription(id, 'en'), en.shortDescription);
		assert.equal(entityName(id, 'tr'), raw.name_tr);
	}
	assert.throws(() => entityTranslation('not_an_entity' as CanonicalEntityId, 'en'), UnknownEntityIdError);
});

test('typed token label maps cover every canonical token in both locales', () => {
	const domains: Array<{
		name: string;
		tokens: readonly string[];
		label: (token: never, locale: Locale) => string;
	}> = [
		{ name: 'season', tokens: SEASON_TOKENS, label: seasonLabel as (token: never, locale: Locale) => string },
		{
			name: 'climate zone',
			tokens: CLIMATE_ZONE_TOKENS,
			label: climateZoneLabel as (token: never, locale: Locale) => string
		},
		{ name: 'guild', tokens: GUILD_TOKENS, label: guildLabel as (token: never, locale: Locale) => string },
		{
			name: 'habitat zone',
			tokens: HABITAT_ZONE_TOKENS,
			label: habitatZoneLabel as (token: never, locale: Locale) => string
		},
		{
			name: 'depth band',
			tokens: DEPTH_BAND_TOKENS,
			label: depthBandLabel as (token: never, locale: Locale) => string
		},
		{
			name: 'habitat layer',
			tokens: HABITAT_LAYER_TOKENS,
			label: habitatLayerLabel as (token: never, locale: Locale) => string
		},
		{
			name: 'provenance layer',
			tokens: PROVENANCE_LAYER_TOKENS,
			label: provenanceLayerLabel as (token: never, locale: Locale) => string
		},
		{
			name: 'provenance kind',
			tokens: PROVENANCE_KIND_TOKENS,
			label: provenanceKindLabel as (token: never, locale: Locale) => string
		},
		{
			name: 'water optics',
			tokens: WATER_OPTICS_TOKENS,
			label: waterOpticsLabel as (token: never, locale: Locale) => string
		},
		{
			name: 'water preset',
			tokens: WATER_PRESET_TOKENS,
			label: waterPresetLabel as (token: never, locale: Locale) => string
		},
		{
			name: 'archetype',
			tokens: ARCHETYPE_TOKENS,
			label: archetypeLabel as (token: never, locale: Locale) => string
		},
		{
			name: 'entity kind',
			tokens: ENTITY_KIND_TOKENS,
			label: entityKindLabel as (token: never, locale: Locale) => string
		}
	];
	for (const domain of domains) {
		for (const token of domain.tokens) {
			for (const localeName of LOCALES) {
				const label = domain.label(token as never, localeName);
				assert.ok(label.trim().length > 0, `${domain.name}.${token}.${localeName} empty`);
				assert.notEqual(label, token, `${domain.name}.${token}.${localeName} returned raw token`);
				assert.equal(SNAKE_CASE.test(label), false, `${domain.name}.${token}.${localeName} snake_case`);
			}
		}
		assert.throws(() => domain.label('bogus_token' as never, 'tr'), UnknownI18nTokenError);
	}
	assert.equal(seasonLabel('ilkbahar', 'tr'), 'İlkbahar');
	assert.equal(seasonLabel('ilkbahar', 'en'), 'Spring');
	assert.equal(guildLabel('flora_shore', 'en'), 'Shore Flora');
	assert.equal(habitatLayerLabel('K3', 'en'), 'K3 Bottom');
	assert.equal(waterOpticsLabel('soda_alkaline', 'en'), 'Soda / Alkaline (Lake Van type)');
	assert.equal(archetypeLabel('soda_lake', 'en'), 'Soda Lake');
});

test('locale store persists, syncs documentElement.lang, and reacts through t/locale', () => {
	const env = fakeEnv();
	locale.set('tr');
	const seen: Locale[] = [];
	const unsubscribe = locale.subscribe((value) => seen.push(value));
	try {
		assert.equal(initLocale({ storage: env.storage, document: env.doc }), 'tr');
		assert.equal(env.doc.documentElement.lang, 'tr');

		assert.equal(setLocale('en', { storage: env.storage, document: env.doc }), 'en');
		assert.equal(env.data.get(LOCALE_STORAGE_KEY), 'en');
		assert.equal(env.doc.documentElement.lang, 'en');
		assert.equal(get(locale), 'en');
		assert.equal(get(localeTag), 'en-US');
		assert.equal(t('nav.discover'), 'Discover');
		assert.equal(t('nav.discover', 'tr'), 'Keşfet');

		// Fresh page init reads the persisted EN preference and reapplies lang.
		const reloadedDoc: LocaleDocument = { documentElement: { lang: 'tr' } };
		assert.equal(initLocale({ storage: env.storage, document: reloadedDoc }), 'en');
		assert.equal(reloadedDoc.documentElement.lang, 'en');
		assert.ok(seen.includes('tr') && seen.includes('en'));
		assert.deepEqual(env.writes, [[LOCALE_STORAGE_KEY, 'en']]);
	} finally {
		unsubscribe();
		locale.set('tr');
	}
});

test('locale store guards absent storage/document and fails loud on bad persisted values', () => {
	// No browser globals in Node: init defaults to TR and setLocale works in-memory.
	assert.equal(initLocale({ storage: null, document: null }), 'tr');
	assert.equal(setLocale('en', { storage: null, document: null }), 'en');
	assert.equal(get(locale), 'en');
	locale.set('tr');

	const bad = fakeEnv({ [LOCALE_STORAGE_KEY]: 'de' });
	assert.throws(
		() => initLocale({ storage: bad.storage, document: bad.doc }),
		UnknownLocaleError
	);

	const brokenStorage: LocaleStorage = {
		getItem() {
			return null;
		},
		setItem() {
			throw new Error('quota exceeded');
		}
	};
	assert.throws(
		() => setLocale('en', { storage: brokenStorage, document: null }),
		(error: unknown) =>
			error instanceof LocaleStorageError && error.operation === 'write' && error.cause instanceof Error
	);
	assert.equal(get(locale), 'tr');
});

test('locale-aware formatters produce TR and EN outputs', () => {
	assert.equal(formatInteger(1234, 'tr'), '1.234');
	assert.equal(formatInteger(1234, 'en'), '1,234');
	assert.equal(formatDecimal(13.5, 'tr', { maximumFractionDigits: 1 }), '13,5');
	assert.equal(formatDecimal(13.5, 'en', { maximumFractionDigits: 1 }), '13.5');
	assert.equal(formatDecimal(1234.5, 'tr', { minimumFractionDigits: 2, maximumFractionDigits: 2 }), '1.234,50');
	assert.equal(formatDecimal(1234.5, 'en', { minimumFractionDigits: 2, maximumFractionDigits: 2 }), '1,234.50');
	assert.equal(formatPercent(0.452, 'tr'), '%45,2');
	assert.equal(formatPercent(0.452, 'en'), '45.2%');
	assert.equal(formatUnit(13.5, 'm', 'tr', { maximumFractionDigits: 1 }), '13,5 m');
	assert.equal(formatUnit(13.5, 'm', 'en', { maximumFractionDigits: 1 }), '13.5 m');
	assert.equal(formatUnit(21, 'degC', 'tr'), '21°C');
	assert.equal(formatUnit(21, 'degC', 'en'), '21°C');
	assert.equal(formatUnit(1234.5, 'km2', 'tr', { maximumFractionDigits: 1 }), '1.234,5 km²');
	assert.equal(formatUnit(1234.5, 'km2', 'en', { maximumFractionDigits: 1 }), '1,234.5 km²');
	assert.equal(formatUnit(0.75, 'mgL', 'tr'), '0,75 mg/L');
	assert.equal(formatUnit(0.75, 'mgL', 'en'), '0.75 mg/L');
});

test('formatters fail loud on non-finite values, invalid options and unknown units', () => {
	assert.throws(() => formatInteger(Number.NaN, 'tr'), RangeError);
	assert.throws(() => formatDecimal(Number.POSITIVE_INFINITY, 'en'), RangeError);
	assert.throws(() => formatPercent(Number.NaN, 'tr'), RangeError);
	assert.throws(() => formatUnit(1, 'm', 'tr', { minimumFractionDigits: 3, maximumFractionDigits: 1 }), RangeError);
	assert.throws(() => formatUnit(1, 'furlong' as never, 'en'), RangeError);
	assert.throws(() => formatInteger(1, 'de' as Locale), UnknownLocaleError);
});


test('formatMessage interpolates placeholders and fails loud on missing parameters', () => {
	assert.equal(formatMessage('home.evidenceBadge', 'tr', { count: 3 }), 'Gözlem · 3 kaynak');
	assert.equal(formatMessage('home.evidenceBadge', 'en', { count: 3 }), 'Observation · 3 sources');
	assert.equal(
		formatMessage('bathymetry.modeledWithDepth', 'tr', { depth: '13,5' }),
		'Modellenmiş derinlik haritası (en fazla 13,5 m)'
	);
	assert.throws(() => formatMessage('home.evidenceBadge', 'en', {}), RangeError);
	assert.throws(() => formatMessage('nav.missing' as DictionaryKey, 'en'), UnknownI18nKeyError);
});

test('all dictionary values are non-empty, pass the banned-jargon gate in both locales', () => {
	for (const localeName of LOCALES) {
		const dictionary = dictionaryFor(localeName);
		for (const [key, value] of Object.entries(dictionary)) {
			assert.ok(value.trim().length > 0, `${localeName}.${key} empty`);
			assert.deepEqual(findBannedJargon(value), [], `${localeName}.${key} banned jargon: ${value}`);
		}
	}
});

test('workspace shell messages keep full TR/EN nested parity, zero empty strings and clean copy', () => {
	const flatten = (value: unknown, prefix = ''): Record<string, string> => {
		const out: Record<string, string> = {};
		for (const [key, child] of Object.entries(value as Record<string, unknown>)) {
			const path = prefix ? `${prefix}.${key}` : key;
			if (typeof child === 'string') out[path] = child;
			else Object.assign(out, flatten(child, path));
		}
		return out;
	};
	const tr = flatten(WORKSPACE_UI.tr);
	const en = flatten(WORKSPACE_UI.en);
	assert.deepEqual(Object.keys(en).sort(), Object.keys(tr).sort());
	assert.ok(Object.keys(tr).length >= 200);
	for (const [key, value] of Object.entries(tr)) {
		assert.ok(value.trim().length > 0, `workspace.tr.${key} empty`);
		assert.deepEqual(findBannedJargon(value), [], `workspace.tr.${key} banned jargon`);
	}
	for (const [key, value] of Object.entries(en)) {
		assert.ok(value.trim().length > 0, `workspace.en.${key} empty`);
		assert.deepEqual(findBannedJargon(value), [], `workspace.en.${key} banned jargon`);
	}
	assert.equal(WORKSPACE_UI.tr.entitiesTitle, 'Varlık İşaretleri');
	assert.equal(WORKSPACE_UI.en.entitiesTitle, 'Entity markers');
	assert.equal(WORKSPACE_UI.en.sources.noRecord, 'No record in this package');
});

test('GlobalNav source contract: accessible TR|EN toggle, 44px targets, intact 5-link nav + picker row', () => {
	const source = readFileSync(new URL('../GlobalNav.svelte', import.meta.url), 'utf8');
	assert.match(source, /data-testid="locale-toggle"/);
	assert.match(source, /type="button"[\s\S]*?aria-pressed=\{\$locale === 'en'\}/);
	assert.match(source, /initLocale\(\)/);
	assert.match(source, /setLocale\(\$locale === 'tr' \? 'en' : 'tr'\)/);
	assert.match(source, /dictionaryFor\(\$locale\)/);
	assert.match(source, /min-width:\s*44px/);
	assert.match(source, /min-height:\s*44px/);
	assert.match(source, />TR<\/span>/);
	assert.match(source, />EN<\/span>/);
	for (const href of ["'/'", "'/ikiz'", "'/harita'", "'/karsilastir'", "'/atlas'"]) {
		assert.ok(source.includes(`href: ${href}`), `missing nav link ${href}`);
	}
	assert.match(source, /<WaterBodyPicker \/>/);
	assert.match(source, /data-testid="theme-toggle"/);
	assert.match(source, /grid-template-areas:[\s\S]*?'brand links tools'[\s\S]*?'picker picker picker'/);
	assert.match(source, /\.nav-actions\s*\{[\s\S]*?grid-area:\s*tools/);
	assert.doesNotMatch(source, /label: '/, 'LINKS must use i18n keys, not hardcoded labels');
});
