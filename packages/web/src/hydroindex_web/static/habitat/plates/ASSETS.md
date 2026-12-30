# Habitat plate and font provenance

Static visual plates and local fonts bundled with the HydroIndex web panel.
Runtime serves every asset from the same origin; there are no CDN or external
font requests.

## WebP plates (`static/habitat/plates/`, CC0-1.0)

| File | Bytes |
|---|---|
| hero-basin-overview.webp | 99758 |
| layer-1-aquatic-depth.webp | 53382 |
| layer-2-riparian-reedbed.webp | 97016 |
| layer-3-terrestrial-basin.webp | 105822 |
| card-phytoplankton-macrophytes.webp | 36908 |
| card-fish-zooplankton-benthos.webp | 44270 |
| card-riparian-amphibians-birds.webp | 42758 |
| card-basin-geomorphology-pressures.webp | 37662 |

## OFL-1.1 fonts (`static/fonts/`, Fraunces/Inter/JetBrains Mono)

| File | Bytes | SHA-256 |
|---|---|---|
| fraunces-latin-ext.woff2 | 59388 | a2930b27d13a228bd9ab6a49269b5f800237892ad560cb9dd7fab01b1620f88e |
| fraunces-latin.woff2 | 67304 | 7234ed860a9cc83045413c4faee63c960a8f2d1917adcf728119307d56e0d783 |
| inter-400.woff2 | 23664 | 8909904ab6c872eb994093482a88a28eca2cd95912d7b6fecd72103b0dc07edc |
| inter-500.woff2 | 24272 | f3779f1efccc4bdcdf9c0a02ab95bf6bd092ed09c48c08cedc725889edd1d19f |
| inter-600.woff2 | 24452 | f9a06e79cd3a2a20951c0f0e28f66dd0e6d3fda73911d640a2125c8fcb78f21a |
| inter-700.woff2 | 24356 | 6f56409fd3d64bb85f7d070bce20749db2d66b6d63cec586cc22d1c761be2491 |
| jetbrains-mono-400.woff2 | 21168 | 14425ba9c695763c1547f48a206b7aa60350a33ae23de09f0407877f3fcd89eb |
| jetbrains-mono-500.woff2 | 21832 | cb182feeed4d798ff6961d3c79f7026279448fca0676438aaecb21f3fc39553a |
| jetbrains-mono-600.woff2 | 21860 | 400c6bfda18d5d14acad1c15d6dcb9f8e13c015e7286317e0b9a482539bef147 |

Bundle impact: plates 517576 B + fonts 288296 B = 805872 B added
(fonts are loaded lazily via local CSS `@font-face`; plates via lazy `<img>`).
