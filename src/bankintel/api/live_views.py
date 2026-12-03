"""Display projections for verified synthetic banking service results."""

from collections import Counter
from decimal import Decimal
from typing import Any

from bankintel.banking.compliance import (
    ComparisonRequest,
    TrustedComplianceScope,
    assess_compliance_gaps,
)
from bankintel.banking.evidence import Evidence, SyntheticSource
from bankintel.banking.financial_risk import (
    FinancialAnalysisRequest,
    FinancialSelection,
    TrustedRiskScope,
    assess_financial_risk,
)
from bankintel.banking.quantities import Count
from bankintel.banking.ratio_formulas import FORMULAS, FormulaId
from bankintel.banking.reporting import AnalyticalReport, create_analytical_report
from bankintel.banking.requirements import PolicyRequirement, RegulatoryObligation, RequirementTerms
from bankintel.documents.manifest import DateFact

OPERATORS = {"lt": "<", "le": "≤", "eq": "=", "ge": "≥", "gt": ">"}


def exact(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def date_label(fact: DateFact | None) -> str:
    if fact is None:
        return "Unknown"
    return fact.value.isoformat() if fact.value else fact.state.value.replace("_", " ").title()


def source(evidence: Evidence) -> str:
    if not isinstance(evidence, SyntheticSource):
        raise ValueError("Only authored synthetic banking evidence is allowed")
    return f"{evidence.dataset}/{evidence.record_key}@{evidence.generator_version}"


def report_summary(report: AnalyticalReport) -> dict[str, Any]:
    return {
        "id": report.identity,
        "summary": report.summary,
        "access": report.access,
        "review": report.review_required,
        "limitations": report.limitations,
        "missing": report.missing_information,
        "evidence": [source(evidence) for evidence in report.evidence],
    }


def customer_view(selected: FinancialSelection, scope: TrustedRiskScope) -> dict[str, Any]:
    party = selected.customer
    request = FinancialAnalysisRequest(selection_id=selected.key, include_deterioration=True)
    result = assess_financial_risk(request, scope)
    prior_ratios: dict[FormulaId, str | None] = {}
    if selected.opening is not None:
        previous = selected.model_copy(update={"current": selected.opening, "opening": None})
        prior_scope = TrustedRiskScope(scope.financial, (previous,), scope.registry)
        prior = assess_financial_risk(
            request.model_copy(
                update={"selection_id": previous.key, "include_deterioration": False}
            ),
            prior_scope,
        )
        prior_ratios = {item.formula: exact(item.display) for item in prior.calculations}
    ratios = []
    for item in result.calculations:
        if item.period is not None and item.period.identity != selected.current.period.identity:
            continue
        formula = FORMULAS[(item.formula, item.formula_version)]
        ratios.append(
            {
                "id": item.formula,
                "name": formula.name,
                "status": item.status,
                "display": exact(item.display),
                "prior": prior_ratios.get(item.formula),
                "unit": formula.unit,
                "code": item.code,
                "identity": item.identity,
                "version": item.formula_version,
                "operands": [
                    {
                        "role": operand.role,
                        "field": operand.field,
                        "value": exact(operand.value.amount.value),
                        "currency": operand.value.amount.currency,
                        "scale": operand.value.amount.scale,
                        "period": operand.period.identity.key,
                        "statement": operand.statement.version_id,
                        "evidence": source(operand.value.evidence),
                    }
                    for operand in item.operands
                ],
                "numerator": formula.numerator_definition,
                "denominator": formula.denominator_definition,
                "limitation": formula.limitation,
            }
        )
    snapshots = []
    for selected_period in (selected.opening, selected.current):
        if selected_period is None:
            continue
        period, statement = selected_period.period, selected_period.statement
        fields = Counter(line.field for line in statement.lines)
        snapshots.append(
            {
                "id": period.identity.key,
                "label": (period.fiscal_label or period.identity.key).replace("fy-", "FY "),
                "end": date_label(period.end),
                "statement": statement.version.version_id,
                "balances": {
                    line.field: exact(line.value.amount.units)
                    for line in statement.lines
                    if fields[line.field] == 1
                    and line.value.amount.currency == party.reporting_currency
                    and (line.period is None or line.period == period.identity)
                },
            }
        )
    return {
        "id": party.identity.key,
        "name": party.display_name,
        "sector": party.sector or "Unknown",
        "type": party.customer_type,
        "currency": party.reporting_currency,
        "periods": snapshots,
        "ratios": ratios,
        "indicators": [
            {
                "category": item.category,
                "status": item.status,
                "operator": OPERATORS[item.operator],
                "threshold": exact(item.threshold),
                "value": exact(item.value),
                "unit": item.unit,
                "calculation": item.calculation_ids[0] if item.calculation_ids else None,
            }
            for item in result.indicators
        ],
        "rule": result.registry.version,
        "report": report_summary(create_analytical_report(request, scope)),
    }


def terms(value: RequirementTerms, authority: str, version: str) -> dict[str, Any]:
    threshold = value.threshold
    frequency = value.review_frequency
    threshold_text = "Not specified"
    if threshold is not None:
        if not isinstance(threshold.quantity, Count):
            raise ValueError("Unexpected threshold in the approved demo corpus")
        threshold_text = f"{OPERATORS[threshold.operator]} {threshold.quantity.value}"
    return {
        "action": value.action,
        "modality": value.modality,
        "applicability": ", ".join(
            item.value.replace("_", " ").title() for item in value.applicability.entity_categories
        )
        or value.applicability.state.replace("_", " ").title(),
        "threshold": threshold_text,
        "frequency": f"Every {frequency.value} {frequency.unit.replace('_', ' ')}(s)"
        if frequency
        else "Not specified",
        "effective": date_label(value.effective_dates.effective_from),
        "deadline": date_label(value.deadline),
        "exceptions": value.exceptions,
        "authority": authority,
        "evidence": [source(item) for item in value.evidence],
        "version": version,
    }


def scenario_view(
    request: ComparisonRequest,
    scope: TrustedComplianceScope,
    regulation: RegulatoryObligation,
    policy: PolicyRequirement | None,
    case_id: str,
    condition: str,
) -> dict[str, Any]:
    result = assess_compliance_gaps(request, scope)
    name = regulation.terms.subject.replace("-", " ").title()
    return {
        "id": case_id,
        "name": f"{name} · {case_id[-2:]}",
        "status": result.status,
        "condition": condition,
        "asOf": request.as_of.isoformat(),
        "regulation": terms(regulation.terms, regulation.issuer, regulation.version.version_id),
        "policy": terms(
            policy.terms, policy.authority or "Not specified", policy.version.version_id
        )
        if policy
        else None,
        "fields": [item.model_dump(mode="json") for item in result.fields],
        "report": report_summary(create_analytical_report(request, scope)),
    }
