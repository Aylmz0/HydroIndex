"""PDF-only runner for the handoff machine.

Loads the transferred database and checkpoint, then downloads PDFs for
articles already selected by the metadata stage. No OAI-PMH harvest and
no rescoring: the selection and metadata links stored in the database
are treated as final. Article-level progress keeps the run resumable.

Usage (from packages/miner):

    uv run python run_pdf_only.py
"""

from __future__ import annotations

import asyncio
import signal

import httpx
from main import (
    CHECKPOINT_PATH,
    DB_PATH,
    PipelineState,
    _handle_signal,
    _run_pdf_phase,
)
from src.crawler import DEFAULT_USER_AGENT, PDF_DIR
from src.storage import init_db
from src.utils import AdaptiveDelay, load_checkpoint, setup_logger


async def run() -> None:
    """Download PDFs for selected articles without touching harvest state."""
    setup_logger()
    # require_disk_headroom() stats this path before the first download,
    # so a fresh machine must have it before the PDF phase starts.
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    checkpoint = load_checkpoint(CHECKPOINT_PATH)
    state = PipelineState.from_checkpoint(checkpoint)
    state.adaptive_delay = AdaptiveDelay(
        default=2.0,
        min_delay=2.0,
        max_delay=60.0,
        backoff_factor=2.0,
        decay_factor=0.9,
    )
    if checkpoint.get("adaptive_delays"):
        state.adaptive_delay = AdaptiveDelay.from_dict(checkpoint["adaptive_delays"])

    conn = init_db(DB_PATH)
    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            headers={"User-Agent": DEFAULT_USER_AGENT},
            timeout=httpx.Timeout(60.0),
        ) as client:
            await _run_pdf_phase(client, conn, state)
    finally:
        conn.close()
        state.save_ckpt()


if __name__ == "__main__":
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)
    asyncio.run(run())
