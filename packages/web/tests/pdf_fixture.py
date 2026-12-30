"""Tiny deterministic multi-page PDF builder for viewer acceptance tests."""

from __future__ import annotations


def build_pdf(pages: list[str]) -> bytes:
    """Build a minimal valid PDF with one text line per page.

    Args:
        pages: Text drawn at the top of each page.

    Returns:
        PDF bytes with a correct cross-reference table.
    """
    objects: list[bytes] = []
    page_refs = []
    first_page_object = 3
    for index in range(len(pages)):
        page_refs.append(f"{first_page_object + index * 2} 0 R")
    font_object = first_page_object + len(pages) * 2
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(
        (f"<< /Type /Pages /Kids [{' '.join(page_refs)}] /Count {len(pages)} >>").encode()
    )
    for index, text in enumerate(pages):
        content = f"BT /F1 24 Tf 72 700 Td ({text}) Tj ET".encode()
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
                f" /Resources << /Font << /F1 {font_object} 0 R >> >>"
                f" /Contents {first_page_object + index * 2 + 1} 0 R >>"
            ).encode()
        )
        objects.append(
            b"<< /Length "
            + str(len(content)).encode()
            + b" >>\nstream\n"
            + content
            + b"\nendstream"
        )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    payload = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for number, body in enumerate(objects, start=1):
        offsets.append(len(payload))
        payload += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_offset = len(payload)
    payload += f"xref\n0 {len(objects) + 1}\n".encode()
    payload += b"0000000000 65535 f \n"
    for offset in offsets[1:]:
        payload += f"{offset:010d} 00000 n \n".encode()
    payload += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    ).encode()
    return bytes(payload)
