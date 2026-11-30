"""Build and validate an immutable chunk set for one prepared extraction run."""

from collections.abc import Iterator

from bankintel.documents.extraction import BlockType, ContentBlock
from bankintel.retrieval.contracts import (
    Chunk,
    ChunkingConfiguration,
    ChunkPayload,
    ChunkSet,
    ChunkSetPayload,
    ExcludedTable,
    SourceReference,
    Strategy,
    fingerprint,
)
from bankintel.retrieval.evidence import PreparedEvidence
from bankintel.retrieval.rendering import ChunkDraft
from bankintel.retrieval.tables import split_table
from bankintel.retrieval.text import split_text
from bankintel.retrieval.tokens import CodePointEstimate, TokenCounter
from bankintel.retrieval.validation import source_references, validate_chunk_set


def _barrier(source: SourceReference, strategy: Strategy) -> tuple[object, ...]:
    quality = (frozenset(source.block_flags), frozenset(source.page_flags))
    if strategy is Strategy.STRUCTURE:
        return (*quality, source.section_path)
    return quality


def _drafts(
    inputs: tuple[tuple[SourceReference, ContentBlock], ...],
    configuration: ChunkingConfiguration,
    counter: TokenCounter,
    trusted_tables: frozenset[int],
) -> Iterator[ChunkDraft]:
    group: list[tuple[SourceReference, str]] = []
    for source, block in inputs:
        if group and (
            block.table is not None
            or _barrier(group[0][0], configuration.strategy)
            != _barrier(source, configuration.strategy)
            or (
                configuration.strategy is Strategy.STRUCTURE
                and block.block_type is BlockType.HEADING
            )
        ):
            yield from split_text(group, configuration, counter)
            group = []
        if block.table is not None:
            if source.block_index in trusted_tables:
                yield from split_table(source, block.table, configuration, counter)
        elif block.text is not None:
            group.append((source, block.text))
    if group:
        yield from split_text(group, configuration, counter)


DEFAULT_CONFIGURATION = ChunkingConfiguration()
DEFAULT_COUNTER = CodePointEstimate()


def build_chunks(
    evidence: PreparedEvidence,
    configuration: ChunkingConfiguration = DEFAULT_CONFIGURATION,
    *,
    counter: TokenCounter = DEFAULT_COUNTER,
) -> ChunkSet:
    if configuration.counting_method != counter.method:
        raise ValueError("The configured counting method must match the token counter")
    refs = source_references(evidence)
    sha256 = configuration.sha256
    inputs = tuple(zip(refs, evidence.result.blocks, strict=True))
    trusted = frozenset(evidence.trusted_tables)
    chunks = []
    for index, draft in enumerate(_drafts(inputs, configuration, counter, trusted)):
        rendered = draft.render()
        chunks.append(
            Chunk.seal(
                ChunkPayload(
                    scope=evidence.scope,
                    configuration=configuration,
                    configuration_sha256=sha256,
                    sequence=index,
                    kind="table" if draft.table is not None else "text",
                    section_path=draft.section_path,
                    text=draft.text,
                    table=draft.table,
                    context_prefix=draft.context_prefix,
                    retrieval_text=rendered,
                    token_count=counter.count(rendered),
                    token_count_kind=counter.kind,
                    notices=draft.notices,
                )
            )
        )
    chunk_set = ChunkSet.seal(
        ChunkSetPayload(
            scope=evidence.scope,
            configuration=configuration,
            configuration_sha256=sha256,
            evidence_sha256=fingerprint("bankintel:ordered-extraction:v1", evidence.result),
            chunks=tuple(chunks),
            excluded_tables=tuple(
                ExcludedTable(source=source)
                for source, block in inputs
                if block.table is not None and source.block_index not in trusted
            ),
        )
    )
    validate_chunk_set(chunk_set, evidence, counter)
    return chunk_set
