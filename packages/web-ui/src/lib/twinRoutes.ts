/**
 * Shared default-route resolution for water bodies (issue #113).
 *
 * One cached `/twin/manifest.json` fetch backs every surface that links to a
 * water body: flagship home cards, the map dive, the quick picker, atlas
 * overview/compare tables and the `/sular/[id]` title card. Twin-enabled ids
 * open `/ikiz/{id}`; every other body (and any manifest failure) degrades to
 * `/sular/{id}` so links never point at a missing bundle.
 */

import {
	TWIN_ARCHETYPES,
	parseTwinCatalog,
	type TwinArchetype,
	type TwinCatalog
} from './twinSchema.ts';

const TWIN_MANIFEST_URL = '/twin/manifest.json';

let cachedCatalog: Promise<TwinCatalog | null> | null = null;

/**
 * Resolve the primary href for a water body from the twin manifest id set.
 *
 * Args:
 *   id: Water body id from the read-only API.
 *   twinIdSet: Ids present in `/twin/manifest.json`, or null when unavailable.
 *
 * Returns:
 *   `/ikiz/{id}` for twin-enabled positive integer ids, otherwise `/sular/{id}`.
 */
export function waterBodyDefaultHref(
	id: number,
	twinIdSet: ReadonlySet<number> | null | undefined
): string {
	if (Number.isInteger(id) && id > 0 && twinIdSet?.has(id)) return `/ikiz/${id}`;
	return `/sular/${id}`;
}

async function fetchDefaultTwinCatalog(
	fetchImpl: typeof fetch
): Promise<TwinCatalog | null> {
	try {
		const response = await fetchImpl(TWIN_MANIFEST_URL, {
			headers: { accept: 'application/json' }
		});
		if (!response.ok) return null;
		return parseTwinCatalog(await response.json());
	} catch {
		return null;
	}
}

/**
 * Load the static twin catalog once through a cached promise.
 *
 * A failed fetch or invalid manifest resolves to null (never throws) and
 * clears the cache so a later call can retry; callers fall back to `/sular/`.
 *
 * Args:
 *   fetchImpl: Fetch implementation (injectable for Node tests).
 *
 * Returns:
 *   Parsed twin catalog, or null when the manifest is unavailable.
 */
export function loadDefaultTwinCatalog(
	fetchImpl: typeof fetch = fetch
): Promise<TwinCatalog | null> {
	if (!cachedCatalog) {
		let promise: Promise<TwinCatalog | null>;
		promise = fetchDefaultTwinCatalog(fetchImpl).then((catalog) => {
			if (catalog === null && cachedCatalog === promise) cachedCatalog = null;
			return catalog;
		});
		cachedCatalog = promise;
	}
	return cachedCatalog;
}

/**
 * Load the set of water-body ids that have a published digital twin.
 *
 * Args:
 *   fetchImpl: Fetch implementation (injectable for Node tests).
 *
 * Returns:
 *   Readonly id set; an empty set when the manifest cannot be loaded.
 */
export async function loadTwinIdSet(
	fetchImpl: typeof fetch = fetch
): Promise<ReadonlySet<number>> {
	const catalog = await loadDefaultTwinCatalog(fetchImpl);
	if (!catalog) return new Set<number>();
	return new Set(catalog.lakes.map((lake) => lake.water_body_id));
}

/**
 * Count catalog twins per archetype, always including all five keys.
 *
 * Args:
 *   catalog: Parsed twin catalog from `/twin/manifest.json`.
 *
 * Returns:
 *   Counts keyed by `lake`, `reservoir`, `wetland`, `river` and `sea`.
 */
export function countTwinsByArchetype(catalog: TwinCatalog): Record<TwinArchetype, number> {
	const counts: Record<TwinArchetype, number> = {
		lake: 0,
		reservoir: 0,
		wetland: 0,
		river: 0,
		sea: 0
	};
	for (const lake of catalog.lakes) {
		const archetype = (lake.archetype ?? 'lake') as TwinArchetype;
		counts[archetype] = (counts[archetype] ?? 0) + 1;
	}
	return counts;
}

/**
 * Parse the optional `?archetype=` filter value for `/ikiz`.
 *
 * Args:
 *   value: Raw query-string value.
 *
 * Returns:
 *   A known twin archetype, or null for missing/unknown values (fail closed).
 */
export function parseTwinArchetypeFilter(
	value: string | null | undefined
): TwinArchetype | null {
	if (!value) return null;
	return (TWIN_ARCHETYPES as readonly string[]).includes(value)
		? (value as TwinArchetype)
		: null;
}

/** Reset the cached manifest promise; used by unit tests between fetch mocks. */
export function resetTwinManifestCache(): void {
	cachedCatalog = null;
}
