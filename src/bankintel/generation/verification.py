"""Validate closed model drafts and verify literal claims against server-owned facts."""

import json

from pydantic import ValidationError

from .contracts import Abstention, GenerationError, GenerationIssue, ModelDraft, VerifiedClaim
from .evidence import Fact, Slot


def _unique_pairs(items: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate JSON key")
    return result


def parse(raw: str) -> ModelDraft:
    try:
        json.loads(raw, object_pairs_hook=_unique_pairs)
        return ModelDraft.model_validate_json(raw)
    except (ValueError, RecursionError, ValidationError):
        raise GenerationError(GenerationIssue.OUTPUT_INVALID) from None


def verify(
    draft: ModelDraft, slots: tuple[Slot, ...], sources: dict[str, Fact]
) -> tuple[tuple[VerifiedClaim, ...], Abstention | None]:
    if draft.status == "abstain":
        return (), Abstention.MODEL_ABSTAINED
    records: dict[Slot, tuple[str, Fact]] = {}
    for claim in draft.claims:
        fact = sources.get(claim.source)
        if fact is None:
            return (), Abstention.BAD_CITATION
        if claim.quote is not None and claim.quote != fact.quote:
            return (), Abstention.BAD_QUOTE
        if fact.slot not in slots or fact.slot in records or claim.value != fact.value:
            return (), Abstention.UNSUPPORTED_CLAIM
        records[fact.slot] = claim.source, fact
    if set(records) != set(slots):
        return (), Abstention.MISSING_SUPPORT
    return tuple(
        VerifiedClaim(
            claim_id=f"claim-{i}",
            subject=slot[0],
            field=slot[1],
            value=records[slot][1].value,
            citation=records[slot][1].citation(records[slot][0]),
        )
        for i, slot in enumerate(slots, start=1)
    ), None
