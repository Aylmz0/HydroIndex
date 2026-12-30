/**
 * Zero-dependency tests for the Epic 1 visitor-copy helper (copy.ts).
 * Run with Node 24's native TypeScript test runner:
 *   node --test src/lib/copy.test.ts
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import {
	BANNED_JARGON_PATTERNS,
	ENTITY_KIND_LABELS_TR,
	ENTITY_ZONE_LABELS_TR,
	EXTRACTION_METHOD_LABELS_TR,
	LAYER_LABELS_TR,
	PROVENANCE_KIND_LABELS_TR,
	SHORELINE_LABELS_TR,
	TECHNICAL_DETAILS_TITLE,
	WATER_PRESET_LABELS_TR,
	bathymetryStatusLabel,
	bathymetrySummaryLabel,
	entityKindLabel,
	entityZoneLabel,
	extractionMethodLabel,
	findBannedJargon,
	hasBannedJargon,
	layerLabel,
	paletteLabel,
	provenanceKindLabel,
	shorelineLabel,
	technicalDetailsInitialState,
	waterPresetLabel
} from './copy.ts';

const REPRESENTATIVE_ROUTE_COPY = [
	'Keşfet',
	'Dijital İkizler',
	'Harita',
	'Karşılaştır',
	'Atlas Özeti',
	'Van Gölü',
	'Ölçülmüş en derin nokta: 451 m',
	'Bu su kütlesi için ölçülmüş derinlik bulunmuyor',
	'Modellenmiş batimetri',
	'Kanıtı incele',
	'Makaleyi gör',
	'Kaynaklar arası değerler ortalanmaz.',
	'Çelişkili kaynak: 2 uyumlu · 1 çelişkili',
	'Teknik & Kanıt Detayları'
].join('\n');

test('representative route copy has zero banned jargon tokens', () => {
	assert.deepEqual(findBannedJargon(REPRESENTATIVE_ROUTE_COPY), []);
	assert.equal(hasBannedJargon(REPRESENTATIVE_ROUTE_COPY), false);
});

test('detector catches every banned token class before editing', () => {
	const bad = [
		'paper_id 200',
		'PDF',
		'no_bathymetry',
		'marine_bathymetry_matched',
		'modeled_fallback',
		'h-A-V',
		'regex_table',
		'extraction_method',
		'scaled_corroborated',
		'nominal_absent',
		'flow_cross_section',
		'geospatial_modeled',
		'globathy_matched',
		'GLOBathy',
		'EMODnet',
		'OSM/HydroLAKES',
		'entity.kind taxon',
		'shore_air',
		'provenance_layers'
	];
	for (const sample of bad) {
		assert.equal(hasBannedJargon(sample), true, `expected banned: ${sample}`);
	}
	assert.ok(BANNED_JARGON_PATTERNS.length >= 10);
});

test('label maps return clean Turkish for every known raw token', () => {
	const samples: Array<[string, string]> = [
		[bathymetryStatusLabel('no_bathymetry'), 'no_bathymetry'],
		[bathymetryStatusLabel('marine_bathymetry_matched'), 'marine_bathymetry_matched'],
		[bathymetryStatusLabel('modeled_fallback'), 'modeled_fallback'],
		[bathymetryStatusLabel('globathy_matched'), 'globathy_matched'],
		[bathymetrySummaryLabel({ status: 'no_bathymetry' }), 'no_bathymetry'],
		[bathymetrySummaryLabel({ status: 'marine_bathymetry_matched' }), 'marine_bathymetry_matched'],
		[bathymetrySummaryLabel({ status: 'modeled_fallback' }), 'modeled_fallback'],
		[shorelineLabel('osm'), 'osm'],
		[shorelineLabel('hydrolakes'), 'hydrolakes'],
		[shorelineLabel('worldcover'), 'worldcover'],
		[waterPresetLabel('soda_lake'), 'soda_lake'],
		[paletteLabel('nocturne_monolith'), 'nocturne_monolith'],
		[extractionMethodLabel('regex_table'), 'regex_table'],
		[extractionMethodLabel('pattern-v1'), 'pattern-v1'],
		[extractionMethodLabel('habitat-traits-v1'), 'habitat-traits-v1'],
		...Object.keys(PROVENANCE_KIND_LABELS_TR).map((key): [string, string] => [provenanceKindLabel(key), key]),
		...Object.keys(ENTITY_KIND_LABELS_TR).map((key): [string, string] => [entityKindLabel(key), key]),
		...Object.keys(ENTITY_ZONE_LABELS_TR).map((key): [string, string] => [entityZoneLabel(key), key]),
		...Object.keys(LAYER_LABELS_TR).map((key): [string, string] => [layerLabel(key), key]),
		...Object.keys(SHORELINE_LABELS_TR).map((key): [string, string] => [shorelineLabel(key), key]),
		...Object.keys(WATER_PRESET_LABELS_TR).map((key): [string, string] => [waterPresetLabel(key), key]),
		...Object.keys(EXTRACTION_METHOD_LABELS_TR).map((key): [string, string] => [extractionMethodLabel(key), key])
	];
	for (const [label, raw] of samples) {
		assert.equal(hasBannedJargon(label), false, `${raw} leaked in label: ${label}`);
		assert.notEqual(label.toLowerCase(), raw.toLowerCase());
	}
});

test('technical details panel starts collapsed by default', () => {
	assert.equal(TECHNICAL_DETAILS_TITLE, 'Teknik & Kanıt Detayları');
	const state = technicalDetailsInitialState();
	assert.equal(state.open, false);
	assert.equal(hasBannedJargon(TECHNICAL_DETAILS_TITLE), false);
});
