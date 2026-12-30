"""Deterministic Turkish research report and Marp slide generation.

Both outputs describe the same snapshot manifest, list source URLs with their
SHA-256 digests, and state missing data and conflicts explicitly. No timestamps
or source-independent ordering enter the generated text.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from hydroindex_offline.atomic import atomic_write_text
from hydroindex_offline.manifest import OfflineManifest

_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class SourceRef:
    """A citable source behind one selected page.

    Attributes:
        paper_id: Paper identifier.
        page_no: Page number carrying the evidence.
        url: HTTP or HTTPS source address.
        sha256: SHA-256 of the source artifact.
        quote: Exact quote span, optionally empty.
    """

    paper_id: int
    page_no: int
    url: str
    sha256: str
    quote: str = ""


@dataclass(frozen=True)
class MissingNote:
    """An explicitly recorded data gap.

    Attributes:
        label: Short Turkish name of the missing input.
        detail: Explanation of the consequence, optionally empty.
    """

    label: str
    detail: str = ""


@dataclass(frozen=True)
class ConflictNote:
    """Two or more source values that must stay separate.

    Attributes:
        label: Short Turkish name of the disputed quantity.
        values: Distinct reported values; never averaged.
        detail: Explanation of the conflict, optionally empty.
    """

    label: str
    values: tuple[str, ...]
    detail: str = ""


def generate_report(
    manifest: OfflineManifest,
    sources: Iterable[SourceRef] = (),
    *,
    missing: Iterable[MissingNote] = (),
    conflicts: Iterable[ConflictNote] = (),
) -> str:
    """Generate a deterministic Turkish Markdown research report.

    Args:
        manifest: Snapshot manifest that defines the package.
        sources: Source pages cited by the report.
        missing: Explicit missing-data notes.
        conflicts: Explicit conflict notes.

    Returns:
        Complete Markdown document as a string.

    Raises:
        ValueError: If a source URL, hash or conflict record is invalid.
    """
    sources = _normalize_sources(sources)
    missing = _normalize_missing(missing)
    conflicts = _normalize_conflicts(conflicts)
    lines = [
        "# HydroIndex araştırma raporu",
        "",
        "Bu rapor üretilmiş bir çıktıdır; el ile düzenlenmez.",
        "",
        f"- Anlık görüntü SHA-256: `{manifest.snapshot_hash}`",
        f"- Paket sürümü: `{manifest.version}`",
        f"- Manifest SHA-256: `{manifest.manifest_hash}`",
        f"- Şema: `{manifest.schema_version}`",
        "",
        "## Kapsam",
        "",
        f"- Seçili makale: {len(manifest.selected_paper_ids)}",
        f"- Seçili sayfa: {len(manifest.selected_pages)}",
        f"- Ölçüm: {manifest.measurement_count}",
        f"- Kanıt satırı: {manifest.evidence_count}",
        f"- Lisans: {_join(manifest.license_ids)}",
        f"- Görüntüleme izni: {_yes_no(manifest.display_allowed)}",
        f"- İndirme izni: {_yes_no(manifest.download_allowed)}",
        f"- Yeniden dağıtım izni: {_yes_no(manifest.redistribute_allowed)}",
        "",
        "## Kaynaklar",
        "",
    ]
    if sources:
        lines.extend(
            [
                "| Makale | Sayfa | Kaynak adresi | SHA-256 |",
                "|---|---|---|---|",
            ]
        )
        lines.extend(
            f"| {source.paper_id} | {source.page_no} | {_cell(source.url)} | `{source.sha256}` |"
            for source in sources
        )
        lines.append("")
        quoted = [source for source in sources if source.quote]
        if quoted:
            lines.append("### Kanıt alıntıları")
            lines.append("")
            for source in quoted:
                lines.append(
                    f"- Makale {source.paper_id}, s. {source.page_no}: "
                    f"{_cell(source.quote)} — `{source.sha256}`"
                )
            lines.append("")
    else:
        lines.extend(["Kaynak kaydı yok; bu durum verinin bulunmadığı anlamına gelir.", ""])
    lines.extend(["## Paket yapıtları", ""])
    if manifest.artifacts:
        lines.extend(["| Yol | Bayt | SHA-256 |", "|---|---|---|"])
        lines.extend(
            f"| `{_cell(artifact.path)}` | {artifact.size_bytes} | `{artifact.sha256}` |"
            for artifact in manifest.artifacts
        )
    else:
        lines.append("Pakete yapıt eklenmedi.")
    lines.extend(["", "## Dışlanan satırlar", ""])
    if manifest.excluded_total:
        lines.append(f"Toplam dışlanan satır: {manifest.excluded_total}.")
        lines.append("")
        for reason, count in manifest.excluded_by_reason:
            lines.append(f"- `{reason}`: {count}")
        lines.append("")
        if manifest.excluded_examples:
            lines.append("Örnek dışlanan satırlar:")
            lines.append("")
            for example in manifest.excluded_examples:
                lines.append(
                    f"- Makale {example.paper_id}, s. {example.page_no}, "
                    f"ölçüm {example.measurement_id}: `{example.reason}`"
                )
            lines.append("")
    else:
        lines.extend(["Dışlanan satır kaydı yok.", ""])
    lines.extend(_missing_lines(missing))
    lines.extend(_conflict_lines(conflicts))
    lines.extend(
        [
            "## Üretim notu",
            "",
            "Çelişen kaynaklar ortalanmaz; ayrı satır olarak korunur. "
            "Ölçülmemiş değerler `ölçülmedi` olarak etiketlenir.",
            "",
        ]
    )
    return "\n".join(lines)


def generate_slides(
    manifest: OfflineManifest,
    sources: Iterable[SourceRef] = (),
    *,
    missing: Iterable[MissingNote] = (),
    conflicts: Iterable[ConflictNote] = (),
) -> str:
    """Generate a deterministic Turkish Marp slide deck from the same inputs.

    Args:
        manifest: Snapshot manifest that defines the package.
        sources: Source pages cited by the deck.
        missing: Explicit missing-data notes.
        conflicts: Explicit conflict notes.

    Returns:
        Complete Marp Markdown document as a string.

    Raises:
        ValueError: If a source URL, hash or conflict record is invalid.
    """
    sources = _normalize_sources(sources)
    missing = _normalize_missing(missing)
    conflicts = _normalize_conflicts(conflicts)
    lines = [
        "---",
        "marp: true",
        "title: HydroIndex araştırma özeti",
        "lang: tr",
        "---",
        "",
        "# HydroIndex araştırma özeti",
        "",
        f"Anlık görüntü: `{manifest.snapshot_hash}`",
        "",
        "Kaynaklara götüren her sayı bu özetin altındaki adres ve hash ile eşleşir.",
        "",
        "---",
        "",
        "# Kapsam",
        "",
        f"- Paket sürümü: `{manifest.version}`",
        f"- Makale: {len(manifest.selected_paper_ids)}; sayfa: {len(manifest.selected_pages)}",
        f"- Ölçüm: {manifest.measurement_count}; kanıt: {manifest.evidence_count}",
        f"- Yeniden dağıtım izni: {_yes_no(manifest.redistribute_allowed)}",
        f"- Dışlanan satır: {manifest.excluded_total}",
        "",
        "---",
        "",
        "# Kaynaklar",
        "",
    ]
    if sources:
        for source in sources:
            lines.append(
                f"- Makale {source.paper_id}, s. {source.page_no}: {source.url} — `{source.sha256}`"
            )
    else:
        lines.append("- Kaynak kaydı yok; veri varlığı iddia edilmez.")
    lines.extend(["", "---", ""])
    lines.extend(_missing_lines(missing))
    lines.append("")
    lines.extend(_conflict_lines(conflicts))
    lines.extend(
        [
            "",
            "---",
            "",
            "# Üretim notu",
            "",
            "Bu slaytlar aynı snapshot manifestinden üretilir; elle düzenlenmez.",
            "Çelişen değerler ortalanmaz, ölçülmeyen değer `ölçülmedi` kalır.",
            "",
        ]
    )
    return "\n".join(lines)


def write_report(
    path: Path,
    manifest: OfflineManifest,
    sources: Iterable[SourceRef] = (),
    *,
    missing: Iterable[MissingNote] = (),
    conflicts: Iterable[ConflictNote] = (),
) -> None:
    """Write the research report atomically to a caller-chosen path."""
    atomic_write_text(
        path,
        generate_report(manifest, sources, missing=missing, conflicts=conflicts),
    )


def write_slides(
    path: Path,
    manifest: OfflineManifest,
    sources: Iterable[SourceRef] = (),
    *,
    missing: Iterable[MissingNote] = (),
    conflicts: Iterable[ConflictNote] = (),
) -> None:
    """Write the Marp deck atomically to a caller-chosen path."""
    atomic_write_text(
        path,
        generate_slides(manifest, sources, missing=missing, conflicts=conflicts),
    )


def _normalize_sources(sources: Iterable[SourceRef]) -> tuple[SourceRef, ...]:
    """Validate and sort source references without changing their content."""
    result: set[SourceRef] = set()
    for source in sources:
        if not isinstance(source, SourceRef):
            raise ValueError("sources must contain SourceRef records")
        if not isinstance(source.paper_id, int) or source.paper_id <= 0:
            raise ValueError("source paper_id must be a positive integer")
        if not isinstance(source.page_no, int) or source.page_no <= 0:
            raise ValueError("source page_no must be a positive integer")
        parsed = urlsplit(source.url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("source URL must be an absolute http or https address")
        if not _SHA256_RE.fullmatch(source.sha256 or ""):
            raise ValueError("source sha256 must be a lowercase SHA-256 hex digest")
        result.add(source)
    return tuple(
        sorted(result, key=lambda item: (item.paper_id, item.page_no, item.url, item.sha256))
    )


def _normalize_missing(notes: Iterable[MissingNote]) -> tuple[MissingNote, ...]:
    """Validate and sort missing-data notes."""
    result: set[MissingNote] = set()
    for note in notes:
        if not isinstance(note, MissingNote) or not note.label.strip():
            raise ValueError("missing notes must be non-empty MissingNote records")
        result.add(note)
    return tuple(sorted(result, key=lambda item: (item.label, item.detail)))


def _normalize_conflicts(notes: Iterable[ConflictNote]) -> tuple[ConflictNote, ...]:
    """Validate and sort conflicts, keeping all reported values distinct."""
    result: set[ConflictNote] = set()
    for note in notes:
        if not isinstance(note, ConflictNote) or not note.label.strip():
            raise ValueError("conflicts must be non-empty ConflictNote records")
        if len(note.values) < 2 or len(set(note.values)) != len(note.values):
            raise ValueError("a conflict needs two or more distinct values")
        if any(not isinstance(value, str) or not value.strip() for value in note.values):
            raise ValueError("conflict values must be non-empty strings")
        result.add(note)
    return tuple(sorted(result, key=lambda item: (item.label, item.detail, item.values)))


def _missing_lines(notes: tuple[MissingNote, ...]) -> list[str]:
    """Render the missing-data section."""
    lines = ["", "## Eksik veriler", ""]
    if not notes:
        lines.extend(["Kayıtlı eksik veri yok; bu, verinin var olduğu anlamına gelmez.", ""])
        return lines
    for note in notes:
        suffix = f" — {_cell(note.detail)}" if note.detail else ""
        lines.append(f"- {_cell(note.label)}{suffix}")
    lines.append("")
    return lines


def _conflict_lines(notes: tuple[ConflictNote, ...]) -> list[str]:
    """Render the conflict section without merging values."""
    lines = ["", "## Çelişkiler", ""]
    if not notes:
        lines.extend(["Kayıtlı çelişki yok.", ""])
        return lines
    for note in notes:
        values = "; ".join(_cell(value) for value in note.values)
        suffix = f" — {_cell(note.detail)}" if note.detail else ""
        lines.append(f"- {_cell(note.label)}: {values}{suffix}")
    lines.append("")
    return lines


def _yes_no(value: bool) -> str:
    """Render a permission flag in Turkish."""
    return "evet" if value else "hayır"


def _join(values: tuple[str, ...]) -> str:
    """Render a tuple of identifiers or a Turkish absence marker."""
    return ", ".join(f"`{value}`" for value in values) if values else "yok"


def _cell(text: str) -> str:
    """Escape Markdown table and line-break characters in arbitrary text."""
    return text.replace("|", r"\|").replace("\r", " ").replace("\n", " ")
