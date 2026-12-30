# HydroIndex

**Türkiye su ekosistemleri için kanıta dayalı bilgi ve analiz platformu.**

HydroIndex; göller, akarsular, barajlar, sulak alanlar ve denizler hakkındaki
bilimsel literatürü DergiPark OAI-PMH kayıtlarından derler; her ölçümü makale,
sayfa, alıntı ve çıkarım yöntemiyle birlikte saklar. Bu kayıtlardan tarayıcıda
çalışan bir atlas, su varlığı sayfaları, ekoloji rehberi ve 3B dijital ikiz
sahneleri üretir.

Canlı demo: https://hydroindex.yilmazcs.xyz

## English summary

HydroIndex is an evidence-backed knowledge and analysis platform for Turkish
water bodies. It harvests scientific literature metadata through OAI-PMH,
extracts source-located measurements (paper, page, quote, method), and serves
a static Svelte 5 frontend plus a read-only FastAPI panel: a map atlas,
water-body dossiers, comparison views, habitat/ecology guides and interactive
3D digital-twin scenes. Contradicting sources are kept side by side and never
averaged; every displayed number links back to its source sentence.

## Mimari

| Paket | Görev |
|---|---|
| `packages/miner/` | DergiPark OAI-PMH hasat hattı, PDF indirme ve Parquet dışa aktarım |
| `packages/core/` | Yapılandırma, alan modelleri, şemalar ve Türkçe katlama (`tr_fold`) |
| `packages/extract/` | Metin işleme, varlık tanıma, ölçüm ve habitat çıkarımı |
| `packages/normalize/` | Birim/zaman dönüşümü ve ortak kalite kapısı |
| `packages/temporal/` | Zamansal seri ve kırılma analizi |
| `packages/ecology/`, `packages/geometry/`, `packages/scenario/` | Ekoloji, geometri/dijital ikiz ve senaryo katmanları |
| `packages/content/`, `packages/offline/` | Kaynaklı içerik kayıtları ve çevrimdışı yayın çıktıları |
| `packages/web/` | Salt okunur FastAPI paneli (SQLite `mode=ro`) |
| `packages/web-ui/` | Svelte 5 + SvelteKit + MapLibre GL + Three.js statik ön yüz |
| `packages/verify/`, `verify/` | Lisans, belge, performans ve erişilebilirlik doğrulama kapıları |

Veri akışı: OAI-PMH üstverisi → aday makale seçimi → PDF sayfa ayrıştırma →
kanıtlı ölçüm/özellik çıkarımı → normalizasyon → SQLite/Parquet → salt okunur
API ve statik ön yüz.

## Kurulum

Gereksinimler: Python 3.14 ve Node.js 22+ (yalnızca ön yüz derlemesi için).

### Python (uv ile)

```bash
uv sync
```

### Python (pip ile)

```bash
pip install -r requirements.txt
```

### Ön yüz

```bash
cd packages/web-ui
npm ci
npm run build
```

### Sunum

```bash
# Panel (varsayılan olarak salt okunur SQLite kullanır)
uv run uvicorn hydroindex_web.app:app --port 8000

# Derlenmiş statik ön yüzü FastAPI üzerinden sunma
HYDROINDEX_SERVE_UI=1 uv run uvicorn hydroindex_web.app:app --port 8765
```

## Test ve doğrulama

```bash
make setup           # gerekirse: uv sync
make lint            # ruff
make test            # Python testleri
make verify          # lisans, belge, erişilebilirlik ve performans kapıları
make web-ui-typecheck
make web-ui-build

cd packages/web-ui
npm run check
npm run build
npm run asset-budget
npm run license-audit
npm run test:catalog && npm run test:depth && npm run test:evidence &&   npm run test:viewport && npm run test:ux && npm run test:copy &&   npm run test:twin && npm run test:assembler && npm run test:links &&   npm run test:design && npm run test:data
```

## Veri ve lisanslar

- Kaynak ölçüm ve habitat kayıtları DergiPark makalelerinden alıntılarıyla
  birlikte türetilir; her satır `paper_id`, `page_no`, `quote_span` ve
  `extraction_method` taşır.
- Sınır ve hidrografi verileri: HydroLAKES (CC-BY-4.0), OpenStreetMap
  katkıları (ODbL), Copernicus DEM GLO-30, ESA WorldCover 2021 (CC-BY-4.0) ve
  GLOBathy (CC0-1.0 / CC-BY-4.0).
- Tür ve gözlem verileri: GBIF (CC0-1.0 / CC-BY-4.0).
- Gömülü yazı tipleri: Fraunces, Bricolage Grotesque, JetBrains Mono, Inter
  ve Source Sans 3 — SIL Open Font License 1.1 (lisans metinleri
  `packages/web/src/hydroindex_web/static/fonts/` ve
  `packages/web-ui/static/fonts/` altındadır).
- Üçüncü taraf JavaScript kütüphaneleri (MapLibre GL, Three.js, Lucide,
  ECharts, Leaflet, PDF.js, axe-core) `packages/web-ui/package.json` ve
  `packages/web/src/hydroindex_web/static/` altındaki lisans defterlerinde
  listelenir.
- Statik görsel/ses varlıklarının kökeni ve SHA-256 envanteri
  `packages/web-ui/ASSETS.md`, `packages/web-ui/static/SHA256SUMS` ve
  `packages/web/src/hydroindex_web/static/habitat/plates/ASSETS.md`
  dosyalarındadır.
