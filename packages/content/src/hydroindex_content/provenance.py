"""Provenance constants shared by the frozen Faz 6 sample content.

The snapshot hash identifies the read-only cachy production database audited
on 29-30 November 2026. It is carried as a source id, never as a measurement.
"""

from __future__ import annotations

from hydroindex_content.models import EvidenceLink

SNAPSHOT_SHA256 = "e40fc0cf40216c45b1b40a93ec6ef6912f06907e7f95eb4e7d137e6c5a0ba5db"
SOURCE_DB = "cachy:HydroIndex-production"
SAMPLE_REVIEWER = "ornek-editor"
SAMPLE_REVIEWED_AT = "2026-11-30T00:00:00Z"

_EVIDENCE_ADR = "repo:README.md#evidence"


def snapshot_source_id() -> str:
    """Return the full-hash source id of the audited cachy snapshot."""
    return f"cachy-snapshot:{SNAPSHOT_SHA256}"


def adr_source_id() -> str:
    """Return the source id of the observation/limit/simulation ADR."""
    return _EVIDENCE_ADR


def doc_evidence(path: str, label: str) -> EvidenceLink:
    """Return an evidence link into a repository document."""
    return EvidenceLink(url=f"repo:{path}", label=label)
