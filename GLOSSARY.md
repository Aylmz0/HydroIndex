# HydroIndex Glossary

Core domain terms used across the Python pipeline and the Svelte frontend.
Each term is grounded in the current code and product docs.

- **Observation / measurement**: a normalized source-located fact extracted from
  a paper, including `paper_id`, `page_no`, `quote_span`, `extraction_method`,
  value/unit and confidence. Rows are grouped by property and unit, never
  silently merged.
- **Conflict group (contradiction group)**: measurement rows that share a
  `property_key` + `unit_si` scope and disagree on canonical value. The UI shows
  compatible and conflicting counts separately (`packages/web-ui/src/lib/evidence.ts`).
- **Evidence chain**: the trace from a displayed number or habitat claim back to
  its source: source label (DergiPark or GBIF), paper id, page, verbatim quote,
  extraction method and validated PDF/article link.
- **Water body**: the canonical lake, reservoir, wetland, river or sea entity
  with name, basin, archetype, geometry and evidenced depth.
- **Scene archetype**: one of `lake`, `soda_lake`, `reservoir`, `wetland`,
  `river`, `sea` (`packages/web-ui/src/lib/catalog.ts`).
- **Digital twin / twin bundle**: a `lake-twin-bundle/1` payload (`*.json` /
  `*.twb` under `packages/web-ui/static/twin/`) describing a water body's
  staged diorama, entities, terrain and evidence; parsed strictly at the loader
  boundary by `packages/web-ui/src/lib/twinSchema.ts`.
- **Provenance**: the source kind attached to a twin or catalog value —
  `observation`, `geospatial_measured`, `geospatial_modeled` or `simulated`.
- **Entity Workshop**: the curated 64-entity atlas (6 guilds, evidence-gated
  fauna) in `packages/web-ui/static/entity-workshop/entity-atlas-v4.*`.
- **Habitat guide**: the evidence-backed habitat panel grouping `env:*`,
  `feature:*`, `trait:*` and `taxon:*` entities for a water body.
- **Seasons**: the four-season twin contract (`spring`, `summer`, `autumn`,
  `winter`) defined in `packages/web-ui/src/lib/twinAssembler.ts` and
  `packages/web-ui/src/lib/twinSeasons.ts`.
- **Catalog**: deterministic seven-slot visual catalog (`hydroindex.catalog`,
  `0.1.0-draft`) generated and validated in `packages/web-ui/src/lib/catalog.ts`.
- **Gold**: curated reference fixtures and manifests under `data/gold/` used by
  water-body and habitat verification gates (for example `data/gold/habitat/`).
- **Flagship**: a curated showcase water body surfaced on the home and atlas
  overviews and used as the primary Playwright verification set.

Update this file when a domain term changes meaning or a new invariant-bearing
term appears in code, API labels or UI copy.
