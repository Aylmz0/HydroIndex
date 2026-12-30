"""CLI for the compact flagship bundle builder (issue #28).

Usage (mirrors habitat_cli wiring; no pyproject entry point needed):

    python -m hydroindex_extract.bundle_cli \
        --db data/HydroIndex.sqlite \
        --gold-dir data/gold/habitat \
        --output-dir bundle-output

Exit codes: 0 PASS, 2 citation-gate/size-cap failure (manifest still
written), 1 input error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from hydroindex_extract.bundle import (
    DEFAULT_MAX_BYTES,
    FLAGSHIP_IDS,
    BundleGateError,
    build_bundle,
)


def _parse_body_ids(raw: str) -> tuple[int, ...]:
    ids = tuple(int(part.strip()) for part in raw.split(",") if part.strip())
    if not ids:
        raise ValueError("--body-ids must name at least one water body id")
    return ids


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the compact flagship bundle")
    parser.add_argument("--db", type=Path, default=Path("data/HydroIndex.sqlite"))
    parser.add_argument("--gold-dir", type=Path, default=Path("data/gold/habitat"))
    parser.add_argument("--output-dir", type=Path, default=Path("bundle-output"))
    parser.add_argument("--body-ids", default=",".join(str(i) for i in FLAGSHIP_IDS))
    parser.add_argument("--max-bundle-bytes", type=int, default=DEFAULT_MAX_BYTES)
    parser.add_argument(
        "--enrichment-overlay",
        type=Path,
        default=None,
        help="Bibliography enrichment JSON overlay (defaults to packaged overlay)",
    )
    args = parser.parse_args(argv)
    try:
        result = build_bundle(
            db_path=args.db,
            gold_dir=args.gold_dir,
            output_dir=args.output_dir,
            flagship_ids=_parse_body_ids(args.body_ids),
            max_bytes=args.max_bundle_bytes,
            enrichment_path=args.enrichment_overlay,
        )
    except BundleGateError as exc:
        res = exc.result
        print(
            json.dumps(
                {
                    "status": "FAIL",
                    "error": str(exc),
                    "manifest": str(res.manifest_path),
                    "manifest_sha256": res.manifest_sha256,
                    "total_bundle_size_bytes": res.total_bytes,
                    "violation_count": len(res.violations),
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2
    except (FileNotFoundError, ValueError) as exc:
        print(f"bundle build failed: {exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "status": "PASS",
                "gate": result.gate_status,
                "manifest": str(result.manifest_path),
                "manifest_sha256": result.manifest_sha256,
                "compact_sqlite": str(result.output_dir / "compact.sqlite"),
                "compact_sqlite_sha256": next(
                    (
                        f["sha256"]
                        for f in json.loads(result.manifest_path.read_text(encoding="utf-8"))[
                            "files"
                        ]
                        if f["path"] == "compact.sqlite"
                    ),
                    None,
                ),
                "total_bundle_size_bytes": result.total_bytes,
                "tables": result.table_counts,
                "gold_record_counts": result.gold_record_counts,
                "enrichment_sha256": result.enrichment_sha256,
                "enrichment_applied_paper_count": len(result.enrichment_applied_paper_ids),
                "volume_waiver_paper_count": len(result.volume_waiver_paper_ids),
                "issue_waiver_paper_count": len(result.issue_waiver_paper_ids),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
