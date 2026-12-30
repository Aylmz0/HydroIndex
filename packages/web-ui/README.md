# HydroIndex Web UI

**Svelte 5 + SvelteKit (`@sveltejs/adapter-static`) + MapLibre GL + Three.js.**
SvelteKit emits `dist/`; FastAPI serves it when `HYDROINDEX_SERVE_UI=1` (no
Node runtime is needed in production). `/sular/[id]` renders the scientific
dossier with a semantic hero, KPI/chart strip, habitat guide and evidence
drawer; `/ikiz/[id]` hosts the Three.js digital-twin stage.

Direct runtime dependencies are FOSS only: `maplibre-gl` (BSD-3-Clause),
`three` (MIT), `@lucide/svelte` (ISC). Static provenance lives in `ASSETS.md`
and `static/SHA256SUMS`; fonts are local OFL-1.1 WOFF2 files.

## Run / build

```sh
cd packages/web-ui
npm ci
npm run build       # adapter-static output -> dist/
npm run check       # svelte-check
npm run license-audit
npm run asset-budget
npm run preview     # standalone static server (local convenience only)
```

## Servers and checks

Production serving is FastAPI, never Node. With `HYDROINDEX_SERVE_UI=1` the
panel serves `dist/` at `/`, `/ikiz`, `/harita`, `/atlas`, `/karsilastir`,
`/sular/{id}`. Setting `HYDROINDEX_SERVE_UI=0` restores the Jinja routes.

```sh
# from the repository root, against the real database:
HYDROINDEX_DB=/path/to/HydroIndex.sqlite HYDROINDEX_SERVE_UI=1 \
  uv run uvicorn hydroindex_web.app:app --port 8765
cd packages/web-ui && HYDROINDEX_BASE_URL=http://127.0.0.1:8765 npm run verify:prod
```

`verify:prod` is the Playwright production-like verification (1440×900
desktop and 390×844 DPR2 mobile/touch) against the FastAPI-served build. It
checks strict hashed CSP, zero console/network/CSP errors, semantic
`/sular/[id]` hero and evidence drawer, 44px targets and axe WCAG 2.2
critical/serious findings.

Unit suites:

```sh
npm run test:catalog
npm run test:depth
npm run test:evidence
npm run test:viewport
npm run test:ux
npm run test:copy
npm run test:twin
npm run test:assembler
npm run test:links
npm run test:design
npm run test:data
```

Environment options:

- `HYDROINDEX_BASE_URL` (default `http://127.0.0.1:8765`)
- `HYDROINDEX_SHOT_DIR` (defaults to a gitignored screenshots directory under packages/web-ui)
- `HYDROINDEX_SHOT_PREFIX` (default `g4`; files `g4-*.png`)
- `HYDROINDEX_REPORT_JSON` optional metrics JSON dump
- `HYDROINDEX_SERVE_UI`, `HYDROINDEX_WEB_UI_DIR`, `HYDROINDEX_PREVIEW_UI`
  for FastAPI static serving
- `HYDROINDEX_DB` for the read-only SQLite path

Note: FastAPI hashes inline SvelteKit bootstrap scripts at app import time;
restart the server after `npm run build` or strict CSP intentionally blocks
the new shell.

## Routes & data

- `/` — Keşfet: Liquid Glass hero, 52-twin manifest archetype strip, flagship
  cards linking `/ikiz/{id}` (fallback `/sular/{id}` when manifest fails),
  embedded filtered MapLibre map and evidence preview card.
- `/ikiz`, `/ikiz/[id]` — digital-twin catalog and Three.js terraced diorama
  (`static/twin/**`, `static/entity-workshop/**`).
- `/harita`, `/atlas`, `/karsilastir` — full MapLibre atlas, coverage
  overview and multi-lake comparison.
- `/sular/[id]` — water-body detail: real `/api/v1/water-bodies/{id}` data,
  semantic hero with honest depth-axis summary, `Dijital ikizi aç →`,
  `Karşılaştır →` and `#veri`, followed by `LakeKpiStrip`, `LakeCharts`,
  `HabitatGuide`, collapsed `Teknik & Kanıt Detayları` and `EvidenceDrawer`
  with validated DergiPark PDF/article links (`file:///` rejected).
