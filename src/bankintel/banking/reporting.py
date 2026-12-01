"""Immutable analytical reports assembled only from scoped service results."""

from typing import Literal, overload

from pydantic import Field

from bankintel.documents.identity import Contract, DocumentVersionIdentity, Sha256
from bankintel.documents.manifest import AccessClassification
from bankintel.generation.contracts import Citation

from .compliance import (
    COMPARISON_VERSION,
    ComparisonRequest,
    ComparisonStatus,
    PolicyComparison,
    TrustedComplianceScope,
    assess_compliance_gaps,
)
from .evidence import AnalysisEvidenceUnavailable, DocumentSource, Evidence
from .financial_risk import (
    FinancialAnalysisRequest,
    FinancialRiskAssessment,
    RiskStatus,
    TrustedRiskScope,
    assess_financial_risk,
)
from .identity import CustomerId, ObligationVersion, digest
from .ratio_contracts import CalculationResult
from .regulatory_contracts import ObligationExtraction


class AnalyticalReport(Contract):
    identity: Sha256
    schema_version: Literal[1] = 1
    subject: ObligationVersion | DocumentVersionIdentity | CustomerId = Field(repr=False)
    analysis_type: Literal["written_policy_comparison", "financial_risk_indicators"]
    findings: tuple[PolicyComparison | FinancialRiskAssessment, ...] = Field(repr=False)
    calculations: tuple[CalculationResult, ...] = Field(default=(), repr=False)
    evidence: tuple[Evidence, ...] = Field(repr=False)
    citations: tuple[Citation, ...] = Field(repr=False)
    access: AccessClassification
    source_classifications: tuple[AccessClassification, ...]
    rule_versions: tuple[str, ...]
    missing_information: tuple[str, ...]
    limitations: tuple[str, ...]
    review_required: Literal[True] = True
    summary: str


def _compliance(request: ComparisonRequest, scope: TrustedComplianceScope) -> AnalyticalReport:
    result = assess_compliance_gaps(request, scope)
    record = result.regulation
    if isinstance(record, ObligationExtraction):
        extraction = record
        obligation = record.obligation
        subject: ObligationVersion | DocumentVersionIdentity = (
            obligation.version if obligation is not None else extraction.scope.version
        )
    else:
        extraction = None
        obligation = record
        subject = record.version
    sources = tuple(obligation.terms.evidence) if obligation is not None else ()
    sources += tuple(
        item for policy in result.policies for item in policy.requirement.terms.evidence
    )
    marks = tuple(item.citation for item in extraction.support) if extraction is not None else ()
    citations = (
        *marks,
        *(source.citation for source in sources if isinstance(source, DocumentSource)),
    )
    classifications = {item.access for item in sources} | {cite.scope.access for cite in citations}
    if extraction is not None:
        classifications.add(extraction.scope.access)
    if result.policies:
        classifications.add(AccessClassification.INTERNAL)
    missing = tuple(
        field.code
        for field in result.fields
        if field.status in {ComparisonStatus.MISSING, ComparisonStatus.REVIEW}
    )
    return AnalyticalReport(
        identity=digest(("bankintel-policy-report-v1", result.model_dump(mode="json"))),
        subject=subject,
        analysis_type="written_policy_comparison",
        findings=(result,),
        evidence=sources,
        citations=citations,
        access=result.access,
        source_classifications=tuple(sorted(classifications)),
        rule_versions=(COMPARISON_VERSION,)
        if extraction is None
        else (COMPARISON_VERSION, extraction.strategy),
        missing_information=missing,
        limitations=(
            "Written evidence cannot establish operational compliance or legal applicability.",
            "A missing authorized policy record supplies no finding about actual noncompliance.",
            "Unknown effective end dates remain unconfirmed in explicitly selected editions.",
        ),
        summary=(
            f"Written policy assessment: {result.status.value.replace('_', ' ')}. "
            "Human review required."
        ),
    )


def _financial(request: FinancialAnalysisRequest, scope: TrustedRiskScope) -> AnalyticalReport:
    result = assess_financial_risk(request, scope)
    evidence = (
        *result.sources,
        *(
            operand.value.evidence
            for calculation in result.calculations
            for operand in calculation.operands
        ),
    )
    signaled = sum(item.status is RiskStatus.SIGNAL for item in result.indicators)
    unresolved = sum(
        item.status in {RiskStatus.UNAVAILABLE, RiskStatus.INCOMPATIBLE}
        for item in result.indicators
    )
    missing = {code for item in result.indicators for code in (item.code,) if code is not None}
    missing.update(
        calculation.code for calculation in result.calculations if calculation.code is not None
    )
    if request.include_deterioration and result.registry.margin_drop_points is None:
        missing.add("deterioration_rule_not_configured")
    return AnalyticalReport(
        identity=digest(
            (
                "bankintel-financial-report-v1",
                request.model_dump(mode="json"),
                result.model_dump(mode="json"),
            )
        ),
        subject=result.subject,
        analysis_type="financial_risk_indicators",
        findings=(result,),
        calculations=result.calculations,
        evidence=evidence,
        citations=tuple(item.citation for item in evidence if isinstance(item, DocumentSource)),
        access=result.access,
        source_classifications=tuple(sorted({item.access for item in evidence} | {result.access})),
        rule_versions=(
            result.registry.version,
            *(
                sorted(
                    {f"{item.formula.value}:{item.formula_version}" for item in result.calculations}
                )
            ),
        ),
        missing_information=tuple(sorted(missing)),
        limitations=(
            "Thresholds are synthetic portfolio controls with no regulatory or lending meaning.",
            "Indicators apply only to the selected statement periods and accounting basis.",
        ),
        summary=(
            f"Synthetic financial indicators: {signaled} triggered and {unresolved} unresolved "
            f"of {len(result.indicators)}. Human review required."
        ),
    )


@overload
def create_analytical_report(
    request: ComparisonRequest, scope: TrustedComplianceScope
) -> AnalyticalReport: ...


@overload
def create_analytical_report(
    request: FinancialAnalysisRequest, scope: TrustedRiskScope
) -> AnalyticalReport: ...


def create_analytical_report(
    request: ComparisonRequest | FinancialAnalysisRequest,
    scope: TrustedComplianceScope | TrustedRiskScope,
) -> AnalyticalReport:
    """Build the report by reusing scoped services and server-selected rules."""
    if isinstance(request, ComparisonRequest) and isinstance(scope, TrustedComplianceScope):
        return _compliance(request, scope)
    if isinstance(request, FinancialAnalysisRequest) and isinstance(scope, TrustedRiskScope):
        return _financial(request, scope)
    raise AnalysisEvidenceUnavailable()
