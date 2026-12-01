"""Read-only adapters over the existing document and banking services."""

from uuid import UUID

from bankintel.banking.compliance import (
    ComparisonRequest,
    PolicyComparison,
    TrustedComplianceScope,
    assess_compliance_gaps,
    compare_policy_requirements,
)
from bankintel.banking.evidence import AnalysisEvidenceUnavailable
from bankintel.banking.financial_risk import (
    FinancialAnalysisRequest,
    FinancialRiskAssessment,
    TrustedRiskScope,
    assess_financial_risk,
    calculate_financial_ratios,
)
from bankintel.banking.ratio_contracts import CalculationResult, TrustedFinancialScope
from bankintel.banking.reporting import AnalyticalReport, create_analytical_report
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction import BlockType
from bankintel.generation.contracts import GroundedAnswer, RagRequest
from bankintel.generation.service import GroundedGeneration
from bankintel.retrieval.rerank_contracts import CandidateStrategy
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import (
    RankedResults,
    SearchConfiguration,
    SearchMethod,
    SearchQuery,
    TrustedRetrievalScope,
)
from bankintel.retrieval.service import RetrievalService

from .contracts import (
    ComparisonInput,
    ComplianceReportInput,
    DocumentPage,
    OperatorProfile,
    PageBlock,
    PageInput,
    QuestionInput,
    ReportInput,
    SearchInput,
)


class GenerationUnavailable(ValueError):
    """No provisioned, verified local generator was selected at startup."""


class BankingTools:
    def __init__(
        self,
        profile: OperatorProfile,
        catalog: DocumentCatalog,
        resolver: ScopeResolver,
        retrieval: RetrievalService,
        generation: GroundedGeneration | None,
    ) -> None:
        self._profile = profile
        self._catalog = catalog
        self._resolver = resolver
        self._retrieval = retrieval
        self._generation = generation
        access = profile.retrieval.permitted_access
        self._compliance = TrustedComplianceScope(access, profile.obligations, profile.policies)
        self._risk = TrustedRiskScope(TrustedFinancialScope(access), profile.financial)

    async def _synthetic_scope(self) -> TrustedRetrievalScope:
        scope = self._profile.retrieval
        allowed = []
        for target in scope.targets:
            version = await self._catalog.get_version(target.version_id)
            if (
                version is not None
                and version.manifest.access in scope.permitted_access
                and version.manifest.provenance.kind == "synthetic"
            ):
                allowed.append(target)
        return scope.model_copy(update={"targets": tuple(allowed)})

    async def search(self, request: SearchInput, _: UUID) -> tuple[RankedResults, bool]:
        scope = await self._synthetic_scope()
        configuration = SearchConfiguration(
            method=SearchMethod.LEXICAL, lexical=self._profile.lexical, limit=request.limit
        )
        result = await self._retrieval.search(SearchQuery(text=request.query), scope, configuration)
        await self._retrieval.verify_evidence(scope, result.results)
        return result, any(hit.evidence.scope.review_required for hit in result.results)

    async def page(self, request: PageInput, _: UUID) -> tuple[DocumentPage, bool]:
        scope = self._profile.retrieval
        target = next(
            (
                item
                for item in scope.targets
                if (item.version_id, item.run_id) == (request.version_id, request.run_id)
            ),
            None,
        )
        if target is None:
            raise AnalysisEvidenceUnavailable()
        resolved = await self._resolver.resolve_one(scope, target)
        if resolved is None or resolved.prepared.scope.provenance.kind != "synthetic":
            raise AnalysisEvidenceUnavailable()
        prepared = resolved.prepared
        result = prepared.result
        if result.page_count is None or request.page_number > result.page_count:
            raise AnalysisEvidenceUnavailable()
        await self._catalog.read_verified_artifact(resolved.version)
        assessment = next(
            (page for page in result.pages if page.page_number == request.page_number), None
        )
        trusted_tables = frozenset(prepared.trusted_tables)
        blocks = []
        omitted = 0
        for index, block in enumerate(result.blocks):
            if block.source_page.page_number != request.page_number:
                continue
            if block.block_type is BlockType.TABLE and index not in trusted_tables:
                omitted += 1
            else:
                blocks.append(PageBlock(block_index=index, block=block))
        return DocumentPage(
            scope=prepared.scope,
            page_number=request.page_number,
            printed_label=assessment.printed_label if assessment else None,
            content=assessment.content if assessment else None,
            quality_flags=assessment.quality_flags if assessment else (),
            omitted_untrusted_tables=omitted,
            blocks=tuple(blocks),
        ), prepared.scope.review_required or bool(omitted)

    async def answer(self, request: QuestionInput, execution: UUID) -> tuple[GroundedAnswer, bool]:
        if self._generation is None:
            raise GenerationUnavailable()
        scope = await self._synthetic_scope()
        result = await self._generation.answer(
            RagRequest(
                question=SearchQuery(text=request.question),
                correlation_id=execution,
                strategy=CandidateStrategy.LEXICAL,
                context_mode="requested-only",
            ),
            scope,
        )
        return result, result.reason is not None or any(
            claim.citation.scope.review_required for claim in result.claims
        )

    async def compare(self, request: ComparisonInput, _: UUID) -> tuple[PolicyComparison, bool]:
        comparison = ComparisonRequest.model_validate(request.model_dump(exclude={"policy_id"}))
        result = compare_policy_requirements(comparison, request.policy_id, self._compliance)
        return result, result.review_required

    async def gaps(self, request: ComparisonRequest, _: UUID) -> tuple[PolicyComparison, bool]:
        result = assess_compliance_gaps(request, self._compliance)
        return result, result.review_required

    async def ratios(
        self, request: FinancialAnalysisRequest, _: UUID
    ) -> tuple[tuple[CalculationResult, ...], bool]:
        result = calculate_financial_ratios(request, self._risk)
        return result, any(item.value is None for item in result)

    async def risk(
        self, request: FinancialAnalysisRequest, _: UUID
    ) -> tuple[FinancialRiskAssessment, bool]:
        result = assess_financial_risk(request, self._risk)
        return result, result.review_required

    async def report(self, request: ReportInput, _: UUID) -> tuple[AnalyticalReport, bool]:
        selected = request.analysis
        typed = selected.model_dump(exclude={"kind"})
        if isinstance(selected, ComplianceReportInput):
            result = create_analytical_report(
                ComparisonRequest.model_validate(typed), self._compliance
            )
        else:
            result = create_analytical_report(
                FinancialAnalysisRequest.model_validate(typed), self._risk
            )
        return result, result.review_required
