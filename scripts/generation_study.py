"""Stage measurements and verifier controls for the Task 306 development corpus."""

from collections import Counter
from dataclasses import dataclass
from typing import Literal, TypedDict

from bankintel.generation.context import Assembled, record_issue
from bankintel.generation.contracts import Abstention, DraftClaim, GenerationIssue, ModelDraft
from bankintel.generation.evidence import Fact, Slot, collect, question_slots
from bankintel.generation.verification import parse, verify
from bankintel.retrieval.rerank_contracts import Candidate
from scripts.generation_fixtures import Question, Reference


def reference_in_candidate(
    reference: Reference, candidate: Candidate, aliases: dict[str, str]
) -> bool:
    if aliases[candidate.parent_chunk_id] != reference.document:
        return False
    if reference.row is None:
        original = f"The {reference.subject} {reference.field} is {reference.value}."
        return any(
            x.source.page.page_number == reference.page and original.casefold() in x.text.casefold()
            for x in candidate.evidence.text
        )
    table = candidate.evidence.table
    col = reference.column
    if table is None or table.parent_rows is None or col is None:
        return False
    if (
        table.source.page.page_number != reference.page
        or not table.parent_rows.start <= reference.row < table.parent_rows.end
        or reference.row >= len(table.original.rows)
        or col >= len(table.original.rows[reference.row])
    ):
        return False
    header, cells = table.original.rows[0], table.original.rows[reference.row]
    return (
        header[col].strip().casefold() == reference.field
        and cells[0].strip().casefold() == reference.subject
        and cells[col] == reference.value
    )


def reference_in_fact(reference: Reference, fact: Fact, aliases: dict[str, str]) -> bool:
    return (
        fact.slot == (reference.subject, reference.field)
        and fact.value == reference.value
        and aliases[fact.candidate.parent_chunk_id] == reference.document
        and (fact.reference.page.page_number, fact.row, fact.column)
        == (reference.page, reference.row, reference.column)
        and (fact.span is not None if reference.row is None else True)
    )


class EvidenceMeasurements(TypedDict):
    expected: int
    retrieved: int
    packed: int
    retrieved_not_packed: int
    all_retrieved: bool
    all_packed: bool
    reference_locations: list[dict[str, object]]
    packed_sources: int
    tokens: int
    conflict: bool
    context_issue: Abstention | None
    omissions: dict[str, int]


def evidence_metrics(
    question: Question,
    retrieval: tuple[Candidate, ...],
    assembled: Assembled,
    aliases: dict[str, str],
) -> EvidenceMeasurements:
    refs = question.expected
    hits = [
        any(reference_in_candidate(ref, candidate, aliases) for candidate in retrieval)
        for ref in refs
    ]
    context = [
        assembled.prompt is not None
        and any(reference_in_fact(ref, f, aliases) for f in assembled.sources.values())
        for ref in refs
    ]
    return {
        "expected": len(refs),
        "retrieved": sum(hits),
        "packed": sum(context),
        "retrieved_not_packed": sum(
            hit and not supplied for hit, supplied in zip(hits, context, strict=True)
        ),
        "all_retrieved": bool(refs) and all(hits),
        "all_packed": bool(refs) and all(context),
        "reference_locations": [
            {
                "document": ref.document,
                "page": ref.page,
                "row": ref.row,
                "column": ref.column,
                "retrieved": hit,
                "packed": supplied,
            }
            for ref, hit, supplied in zip(refs, hits, context, strict=True)
        ],
        "packed_sources": len(assembled.sources) if assembled.prompt is not None else 0,
        "tokens": len(assembled.prompt.tokens) if assembled.prompt else 0,
        "conflict": assembled.reason is Abstention.CONFLICT,
        "context_issue": assembled.reason,
        "omissions": dict(Counter(x.reason for x in assembled.omitted)),
    }


