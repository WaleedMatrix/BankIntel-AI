"""Trusted configuration, bounded local execution, and Tesseract TSV decoding."""

import csv
import os
import struct
import subprocess
import sys
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from time import monotonic
from typing import Annotated

from pydantic import Field

from bankintel.documents.extraction import (
    BlockType,
    BoundingRegion,
    ContentBlock,
    ExtractionErrorCode,
    ExtractionMethod,
    OcrEvidence,
    OcrStatus,
    SourcePage,
)
from bankintel.documents.identity import Contract

_MAX_PNG = 4_100_000
_MAX_TSV = 1_000_000
_PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
_TSV_FIELDS = (
    "level",
    "page_num",
    "block_num",
    "par_num",
    "line_num",
    "word_num",
    "left",
    "top",
    "width",
    "height",
    "conf",
    "text",
)
_PRLIMIT = Path("/usr/bin/prlimit")


class OcrLimits(Contract):
    dpi: Annotated[int, Field(ge=72, le=180)] = 180
    max_pixels: Annotated[int, Field(ge=1, le=4_000_000)] = 4_000_000
    max_pages: Annotated[int, Field(ge=1, le=8)] = 8
    page_seconds: Annotated[float, Field(gt=0, le=12)] = 12.0
    total_seconds: Annotated[float, Field(gt=0, le=45)] = 45.0


@dataclass(frozen=True)
class OcrConfig:
    executable: Path | None = None
    tessdata: Path | None = None
    language: str = "eng"

    @classmethod
    def from_environment(cls) -> "OcrConfig":
        executable = os.environ.get("BANKINTEL_TESSERACT")
        tessdata = os.environ.get("BANKINTEL_TESSDATA")
        return cls(Path(executable) if executable else None, Path(tessdata) if tessdata else None)

    def availability_issue(self) -> ExtractionErrorCode | None:
        try:
            if (
                self.executable is None
                or not self.executable.is_absolute()
                or self.executable.name.casefold() not in {"tesseract", "tesseract.exe"}
                or (os.name == "nt" and self.executable.suffix.casefold() != ".exe")
                or not self.executable.is_file()
                or not os.access(self.executable, os.X_OK)
            ):
                return ExtractionErrorCode.OCR_ENGINE_UNAVAILABLE
            if (
                self.language != "eng"
                or self.tessdata is None
                or not self.tessdata.is_absolute()
                or not (self.tessdata / "eng.traineddata").is_file()
            ):
                return ExtractionErrorCode.OCR_LANGUAGE_UNAVAILABLE
        except OSError:
            return ExtractionErrorCode.OCR_ENGINE_UNAVAILABLE
        return None


def _execute(command: list[str], payload: bytes, deadline: float) -> bytes:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise subprocess.TimeoutExpired(command[0], 0)
    environment = {
        key: os.environ[key]
        for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR")
        if key in os.environ
    }
    environment["OMP_THREAD_LIMIT"] = "1"
    return subprocess.run(
        command,
        input=payload,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=environment,
        timeout=remaining,
        check=True,
    ).stdout


def render(
    content: bytes, page: int, limits: OcrLimits, deadline: float
) -> tuple[bytes, int, int] | OcrStatus | ExtractionErrorCode:
    try:
        output = _execute(
            [
                sys.executable,
                "-I",
                "-m",
                "bankintel.documents.ocr_render",
                str(page),
                str(limits.dpi),
                str(limits.max_pixels),
            ],
            content,
            deadline,
        )
    except subprocess.TimeoutExpired:
        return ExtractionErrorCode.OCR_TIMEOUT
    except (OSError, subprocess.CalledProcessError):
        return ExtractionErrorCode.OCR_RENDER_FAILED
    if output == b"B":
        return OcrStatus.BLANK
    if output == b"L":
        return ExtractionErrorCode.OCR_RASTER_LIMIT

    png = output[1:]
    if not output.startswith(b"P") or not png.startswith(_PNG) or len(png) < 24:
        return ExtractionErrorCode.OCR_RENDER_FAILED
    width, height = struct.unpack_from(">II", png, 16)
    if not (1 <= width <= 3000 and 1 <= height <= 3000) or width * height > limits.max_pixels:
        return ExtractionErrorCode.OCR_RASTER_LIMIT
    if len(png) > _MAX_PNG:
        return ExtractionErrorCode.OCR_RASTER_LIMIT
    return png, width, height


def _lines(output: bytes, page: int, width: int, height: int) -> tuple[ContentBlock, ...]:
    if len(output) > _MAX_TSV:
        raise ValueError("OCR output limit")
    records = csv.DictReader(
        StringIO(output.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE
    )
    if tuple(records.fieldnames or ()) != _TSV_FIELDS:
        raise ValueError("Invalid OCR response")
    lines: dict[tuple[int, int, int], list[tuple[str, int, int, int, int]]] = {}
    count = 0
    for record in records:
        if record["level"] != "5" or not record["text"]:
            continue
        text = record["text"].strip()
        if not text:
            continue
        left, top, w, h = (int(record[key]) for key in ("left", "top", "width", "height"))
        right, bottom = left + w, top + h
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ValueError("Invalid OCR geometry")
        key = int(record["block_num"]), int(record["par_num"]), int(record["line_num"])
        lines.setdefault(key, []).append((text, left, top, right, bottom))
        count += 1
        if count > 2000 or len(lines) > 512:
            raise ValueError("OCR evidence limit")
    return tuple(
        ContentBlock(
            source_page=SourcePage(
                page_number=page,
                region=BoundingRegion(
                    left=min(word[1] for word in words) / width,
                    top=min(word[2] for word in words) / height,
                    right=max(word[3] for word in words) / width,
                    bottom=max(word[4] for word in words) / height,
                ),
            ),
            section_path=(),
            block_type=BlockType.PARAGRAPH,
            method=ExtractionMethod.OCR,
            text=" ".join(word[0] for word in words),
        )
        for words in lines.values()
    )


def recognize_page(
    content: bytes, page: int, config: OcrConfig, limits: OcrLimits, deadline: float
) -> OcrEvidence | ExtractionErrorCode:
    rendered = render(content, page, limits, deadline)
    if isinstance(rendered, ExtractionErrorCode):
        return rendered
    if rendered is OcrStatus.BLANK:
        return OcrEvidence(status=OcrStatus.BLANK)
    if not isinstance(rendered, tuple):
        return ExtractionErrorCode.OCR_RENDER_FAILED
    assert config.executable is not None and config.tessdata is not None
    png, width, height = rendered
    command = [
        str(config.executable),
        "stdin",
        "stdout",
        "--tessdata-dir",
        str(config.tessdata),
        "-l",
        "eng",
        "--dpi",
        str(limits.dpi),
        "--psm",
        "6",
        "tsv",
    ]
    if sys.platform.startswith("linux") and _PRLIMIT.is_file():
        command = [str(_PRLIMIT), "--as=805306368", "--", *command]
    try:
        output = _execute(command, png, deadline)
        lines = _lines(output, page, width, height)
    except subprocess.TimeoutExpired:
        return ExtractionErrorCode.OCR_TIMEOUT
    except (OSError, subprocess.CalledProcessError, ValueError, TypeError, csv.Error):
        return ExtractionErrorCode.OCR_ENGINE_FAILED
    return (
        OcrEvidence(status=OcrStatus.RECOGNIZED, observations=lines)
        if lines
        else ExtractionErrorCode.OCR_NO_TEXT
    )
