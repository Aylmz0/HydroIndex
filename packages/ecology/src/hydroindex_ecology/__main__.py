"""CLI for the read-only ecology data-quality audit."""

from __future__ import annotations

import argparse
from pathlib import Path

from hydroindex_ecology.audit import audit_ecology_db, write_audit


def main(argv: list[str] | None = None) -> int:
    """Audit a local ecology database and write a deterministic report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    report = audit_ecology_db(Path(args.db))
    write_audit(report, Path(args.output))
    print(f"issues={report['issue_count']} tables={len(report['counts'])}")
    return 0 if report["issue_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
