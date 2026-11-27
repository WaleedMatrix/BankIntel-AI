"""Conservative page geometry and layout rules for native PDF text."""

import re
from collections import Counter
from dataclasses import dataclass, field
from statistics import median
from typing import Any

from pdfplumber.page import Page

from bankintel.documents.extraction import (
    BlockType,
    BoundingRegion,
    ContentBlock,
    ExtractionMethod,
    QualityFlag,
    SourcePage,
    Table,
)

Box = tuple[float, float, float, float]
Word = dict[str, Any]
_NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)\.?\s")
_LIST = re.compile(r"^(?:[-–•]|\([a-z]\))\s")
_PRINTED_PAGE = re.compile(r"^(?:printed )?page \d+(?: of \d+)?$", re.IGNORECASE)


@dataclass
class Element:
    box: Box
    text: str | None = None
    table: Table | None = None
    size: float = 0
    bold: bool = False
    flags: tuple[QualityFlag, ...] = ()

    @property
    def heading(self) -> bool:
        return self.text is not None and self.bold and self.size >= 12


@dataclass
class Layout:
    number: int
    bounds: Box
    elements: list[Element] = field(default_factory=list)


def region(box: Box, bounds: Box) -> BoundingRegion | None:
    x0, top, x1, bottom = bounds
    if x1 <= x0 or bottom <= top:
        return None
    left, upper, right, lower = (
        min(1.0, max(0.0, value))
        for value in (
            (box[0] - x0) / (x1 - x0),
            (box[1] - top) / (bottom - top),
            (box[2] - x0) / (x1 - x0),
            (box[3] - top) / (bottom - top),
        )
    )
    if left >= right or upper >= lower:
        return None
    return BoundingRegion(left=left, top=upper, right=right, bottom=lower)


def _box(word: Word) -> Box:
    return float(word["x0"]), float(word["top"]), float(word["x1"]), float(word["bottom"])


def _inside(word: Word, box: Box) -> bool:
    x0, top, x1, bottom = _box(word)
    return box[0] <= (x0 + x1) / 2 < box[2] and box[1] <= (top + bottom) / 2 < box[3]


def _is_bold(word: Word) -> bool:
    return any("bold" in char["fontname"].casefold() for char in word["chars"])


def _lines(words: list[Word], gap: float) -> list[Element]:
    bands: list[list[Word]] = []
    for word in sorted(words, key=lambda w: w["top"]):
        if not bands or word["top"] - bands[-1][0]["top"] > 3:
            bands.append([])
        bands[-1].append(word)

    lines: list[Element] = []
    for band in bands:
        segments: list[list[Word]] = []
        for word in sorted(band, key=lambda w: w["x0"]):
            if not segments or word["x0"] - segments[-1][-1]["x1"] > gap:
                segments.append([])
            segments[-1].append(word)
        for segment in segments:
            boxes = [_box(word) for word in segment]
            style_sizes = [float(char["size"]) for word in segment for char in word["chars"]]
            lines.append(
                Element(
                    box=(
                        min(box[0] for box in boxes),
                        min(box[1] for box in boxes),
                        max(box[2] for box in boxes),
                        max(box[3] for box in boxes),
                    ),
                    text=" ".join(word["text"] for word in segment),
                    size=median(style_sizes) if style_sizes else 0,
                    bold=sum(_is_bold(word) for word in segment) > len(segment) / 2,
                )
            )
    return lines


def page_elements(page: Page) -> tuple[list[Element], tuple[QualityFlag, ...]]:
    words = page.extract_words(return_chars=True)
    tables: list[Element] = []
    flags: tuple[QualityFlag, ...] = ()
    for candidate in page.find_tables():
        rows = candidate.extract()
        if len(rows) < 2 or len(rows[0]) < 2:
            flags = (QualityFlag.TABLE_STRUCTURE_UNCERTAIN,)
            continue

        # Absent grid cells may indicate spans. Keep all raw page text and flag the result.
        incomplete = any(cell is None for row in rows for cell in row)
        width = len(rows[0])
        if any(len(row) != width for row in rows):
            flags = (QualityFlag.TABLE_STRUCTURE_UNCERTAIN,)
            continue
        header_words = [word for word in words if _inside(word, candidate.rows[0].bbox)]
        header_rows = int(
            bool(header_words)
            and sum(_is_bold(word) for word in header_words) > len(header_words) / 2
        )
        tables.append(
            Element(
                box=candidate.bbox,
                table=Table(
                    rows=tuple(
                        tuple(cell if cell is not None else "" for cell in row) for row in rows
                    ),
                    header_rows=header_rows,
                ),
                flags=(QualityFlag.TABLE_STRUCTURE_UNCERTAIN,) if incomplete else (),
            )
        )

    if not tables and len(page.horizontal_edges) >= 3 and len(page.vertical_edges) >= 3:
        flags = (QualityFlag.TABLE_STRUCTURE_UNCERTAIN,)
    lines = _lines(
        [word for word in words if not any(_inside(word, table.box) for table in tables)],
        max(32, page.width * 0.075),
    )
    for line in lines:
        text = line.text or ""
        marker = re.match(r"^(\*+)\s", text)
        if marker is None or len(text) > 300:
            continue
        matches = [
            item
            for item in tables
            if item.table is not None
            and 0 <= line.box[1] - item.box[3] <= 32
            and item.box[0] - 5 <= line.box[0] <= item.box[2]
            and any(cell.rstrip().endswith(marker[1]) for row in item.table.rows for cell in row)
        ]
        if len(matches) == 1 and (table := matches[0].table) is not None:
            matches[0].table = table.model_copy(update={"footnotes": (*table.footnotes, text)})
    return lines + tables, flags


