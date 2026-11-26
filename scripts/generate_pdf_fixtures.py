"""Generate small synthetic PDF fixtures without importing a PDF library."""

import hashlib
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "pdf"
Page = tuple[bytes, bool]

# PDF Standard Security Handler revision 2. Used only to generate a legacy test fixture.
_PADDING = bytes.fromhex("28bf4e5e4e758a4164004e56fffa01082e2e00b6d0683e802f0ca9fe6453697a")


def _rc4(key: bytes, data: bytes) -> bytes:
    state = list(range(256))
    j = 0
    for i, value in enumerate(state):
        j = (j + value + key[i % len(key)]) % 256
        state[i], state[j] = state[j], state[i]
    i = j = 0
    output = bytearray()
    for value in data:
        i = (i + 1) % 256
        j = (j + state[i]) % 256
        state[i], state[j] = state[j], state[i]
        output.append(value ^ state[(state[i] + state[j]) % 256])
    return bytes(output)


def _md5(data: bytes) -> bytes:
    return hashlib.md5(data, usedforsecurity=False).digest()


def _text(x: int, y: int, text: str, size: int = 11, *, bold: bool = False) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"BT /{'Bold' if bold else 'Body'} {size} Tf {x} {y} Td ({escaped}) Tj ET\n".encode(
        "cp1252"
    )


def _stream(data: bytes, extra: bytes = b"") -> bytes:
    return b"<< /Length %d %s >>\nstream\n" % (len(data), extra) + data + b"\nendstream"


def _image() -> bytes:
    # Draw "SYNTHETIC" as pixels. The page contains no font or hidden text layer.
    alphabet = {
        "S": (7, 4, 7, 1, 7),
        "Y": (5, 5, 2, 2, 2),
        "N": (5, 7, 7, 5, 5),
        "T": (7, 2, 2, 2, 2),
        "H": (5, 5, 7, 5, 5),
        "E": (7, 4, 7, 4, 7),
        "I": (7, 2, 2, 2, 7),
        "C": (7, 4, 4, 4, 7),
    }
    pixels = bytearray()
    for row in range(5):
        for letter in "SYNTHETIC":
            bits = alphabet[letter][row]
            pixels.extend(0 if bits & mask else 255 for mask in (4, 2, 1))
            pixels.append(255)
    return _stream(
        bytes(pixels),
        b"/Type /XObject /Subtype /Image /Width 36 /Height 5 "
        b"/ColorSpace /DeviceGray /BitsPerComponent 8",
    )


