# HydroIndex agent contract

## 1. North Star

HydroIndex is an evidence-backed knowledge and analysis platform for Turkish water bodies: every displayed number stays tied to its source sentence (paper, page, quote, extraction method), and contradicting sources remain visible side by side, never averaged.

## 2. Project invariants and boundaries

- **Frontend stack is fixed:** Svelte 5 + SvelteKit (`@sveltejs/adapter-static`) + MapLibre GL + Three.js, bundled by Vite under `packages/web-ui/`. No React in runtime or dev dependencies; `npm run license-audit` rejects React and non-allowlisted licenses, and `make verify` runs the repository license and docs gates.
- **No Node runtime in production:** SvelteKit emits static `packages/web-ui/dist/`; FastAPI (`packages/web/src/hydroindex_web/app.py`) serves it only when `HYDROINDEX_SERVE_UI=1`, otherwise the Jinja routes remain the fallback. Run Node/Vite builds only locally or in CI.
- **Local fonts and strict CSP:** fonts are bundled OFL-1.1 WOFF2 files under `packages/web-ui/static/fonts/` and `packages/web/src/hydroindex_web/static/fonts/`; no remote font requests. The CSP allows `'self'`, filtered Esri tiles where configured, and exact sha256 hashes of SvelteKit inline bootstrap scripts — never add `'unsafe-inline'` or `eval` to `script-src`. Restart FastAPI after rebuilding `dist/` because hashes are computed at import time.
- **Read-only large datasets:** `data/HydroIndex.sqlite`, `data/gold/`, harvested PDFs and Parquet exports are gitignored operational inputs and never committed, copied or edited by a worktree. When a local gate needs the database, temporarily symlink `data/HydroIndex.sqlite` from the primary checkout and remove the link before handoff.
- **FOSS-only runtime and asset budgets:** Python and JavaScript runtime dependencies stay in the MIT/Apache-2.0/BSD/ISC family (GPL/AGPL/SSPL rejected; explicit SciPy runtime-library exception is recorded in `packages/verify/src/hydroindex_verify/licenses.py`). Direct web-ui dependencies are registered there; shipped static files are locked by `packages/web-ui/static/SHA256SUMS`, provenance notes in `packages/web-ui/ASSETS.md`, and the 15 MB visual cap plus approved atlas hash in `packages/web-ui/scripts/asset-budget.mjs`.
- **Scientific honesty:** never fabricate, average or merge conflicting measurements; every extracted row keeps `paper_id`, `page_no`, `quote_span` and `extraction_method`; quotes stay verbatim; outliers are disclosed, not hidden; absent data is never rendered as zero.
- **Visitor copy:** Turkish is the default locale with full TR/EN i18n under `packages/web-ui/src/lib/i18n/`. Visitor-facing UI never shows internal jargon (`paper_id`, `HydroLAKES`, raw `snake_case` tokens).
- **Read-only serving:** the SQLite panel opens the database with `mode=ro`; live writes belong to the mining/extraction pipeline, not the web app.
- **No secrets in the repository:** tokens, credentials, personal data and account identifiers never enter docs, tests, fixtures or memory files.
- Generic engineering rules live in `~/orca-fleet/docs/standards/engineering.md`; git push/PR/merge/tag authority follows the fleet contract (`~/orca-fleet/config/shared/fleet-core.md` and the active role `SOUL.md`), not this file.

## 3. Verification gate and architecture entry

Run synchronously in the foreground before a PR; a change ships with the test that would have caught it. Python 3.14 via `uv sync`; Node 22+ only for web-ui local/CI work.

```bash
make lint     # ruff check + ruff format --check over packages/
make test     # pytest packages -q
make verify   # licenses + docs gates, writes verification/sbom.json
```

`make verify-db` checks `data/HydroIndex.sqlite` against the recorded sha256 (needs the temporary read-only symlink); `make verify-gold`, `make a11y` and `make perf` cover their named gates.

Web-ui gate (from `packages/web-ui/`):

```bash
npm ci
npm run check
npm run build
npm run asset-budget
npm run license-audit
for t in catalog depth evidence viewport ux copy twin assembler links design data cache i18n layout hud seasons; do npm run "test:$t"; done
```

Production-like Playwright gates run against the built `dist/` served by FastAPI with `HYDROINDEX_SERVE_UI=1` (never dev mode):

```bash
HYDROINDEX_DB=/path/to/HydroIndex.sqlite HYDROINDEX_SERVE_UI=1 \
  uv run uvicorn hydroindex_web.app:app --port 8765
cd packages/web-ui
HYDROINDEX_BASE_URL=http://127.0.0.1:8765 npm run verify:prod
HYDROINDEX_BASE_URL=http://127.0.0.1:8765 npm run verify:perf
HYDROINDEX_BASE_URL=http://127.0.0.1:8765 npm run verify:i18n
```

If a gate cannot run, report the exact command and error; never lower a threshold to make it pass.

### Architecture map

- `packages/miner/` — DergiPark OAI-PMH harvest, PDF download, Parquet export.
- `packages/core/` — config, field models, schemas, Turkish folding (`tr_fold`), matching.
- `packages/extract/` — page parsing, entity/measurement/habitat extraction and audits.
- `packages/normalize/` — unit/time conversion and shared quality gates.
- `packages/temporal/` — time-series and break analysis.
- `packages/ecology/`, `packages/geometry/`, `packages/scenario/` — ecology, geometry/digital-twin, scenario layers.
- `packages/content/`, `packages/offline/` — sourced content records and offline publishing artifacts.
- `packages/web/` — read-only FastAPI panel, `/api/v1/*`, static mounts and CSP middleware.
- `packages/web-ui/` — SvelteKit routes `src/routes/{,harita,atlas,karsilastir,ikiz,sular/[id]}`, `src/lib/twin*`, `src/lib/i18n/`, `static/` provenance assets.
- `packages/verify/` — license, docs, backup, accessibility and performance verification CLI.
- `Makefile` — canonical Python gates and web-ui shortcuts; `README.md` — product and setup overview.

## 4. Where detail lives

| Topic | Read |
|---|---|
| Issue tracker workflow | `docs/agents/issue-tracker.md` |
| Triage and fleet labels | `docs/agents/triage-labels.md` |
| Domain vocabulary and decisions | `docs/agents/domain.md` → `GLOSSARY.md`, `docs/adr/README.md` |
| Product overview and setup | `README.md` |
| Frontend build, routes and verification | `packages/web-ui/README.md`, `packages/web-ui/package.json` |
| Static asset provenance and budgets | `packages/web-ui/ASSETS.md`, `packages/web-ui/static/SHA256SUMS` |
| Font licenses and ledgers | `packages/web/src/hydroindex_web/static/fonts/LICENSES.md`, `packages/web/src/hydroindex_web/static/habitat/plates/ASSETS.md` |
| Miner pipeline contracts | `packages/miner/README.md` |
| Current work | GitHub issues via `docs/agents/issue-tracker.md` |
