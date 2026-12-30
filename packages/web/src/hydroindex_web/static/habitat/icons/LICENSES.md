# Habitat simge kütüphanesi lisans ve stil defteri

Bu dizindeki kaynak SVG dosyaları elle düzenlenebilir **Stil (b) yarı gerçekçi** vektör öğeleridir. Atlas çıktısı (`../habitat-atlas.svg` ve `../habitat-atlas.manifest.json`) üretilmiş çıktıdır, elle düzenlenmez.

## Lisans ve SHA-256 defteri

| Dosya | Sürüm | Kaynak | Lisans | SHA-256 |
|---|---|---|---|---|
| `algae.svg` | 3.0.0 | HydroIndex (yerel özgün vektör) | CC0-1.0 | `c3e7a63578bfea9806115bbc01b5898d7699df7cd1dabb409ccd2a5fe8367554` |
| `bird.svg` | 3.0.0 | HydroIndex (yerel özgün vektör) | CC0-1.0 | `0044c2ae5eb6ad715fb43101d4062f82c467c688e0e7ec06ecd8cc33a6c5fdb0` |
| `buoy.svg` | 3.0.0 | HydroIndex (yerel özgün vektör) | CC0-1.0 | `f8fd3f6ae8234efb1791353c3efa3e0ea746d4c382cf26acdaaa3892e6f66cc4` |
| `conifer.svg` | 3.0.0 | HydroIndex (yerel özgün vektör) | CC0-1.0 | `adb490c6c12e9f635bff7826382916367f147bef0bca9122b2df17ed9487fe36` |
| `fish.svg` | 3.0.0 | HydroIndex (yerel özgün vektör) | CC0-1.0 | `fc6ea8d4bc349383dc396a6e82987a758d82725e7e596390943b74840808d8bd` |
| `insect.svg` | 3.0.0 | HydroIndex (yerel özgün vektör) | CC0-1.0 | `81429241e4b625198823c96fe8a0be74aa291c042bb6e9179ffce3c68f6d9a97` |
| `macrophyte.svg` | 3.0.0 | HydroIndex (yerel özgün vektör) | CC0-1.0 | `0359a66c615fa246c0e1ab3635c02bf6e0aa1ef25f15183e419dc4ad9321cf90` |
| `microbial_mat.svg` | 3.0.0 | HydroIndex (yerel özgün vektör) | CC0-1.0 | `8dd90ea206098c8b5747995ed73eccf001eb4d2ae7a9a482b5fdd9f1d870da3e` |
| `microbialite.svg` | 3.0.0 | HydroIndex (yerel özgün vektör) | CC0-1.0 | `7f1d4657933d069cb6cc43cdba697b48a3f4cf41836c404b4e554cddd01a373f` |
| `trait_pin.svg` | 3.0.0 | HydroIndex (yerel özgün vektör) | CC0-1.0 | `7aed6b25064b75e8712fe12d083708391b2de16ad474c029d97abd936732c332` |
| `zooplankton.svg` | 3.0.0 | HydroIndex (yerel özgün vektör) | CC0-1.0 | `10615584af8d326a1adac1fd14aeeb8874f51b103259138daa5065e26670e079` |

## Stil (b) tutarlılık kontrol listesi

- **Palet:** Modern Bilimsel Atlas / Yaşayan Diorama doğa paleti (`#1B363C` / `#2B3F2E` / `#3F2E22` doğal ince kontur — saf siyah yok; `#7AC4C5`–`#195462` su derinliği; `#93A873`–`#4F653C` kıyı bitki örtüsü; `#826246`–`#352418` kesit toprağı; `#4AD2DA` düğüm halesi; olgu iğnesi için `#B54921` / `#9F3D19`).
- **Kontur kalınlığı ve kontrast:** Sınır konturu `2.0`–`2.5` px (`viewBox="0 0 128 128"`); WCAG 2.2 §1.4.11 gereği hem açık zeminde (`#F4F6F4`) hem sığ suda (`#7AC4C5`) `0.94` su altı alfa örtüsü altında ≥3:1 sınır ayrımı.
- **Tek ışık yönü ve gradyan:** Üst-sol `315°` yönlü ışık (`x1="0.15" y1="0.10" x2="0.85" y2="0.90"` yöresi); 3–5 duraklı `<linearGradient>` kullanımı. Her `<id>` değeri `<dosya-kökü>-*` önekiyle benzersizdir (atlasta çakışma derleme hatası üretir).
- **Ortam gölgesi (filtresiz):** Pahalı `<filter>` (`feGaussianBlur`) yerine düzleştirilmiş yarı saydam vektör gölge yolları (`#123138`, saydamlık `0.14–0.22`).
- **Koordinat, ViewBox ve güvenlik:** En fazla 1 ondalık hassasiyet; yalnızca `0 0 128 128`; `<script>` ve harici URL/font başvurusu yasaktır.
- **PhyloPic uyarlama kuralı:** İleride PhyloPic silueti uyarlanırsa her öğe tek tek yalnızca `CC0-1.0` veya `CC-BY-4.0` ise deftere eklenir ve `CC-BY-NC` reddedilir.