def _pdf(
    pages: list[Page],
    *,
    first_label: int | None = None,
    encrypted: bool = False,
    active_marker: bool = False,
) -> bytes:
    objects: list[bytes] = [b"", b""]
    for font in (b"Helvetica", b"Helvetica-Bold"):
        objects.append(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % font
        )
    objects.append(_image())
    key = b""
    trailer = b""
    if encrypted:
        identifier = b"synthetic-task22"
        owner = _rc4(
            _md5((b"fixture-owner" + _PADDING)[:32])[:5], (b"fixture-review" + _PADDING)[:32]
        )
        key = _md5(
            (b"fixture-review" + _PADDING)[:32] + owner + struct.pack("<i", -4) + identifier
        )[:5]
        user = _rc4(key, _PADDING)
        objects.append(
            b"<< /Filter /Standard /V 1 /R 2 /P -4 /O <%s> /U <%s> >>"
            % (owner.hex().encode(), user.hex().encode())
        )
        trailer = b" /Encrypt 6 0 R /ID [<%s> <%s>]" % (
            identifier.hex().encode(),
            identifier.hex().encode(),
        )

    references = []
    for content, image in pages:
        page_number = len(objects) + 1
        references.append(b"%d 0 R" % page_number)
        image_resource = b" /XObject << /Scan 5 0 R >>" if image else b""
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /Body 3 0 R /Bold 4 0 R >>%s >> /Contents %d 0 R >>"
            % (image_resource, page_number + 1)
        )
        if encrypted:
            stream_key = _md5(key + (page_number + 1).to_bytes(3, "little") + b"\0\0")[:10]
            content = _rc4(stream_key, content)
        objects.append(_stream(content))

    labels = b""
    if first_label is not None:
        labels = b" /PageLabels << /Nums [0 << /S /D /St %d >>] >>" % first_label
    action = b" /OpenAction [ %s /Fit ]" % references[0] if active_marker else b""
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R%s%s >>" % (labels, action)
    objects[1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(pages), b" ".join(references))
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for index, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(b"%d 0 obj\n%s\nendobj\n" % (index, body))
    start = len(output)
    output.extend(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    output.extend(b"".join(b"%010d 00000 n \n" % offset for offset in offsets))
    output.extend(
        b"trailer\n<< /Size %d /Root 1 0 R%s >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objects) + 1, trailer, start)
    )
    return bytes(output)


def _policy_page(number: int, content: bytes) -> Page:
    return (
        _text(48, 762, "SYNTHETIC Training Bank")
        + content
        + _text(48, 27, f"Printed page {number}"),
        False,
    )


def fixtures() -> dict[str, bytes]:
    circular = (
        _text(48, 715, "SYNTHETIC Regulatory Circular", 18, bold=True)
        + _text(48, 676, "1 Scope", 13, bold=True)
        + _text(48, 650, "Record the evidence source.")
        + _text(48, 629, "- Keep the original reference.")
    )
    policy_a = (
        _text(48, 718, "SYNTHETIC Evidence Policy", 18, bold=True)
        + _text(48, 677, "1 Review", 14, bold=True)
        + _text(48, 644, "1.1 Evidence", 12, bold=True)
        + _text(48, 620, "Record the reviewed source.")
    )
    policy_b = (
        _text(48, 718, "Keep the original page reference.")
        + _text(48, 667, "1.2 Escalation", 12, bold=True)
        + _text(48, 640, "Escalate unclear evidence.")
    )
    table = _text(48, 716, "SYNTHETIC Financial Statement", 18, bold=True)
    for y in (650, 621, 592, 563):
        table += f"48 {y} m 375 {y} l S\n".encode()
    for x in (48, 190, 292, 375):
        table += f"{x} 563 m {x} 650 l S\n".encode()
    for x, heading in zip((56, 198, 300), ("Item", "Amount", "Notes"), strict=True):
        table += _text(x, 631, heading, bold=True)
    table += (
        _text(56, 603, "Réserves")
        + _text(198, 603, "€1,245.50")
        + _text(300, 603, "*")
        + _text(56, 575, "Adjustment")
        + _text(198, 575, "(£12.30)")
        + _text(48, 545, "* Synthetic illustrative figures only.", 9)
    )
    columns = (
        _text(48, 715, "SYNTHETIC Two-column Circular", 18, bold=True)
        + _text(48, 665, "Left column first.")
        + _text(327, 665, "Right column first.")
        + _text(48, 644, "Left column second.")
        + _text(327, 644, "Right column second.")
    )
    broken_grid = _text(48, 715, "SYNTHETIC Table Review", 18, bold=True) + _text(
        48, 620, "Grid rules do not connect."
    )
    for y in (670, 640, 605):
        broken_grid += f"45 {y} m 180 {y} l S\n".encode()
    for x in (230, 270, 310):
        broken_grid += f"{x} 540 m {x} 640 l S\n".encode()
    scan = b"q 510 0 0 470 51 155 cm /Scan Do Q\n"
    note = _text(48, 718, "SYNTHETIC Raster Appendix", 18, bold=True)
    return {
        "circular": _pdf([(circular, False)]),
        "policy": _pdf([_policy_page(10, policy_a), _policy_page(11, policy_b)], first_label=10),
        "statement": _pdf([(table, False)]),
        "columns": _pdf([(columns, False)]),
        "scan": _pdf([(scan, True)]),
        "mixed": _pdf([(circular, False), (scan, True), (note + scan, True), (b"", False)]),
        "blank": _pdf([(b"", False)]),
        "broken-grid": _pdf([(broken_grid, False)]),
        "truncated": _pdf([(circular, False)])[:-90],
        "encrypted": _pdf([(circular, False)], encrypted=True),
        "page-limit": _pdf([(circular, False)] * 3),
        "active-marker": _pdf([(circular, False)], active_marker=True),
        "ambiguous": _pdf([(b"60 600 m 200 600 l S\n", False)]),
    }


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, data in fixtures().items():
        (ROOT / f"synthetic-{name}.pdf").write_bytes(data)


if __name__ == "__main__":
    main()
