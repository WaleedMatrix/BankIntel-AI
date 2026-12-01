"""Banking references to existing evidence. Serialization does not authorize access."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Annotated, Literal, Protocol, Self

from pydantic import Field, model_validator

from bankintel.documents.extraction import BlockType, ExtractionMethod, ExtractionStatus
from bankintel.documents.extraction_quality import TABLE_REVIEW_FLAGS
from bankintel.documents.identity import Contract, Key
from bankintel.documents.manifest import AccessClassification
from bankintel.generation.context import record_issue
from bankintel.generation.contracts import Citation, VerifiedClaim
from bankintel.generation.evidence import collect
from bankintel.generation.financial_evidence import financial_value, resolve_cells
from bankintel.retrieval.search_contracts import RetrievalResult, TrustedRetrievalScope

from .public_observations import Observation
from .quantities import Amount, Currency, Scale, SourceLiteral

_STATEMENT_MONEY = re.compile(
    r"(USD|EUR|GBP|PKR|JPY) (-?(?:[0-9]{1,18}|[0-9]{1,3}(?:,[0-9]{3}){1,5})(?:\.[0-9]{1,6})?)"
)
_STATEMENT_FIELDS = frozenset(
    {
        "total debt",
        "total equity",
        "current assets",
        "current liabilities",
        "total assets",
        "gross profit",
        "net income",
        "operating income",
        "interest expense",
        "revenue",
        "operating cash flow",
    }
)


def _statement_money(source: DocumentSource) -> tuple[str, Decimal] | None:
    if source.field not in _STATEMENT_FIELDS or source.citation.row is None:
        return None
    text = _STATEMENT_MONEY.fullmatch(source.value)
    if text is None:
        return None
    return text[1], Decimal(text[2].replace(",", ""))


class SyntheticSource(Contract):
    kind: Literal["synthetic_record"] = "synthetic_record"
    dataset: Key
    generator_version: Key
    record_key: Key
    access: Literal[AccessClassification.PUBLIC, AccessClassification.INTERNAL]


class DocumentSource(Contract):
    kind: Literal["document"] = "document"
    citation: Citation
    subject: SourceLiteral
    field: SourceLiteral
    value: SourceLiteral
    unit: SourceLiteral | None = None
    period_label: SourceLiteral | None = None

    @model_validator(mode="after")
    def consistent_reference(self) -> Self:
        cite = self.citation
        scope = cite.scope
        cell = cite.row is not None and cite.column is not None
        if (
            cite.version_id != scope.version.version_id
            or cite.run_id != scope.extraction_run_id
            or scope.extraction_status is ExtractionStatus.FAILED
            or (scope.review_required and not scope.review_confirmed)
            or scope.access not in {AccessClassification.PUBLIC, AccessClassification.INTERNAL}
            or not cite.quote
            or (cite.row is None) != (cite.column is None)
            or cell == (cite.span is not None)
        ):
            raise ValueError("invalid_evidence_reference")
        if cell:
            ref = cite.reference
            if (
                ref.block_type is not BlockType.TABLE
                or ref.method not in {ExtractionMethod.NATIVE, ExtractionMethod.MANUAL}
                or not TABLE_REVIEW_FLAGS.isdisjoint((*ref.block_flags, *ref.page_flags))
                or self.value != cite.quote
            ):
                raise ValueError("untrusted_table_cell")
        elif (
            cite.reference.block_type is BlockType.TABLE
            or cite.span is None
            or cite.span.end - cite.span.start != len(cite.quote)
        ):
            raise ValueError("invalid_text_span")
        return self

    @property
    def access(self) -> AccessClassification:
        return self.citation.scope.access


class DatasetSource(Contract):
    kind: Literal["structured_dataset"] = "structured_dataset"
    observation: Observation

    @property
    def access(self) -> AccessClassification:
        return self.observation.access


Evidence = Annotated[SyntheticSource | DocumentSource | DatasetSource, Field(discriminator="kind")]


class AnalysisEvidenceUnavailable(ValueError):
    """The selected record cannot be used in this trusted analysis scope."""

    def __init__(self) -> None:
        super().__init__("analysis_evidence_unavailable")


class EvidenceVerifier(Protocol):
    async def verify_evidence(
        self, scope: TrustedRetrievalScope, results: tuple[RetrievalResult, ...]
    ) -> None: ...


async def attach_verified_claim(
    verifier: EvidenceVerifier,
    scope: TrustedRetrievalScope,
    candidates: tuple[RetrievalResult, ...],
    claim: VerifiedClaim,
) -> DocumentSource:
    """Recheck authoritative candidates and bind the Phase 3 source-map to a banking input."""
    await verifier.verify_evidence(scope, candidates)
    slot = (claim.subject, claim.field)
    facts = collect(candidates, (slot,))
    if record_issue(facts, (slot,)) is not None:
        raise ValueError("unresolved_document_evidence")
    for fact in facts.facts:
        if (
            fact.slot != slot
            or fact.value != claim.value
            or fact.citation(claim.citation.source_id) != claim.citation
        ):
            continue
        unit = period = None
        if fact.row is not None:
            cells, _ = resolve_cells(fact.candidate, (slot,), None)
            cell = next(c for c in cells if (c.row, c.column) == (fact.row, fact.column))
            unit, period = cell.unit, cell.period
        return DocumentSource(
            citation=claim.citation,
            subject=claim.subject,
            field=claim.field,
            value=claim.value,
            unit=unit,
            period_label=period,
        )
    raise ValueError("document_claim_mismatch")


async def attach_verified_statement_cell(
    verifier: EvidenceVerifier,
    scope: TrustedRetrievalScope,
    candidate: RetrievalResult,
    *,
    subject: str,
    field: str,
    period_label: str,
) -> AttributedAmount:
    """Bind a governed three-column statement table after authoritative reconstruction."""
    await verifier.verify_evidence(scope, (candidate,))
    evidence = candidate.evidence
    table = evidence.table
    if (
        table is None
        or table.parent_rows is None
        or field not in _STATEMENT_FIELDS
        or evidence.scope.review_required
        or table.original.footnotes
        or table.original.header_rows != 1
        or tuple(value.casefold() for value in table.original.rows[0])
        != ("entity", field, "reporting period")
    ):
        raise ValueError("unsupported_statement_table")
    matches = [
        (index, values[1])
        for index, values in enumerate(table.original.rows[1:], 1)
        if (values[0], values[2]) == (subject, period_label)
    ]
    if len(matches) != 1 or not table.parent_rows.start <= matches[0][0] < table.parent_rows.end:
        raise ValueError("statement_cell_unresolved")
    row, original = matches[0]
    parsed = _STATEMENT_MONEY.fullmatch(original)
    if parsed is None:
        raise ValueError("unsupported_statement_amount")
    currency = Currency(parsed[1])
    evidence_scope = evidence.scope
    source = DocumentSource(
        citation=Citation(
            source_id="S1",
            parent_id=candidate.parent_chunk_id,
            version_id=evidence_scope.version.version_id,
            run_id=evidence_scope.extraction_run_id,
            scope=evidence_scope,
            reference=table.source,
            row=row,
            column=1,
            quote=original,
        ),
        subject=subject,
        field=field,
        value=original,
        unit=currency.value,
        period_label=period_label,
    )
    return AttributedAmount(
        evidence=source,
        amount=Amount(
            value=Decimal(parsed[2].replace(",", "")), currency=currency, original=original
        ),
    )


class AttributedAmount(Contract):
    amount: Amount
    evidence: Evidence

    @model_validator(mode="after")
    def exact_document_amount(self) -> Self:
        if isinstance(self.evidence, DatasetSource):
            observation = self.evidence.observation
            if (
                observation.state != "present"
                or not isinstance(observation.value, Amount)
                or self.amount != observation.value
                or self.amount.original != observation.original
            ):
                raise ValueError("structured_amount_mismatch")
        if isinstance(self.evidence, DocumentSource):
            source = self.evidence
            parsed = financial_value(source.field, source.value) or _statement_money(source)
            units = {
                "GBP": Currency.GBP,
                "£": Currency.GBP,
                "EUR": Currency.EUR,
                "€": Currency.EUR,
                "USD": Currency.USD,
                "PKR": Currency.PKR,
                "JPY": Currency.JPY,
            }
            if (
                parsed is None
                or units.get(parsed[0]) != self.amount.currency
                or parsed[1] != self.amount.value
                or self.amount.scale is not Scale.UNIT
                or self.amount.original != source.value
            ):
                raise ValueError("document_amount_mismatch")
        return self