def _running_key(element: Element, bounds: Box) -> tuple[QualityFlag, str] | None:
    if element.text is None:
        return None
    position = region(element.box, bounds)
    if position is None:
        return None
    if position.bottom < 0.075:
        return QualityFlag.RUNNING_HEADER, element.text
    if position.top > 0.92:
        label = "printed page number" if _PRINTED_PAGE.fullmatch(element.text) else element.text
        return QualityFlag.RUNNING_FOOTER, label
    return None


def mark_running_text(layouts: list[Layout]) -> None:
    frequency: Counter[tuple[QualityFlag, str]] = Counter()
    for layout in layouts:
        frequency.update(
            {key for element in layout.elements if (key := _running_key(element, layout.bounds))}
        )
    for layout in layouts:
        for element in layout.elements:
            key = _running_key(element, layout.bounds)
            if key is not None and frequency[key] > 1:
                element.flags += (key[0],)


def _reading_order(layout: Layout) -> tuple[list[Element], bool]:
    midpoint = (layout.bounds[0] + layout.bounds[2]) / 2
    ordered = sorted(layout.elements, key=lambda element: (element.box[1], element.box[0]))
    result: list[Element] = []
    group: list[Element] = []
    uncertain = False

    def emit() -> None:
        nonlocal uncertain
        left = [item for item in group if item.box[2] <= midpoint - 8]
        right = [item for item in group if item.box[0] >= midpoint + 8]
        aligned = sum(
            any(abs(a.box[1] - b.box[1]) <= 5 for b in right) for a in left if not a.heading
        )
        if aligned >= 2:
            result.extend(left)
            result.extend(right)
        else:
            result.extend(group)
            uncertain |= aligned == 1
        group.clear()

    for element in ordered:
        if (
            element.box[0] < midpoint + 8
            and element.box[2] > midpoint - 8
            or any(
                flag in element.flags
                for flag in (QualityFlag.RUNNING_HEADER, QualityFlag.RUNNING_FOOTER)
            )
        ):
            emit()
            result.append(element)
        else:
            group.append(element)
    emit()
    return result, uncertain


def _merge_paragraphs(elements: list[Element]) -> list[Element]:
    merged: list[Element] = []
    for element in elements:
        prior = merged[-1] if merged else None
        if (
            prior is not None
            and prior.text is not None
            and element.text is not None
            and not prior.heading
            and not element.heading
            and not prior.flags
            and not element.flags
            and not _LIST.match(prior.text)
            and not _LIST.match(element.text)
            and abs(prior.box[0] - element.box[0]) <= 3
            and 0 <= element.box[1] - prior.box[3] <= 5
            and abs(prior.size - element.size) <= 1
        ):
            prior.text += "\n" + element.text
            prior.box = (
                min(prior.box[0], element.box[0]),
                prior.box[1],
                max(prior.box[2], element.box[2]),
                element.box[3],
            )
        else:
            merged.append(element)
    return merged


def to_blocks(layout: Layout, sections: list[tuple[int, str]]) -> tuple[list[ContentBlock], bool]:
    ordered, uncertain = _reading_order(layout)
    blocks: list[ContentBlock] = []
    for element in _merge_paragraphs(ordered):
        flags = element.flags
        kind = BlockType.PARAGRAPH
        running = bool({QualityFlag.RUNNING_HEADER, QualityFlag.RUNNING_FOOTER}.intersection(flags))
        if element.table is not None:
            kind = BlockType.TABLE
        elif element.heading and not running and element.text is not None:
            kind = BlockType.HEADING
            numbered = _NUMBERED.match(element.text)
            if len(element.text) <= 300 and (numbered or element.size >= 16):
                level = len(numbered[1].split(".")) if numbered else 0
                while sections and sections[-1][0] >= level:
                    sections.pop()
                if level > 1 and (not sections or sections[-1][0] != level - 1):
                    flags += (QualityFlag.LAYOUT_UNCERTAIN,)
                sections.append((level, element.text))
            else:
                flags += (QualityFlag.LAYOUT_UNCERTAIN,)
        elif element.text is not None and _LIST.match(element.text):
            kind = BlockType.LIST_ITEM
        blocks.append(
            ContentBlock(
                source_page=SourcePage(
                    page_number=layout.number, region=region(element.box, layout.bounds)
                ),
                section_path=() if running else tuple(label for _, label in sections),
                block_type=kind,
                method=ExtractionMethod.NATIVE,
                text=element.text,
                table=element.table,
                quality_flags=flags,
            )
        )
    return blocks, uncertain
