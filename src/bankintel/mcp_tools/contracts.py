"""Wire schemas and the operator-owned selection profile."""

from typing import Annotated, Generic, Literal, Self, TypeVar
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from bankintel.banking.compliance import ComparisonRequest, PolicySelection
from bankintel.banking.evidence import SyntheticSource
from bankintel.banking.financial_risk import FinancialAnalysisRequest, FinancialSelection
from bankintel.banking.requirements import RegulatoryObligation
from bankintel.documents.extraction import ContentBlock, PageContent, PageNumber, QualityFlag
from bankintel.documents.identity import Contract, Sha256
from bankintel.retrieval.contracts import EvidenceScope
from bankintel.retrieval.search_contracts import LexicalConfiguration, TrustedRetrievalScope

_T = TypeVar("_T")
QueryText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]


class OperatorProfile(Contract):
    schema_version: Literal[1] = 1
    retrieval: TrustedRetrievalScope
    lexical: LexicalConfiguration = Field(default_factory=LexicalConfiguration)
    obligations: Annotated[tuple[RegulatoryObligation, ...], Field(max_length=32)] = ()
    policies: Annotated[tuple[PolicySelection, ...], Field(max_length=32)] = ()
    financial: Annotated[tuple[FinancialSelection, ...], Field(max_length=32)] = ()

    @model_validator(mode="after")
    def controlled_inventory(self) -> Self:
        if len(self.retrieval.targets) > 16 or self.lexical != LexicalConfiguration():
            raise ValueError("unsupported_profile")
        if any(not item.synthetic for item in self.obligations) or any(
            not isinstance(source, SyntheticSource)
            for terms in (
                *(item.terms for item in self.obligations),
                *(item.requirement.terms for item in self.policies),
            )
            for source in terms.evidence
        ):
            raise ValueError("unsupported_profile")
        return self


class SearchInput(Contract):
    query: QueryText
    limit: Annotated[int, Field(ge=1, le=10)] = 5


class QuestionInput(Contract):
    question: QueryText


class PageInput(Contract):
    version_id: Sha256
    run_id: UUID
    page_number: PageNumber


class PageBlock(Contract):
    block_index: Annotated[int, Field(ge=0)]
    block: ContentBlock = Field(repr=False)


class DocumentPage(Contract):
    scope: EvidenceScope = Field(repr=False)
    page_number: PageNumber
    printed_label: str | None
    content: PageContent | None
    quality_flags: tuple[QualityFlag, ...]
    omitted_untrusted_tables: Annotated[int, Field(ge=0)]
    blocks: tuple[PageBlock, ...] = Field(repr=False)


class ComparisonInput(ComparisonRequest):
    policy_id: Sha256


class ComplianceReportInput(ComparisonRequest):
    kind: Literal["compliance"]


class FinancialReportInput(FinancialAnalysisRequest):
    kind: Literal["financial"]


class ReportInput(Contract):
    analysis: Annotated[ComplianceReportInput | FinancialReportInput, Field(discriminator="kind")]


class ToolOutput(Contract, Generic[_T]):
    execution_id: UUID
    review_required: bool
    result: _T = Field(repr=False)
