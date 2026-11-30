"""Deterministically split exact extraction text and retain block-local offsets."""

import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterator

from bankintel.retrieval.contracts import (
    ChunkingConfiguration,
    ChunkNotice,
    SourceReference,
    Span,
    Strategy,
    TextFragment,
)
from bankintel.retrieval.rendering import (
    TEXT_SEPARATOR,
    ChunkDraft,
    common_section,
    section_context,
)
from bankintel.retrieval.tokens import TokenCounter, fitting_prefix, fitting_suffix

# Require whitespace after sentence punctuation, and skip common English abbreviations.
_BOUNDARIES = (
    re.compile(r"\r?\n[^\S\r\n]*(?:\r?\n)+"),
    re.compile(r"\r\n|\n|\r"),
    re.compile(r"(?<!\bMr)(?<!\bMs)(?<!\bDr)(?<!\bNo)(?<!\be\.g)(?<!\bi\.e)[.!?][\"')\]]*\s+"),
    re.compile(r"\s+"),
)


class TextStream:
    def __init__(self, blocks: list[tuple[SourceReference, str]], strategy: Strategy) -> None:
        self.blocks = blocks
        self.starts: list[int] = []
        self.ends: list[int] = []
        length = 0
        for _, text in blocks:
            self.starts.append(length)
            self.ends.append(length + len(text))
            length += len(text) + len(TEXT_SEPARATOR)
        self.body = TEXT_SEPARATOR.join(text for _, text in blocks)
        self.boundaries = (
            tuple(
                tuple(match.end() for match in regex.finditer(self.body)) for regex in _BOUNDARIES
            )
            if strategy is not Strategy.FIXED
            else ()
        )

    def next_source(self, offset: int) -> int:
        index = bisect_right(self.ends, offset)
        return max(offset, self.starts[index]) if index < len(self.starts) else len(self.body)

    def source_end(self, offset: int) -> int:
        # A cut in the generated separator adds no original source characters.
        index = bisect_left(self.starts, offset) - 1
        return min(offset, self.ends[index]) if index >= 0 else 0

    def fragments(self, start: int, end: int) -> tuple[TextFragment, ...]:
        first = bisect_right(self.ends, start)
        last = bisect_left(self.starts, end)
        fragments = []
        for index in range(first, last):
            source, text = self.blocks[index]
            a = max(0, start - self.starts[index])
            b = min(len(text), end - self.starts[index])
            fragments.append(TextFragment(source=source, span=Span(start=a, end=b), text=text[a:b]))
        return tuple(fragments)

    def preferred_end(self, start: int, target: int, maximum: int, strategy: Strategy) -> int:
        if target == len(self.body) or (
            maximum == len(self.body) and strategy is Strategy.STRUCTURE
        ):
            return len(self.body)
        minimum = start + max(1, (target - start) // 2)
        if strategy is Strategy.STRUCTURE:
            index = bisect_left(self.ends, target)
            if index < len(self.ends) and self.ends[index] <= maximum:
                return self.ends[index]
            if index > 0 and self.ends[index - 1] >= minimum:
                return self.ends[index - 1]
        for boundaries in self.boundaries:
            index = bisect_right(boundaries, target) - 1
            if index >= 0 and boundaries[index] >= minimum:
                return boundaries[index]
        return target


def _text_draft(
    stream: TextStream, start: int, end: int, prefix: str, notices: tuple[ChunkNotice, ...]
) -> ChunkDraft:
    fragments = stream.fragments(start, end)
    return ChunkDraft(
        common_section(fragments), text=fragments, context_prefix=prefix, notices=notices
    )


def split_text(
    blocks: list[tuple[SourceReference, str]],
    configuration: ChunkingConfiguration,
    counter: TokenCounter,
) -> Iterator[ChunkDraft]:
    strategy = configuration.strategy
    stream = TextStream(blocks, strategy)
    prefix = ""
    notices: tuple[ChunkNotice, ...] = ()
    if strategy is Strategy.STRUCTURE:
        prefix, notices = section_context(
            blocks[0][0].section_path, configuration.target_tokens, counter
        )
    start = previous_end = 0
    while start < len(stream.body):
        target = start + fitting_prefix(
            stream.body, start, prefix, configuration.target_tokens, counter
        )
        maximum = target
        if strategy is Strategy.STRUCTURE:
            maximum = max(
                target,
                start
                + fitting_prefix(stream.body, start, prefix, configuration.max_tokens, counter),
            )
        end = stream.source_end(stream.preferred_end(start, target, maximum, strategy))
        if end <= previous_end and start < previous_end:
            start = stream.next_source(previous_end)
            continue
        if end <= start:
            raise ValueError("Token budget cannot fit the next source character")
        draft = _text_draft(stream, start, end, prefix, notices)
        if counter.count(draft.render()) > configuration.max_tokens:
            # An exact tokenizer can count a shorter slice as more tokens.
            end = stream.source_end(target)
            if end <= max(start, previous_end):
                raise ValueError("Token counter cannot fit the mapped source window")
            draft = _text_draft(stream, start, end, prefix, notices)
            if counter.count(draft.render()) > configuration.max_tokens:
                raise ValueError("Token counter cannot fit the mapped source window")
        yield draft
        if end == len(stream.body):
            break

        overlap_start = start
        if strategy is Strategy.STRUCTURE:
            # Structure-aware overlap is confined to the block being split.
            index = bisect_right(stream.starts, end - 1) - 1
            overlap_start = end if end >= stream.ends[index] else max(start, stream.starts[index])
        overlap = fitting_suffix(
            stream.body[overlap_start:end], configuration.overlap_tokens, counter
        )
        previous_end = end
        start = stream.next_source(max(start + 1, end - overlap))