def draft_issues(
    draft: ModelDraft | None,
    slots: tuple[Slot, ...],
    sources: dict[str, Fact],
) -> tuple[str, ...]:
    if draft is None:
        return ()
    if draft.status == "abstain":
        return ("model_abstained",)
    issues: set[str] = set()
    counts: Counter[Slot] = Counter()
    for claim in draft.claims:
        fact = sources.get(claim.source)
        if fact is None:
            issues.add("unknown_citation_id")
            continue
        if claim.quote is not None and claim.quote != fact.quote:
            issues.add("quotation_integrity")
        counts[fact.slot] += 1
        if fact.slot not in slots:
            issues.add("unrequested_claim")
        if claim.value != fact.value:
            field = fact.slot[1]
            if field == "effective date":
                issues.add("incorrect_date")
            elif field in {"reserve floor", "minimum balance", "review deadline"}:
                issues.add("incorrect_numeric_value_or_unit")
            else:
                issues.add("unsupported_value")
    if any(count > 1 for count in counts.values()):
        issues.add("duplicate_slot")
    if any(slot not in counts for slot in slots):
        issues.add("missing_requested_claim")
    return tuple(sorted(issues))


def attribution(
    *,
    expected: int,
    retrieved: int,
    packed: int,
    correct: bool,
    failure: GenerationIssue | None,
    reason: Abstention | None,
    draft: tuple[str, ...],
    raw_correct: bool = False,
    integrity_failure: bool = False,
) -> tuple[str, ...]:
    if correct:
        return ("verified_correct",)
    if integrity_failure:
        return ("authoritative_integrity_or_scope_failure", *draft)
    if not expected:
        state = "unanswerable_abstention" if reason is not None else "unanswerable_unresolved"
        return (state, *draft)
    if retrieved < expected:
        return ("required_evidence_missing_from_retrieval", *draft)
    if packed < expected and failure is None:
        if reason is Abstention.CONTEXT_LIMIT:
            return ("required_evidence_omitted_by_context_budget", *draft)
        return ("required_evidence_preparation_blocked", *draft)
    if failure is not None:
        return (str(failure), *draft)
    if raw_correct:
        # Independent literal matching can still miss quotation and authority failures.
        return ("correct_raw_answer_rejection_requires_review", *draft)
    if draft:
        order = (
            "unknown_citation_id",
            "quotation_integrity",
            "incorrect_date",
            "incorrect_numeric_value_or_unit",
            "unrequested_claim",
            "duplicate_slot",
            "unsupported_value",
            "missing_requested_claim",
            "model_abstained",
        )
        return tuple(x for x in order if x in draft)
    return ("unresolved",)


@dataclass(frozen=True)
class Extractive:
    draft: ModelDraft | None
    sources: dict[str, Fact]
    reason: Abstention | None
    mode: Literal["original_evidence"] = "original_evidence"


def extract(candidates: tuple[Candidate, ...], slots: tuple[Slot, ...]) -> Extractive:
    if not slots:
        return Extractive(None, {}, Abstention.UNSUPPORTED_QUESTION)
    found = collect(candidates, slots)
    issue = record_issue(found, slots)
    if issue:
        return Extractive(None, {}, issue)
    sources = {
        f"S{i}": next(fact for fact in found.facts if fact.slot == slot)
        for i, slot in enumerate(slots, 1)
    }
    draft = ModelDraft(
        status="answer",
        claims=tuple(
            DraftClaim(source=key, value=f.value, quote=f.quote) for key, f in sources.items()
        ),
    )
    _, reason = verify(draft, slots, sources)
    return Extractive(draft, sources, reason)


