"""Authored fictional policy and regulatory scenarios, with no comparison logic."""

from dataclasses import dataclass

from bankintel.banking.identity import (
    Identity,
    ObligationVersion,
    PolicyVersion,
    RegulationVersion,
    RequirementVersion,
)
from bankintel.banking.parties import CustomerType
from bankintel.banking.quantities import Count, Duration
from bankintel.banking.requirements import (
    Applicability,
    Operator,
    PolicyRequirement,
    RegulatoryObligation,
    RequirementTerms,
    Threshold,
)
from bankintel.documents.manifest import AccessClassification, DateFact, DateState, EffectiveDates
from scripts.banking_financial_corpus import known, source


@dataclass(frozen=True)
class Scenario:
    case_id: str
    condition: str
    regulation: RegulatoryObligation
    policy: PolicyRequirement | None


def compliance_corpus() -> tuple[Scenario, ...]:
    domains = (
        ("due-diligence", "Review the fictional onboarding evidence"),
        ("aml-review", "Review the fictional activity file"),
        ("credit-approval", "File the fictional approval record"),
        ("financial-reporting", "File the fictional reporting pack"),
        ("internal-review", "Complete the fictional monitoring review"),
        ("retention", "Retain the fictional records"),
        ("exceptions", "Record the fictional exception approval"),
        ("monitoring", "Review the fictional monitoring evidence"),
    )
    conditions = (
        "aligned",
        "more_restrictive",
        "less_restrictive",
        "missing_policy",
        "conflicting",
        "different_applicability",
        "different_operator",
        "unknown_dates",
        "superseded",
        "exception",
        "ambiguous_review",
    )
    cases: list[Scenario] = []
    for i in range(24):
        case = f"compliance-{i:02}"
        subject, action = domains[i % len(domains)]
        condition = conditions[i % len(conditions)]
        terms = _terms(case, subject, action, condition)
        obligation = RegulatoryObligation(
            version=ObligationVersion(logical=Identity(kind="obligation", key=case), edition="v1"),
            regulation=RegulationVersion(
                logical=Identity(kind="regulation", key=f"rule-{subject}"),
                edition="2026",
            ),
            issuer="Fictional Cedar Supervisory Council",
            jurisdiction="fictional-north",
            terms=terms,
        )
        policy = None
        if condition != "missing_policy":
            policy = _policy(case, subject, condition, terms)
        cases.append(Scenario(case, condition, obligation, policy))
    return tuple(cases)


def _terms(case: str, subject: str, action: str, condition: str) -> RequirementTerms:
    return RequirementTerms(
        subject=subject,
        action=action,
        modality="required",
        applicability=Applicability(
            state="known", entity_categories=(CustomerType.SMALL_BUSINESS,)
        ),
        effective_dates=EffectiveDates(
            published=known(2025, 10, 1),
            effective_from=known(2026, 1, 1),
            effective_until=DateFact(state=DateState.UNKNOWN),
        ),
        deadline=DateFact(state=DateState.NOT_APPLICABLE),
        threshold=Threshold(operator=Operator.AT_LEAST, quantity=Count(value=4)),
        review_frequency=Duration(value=3, unit="month"),
        exceptions=("Document an approved fictional pilot exception.",)
        if condition == "exception"
        else (),
        review="review_required" if condition == "ambiguous_review" else "reference_only",
        evidence=(source(f"{case}-regulation", AccessClassification.PUBLIC),),
    )


def _policy(case: str, subject: str, condition: str, terms: RequirementTerms) -> PolicyRequirement:
    cutoff = {"more_restrictive": 5, "less_restrictive": 3}.get(condition, 4)
    op = Operator.AT_MOST if condition == "different_operator" else Operator.AT_LEAST
    dates = terms.effective_dates
    if condition == "unknown_dates":
        dates = EffectiveDates(
            published=dates.published,
            effective_from=DateFact(state=DateState.UNKNOWN),
            effective_until=dates.effective_until,
        )
    elif condition == "superseded":
        dates = EffectiveDates(
            published=known(2024, 8, 1),
            effective_from=known(2025, 1, 1),
            effective_until=known(2026, 1, 1),
        )
    return PolicyRequirement(
        version=RequirementVersion(logical=Identity(kind="requirement", key=case), edition="v1"),
        policy=PolicyVersion(
            logical=Identity(kind="policy", key=f"policy-{subject}"),
            edition="2025" if condition == "superseded" else "2026",
        ),
        authority="fictional-review-board",
        evidence_role="documented_control",
        terms=RequirementTerms(
            subject=terms.subject,
            action=terms.action,
            modality="prohibited" if condition == "conflicting" else terms.modality,
            applicability=Applicability(state="known", entity_categories=(CustomerType.COMMERCIAL,))
            if condition == "different_applicability"
            else terms.applicability,
            effective_dates=dates,
            deadline=terms.deadline,
            threshold=Threshold(operator=op, quantity=Count(value=cutoff)),
            review_frequency=terms.review_frequency,
            exceptions=terms.exceptions,
            review=terms.review,
            evidence=(source(f"{case}-policy"),),
        ),
    )
