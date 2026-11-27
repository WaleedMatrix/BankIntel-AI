"""Generate small scanned PDF fixtures from independently authored synthetic text."""

import zlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "ocr"
Page = tuple[Image.Image | None, bytes, int]

CIRCULAR = (
    "SYNTHETIC REGULATORY CIRCULAR",
    "Record the evidence source.",
    "Keep the original reference.",
)
FINANCIAL = (
    "SYNTHETIC FINANCIAL STATEMENT",
    "Reserves      $1,245.50",
    "Adjustment    ($12.30)",
    "Fees          -$3.75",
)
FOOTNOTES = (
    "SYNTHETIC REGULATORY NOTES",
    "Annex A applies.",
    "(1) Report by 31 March. Keep section 2.4.",
)
UNICODE = ("SYNTHETIC CURRENCY REVIEW", "Réserves: £12.30; €4.00.", "Net adjustment: -$5.75.")


def scan(
    lines: tuple[str, ...],
    *,
    width: int = 1100,
    height: int = 1425,
    small: bool = False,
    font_file: Path | None = None,
) -> Image.Image:
    image = Image.new("L", (width, height), color=255)
    draw = ImageDraw.Draw(image)
    margin = width // 13
    for index, text in enumerate(lines):
        size = int(width * (0.025 if small and index > 0 else 0.037))
        font = (
            ImageFont.truetype(font_file, size=size)
            if font_file
            else ImageFont.load_default(size=size)
        )
        draw.text((margin, margin + index * width // 15), text, fill=0, font=font)
    return image


def _stream(content: bytes, metadata: bytes = b"") -> bytes:
    return b"<< /Length %d %s >>\nstream\n" % (len(content), metadata) + content + b"\nendstream"


def _native(text: str, y: int = 745) -> bytes:
    return f"BT /F 15 Tf 48 {y} Td ({text}) Tj ET\n".encode("ascii")


def pdf(pages: list[Page]) -> bytes:
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    children = []
    for image, native, rotation in pages:
        image_ref = b""
        render = b""
        if image is not None:
            width, height = image.size
            objects.append(
                _stream(
                    zlib.compress(image.tobytes(), 9),
                    b"/Type /XObject /Subtype /Image /Width %d /Height %d "
                    b"/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode"
                    % (width, height),
                )
            )
            image_ref = b" /XObject << /Scan %d 0 R >>" % len(objects)
            render = b"q 555 0 0 718 28 36 cm /Scan Do Q\n"
        number = len(objects) + 1
        children.append(b"%d 0 R" % number)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Rotate %d "
            b"/Resources << /Font << /F 3 0 R >>%s >> /Contents %d 0 R >>"
            % (rotation, image_ref, number + 1)
        )
        objects.append(_stream(render + native))
    objects[1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(pages), b" ".join(children))
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(b"%d 0 obj\n%s\nendobj\n" % (index, obj))
    start = len(output)
    output.extend(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    output.extend(b"".join(b"%010d 00000 n \n" % offset for offset in offsets))
    output.extend(
        b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    )
    return bytes(output)


def fixtures() -> dict[str, bytes]:
    clean = scan(CIRCULAR)
    low = scan(CIRCULAR, width=390, height=505)
    skew = clean.rotate(3, resample=Image.Resampling.BICUBIC, fillcolor=255)
    rotated = clean.transpose(Image.Transpose.ROTATE_90)
    noisy = clean.copy()
    noise = ImageDraw.Draw(noisy)
    for index in range(3200):
        x, y = (index * 371) % clean.width, (index * 127) % clean.height
        noise.point((x, y), fill=140 if index % 3 else 70)
    mixed_image = scan(("SYNTHETIC SCANNED APPENDIX", "Keep the signed evidence register."))
    blank = Image.new("L", (1100, 1425), 255)
    return {
        "clean": pdf([(clean, b"", 0)]),
        "low-resolution": pdf([(low, b"", 0)]),
        "skew": pdf([(skew, b"", 0)]),
        "rotation": pdf([(rotated, b"", 90)]),
        "noise": pdf([(noisy, b"", 0)]),
        "mixed": pdf([(mixed_image, _native("SYNTHETIC NATIVE POLICY"), 0)]),
        "financial": pdf([(scan(FINANCIAL), b"", 0)]),
        "multi": pdf(
            [
                (None, _native("SYNTHETIC NATIVE POLICY"), 0),
                (clean, b"", 0),
                (mixed_image, _native("SYNTHETIC NATIVE APPENDIX"), 0),
            ]
        ),
        "overlay": pdf(
            [
                (
                    scan(("SYNTHETIC OVERLAP", "Keep the signed evidence register.")),
                    b"BT /F 19 Tf 3 Tr 70 694 Td (SYNTHETIC OVERLAP) Tj ET",
                    0,
                )
            ]
        ),
        "blank": pdf([(blank, b"", 0)]),
        "footnotes": pdf([(scan(FOOTNOTES, small=True), b"", 0)]),
        "unicode": pdf([(scan(UNICODE, font_file=ROOT / "dejavu-sans-subset.ttf"), b"", 0)]),
    }


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, data in fixtures().items():
        (ROOT / f"synthetic-{name}.pdf").write_bytes(data)


if __name__ == "__main__":
    main()
