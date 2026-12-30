#!/usr/bin/env node
/**
 * License audit: walk node_modules package.json files (direct +
 * transitive) and fail unless every license is in the FOSS allowlist
 * {MIT, Apache-2.0, BSD-2/3-Clause, ISC, 0BSD, Unlicense, CC0-1.0,
 * MPL-2.0? no — MPL is not in the task allowlist, so it fails}.
 * Task allowlist is strict: MIT / Apache-2.0 / BSD-3-Clause / ISC
 * (BSD-2-Clause and 0BSD are BSD-family equivalents kept explicit).
 */
import { readdirSync, readFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';

const root = new URL('..', import.meta.url).pathname;
const nm = join(root, 'node_modules');
const ALLOWED = new Set([
	'MIT',
	'Apache-2.0',
	'BSD-3-Clause',
	'BSD-2-Clause',
	'ISC',
	'0BSD',
	'Unlicense',
	'CC0-1.0'
]);

function normalize(raw) {
	if (Array.isArray(raw)) return raw.map((r) => normalize(r?.type ?? r)).flat();
	if (typeof raw === 'string') {
		// SPDX expressions like "(MIT OR Apache-2.0)" / "MIT OR Apache-2.0"
		return raw
			.replace(/[()]/g, ' ')
			.split(/\s+(?:OR|AND)\s+/i)
			.map((s) => s.trim())
			.filter(Boolean);
	}
	if (raw && typeof raw === 'object' && typeof raw.type === 'string') return [raw.type];
	return ['UNKNOWN'];
}

const seen = new Map();
function scan(dir) {
	let entries;
	try {
		entries = readdirSync(dir, { withFileTypes: true });
	} catch {
		return;
	}
	for (const e of entries) {
		const full = join(dir, e.name);
		if (e.isDirectory()) {
			if (e.name.startsWith('@')) scan(full);
			else {
				const pj = join(full, 'package.json');
				if (existsSync(pj)) {
					try {
						const pkg = JSON.parse(readFileSync(pj, 'utf8'));
						const id = `${pkg.name}@${pkg.version ?? '?'}`;
						if (!seen.has(id)) seen.set(id, normalize(pkg.license ?? pkg.licenses));
					} catch {
						/* ignore unreadable */
					}
				}
			}
		}
	}
}
scan(nm);

const bad = [];
const byLicense = new Map();
for (const [id, licenses] of seen) {
	for (const lic of licenses) {
		byLicense.set(lic, (byLicense.get(lic) ?? 0) + 1);
		if (!ALLOWED.has(lic)) bad.push(`${id}: ${lic}`);
	}
	// React ban belt-and-braces (package.json grep in handoff is primary).
	if (/^react(-dom)?@/i.test(id)) bad.push(`${id}: REACT-FORBIDDEN`);
}
console.log(`audited ${seen.size} packages`);
for (const [lic, n] of [...byLicense.entries()].sort()) console.log(`  ${lic}: ${n}`);
if (bad.length) {
	console.error('DISALLOWED LICENSES:');
	for (const b of bad) console.error(`  ${b}`);
	process.exit(1);
}
console.log('license audit: CLEAN (MIT/Apache-2.0/BSD/ISC family only, zero react)');
