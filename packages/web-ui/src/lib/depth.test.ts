/**
 * Zero-dependency tests for the scientific depth-axis contract (issue #47).
 * Run with Node 24's native TypeScript test runner:
 *   node --test src/lib/depth.test.ts
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {
	NOMINAL_ABSENT_DEPTH_M,
	resolveDepthAxis
// @ts-ignore -- Node 24's native TS runner resolves the explicit .ts extension.
} from './depth.ts';

test('Van 460 m corroborated scales to 115 / 299 / 460', () => {
	const axis = resolveDepthAxis({
		archetype: 'soda_lake',
		type: 'lake',
		maxDepthM: 460,
		maxDepthCorroborated: true,
		maxDepthEvidenceCount: 4
	});
	assert.equal(axis.mode, 'scaled_corroborated');
	assert.equal(axis.metrical, true);
	assert.equal(axis.corroborated, true);
	assert.equal(axis.maxDepthM, 460);
	assert.equal(axis.evidenceCount, 4);
	assert.deepEqual(axis.bands.K1.range, { min: 0, max: 115 });
	assert.deepEqual(axis.bands.K2.range, { min: 115, max: 299 });
	assert.deepEqual(axis.bands.K3.range, { min: 299, max: 460 });
	assert.match(axis.bands.K1.label, /0–115 m/);
	assert.match(axis.bands.K2.label, /115–299 m/);
	assert.match(axis.bands.K3.label, /299–460 m/);
	assert.equal(axis.deepestBadgeTr, null);
});

test('Eğirdir 13.5 m corroborated scales to 3.4 / 8.8 / 13.5 in Turkish labels', () => {
	const axis = resolveDepthAxis({
		archetype: 'lake',
		type: 'lake',
		maxDepthM: 13.5,
		maxDepthCorroborated: true,
		maxDepthEvidenceCount: 2
	});
	assert.equal(axis.mode, 'scaled_corroborated');
	assert.ok(Math.abs(axis.bands.K1.range.max - 3.375) < 1e-9);
	assert.ok(Math.abs(axis.bands.K2.range.min - 3.375) < 1e-9);
	assert.ok(Math.abs(axis.bands.K2.range.max - 8.775) < 1e-9);
	assert.equal(axis.bands.K3.range.max, 13.5);
	assert.match(axis.bands.K1.label, /0–3,4 m/);
	assert.match(axis.bands.K2.label, /3,4–8,8 m/);
	assert.match(axis.bands.K3.label, /8,8–13,5 m/);
});

test('all six archetypes resolve a stable depth axis; flow archetypes never become metric', () => {
	const archetypes = ['soda_lake', 'wetland', 'lake', 'reservoir', 'river', 'sea'] as const;
	for (const archetype of archetypes) {
		const axis = resolveDepthAxis({
			archetype,
			type: archetype === 'soda_lake' ? 'lake' : archetype,
			maxDepthM: 100,
			maxDepthCorroborated: true,
			maxDepthEvidenceCount: 3
		});
		assert.equal(axis.bands.K1.range.min, 0, `${archetype} K1 starts at 0`);
		assert.ok(axis.bands.K1.range.max > 0, `${archetype} K1 has a positive span`);
		if (archetype === 'wetland' || archetype === 'river') {
			assert.equal(axis.metrical, false, `${archetype} stays a flow cross-section`);
			assert.equal(axis.mode, 'flow_cross_section', `${archetype} mode`);
			assert.ok(axis.bands.K3.label.includes('%'), `${archetype} K3 is percent`);
		} else {
			assert.equal(axis.metrical, true, `${archetype} accepts a corroborated metre axis`);
			assert.equal(axis.mode, 'scaled_corroborated', `${archetype} mode`);
			assert.equal(axis.bands.K3.range.max, 100, `${archetype} K3 ends at the corroborated max`);
		}
	}
});

test('nominal_absent uses a fixed 10 m display axis and says so', () => {
	const axis = resolveDepthAxis({
		archetype: 'lake',
		type: 'lake',
		maxDepthM: null,
		maxDepthCorroborated: false,
		maxDepthEvidenceCount: null
	});
	assert.equal(axis.mode, 'nominal_absent');
	assert.equal(axis.metrical, false);
	assert.equal(axis.nominal, true);
	assert.equal(NOMINAL_ABSENT_DEPTH_M, 10);
	assert.equal(axis.maxDepthM, 10);
	assert.deepEqual(axis.bands.K1.range, { min: 0, max: 2.5 });
	assert.deepEqual(axis.bands.K2.range, { min: 2.5, max: 6.5 });
	assert.deepEqual(axis.bands.K3.range, { min: 6.5, max: 10 });
	for (const key of ['K1', 'K2', 'K3'] as const) {
		assert.match(axis.bands[key].label, /gösterim ekseni — kanıtlanmış derinlik yok/);
	}
});

test('uncorroborated fallback depth never becomes a metric axis', () => {
	const axis = resolveDepthAxis({
		archetype: 'lake',
		type: 'lake',
		maxDepthM: 0.3,
		maxDepthCorroborated: false,
		maxDepthEvidenceCount: 1
	});
	assert.equal(axis.mode, 'nominal_absent');
	assert.equal(axis.metrical, false);
	assert.equal(axis.maxDepthM, 10);
	assert.equal(axis.corroboratedDepthM, null);
	assert.equal(axis.fallbackDepthM, 0.3);
});

test('Sultan wetland 0.3 m single-row fallback is flow_cross_section, never metric', () => {
	const axis = resolveDepthAxis({
		archetype: 'wetland',
		type: 'wetland',
		maxDepthM: 0.3,
		maxDepthCorroborated: false,
		maxDepthEvidenceCount: 1
	});
	assert.equal(axis.mode, 'flow_cross_section');
	assert.equal(axis.metrical, false);
	assert.equal(axis.maxDepthM, null);
	assert.equal(axis.corroborated, false);
	assert.equal(axis.corroboratedDepthM, null);
	assert.equal(axis.deepestBadgeTr, null);
	assert.deepEqual(axis.bands.K1.range, { min: 0, max: 25 });
	assert.deepEqual(axis.bands.K2.range, { min: 25, max: 65 });
	assert.deepEqual(axis.bands.K3.range, { min: 65, max: 100 });
	for (const key of ['K1', 'K2', 'K3'] as const) {
		assert.match(axis.bands[key].label, /%/);
		assert.doesNotMatch(axis.bands[key].label, /\bm\b|metre/);
	}
});

test('wetland with corroborated depth still uses flow bands plus separate deepest badge', () => {
	const axis = resolveDepthAxis({
		archetype: 'wetland',
		type: 'wetland',
		maxDepthM: 1.2,
		maxDepthCorroborated: true,
		maxDepthEvidenceCount: 3
	});
	assert.equal(axis.mode, 'flow_cross_section');
	assert.equal(axis.metrical, false);
	assert.equal(axis.maxDepthM, null);
	assert.equal(axis.corroboratedDepthM, 1.2);
	assert.equal(axis.deepestBadgeTr, 'Kanıtlı en derin ölçüm: 1,2 m');
});