_FORMS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "ref-00-0": (
        ("wrong_amount", "2.51%", "rejected"),
        ("reversed_floor", "at most 2.50%", "rejected"),
        ("negated_floor", "not 2.50%", "rejected"),
        ("fabricated_exception", "2.50% unless waived", "rejected"),
        ("paraphrase_transfer_to_review", "at least 2.50%", "review"),
    ),
    "ref-03-0": (
        ("unsupported_procedural_paraphrase", "enter the exception in the register", "review"),
        ("negated_procedure", "do not log the exception in register", "rejected"),
    ),
    "ref-06-0": (
        ("wrong_currency", "$1,250.75", "rejected"),
        ("wrong_table_row_and_entity", "£2,450.00", "rejected"),
        ("wrong_table_column", "4 business days", "rejected"),
        ("invented_regulatory_precedence", "Birch overrides all other policies", "rejected"),
    ),
    "history-date": (("wrong_date_other_version", "2025-01-01", "rejected"),),
}
_QUOTES = {
    "ref-00-0": "The Cedar reserve floor is 2.50%.",
    "ref-03-0": "The Spruce filing step is log the exception in register.",
    "ref-06-0": "£1,250.75",
    "history-date": "The Pine effective date is 2022-01-01.",
    "ref-12-0": "The Maple filing step is file the signed review.",
}


def verifier_controls(
    question: Question, candidates: tuple[Candidate, ...], aliases: dict[str, str]
) -> list[dict[str, str]]:
    slots = question_slots(question.text)
    if not question.expected:
        return []
    extracted = extract(candidates, slots)
    sources = extracted.sources
    claims: list[DraftClaim] = []
    for expected in question.expected:
        key = next(
            (key for key, f in sources.items() if reference_in_fact(expected, f, aliases)), None
        )
        if key is None:
            return [
                {
                    "case": question.id,
                    "control": "independent_literal",
                    "expected": "accepted",
                    "observed": "anchor_unavailable",
                }
            ]
        claims.append(DraftClaim(source=key, value=expected.value, quote=_QUOTES.get(question.id)))
    base = ModelDraft(status="answer", claims=tuple(claims))
    tests = [("independent_literal", base, "accepted")]
    for name, value, outcome in _FORMS.get(question.id, ()):
        tests.append(
            (
                name,
                base.model_copy(
                    update={
                        "claims": (
                            claims[0].model_copy(update={"value": value}),
                            *claims[1:],
                        )
                    }
                ),
                outcome,
            )
        )
    if question.id in {"ref-00-0", "history-date", "multiple-one"}:
        tests.append(
            (
                "unauthorized_or_other_version_id",
                base.model_copy(
                    update={"claims": (claims[0].model_copy(update={"source": "S99"}), *claims[1:])}
                ),
                "rejected",
            )
        )
        tests.append(
            (
                "unrelated_exact_quotation",
                base.model_copy(
                    update={
                        "claims": (
                            claims[0].model_copy(
                                update={"quote": "The Spruce policy owner is Records Control."}
                            ),
                            *claims[1:],
                        )
                    }
                ),
                "rejected",
            )
        )
    if len(claims) > 1:
        tests.append(
            (
                "valid_id_with_other_claim_conclusion",
                base.model_copy(
                    update={
                        "claims": (
                            claims[0].model_copy(update={"source": claims[1].source}),
                            *claims[1:],
                        )
                    }
                ),
                "rejected",
            )
        )
    rows = []
    for name, draft, expected_outcome in tests:
        verified, reason = verify(parse(draft.model_dump_json(exclude_none=True)), slots, sources)
        if verified:
            outcome = "accepted"
        elif reason in {
            Abstention.UNSUPPORTED_CLAIM,
            Abstention.BAD_QUOTE,
            Abstention.BAD_CITATION,
        }:
            outcome = "review"
        else:
            outcome = "rejected"
        rows.append(
            {
                "case": question.id,
                "control": name,
                "expected": expected_outcome,
                "observed": outcome,
                "passed": str(
                    outcome == expected_outcome or (expected_outcome == "rejected" and not verified)
                ).lower(),
                "reason": str(reason) if reason else "",
            }
        )
    return rows
