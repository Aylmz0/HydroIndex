import assert from 'node:assert/strict';
import test from 'node:test';
import {
	HUD_CALLOUT_HEIGHT_DESKTOP_PX,
	HUD_MAX_DESKTOP,
	HUD_MAX_MOBILE,
	HUD_MIN_CALLOUT_GAP_PX,
	computeBriefingHudLayout,
	computeHudSafeBounds,
	formatLeaderPoints,
	leaderDashArray,
	projectScenePoint,
	rectsOverlap,
	resolveHudCalloutLimit,
	type HudRect
} from './twinBriefingHud.ts';

function rect(left: number, top: number, width: number, height: number): HudRect {
	return {
		left,
		top,
		width,
		height,
		right: left + width,
		bottom: top + height
	};
}

const desktopArgs = {
	viewport: { width: 1440, height: 900 },
	modeBar: rect(300, 86, 840, 44),
	bottomDock: rect(420, 832, 600, 50),
	leftWing: rect(20, 132, 316, 684),
	rightWing: rect(1116, 132, 304, 684),
	isMobile: false
};

const anchors = [
	{ id: 'elev', kind: 'obs' as const, x: 520, y: 360 },
	{ id: 'max_depth_model', kind: 'mod' as const, x: 740, y: 420 },
	{ id: 'max_depth_obs', kind: 'obs' as const, x: 560, y: 560 },
	{ id: 'entity:mic', kind: 'obs' as const, x: 840, y: 420 },
	{ id: 'entity:fla', kind: 'obs' as const, x: 780, y: 520 }
];

test('callout limits are bounded to 5 desktop / 3 mobile', () => {
	assert.equal(HUD_MAX_DESKTOP, 5);
	assert.equal(HUD_MAX_MOBILE, 3);
	assert.equal(resolveHudCalloutLimit(false), 5);
	assert.equal(resolveHudCalloutLimit(true), 3);
});

test('projectScenePoint maps NDC to pixels and rejects clipped/non-finite values', () => {
	const viewportRect = { left: 0, top: 0, width: 800, height: 600 };
	assert.deepEqual(
		projectScenePoint([1, 2, 3], () => ({ x: 0, y: 0, z: 0.2 }), viewportRect),
		{ x: 400, y: 300 }
	);
	assert.deepEqual(
		projectScenePoint([0, 0, 0], () => ({ x: 1, y: -1, z: 1 }), viewportRect),
		{ x: 800, y: 600 }
	);
	assert.equal(projectScenePoint([0, 0, 0], () => null, viewportRect), null);
	assert.equal(
		projectScenePoint([0, 0, 0], () => ({ x: Number.NaN, y: 0, z: 0 }), viewportRect),
		null
	);
	assert.equal(projectScenePoint([0, 0, 0], () => ({ x: 0, y: 0, z: 1.2 }), viewportRect), null);
	assert.equal(projectScenePoint([0, 0, 0], () => ({ x: 0, y: 0, z: -1.2 }), viewportRect), null);
});

test('safe bounds subtract open wings, mode bar and bottom dock with margins', () => {
	const bounds = computeHudSafeBounds({
		viewport: { width: 1440, height: 900 },
		modeBar: rect(300, 86, 840, 44),
		bottomDock: rect(420, 832, 600, 50),
		leftWing: rect(20, 132, 316, 684),
		rightWing: rect(1116, 132, 304, 684)
	});
	assert.equal(bounds.left, 20 + 316 + 12);
	assert.equal(bounds.right, 1116 - 12);
	assert.equal(bounds.top, 86 + 44 + 12);
	assert.equal(bounds.bottom, 832 - 12);
	const collapsed = computeHudSafeBounds({
		viewport: { width: 1440, height: 900 },
		modeBar: rect(300, 86, 840, 44),
		bottomDock: rect(420, 832, 600, 50)
	});
	assert.equal(collapsed.left, 12);
	assert.equal(collapsed.right, 1428);
});

