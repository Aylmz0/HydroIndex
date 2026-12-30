#!/usr/bin/env node
/**
 * Production static asset budget audit (dev/CI only; no Node on VDS).
 *
 * Issue #131 retired the illustrated aiorama panorama layers, textures and
 * sprite atlases. This script now measures the remaining shipped asset groups
 * (cards, local OFL fonts, entity-workshop atlas/design-system files and twin
 * bundle data), enforces the Liquid Glass v4 15 MB visual-asset ceiling
 * (images + fonts under static/), locks the approved entity-atlas-v4.webp hash
 * and fails if any retired panorama directory reappears.
 */
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const staticDir = join(root, 'static');
const MiB = 1024 * 1024;
const VISUAL_TOTAL_CAP_BYTES = 15 * MiB;
const APPROVED_ATLAS_V4_SHA256 =
	'964f7ede9fef08734249d1fd9407c23039474e02c8bc55e727275d492b5a0828';
const RETIRED_DIRS = ['layers', 'textures'];

const issues = [];

function sha256(path) {
	return createHash('sha256').update(readFileSync(path)).digest('hex');
}

function walkFiles(dir, predicate = () => true) {
	if (!existsSync(dir)) return [];
	const files = [];
	const walk = (current) => {
		for (const entry of readdirSync(current, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
			const full = join(current, entry.name);
			if (entry.isDirectory()) walk(full);
			else if (entry.isFile() && predicate(full)) files.push(full);
		}
	};
	walk(dir);
	return files;
}

function measureDir(relDir, predicate = () => true) {
	const fullDir = join(staticDir, relDir);
	const files = walkFiles(fullDir, predicate).map((full) => ({
		path: relative(staticDir, full).split('\\').join('/'),
		bytes: statSync(full).size
	}));
	return {
		bytes: files.reduce((sum, file) => sum + file.bytes, 0),
		file_count: files.length,
		files
	};
}

function mb(bytes) {
	return Math.round((bytes / MiB) * 10000) / 10000;
}

for (const dir of RETIRED_DIRS) {
	if (existsSync(join(staticDir, dir))) {
		issues.push(`retired panorama asset directory present: static/${dir}`);
	}
}

const visualFiles = walkFiles(staticDir, (full) => /\.(webp|png|jpe?g|avif|svg|woff2?|ttf|otf)$/i.test(full));
const visualTotalBytes = visualFiles.reduce((sum, file) => sum + statSync(file).size, 0);
if (visualTotalBytes > VISUAL_TOTAL_CAP_BYTES) {
	issues.push(
		`visual asset budget exceeded: ${visualTotalBytes} B > ${VISUAL_TOTAL_CAP_BYTES} B (15 MB)`
	);
}

const atlasV4 = join(staticDir, 'entity-workshop', 'entity-atlas-v4.webp');
if (!existsSync(atlasV4)) {
	issues.push('missing approved entity-workshop/entity-atlas-v4.webp');
} else if (sha256(atlasV4) !== APPROVED_ATLAS_V4_SHA256) {
	issues.push('entity-atlas-v4.webp sha256 drifted from approved #147 delivery');
}

const cards = measureDir('cards');
const fonts = measureDir('fonts');
const entityWorkshop = measureDir('entity-workshop');
const twinData = measureDir('twin');

const report = {
	schema: 'hydroindex.asset-budget-v2',
	ticket: 'HYDRO-REMOVE-AIORAMA-FIX-FOG-2026-12-29 (#131)',
	unit: { mb: 'MiB (1024*1024 bytes)' },
	groups: {
		cards: { ...cards, mb: mb(cards.bytes) },
		fonts: { ...fonts, mb: mb(fonts.bytes) },
		entity_workshop: { ...entityWorkshop, mb: mb(entityWorkshop.bytes) },
		twin_data: { ...twinData, mb: mb(twinData.bytes) }
	},
	visual_budget: {
		bytes: visualTotalBytes,
		mb: mb(visualTotalBytes),
		cap_mb: 15,
		cap_bytes: VISUAL_TOTAL_CAP_BYTES,
		file_count: visualFiles.length,
		within_cap: visualTotalBytes <= VISUAL_TOTAL_CAP_BYTES
	},
	retired_absent: RETIRED_DIRS.every((dir) => !existsSync(join(staticDir, dir))),
	approved_atlas_v4_sha256: APPROVED_ATLAS_V4_SHA256,
	issues
};

const summary = [
	'HydroIndex production static asset budget (exact on-disk bytes, MiB = 1048576 B)',
	`  cards: ${cards.bytes.toLocaleString('en-US')} B = ${mb(cards.bytes).toFixed(2)} MiB (${cards.file_count} files)`,
	`  fonts (OFL): ${fonts.bytes.toLocaleString('en-US')} B = ${mb(fonts.bytes).toFixed(2)} MiB (${fonts.file_count} files)`,
	`  entity-workshop: ${entityWorkshop.bytes.toLocaleString('en-US')} B = ${mb(entityWorkshop.bytes).toFixed(2)} MiB (${entityWorkshop.file_count} files)`,
	`  twin data: ${twinData.bytes.toLocaleString('en-US')} B = ${mb(twinData.bytes).toFixed(2)} MiB (${twinData.file_count} files)`,
	`  total visual assets (images + fonts): ${visualTotalBytes.toLocaleString('en-US')} B = ${mb(visualTotalBytes).toFixed(2)} MiB / 15 MB cap — ${visualTotalBytes <= VISUAL_TOTAL_CAP_BYTES ? 'PASS' : 'FAIL'}`,
	`  retired panorama dirs absent: ${RETIRED_DIRS.join(', ')} — ${report.retired_absent ? 'PASS' : 'FAIL'}`,
	`  entity-atlas-v4.webp sha256 locked — ${existsSync(atlasV4) && sha256(atlasV4) === APPROVED_ATLAS_V4_SHA256 ? 'PASS' : 'FAIL'}`,
	`  issues=${issues.length}`
];
for (const issue of issues) summary.push(`  ISSUE: ${issue}`);

console.log(summary.join('\n'));
console.log('\n--- JSON ---');
console.log(JSON.stringify(report, null, 2));
if (issues.length > 0) process.exit(1);
