"""Post-harvest finish: scoring + exports (resume helper).

Runs the phases that follow a completed metadata harvest without
re-harvesting: journal scoring, article selection, JSONL export and the
partitioned Parquet export. Safe to re-run — every phase recomputes its
outputs from the harvested rows.

Usage (from packages/miner):

    uv run python finish_after_harvest.py

Scoring and exports are streaming; memory stays bounded. The per-journal
scans rely on the idx_articles_journal index (storage schema).
"""

from __future__ import annotations

from src.exporter import export_all_articles, export_articles_parquet
from src.storage import init_db
from src.topic import score_articles, score_journals

DB = "data/HydroIndex.sqlite"
JSONL_PATH = "data/exports/all_articles.jsonl"
PARQUET_DIR = "data/parquet"


def main() -> None:
    """Run scoring and exports, printing one line per phase."""
    conn = init_db(DB)
    print("topic:", score_journals(conn), flush=True)
    print("articles:", score_articles(conn), flush=True)
    print("jsonl:", export_all_articles(conn, JSONL_PATH), flush=True)
    print("parquet:", export_articles_parquet(conn, PARQUET_DIR), flush=True)
    conn.close()
    print("FINISHED", flush=True)


if __name__ == "__main__":
    main()
