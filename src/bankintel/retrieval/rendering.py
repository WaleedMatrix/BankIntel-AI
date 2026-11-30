"""Render retrieval inputs while keeping all generated text outside source fragments."""

import json
from dataclasses import dataclass

from bankintel.retrieval.contracts import ChunkNotice, TableFragment, TextFragment
from bankintel.retrieval.tokens import TokenCounter

TEXT_SEPARATOR = "\n\n"


def render_rows(rows: tuple[tuple[str, ...], ...]) -> str:
    return "\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows)


def render_table(table: TableFragment) -> str:
    rows = render_rows(table.rows)
    notes = "\n".join(json.dumps(note, ensure_ascii=False) for note in table.footnotes)
    return "\n".join(part for part in (rows, "Notes\n" + notes if notes else "") if part)


def common_section(fragments: tuple[TextFragment, ...]) -> tuple[str, ...]:
    section = fragments[0].source.section_path
    for fragment in fragments[1:]:
        other = fragment.source.section_path
        limit = min(len(section), len(other))
        for index in range(limit):
            if section[index] != other[index]:
                limit = index
                break
        section = section[:limit]
    return section


def section_context(
    section: tuple[str, ...], limit: int, counter: TokenCounter
) -> tuple[str, tuple[ChunkNotice, ...]]:
    if not section:
        return "", ()
    prefix = "Section: " + " / ".join(section) + TEXT_SEPARATOR
    if counter.count(prefix) > limit // 4:
        return "", (ChunkNotice.SECTION_CONTEXT_OMITTED,)
    return prefix, ()


@dataclass(frozen=True)
class ChunkDraft:
    section_path: tuple[str, ...]
    text: tuple[TextFragment, ...] = ()
    table: TableFragment | None = None
    context_prefix: str = ""
    notices: tuple[ChunkNotice, ...] = ()

    def render(self) -> str:
        body = (
            render_table(self.table)
            if self.table is not None
            else TEXT_SEPARATOR.join(fragment.text for fragment in self.text)
        )
        return self.context_prefix + body
