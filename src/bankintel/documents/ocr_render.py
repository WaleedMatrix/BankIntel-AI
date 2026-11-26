"""Render one physical page in a short-lived process."""

import math
import sys
from io import BytesIO

import pypdfium2  # type: ignore[import-untyped]
from PIL import Image

from bankintel.documents.validation import DEFAULT_MAX_BYTES

MAX_SIDE = 3000


def render_page(content: bytes, number: int, dpi: int, max_pixels: int) -> bytes:
    scale = dpi / 72
    with pypdfium2.PdfDocument(content) as pdf:
        page = pdf[number - 1]
        try:
            width, height = (math.ceil(points * scale) for points in page.get_size())
            if (
                min(width, height) < 1
                or max(width, height) > MAX_SIDE
                or width * height > max_pixels
            ):
                return b"L"
            bitmap = page.render(scale=scale, draw_annots=False, may_draw_forms=False)
            try:
                image: Image.Image = bitmap.to_pil().convert("L")
            finally:
                bitmap.close()
        finally:
            page.close()
    if image.getextrema() == (255, 255):
        return b"B"
    stream = BytesIO()
    image.save(stream, format="PNG")
    return b"P" + stream.getvalue()


def main() -> None:
    if sys.platform.startswith("linux"):
        import resource

        soft, hard = resource.getrlimit(resource.RLIMIT_AS)
        limit = min(
            value for value in (768 * 1024**2, soft, hard) if value != resource.RLIM_INFINITY
        )
        resource.setrlimit(resource.RLIMIT_AS, (limit, hard))

    try:
        page, dpi, pixels = map(int, sys.argv[1:])
        content = sys.stdin.buffer.read(DEFAULT_MAX_BYTES + 1)
        result = (
            render_page(content, page, dpi, pixels)
            if 1 <= page <= 100
            and 72 <= dpi <= 180
            and 1 <= pixels <= 4_000_000
            and len(content) <= DEFAULT_MAX_BYTES
            else b"L"
        )
    except Exception:
        # The renderer is a process boundary. Diagnostics and input remain private.
        result = b"E"
    sys.stdout.buffer.write(result)


if __name__ == "__main__":
    main()
