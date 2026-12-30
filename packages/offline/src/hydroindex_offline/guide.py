"""Deterministic Turkish mdBook guide generation for an offline package.

The guide describes the API surface, the data-language split, licence
permissions and contribution rules. Chapter text depends only on deterministic
manifest fields; it never includes ``generated_at``.
"""

from __future__ import annotations

from pathlib import Path

from hydroindex_offline.atomic import atomic_write_text
from hydroindex_offline.manifest import OfflineManifest


def generate_summary(manifest: OfflineManifest) -> str:
    """Generate the mdBook summary file with Turkish chapter titles.

    Args:
        manifest: Manifest that provides the package version and snapshot.

    Returns:
        Markdown text for ``SUMMARY.md``.
    """
    return (
        "# Summary\n"
        "\n"
        f"HydroIndex çevrimdışı paket kılavuzu — {manifest.version}\n"
        "\n"
        "- [Giriş](./giris.md)\n"
        "- [API](./api.md)\n"
        "- [Veri modeli](./veri-modeli.md)\n"
        "- [Lisans](./lisans.md)\n"
        "- [Katkı rehberi](./katki.md)\n"
    )


def generate_chapters(manifest: OfflineManifest) -> dict[str, str]:
    """Generate all guide chapters as a deterministic path-to-text mapping.

    Args:
        manifest: Manifest that provides the package facts.

    Returns:
        Mapping of mdBook-relative file names to Turkish Markdown text.
    """
    common = [
        f"- Anlık görüntü SHA-256: `{manifest.snapshot_hash}`",
        f"- Paket sürümü: `{manifest.version}`",
        f"- Manifest SHA-256: `{manifest.manifest_hash}`",
        "",
    ]
    return {
        "giris.md": _document(
            "Giriş",
            [
                "Bu kılavuz, seçilmiş kanıtlarla sınırlı çevrimdışı HydroIndex paketini anlatır.",
                "Ekrandaki her sayı, kaynağına götüren makale, sayfa ve alıntı ile birlikte gelir.",
                *common,
                f"Pakette {len(manifest.selected_paper_ids)} makale, "
                f"{len(manifest.selected_pages)} sayfa ve "
                f"{manifest.measurement_count} ölçüm bulunur.",
                "",
            ],
        ),
        "api.md": _document(
            "API",
            [
                "Paket, saf Python işlevleriyle üretilir; çalışma zamanı bağımlılığı eklenmez.",
                "",
                *common,
                "- `selector.select_evidence`: sınırlı seçim yapar, dışlanan satırları kaydeder.",
                "- `manifest.build_manifest`: yapıtları özetler ve deterministik manifest üretir.",
                "- `manifest.write_manifest`: manifesti atomik olarak yazar.",
                "- `service_worker.generate_service_worker`: yalnızca kabuk ve değişmez varlıkları önbelleğe alır.",
                "- `report.generate_report` / `report.generate_slides`: aynı manifestten yayın çıktısı üretir.",
                "- `guide.generate_summary` / `guide.generate_chapters`: bu kılavuzu üretir.",
                "",
                "Tüm çıktılar çağıranın verdiği dizine yazılır; paket kendiliğinden dosya oluşturmaz.",
                "",
            ],
        ),
        "veri-modeli.md": _document(
            "Veri modeli",
            [
                "Gözlem, düzenleyici sınır ve simülasyon üç ayrı veri dilidir; birbirine karıştırılmaz.",
                "Simülasyon sonucu `measurements` tablosuna yazılmaz; `ölçülmedi` etiketi korunur.",
                "",
                "Kanıt zinciri dört alandan oluşur: makale kimliği, sayfa numarası, alıntı aralığı ve çıkarım yöntemi.",
                "Bu alanlardan biri eksikse satır pakete girmez; dışlanma nedeni manifestte saklanır.",
                "",
                *common,
                "Çelişen kaynaklar ortalanmaz; ayrı satır olarak korunur ve kullanıcıya çelişki olarak gösterilir.",
                "",
                f"Paket yapıtı sayısı: {len(manifest.artifacts)}; dışlanan satır: {manifest.excluded_total}.",
                "",
            ],
        ),
        "lisans.md": _document(
            "Lisans",
            [
                "Pakete dahil edilen her kaynağın lisans kimliği ve kullanım izinleri manifestte tutulur.",
                "",
                *common,
                f"- Lisans kimlikleri: {_join(manifest.license_ids)}",
                f"- Görüntüleme izni: {_yes_no(manifest.display_allowed)}",
                f"- İndirme izni: {_yes_no(manifest.download_allowed)}",
                f"- Yeniden dağıtım izni: {_yes_no(manifest.redistribute_allowed)}",
                "",
                "İzni olmayan kaynak pakete eklenmez. Kısıtlı veri yalnızca atıf için gösterilebilir;",
                "yeniden dağıtım izni yoksa dosya paketlenmez.",
                "",
            ],
        ),
        "katki.md": _document(
            "Katkı rehberi",
            [
                "Üretilmiş dosyalar el ile düzenlenmez; kaynak kodu değiştirip çıktıyı yeniden üretin.",
                "",
                *common,
                "- Değişiklikten önce ilgili testi yazın; kırmızıyı görüp sonra yeşile çevirin.",
                "- Yeni davranışla birlikte docstring ve Türkçe kullanıcı metnini güncelleyin.",
                "- `pytest packages/offline` ve `ruff check packages/offline` temiz bitmelidir.",
                "- Kanıtsız ölçüm eklemeyin; eksik veriyi `ölçülmedi` olarak etiketleyin.",
                "- Çıktıları yalnızca verilen çıktı dizinine yazın.",
                "",
            ],
        ),
    }


def write_guide(output_dir: Path, manifest: OfflineManifest) -> tuple[Path, ...]:
    """Write the summary and all guide chapters atomically into a directory.

    Args:
        output_dir: Destination directory chosen by the caller.
        manifest: Manifest used to generate the guide.

    Returns:
        Sorted paths of the written files.
    """
    destination = Path(output_dir)
    written: list[Path] = []
    summary_path = destination / "SUMMARY.md"
    atomic_write_text(summary_path, generate_summary(manifest))
    written.append(summary_path)
    for name, text in generate_chapters(manifest).items():
        chapter_path = destination / name
        atomic_write_text(chapter_path, text)
        written.append(chapter_path)
    return tuple(sorted(written))


def _document(title: str, lines: list[str]) -> str:
    """Assemble one chapter with a deterministic title and trailing newline."""
    body = [f"# {title}", "", *lines]
    return "\n".join(body).rstrip("\n") + "\n"


def _yes_no(value: bool) -> str:
    """Render a permission flag in Turkish."""
    return "evet" if value else "hayır"


def _join(values: tuple[str, ...]) -> str:
    """Render licence identifiers or a Turkish absence marker."""
    return ", ".join(f"`{value}`" for value in values) if values else "yok"
