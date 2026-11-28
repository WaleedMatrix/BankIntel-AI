"""PostgreSQL ranking expressions over explicitly selected and eligible evidence."""

from typing import Any

from sqlalchemy import REAL, ColumnElement, Select, Table, cast, func, literal, or_, select
from sqlalchemy.dialects.postgresql import REGCONFIG, array
from sqlalchemy.ext.asyncio import AsyncSession

from bankintel.documents.persistence_schema import runs, versions
from bankintel.embeddings.contracts import EmbeddingVector
from bankintel.embeddings.schema import generations, segments
from bankintel.retrieval.lexical_schema import lexical_entries, lexical_generations
from bankintel.retrieval.lexical_terms import query_atoms
from bankintel.retrieval.search_contracts import LexicalConfiguration, TrustedRetrievalScope


def _still_eligible(header: Table, scope: TrustedRetrievalScope) -> ColumnElement[bool]:
    # A successor can be added after the Python scope resolution. Recheck it
    # in the ranking statement's database snapshot, before applying LIMIT.
    successor = versions.alias("retrieval_successor")
    subsequent = select(successor.c.version_id).where(
        successor.c.predecessor_id == versions.c.version_id
    )
    guards = [
        versions.c.version_id == header.c.version_id,
        runs.c.run_id == header.c.run_id,
        runs.c.sealed,
        runs.c.status != "failed",
        versions.c.access == header.c.access,
        versions.c.access.in_(tuple(sorted(scope.permitted_access))),
        versions.c.lifecycle != "withdrawn",
        or_(runs.c.status == "complete", header.c.review_confirmed),
    ]
    if scope.as_of is None:
        guards.append(versions.c.lifecycle == "active")
    else:
        subsequent = subsequent.where(successor.c.effective_from <= scope.as_of)
        guards.extend(
            (
                versions.c.effective_from <= scope.as_of,
                or_(
                    versions.c.end_state == "not_applicable",
                    versions.c.effective_until > scope.as_of,
                ),
            )
        )
    if scope.published_on_or_before is not None:
        guards.extend(
            (
                versions.c.publication_state == "known",
                versions.c.publication_date <= scope.published_on_or_before,
            )
        )
    evidence = (
        select(versions.c.version_id)
        .select_from(versions.join(runs, runs.c.version_id == versions.c.version_id))
        .where(*guards, ~subsequent.correlate(versions).exists())
        .correlate(header)
    )
    return evidence.exists()


def lexical_query(text: str, profile: LexicalConfiguration) -> ColumnElement[Any]:
    atoms, refs = query_atoms(text, include_references=profile.exact_references)
    dictionary = cast(literal(profile.dictionary), REGCONFIG)
    expression: ColumnElement[Any] = func.plainto_tsquery(dictionary, "")
    for atom in atoms:
        constructor = func.phraseto_tsquery if atom.phrase else func.plainto_tsquery
        expression = expression.op("||")(constructor(dictionary, atom.text))
    simple = cast(literal("simple"), REGCONFIG)
    for ref in refs:
        expression = expression.op("||")(func.plainto_tsquery(simple, ref))
    return expression


def lexical_ranking(
    query: ColumnElement[Any],
    profile: LexicalConfiguration,
    scope: TrustedRetrievalScope,
    allowed: tuple[str, ...],
    limit: int,
) -> Select[tuple[Any, ...]]:
    channels = (1.0, 1.0, 1.0, 1.0) if profile.weighting == "uniform" else (0.1, 0.55, 0.8, 1.0)
    weights = array([cast(literal(value), REAL) for value in channels])
    score = func.ts_rank_cd(weights, lexical_entries.c.search_vector, query, 32).label("score")
    return (
        select(
            lexical_entries.c.generation_id,
            lexical_entries.c.parent_chunk_id,
            lexical_entries.c.fields_sha256,
            score,
        )
        .join(
            lexical_generations,
            lexical_entries.c.generation_id == lexical_generations.c.generation_id,
        )
        .where(
            lexical_generations.c.sealed,
            lexical_generations.c.generation_id.in_(allowed),
            lexical_generations.c.profile_sha256 == profile.sha256,
            _still_eligible(lexical_generations, scope),
            lexical_entries.c.search_vector.op("@@", is_comparison=True)(query),
        )
        .order_by(score.desc(), lexical_entries.c.parent_chunk_id, lexical_entries.c.generation_id)
        .limit(limit)
    )


async def has_search_terms(session: AsyncSession, query: ColumnElement[Any]) -> bool:
    return bool(await session.scalar(select(func.numnode(query))))


def semantic_ranking(
    vector: EmbeddingVector,
    inference_sha256: str,
    scope: TrustedRetrievalScope,
    allowed: tuple[str, ...],
    limit: int,
) -> Select[tuple[Any, ...]]:
    distance = segments.c.embedding.cosine_distance(list(vector.values))
    segment_order = (
        func.row_number()
        .over(
            partition_by=segments.c.parent_chunk_id,
            order_by=(distance, segments.c.segment_id, segments.c.generation_id),
        )
        .label("within_parent")
    )
    scored = (
        select(
            segments.c.generation_id,
            segments.c.parent_chunk_id,
            segments.c.segment_id,
            segments.c.input_sha256,
            segments.c.descriptor,
            distance.label("score"),
            segment_order,
        )
        .join(generations, segments.c.generation_id == generations.c.generation_id)
        .where(
            generations.c.sealed,
            generations.c.generation_id.in_(allowed),
            generations.c.configuration_sha256 == inference_sha256,
            segments.c.model_id == vector.model_id,
            segments.c.dimensions == vector.dimensions,
            _still_eligible(generations, scope),
        )
        .subquery()
    )
    return (
        select(
            scored.c.generation_id,
            scored.c.parent_chunk_id,
            scored.c.segment_id,
            scored.c.input_sha256,
            scored.c.descriptor,
            scored.c.score,
        )
        .where(scored.c.within_parent == 1)
        .order_by(scored.c.score, scored.c.parent_chunk_id, scored.c.generation_id)
        .limit(limit)
    )
