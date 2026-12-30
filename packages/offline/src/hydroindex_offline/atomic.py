"""Atomic text writes for generated offline artifacts.

A generated file is replaced only after the complete content has been flushed
to a temporary file in the same directory. Readers therefore see either the
old file or the complete new file, never a partial one.
"""

from __future__ import annotations

import os
import tempfile
from contextlib import suppress
from pathlib import Path


def atomic_write_text(path: Path, text: str) -> None:
    """Write UTF-8 text to a path by replacing a fully written temporary file.

    Args:
        path: Destination path. Parent directories are created if missing.
        text: Complete file content. Newlines are written as LF.

    Raises:
        OSError: If writing, syncing, or replacing the temporary file fails.
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, target)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(temporary_name)
        raise
