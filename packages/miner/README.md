# hydroindex-miner

DergiPark OAI-PMH hasat hattı. Dergileri keşfeder, makale üstverisini
indirir, konu skoru ile su-adaylarını seçer, PDF'leri indirir, Parquet
dışa aktarır. Web paneli salt okunur.

## Çalıştırma

Çalışma dizini burasıdır (`packages/miner`); göreli `data/` ve
`miner.sqlite` yolları buna göre çözülür.

```bash
uv run python main.py --help
uv run python main.py --metadata-only   # hasat + skor, PDF yok
uv run python main.py --limit 50        # ilk 50 dergi
```

## Düzen

- `main.py` — CLI giriş noktası ve orkestrasyon
- `src/crawler.py` — OAI-PMH hasadı (imleç tabanlı), PDF indirme
- `src/storage.py` — SQLite şema, göçler, `harvest_cursors`
- `src/topic.py` — konu skoru ve su-adayı seçimi
- `src/enrich.py` — HTML üstveri zenginleştirme
- `src/exporter.py` — Parquet + JSONL dışa aktarım
- `src/tr_fold.py` — `hydroindex_core.tr_fold` takma adı (tek kaynak core'dadır)
- `src/web/` — salt okunur panel (`mode=ro`)
- `tests/` — birim testleri (`make test-miner`)

## Sözleşmeler

- Keşif OAI-PMH ile yapılır; `/tr/search` kazınmaz.
- İstekler sıralı, 2 sn tabanlı; 429 ve 5xx geçicidir.
- Kanıtsız ölçüm yazılmaz; çelişkili kaynaklar birleştirilmez.
