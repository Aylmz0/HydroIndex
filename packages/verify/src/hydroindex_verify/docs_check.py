"""Cross-document consistency checks for public project documentation."""

from __future__ import annotations

import re
from pathlib import Path

_LINK = re.compile(r"\]\(([^)#]+)(?:#[^)]*)?\)")
_CODE_PATH = re.compile(r"`(packages/[^`\s]+)`")


def check_docs(root: Path) -> tuple[str, ...]:
    """Report dangling relative links and missing canonical documents."""
    issues: list[str] = []
    readme = root / "README.md"
    if not readme.is_file():
        issues.append("missing canonical doc: README.md")
    documents = [readme]
    documents.extend(sorted(root.glob("packages/*/README.md")))
    documents.append(root / "packages/web-ui/ASSETS.md")
    for document in documents:
        if not document.is_file():
            continue
        text = document.read_text(encoding="utf-8")
        for target in _LINK.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "/")):
                continue
            resolved = (document.parent / target).resolve()
            if not resolved.exists():
                issues.append(f"{document.relative_to(root)}: dangling {target}")
        for target in _CODE_PATH.findall(text):
            path = target.split(":", 1)[0]
            if "<" in path or ">" in path or "*" in path:
                continue
            resolved = root / path
            if not resolved.exists():
                issues.append(f"{document.relative_to(root)}: missing {path}")
    return tuple(sorted(set(issues)))


__all__ = ["check_docs"]
