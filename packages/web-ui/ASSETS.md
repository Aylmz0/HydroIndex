# HydroIndex web-ui static assets — provenance

This manifest covers every shipped file under `packages/web-ui/static/`.
`static/SHA256SUMS` is the byte-level inventory (hashes match the files on disk)
and `npm run asset-budget` enforces the 15 MB visual ceiling plus the approved
`entity-atlas-v4.webp` hash.

## Local OFL-1.1 fonts (`static/fonts/`)

| File | Role |
|---|---|
| `fraunces-latin.woff2`, `fraunces-latin-ext.woff2` | Display serif (Turkish ext) |
| `inter-400.woff2`, `inter-500.woff2`, `inter-600.woff2`, `inter-700.woff2` | Body fallback |
| `jetbrains-mono-400.woff2`, `jetbrains-mono-500.woff2`, `jetbrains-mono-600.woff2` | Tabular/mono |
| `bricolage-grotesque-latin.woff2`, `bricolage-grotesque-latin-ext.woff2` | Liquid Glass v4 body (`latin-ext` carries Turkish `ğĞşŞİ` and dotless `ı`) |
| `OFL-bricolage-grotesque.txt` | SIL Open Font License 1.1 text (Bricolage Grotesque) |
| `OFL-fraunces.txt` | SIL Open Font License 1.1 text (Fraunces) |
| `OFL-jetbrains-mono.txt` | SIL Open Font License 1.1 text (JetBrains Mono) |

SIL Open Font License 1.1; no remote font requests (strict `'self'` CSP).

## Habitat note cards (`static/cards/`, CC0-1.0)

- `cards/card-basin-geomorphology-pressures.webp`
- `cards/card-fish-zooplankton-benthos.webp`
- `cards/card-phytoplankton-macrophytes.webp`
- `cards/card-riparian-amphibians-birds.webp`

## Entity Workshop & Liquid Glass (`static/entity-workshop/`, CC0-1.0)

| File | Bytes | SHA-256 | Role |
|---|---:|---|---|
| `entity-workshop/entity-atlas-v4.webp` | 628,598 | `964f7ede9fef08734249d1fd9407c23039474e02c8bc55e727275d492b5a0828` | 2048×2048 8×8 Atlas v4, 64/64 pieces |
| `entity-workshop/entity-atlas-v4.json` | 92,688 | `b2bc917ba9531587c267b9bcb3faa2c554b77b91071094aa33f6737e2df4437a` | 64 entities, 6 guilds, `entity.uv` + CSS sprite positions, `evidence_policy` (43 ambient / 21 gated) |
| `entity-workshop/design-system-v3.json` | 16,796 | `421e429f7947e8b366955b6cfcda5eceea610f42374ff6f69bbd6737c1d063e1` | Nocturne Vitrine Atelier tokens |
| `entity-workshop/design-system-v4.json` | 12,540 | `d2358644d8a41ca3f6af43d00de077bbaec5327f2cda95d5027cb6c243112271` | Dual-theme Liquid Glass v4 tokens (Sunlit Aqua default / Deep Sapphire) with v4 atlas continuity anchor |
| `entity-workshop/entity-workshop-v1.json` | 19,899 | `c13254174670367335378b5ec021f8e88750ae8a7edef8f34e23b359d81fba77` | Legacy v1 workshop fixture |
| `entity-workshop/terrain-palettes-v1.json` | 76,095 | `112907e66def65f5a519bb8bbbd8f5978b64e956440e1ac836eb4618b8c65902` | Terrain palettes |

Shared Liquid Glass v4 styling:

- `src/lib/tokens-liquid-glass-v4.css` defines design tokens, local font
  declarations and theme variables.
- `src/lib/liquid-glass.css` provides shared surface, navigation, card, pill,
  drawer, table and route primitives plus compatibility aliases.
- Local OFL-1.1 font WOFF2 bundles remain byte-identical to their upstream
  releases; OFL license texts ship beside them under `static/fonts/` and are
  locked in `static/SHA256SUMS`.
- Font budget: `asset-budget` measures the license texts plus WOFF2s inside
  the 15 MB visual cap; zero remote fonts (strict `'self'` CSP).

## Digital twin data (`static/twin/`, CC0/project data)

`static/twin/` holds the 52 `lake-*.json` / `lake-*.twb` bundles,
`temporal-*.json` series and `manifest.json` served to `/ikiz/[id]`. These are
data artifacts, not panorama imagery.

## Budget

`npm run asset-budget` reports exact on-disk bytes for cards, fonts,
entity-workshop files and twin data, enforces the 15 MB visual-asset cap
(images + fonts), confirms retired `static/layers` / `static/textures` are
absent, and locks `entity-atlas-v4.webp` to its approved SHA-256.
