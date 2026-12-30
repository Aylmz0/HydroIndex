"""Shared harvest filename rules (single definition).

The miner writes PDFs under data/raw_pdfs with these names; the
extractor reads them back. Two copies drifted before (see tr_fold);
this module prevents a repeat.
"""

from __future__ import annotations


def pdf_filename(oai_id: str) -> str:
    """Map an OAI identifier to the harvested PDF filename.

    Args:
        oai_id: OAI identifier (e.g. oai:dergipark.org.tr:article/123).

    Returns:
        File name with slashes replaced (e.g. oai:..._123.pdf).
    """
    return (oai_id or "").replace("/", "_") + ".pdf"