test('desktop layout yields at most 5 callouts inside live safe bounds with no overlap', () => {
	const layout = computeBriefingHudLayout({ anchors, ...desktopArgs });
	assert.equal(layout.callouts.length, 5);
	for (const callout of layout.callouts) {
		assert.ok(callout.x >= layout.bounds.left);
		assert.ok(callout.x + callout.width <= layout.bounds.right);
		assert.ok(callout.y >= layout.bounds.top);
		assert.ok(callout.y + callout.height <= layout.bounds.bottom);
	}
	for (let i = 0; i < layout.callouts.length; i += 1) {
		for (let j = i + 1; j < layout.callouts.length; j += 1) {
			const a = layout.callouts[i];
			const b = layout.callouts[j];
			assert.equal(
				rectsOverlap(a, b, HUD_MIN_CALLOUT_GAP_PX - 0.01),
				false,
				`${a.id} overlaps ${b.id}`
			);
		}
	}
	assert.equal(layout.callouts[0].id, 'elev');
	assert.equal(layout.callouts[0].side, 'left');
	assert.equal(layout.callouts[1].kind, 'mod');
	assert.equal(layout.callouts[1].side, 'right');
	assert.ok(layout.bracketPath.startsWith('M'));
});

test('mobile layout caps at 3 callouts and reserves the bottom dock', () => {
	const mobileAnchors = [
		{ id: 'elev', kind: 'obs' as const, x: 120, y: 360 },
		{ id: 'max_depth_model', kind: 'mod' as const, x: 270, y: 420 },
		{ id: 'max_depth_obs', kind: 'obs' as const, x: 140, y: 620 },
		{ id: 'entity:mic', kind: 'obs' as const, x: 300, y: 420 },
		{ id: 'entity:fla', kind: 'obs' as const, x: 280, y: 520 }
	];
	const layout = computeBriefingHudLayout({
		anchors: mobileAnchors,
		viewport: { width: 390, height: 844 },
		modeBar: rect(8, 116, 374, 44),
		bottomDock: rect(10, 778, 370, 54),
		isMobile: true
	});
	assert.equal(layout.callouts.length, 3);
	assert.deepEqual(
		layout.callouts.map((c) => c.id),
		['elev', 'max_depth_model', 'max_depth_obs']
	);
	for (const callout of layout.callouts) {
		assert.ok(callout.x >= 0 && callout.x + callout.width <= 390);
		assert.ok(callout.y >= 116 + 44);
		assert.ok(callout.y + callout.height <= 778);
		assert.equal(callout.elbowX, callout.edgeX);
	}
	for (let i = 0; i < layout.callouts.length; i += 1) {
		for (let j = i + 1; j < layout.callouts.length; j += 1) {
			assert.equal(
				rectsOverlap(layout.callouts[i], layout.callouts[j], HUD_MIN_CALLOUT_GAP_PX - 0.01),
				false
			);
		}
	}
});

test('colliding anchors push callouts vertically by at least 8px', () => {
	const tight = [
		{ id: 'elev', kind: 'obs' as const, x: 700, y: 400 },
		{ id: 'max_depth_obs', kind: 'obs' as const, x: 700, y: 402 }
	];
	const layout = computeBriefingHudLayout({
		anchors: tight,
		viewport: { width: 1440, height: 900 },
		modeBar: rect(0, 0, 1440, 44),
		bottomDock: rect(0, 850, 1440, 50),
		isMobile: false
	});
	assert.equal(layout.callouts.length, 2);
	const [a, b] = layout.callouts;
	assert.ok(Math.abs(b.y - a.y) >= HUD_CALLOUT_HEIGHT_DESKTOP_PX + HUD_MIN_CALLOUT_GAP_PX - 1);
});

test('measured/observed is solid and modeled is dashed 5 3; leaders format', () => {
	assert.equal(leaderDashArray('obs'), undefined);
	assert.equal(leaderDashArray('mod'), '5 3');
	const layout = computeBriefingHudLayout({ anchors, ...desktopArgs });
	const obs = layout.callouts.find((c) => c.kind === 'obs')!;
	const mod = layout.callouts.find((c) => c.kind === 'mod')!;
	const obsPoints = formatLeaderPoints(obs).split(' ');
	const modPoints = formatLeaderPoints(mod).split(' ');
	assert.equal(obsPoints.length, 3);
	assert.equal(modPoints.length, 3);
	assert.equal(obsPoints[0], `${obs.anchorX.toFixed(1)},${obs.anchorY.toFixed(1)}`);
});

test('callout limit cannot be raised above the hard bounds or negative', () => {
	const capped = computeBriefingHudLayout({ anchors, ...desktopArgs, maxCallouts: 99 });
	assert.equal(capped.callouts.length, 5);
	const zero = computeBriefingHudLayout({ anchors, ...desktopArgs, maxCallouts: -3 });
	assert.equal(zero.callouts.length, 0);
});
