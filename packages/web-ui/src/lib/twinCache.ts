/**
 * Bounded LRU cache for decoded digital-twin lake bundles.
 *
 * Deep-module contract: callers only see `get`, `set`, `has`, `size`, `keys`,
 * `clear` and `stats`. Eviction is deterministic (least-recently-used first)
 * and always releases the evicted entry's decoded grid buffers so switching
 * between lakes never preloads all 52 bundles or retains stale Float32Array
 * grids in memory. Pure and DOM-free for Node tests.
 */

import type {
	DecodedTwinGrids,
	TwinBundle,
	TwinLegoRecipe
} from './twinSchema.ts';

export const TWIN_CACHE_DEFAULT_MAX_ENTRIES = 2;
export const TWIN_CACHE_MAX_ENTRIES = 3;

export interface TwinCacheEntry {
	bodyId: number;
	bundle: TwinBundle;
	grids: DecodedTwinGrids;
	source: 'api' | 'static';
	recipe?: TwinLegoRecipe | null;
}

export interface TwinCacheStats {
	hits: number;
	misses: number;
	evictions: number;
	entries: number;
}

export interface TwinCache {
	get(bodyId: number): TwinCacheEntry | undefined;
	set(entry: TwinCacheEntry): TwinCacheEntry | null;
	has(bodyId: number): boolean;
	size(): number;
	keys(): number[];
	clear(): TwinCacheEntry[];
	stats(): TwinCacheStats;
}

/** Explicitly drop every typed-array reference held by a decoded grid set. */
export function releaseTwinGrids(grids: DecodedTwinGrids): void {
	if (!grids) return;
	grids.elevationsM = new Float32Array(0);
	grids.depthsM = new Float32Array(0);
	grids.shoreMask = new Uint8Array(0);
	grids.worldcover = new Uint8Array(0);
	grids.width = 0;
	grids.height = 0;
	grids.waterElevationM = 0;
	grids.reliefAboveWaterM = 0;
	grids.nodataCellsFilled = 0;
}

function assertBodyId(bodyId: number): void {
	if (!Number.isInteger(bodyId) || bodyId <= 0) {
		throw new RangeError('twin cache: bodyId must be a positive integer');
	}
}

function assertEntry(entry: TwinCacheEntry): void {
	assertBodyId(entry.bodyId);
	if (!entry.bundle || entry.bundle.water_body_id !== entry.bodyId) {
		throw new Error('twin cache: entry bundle does not match bodyId');
	}
	if (!entry.grids) throw new Error('twin cache: entry grids are required');
}

/**
 * Create a bounded LRU cache (2–3 entries by default; larger caps are rejected
 * so the single-lake memory budget cannot silently drift).
 */
export function createTwinCache(
	maxEntries: number = TWIN_CACHE_DEFAULT_MAX_ENTRIES
): TwinCache {
	if (!Number.isInteger(maxEntries) || maxEntries < 1 || maxEntries > TWIN_CACHE_MAX_ENTRIES) {
		throw new RangeError(
			`twin cache: maxEntries must be an integer in 1..${TWIN_CACHE_MAX_ENTRIES}`
		);
	}
	const entries = new Map<number, TwinCacheEntry>();
	let hits = 0;
	let misses = 0;
	let evictions = 0;

	function touch(bodyId: number): void {
		const existing = entries.get(bodyId);
		if (!existing) return;
		entries.delete(bodyId);
		entries.set(bodyId, existing);
	}

	function evictOne(): TwinCacheEntry | null {
		const oldest = entries.keys().next();
		if (oldest.done) return null;
		const evicted = entries.get(oldest.value);
		if (!evicted) return null;
		entries.delete(oldest.value);
		releaseTwinGrids(evicted.grids);
		evictions += 1;
		return evicted;
	}

	return {
		get(bodyId: number): TwinCacheEntry | undefined {
			assertBodyId(bodyId);
			const entry = entries.get(bodyId);
			if (!entry) {
				misses += 1;
				return undefined;
			}
			hits += 1;
			touch(bodyId);
			return entry;
		},
		set(entry: TwinCacheEntry): TwinCacheEntry | null {
			assertEntry(entry);
			if (entries.has(entry.bodyId)) {
				entries.delete(entry.bodyId);
				entries.set(entry.bodyId, entry);
				return null;
			}
			entries.set(entry.bodyId, entry);
			let evicted: TwinCacheEntry | null = null;
			while (entries.size > maxEntries) {
				const next = evictOne();
				if (!next) break;
				evicted = next;
			}
			return evicted;
		},
		has(bodyId: number): boolean {
			assertBodyId(bodyId);
			return entries.has(bodyId);
		},
		size(): number {
			return entries.size;
		},
		keys(): number[] {
			// LRU (oldest) -> MRU (newest)
			return [...entries.keys()];
		},
		clear(): TwinCacheEntry[] {
			const cleared = [...entries.values()];
			for (const entry of cleared) releaseTwinGrids(entry.grids);
			entries.clear();
			return cleared;
		},
		stats(): TwinCacheStats {
			return { hits, misses, evictions, entries: entries.size };
		}
	};
}
