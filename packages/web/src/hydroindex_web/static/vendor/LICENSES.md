# Web panel vendor assets

Yerel varlıklar sürüm sabitliği ve paketlenen dosyaların çevrimdışı sunumu için tutulur. Harita tile istekleri ağ gerektirir. Dosyalar elle düzenlenmez; yeni sürüm yeni hash ile kaydedilir.

| Dosya | Sürüm | Kaynak | Lisans | SHA-256 |
|---|---|---|---|---|
| `htmx.min.js` | 2.0.4 | https://unpkg.com/htmx.org@2.0.4/dist/htmx.min.js (repo kopyası: `packages/miner/static/vendor/htmx.min.js`) | BSD-2-Clause — https://github.com/bigskysoftware/htmx/blob/master/LICENSE | `e209dda5c8235479f3166defc7750e1dbcd5a5c1808b7792fc2e6733768fb447` |
| `leaflet.js` | 1.9.4 | https://unpkg.com/leaflet@1.9.4/dist/leaflet.js | BSD-2-Clause — https://github.com/Leaflet/Leaflet/blob/main/LICENSE | `db49d009c841f5ca34a888c96511ae936fd9f5533e90d8b2c4d57596f4e5641a` |
| `leaflet.css` | 1.9.4 | https://unpkg.com/leaflet@1.9.4/dist/leaflet.css | BSD-2-Clause — https://github.com/Leaflet/Leaflet/blob/main/LICENSE | `a7837102824184820dfa198d1ebcd109ff6d0ff9a2672a074b9a1b4d147d04c6` |
| `echarts.min.js` | 5.5.0 | https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js | Apache-2.0 — https://github.com/apache/echarts/blob/master/LICENSE | `42f8329d989b6f6539dd2b15bbdf0d82025762ac112fbb60dc57b27d7bcf3946` |
| `axe.min.js` | 4.10.2 | https://cdn.jsdelivr.net/npm/axe-core@4.10.2/axe.min.js | MPL-2.0 — https://github.com/dequelabs/axe-core/blob/develop/LICENSE | `b511cd9dec01c76f4b2ad1723b66b6db37d4c2eb4ed199076e1829d9ee7b75e3` |
| `pdfjs/pdf.mjs` | 6.5.438 | npm `pdfjs-dist@6.5.438`; tarball SHA-256 `7461aefcd27c4ef0dd76f9ca5760f09466eb6b3f934432670c12132e7b3d6faa` | Apache-2.0 — https://github.com/mozilla/pdf.js/blob/master/LICENSE | `cbabeebf4df66f3fe736f2fa2792d332e019a878b0aa88d5e2be17d439079de4` |
| `pdfjs/pdf.worker.mjs` | 6.5.438 | npm `pdfjs-dist@6.5.438`; tarball SHA-256 `7461aefcd27c4ef0dd76f9ca5760f09466eb6b3f934432670c12132e7b3d6faa` | Apache-2.0 — https://github.com/mozilla/pdf.js/blob/master/LICENSE | `43710009ea26bfbcb615524946e46e3aaf8ad927514f5e465e8ff6d18044ffe9` |
| `pdfjs/LICENSE` | 6.5.438 | npm `pdfjs-dist@6.5.438`; tarball SHA-256 `7461aefcd27c4ef0dd76f9ca5760f09466eb6b3f934432670c12132e7b3d6faa` | Apache-2.0 — https://github.com/mozilla/pdf.js/blob/master/LICENSE | `0d542e0c8804e39aa7f37eb00da5a762149dc682d7829451287e11b938e94594` |
| `pdfjs/SHA256SUMS` | 6.5.438 | npm `pdfjs-dist@6.5.438`; tarball SHA-256 `7461aefcd27c4ef0dd76f9ca5760f09466eb6b3f934432670c12132e7b3d6faa` | Apache-2.0 — https://github.com/mozilla/pdf.js/blob/master/LICENSE | `799f1db0496628313015cb9f97a8ef0e61b2a3ac7dc68de68d59cd5f292ee05b` |

Not: `pdfjs/` altındaki `cmaps/`, `standard_fonts/` ve `wasm/` dosyalarının tamamı `pdfjs/SHA256SUMS` envanterinde tek tek kayıtlıdır; `make verify-licenses` bu envanteri ve dosya hash'lerini doğrular. `pdf.mjs` ile `pdf.worker.mjs` aynı tarball'dan geldiği için sürümleri birebir aynıdır.

Not: `axe.min.js` yalnızca erişilebilirlik denetiminde kullanılır; üretim sayfalarına eklenmez. MPL-2.0 dosya bazlı bir lisanstır ve çalışma zamanı bağımlılığı değildir.

Not: Leaflet'in varsayılan marker görselleri kullanılmaz; harita `L.circleMarker` + `L.canvas` ile çalışır.
