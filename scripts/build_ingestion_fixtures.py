"""Build small, fully synthetic DOCX/PDF fixtures for ingestion checks."""

from pathlib import Path
from zlib import compress

ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "ingestion"
DOCS = ROOT / "documents"

GLYPHS = {
    "П": ("11111", "10001", "10001", "10001", "10001", "10001", "10001"),
    "Р": ("11110", "10001", "10001", "11110", "10000", "10000", "10000"),
    "И": ("10001", "10011", "10101", "11001", "10001", "10001", "10001"),
    "К": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
    "А": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
    "З": ("11110", "00001", "00110", "00001", "00001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    " ": ("00000",) * 7,
}


def _xml_text(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _cell(value: str) -> str:
    return (
        "<w:tc><w:tcPr/><w:p><w:r><w:t>"
        + _xml_text(value)
        + "</w:t></w:r></w:p></w:tc>"
    )


def _paragraph(value: str) -> str:
    return "<w:p><w:r><w:t>" + _xml_text(value) + "</w:t></w:r></w:p>"


def build_docx() -> None:
    from zipfile import ZIP_DEFLATED, ZipFile

    path = DOCS / "sample-policy.docx"
    table = (
        "<w:tbl><w:tblPr/><w:tblGrid/>"
        "<w:tr>" + _cell("Роль") + _cell("Срок") + "</w:tr>"
        "<w:tr>" + _cell("Юрист") + _cell("3 дня") + "</w:tr>"
        "</w:tbl>"
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        + _paragraph("Синтетический регламент согласования")
        + _paragraph("Пункт 1. Проверка проекта")
        + _paragraph("Юрист проверяет проект договора до передачи на подпись.")
        + table
        + "<w:sectPr/></w:body></w:document>"
    )
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>",
        )
        archive.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            "</Relationships>",
        )
        archive.writestr("word/document.xml", document)


def _pdf(objects: list[bytes]) -> bytes:
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for number, body in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{number} 0 obj\n".encode())
        output.extend(body)
        output.extend(b"\nendobj\n")
    xref_offset = len(output)
    output.extend(f"xref\n0 {len(offsets)}\n".encode())
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010} 00000 n \n".encode())
    output.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode()
    )
    return bytes(output)


def build_text_pdf() -> None:
    text = b"BT /F1 18 Tf 48 720 Td (SYNTHETIC POLICY - PAGE ONE) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        f"<< /Length {len(text)} >>\nstream\n".encode() + text + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    (DOCS / "sample-text.pdf").write_bytes(_pdf(objects))


def _scan_pixels() -> tuple[int, int, bytes]:
    width, height, scale = 820, 240, 9
    pixels = bytearray(b"\xff\xff\xff" * width * height)
    x_start, y_start = 50, 70
    for letter_index, letter in enumerate("ПРИКАЗ 7"):
        glyph = GLYPHS[letter]
        for row, bitmap in enumerate(glyph):
            for column, bit in enumerate(bitmap):
                if bit != "1":
                    continue
                for dy in range(scale):
                    for dx in range(scale):
                        x = x_start + letter_index * 6 * scale + column * scale + dx
                        y = y_start + row * scale + dy
                        offset = (y * width + x) * 3
                        pixels[offset : offset + 3] = b"\x00\x00\x00"
    return width, height, bytes(pixels)


def build_scan_pdf() -> None:
    width, height, pixels = _scan_pixels()
    image = compress(pixels)
    content = b"q 550 0 0 160 30 520 cm /Im1 Do Q"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /XObject << /Im1 5 0 R >> >> /Contents 4 0 R >>",
        f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream",
        f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /Length {len(image)} >>\nstream\n".encode()
        + image
        + b"\nendstream",
    ]
    (DOCS / "sample-scan.pdf").write_bytes(_pdf(objects))


def main() -> None:
    DOCS.mkdir(parents=True, exist_ok=True)
    build_docx()
    build_text_pdf()
    build_scan_pdf()


if __name__ == "__main__":
    main()
