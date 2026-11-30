"""Bounded CSV and OOXML worksheet readers with one-based original coordinates."""

import csv
import re
from dataclasses import dataclass
from io import BytesIO, StringIO
from pathlib import PurePosixPath
from time import monotonic
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from bankintel.documents.validation import DEFAULT_MAX_BYTES

_MAX_ROWS = 20_000
_MAX_COLS = 256
_MAX_CELLS = 120_000
_MAX_MEMBERS = 128
_MAX_XML = 8 * 1024 * 1024
_MAX_EXPANDED = 32 * 1024 * 1024
_MAX_TEXT = 8_192
_SS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_DOCREL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_COORD = re.compile(r"([A-Z]{1,3})([1-9][0-9]{0,5})")


@dataclass(frozen=True)
class Cell:
    row: int
    column: int
    original: str | None
    storage: str


@dataclass(frozen=True)
class Grid:
    sheet: str
    cells: tuple[Cell, ...]


def _clock(deadline: float) -> None:
    if monotonic() > deadline:
        raise ValueError("table_time_limit")


def _size(content: bytes) -> None:
    if not 1 <= len(content) <= DEFAULT_MAX_BYTES:
        raise ValueError("table_size_limit")


def _cell(row: int, column: int, value: str | None, storage: str) -> Cell:
    if not 1 <= row <= _MAX_ROWS or not 1 <= column <= _MAX_COLS:
        raise ValueError("table_dimension_limit")
    if value is not None and (len(value) > _MAX_TEXT or "\x00" in value):
        raise ValueError("table_cell_limit")
    return Cell(row, column, value, storage)


def read_csv(content: bytes) -> Grid:
    _size(content)
    deadline = monotonic() + 5
    cells: list[Cell] = []
    try:
        reader = csv.reader(StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        while True:
            _clock(deadline)
            row = reader.line_num + 1
            values = next(reader, None)
            if values is None:
                break
            if row != reader.line_num:
                raise ValueError("csv_multiline_record")
            if len(cells) + len(values) > _MAX_CELLS or row > _MAX_ROWS:
                raise ValueError("table_cell_limit")
            cells.extend(_cell(row, col, item, "text") for col, item in enumerate(values, 1))
    except (UnicodeError, csv.Error):
        raise ValueError("invalid_csv") from None
    return Grid("csv", tuple(cells))


def _xml(book: ZipFile, name: str) -> ET.Element:
    try:
        with book.open(name) as stream:
            data = stream.read(_MAX_XML + 1)
        if len(data) > _MAX_XML:
            raise ValueError("workbook_expansion_limit")
        text = data.decode("utf-8-sig")
        if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper() or "\x00" in text:
            raise ValueError("unsafe_workbook_xml")
        return ET.fromstring(text)
    except (UnicodeError, ET.ParseError, KeyError):
        raise ValueError("invalid_workbook_xml") from None


def _package(book: ZipFile, deadline: float) -> set[str]:
    members = book.infolist()
    names = {part.filename for part in members}
    if (
        len(names) != len(members)
        or len(names) > _MAX_MEMBERS
        or sum(part.file_size for part in members) > _MAX_EXPANDED
    ):
        raise ValueError("workbook_expansion_limit")
    for part in members:
        _clock(deadline)
        name = part.filename
        if (
            not name
            or name.startswith("/")
            or "\\" in name
            or ".." in PurePosixPath(name).parts
            or part.flag_bits & 1
            or part.file_size > _MAX_XML
        ):
            raise ValueError("unsafe_workbook_part")
        low = name.casefold()
        if any(token in low for token in ("vbaproject", "externallinks/", "embeddings/")):
            raise ValueError("unsupported_workbook_part")
        if low.endswith(".rels"):
            for rel in _xml(book, name):
                if rel.get("TargetMode", "").casefold() == "external":
                    raise ValueError("external_workbook_link")
    content_types = _xml(book, "[Content_Types].xml")
    if any("macroenabled" in line.get("ContentType", "").casefold() for line in content_types):
        raise ValueError("unsupported_workbook_part")
    return names


def _sheet_path(book: ZipFile, sheet: str) -> str:
    root = _xml(book, "xl/workbook.xml")
    found = [s for s in root.findall(f"{_SS}sheets/{_SS}sheet") if s.get("name") == sheet]
    if len(found) != 1:
        raise ValueError("unknown_worksheet")
    wanted = found[0].get(f"{{{_DOCREL}}}id")
    rels = _xml(book, "xl/_rels/workbook.xml.rels")
    targets = [
        rel.get("Target", "")
        for rel in rels.findall(f"{_REL}Relationship")
        if wanted and rel.get("Id") == wanted and rel.get("Type") == f"{_DOCREL}/worksheet"
    ]
    if len(targets) != 1:
        raise ValueError("invalid_worksheet_reference")
    target = targets[0].lstrip("/") if targets[0].startswith("/") else f"xl/{targets[0]}"
    if not re.fullmatch(r"xl/worksheets/[^/\\]+\.xml", target):
        raise ValueError("invalid_worksheet_reference")
    return target


def _rich(node: ET.Element) -> str:
    return "".join(item.text or "" for item in node.iter(f"{_SS}t"))


def _value(node: ET.Element, shared: tuple[str, ...]) -> tuple[str | None, str]:
    if node.find(f"{_SS}f") is not None:
        return None, "formula"
    kind = node.get("t", "n")
    value = node.findtext(f"{_SS}v")
    if kind == "s":
        if value is None or not re.fullmatch(r"[0-9]{1,6}", value) or int(value) >= len(shared):
            raise ValueError("invalid_shared_string_reference")
        return shared[int(value)], "text"
    if kind == "inlineStr":
        return _rich(node), "text"
    if kind in ("n", "str"):
        return value, "numeric" if kind == "n" else "text"
    return value, "unsupported"


def _worksheet(root: ET.Element, shared: tuple[str, ...], deadline: float) -> tuple[Cell, ...]:
    cells: list[Cell] = []
    coords: set[tuple[int, int]] = set()
    for parent in root.findall(f"{_SS}sheetData/{_SS}row"):
        _clock(deadline)
        for node in parent.findall(f"{_SS}c"):
            if len(cells) >= _MAX_CELLS:
                raise ValueError("table_cell_limit")
            coordinate = _COORD.fullmatch(node.get("r", ""))
            if coordinate is None or parent.get("r") != coordinate[2]:
                raise ValueError("invalid_worksheet_coordinate")
            column = 0
            for letter in coordinate[1]:
                column = column * 26 + ord(letter) - ord("A") + 1
            row = int(coordinate[2])
            if (row, column) in coords:
                raise ValueError("duplicate_worksheet_coordinate")
            coords.add((row, column))
            cells.append(_cell(row, column, *_value(node, shared)))
    return tuple(cells)


def read_xlsx(content: bytes, sheet: str) -> Grid:
    _size(content)
    deadline = monotonic() + 5
    try:
        with ZipFile(BytesIO(content)) as book:
            names = _package(book, deadline)
            path = _sheet_path(book, sheet)
            shared = (
                tuple(_rich(node) for node in _xml(book, "xl/sharedStrings.xml"))
                if "xl/sharedStrings.xml" in names
                else ()
            )
            if len(shared) > _MAX_CELLS:
                raise ValueError("table_cell_limit")
            cells = _worksheet(_xml(book, path), shared, deadline)
            _clock(deadline)
            return Grid(sheet, cells)
    except (BadZipFile, NotImplementedError, RuntimeError, OSError):
        raise ValueError("invalid_workbook") from None
