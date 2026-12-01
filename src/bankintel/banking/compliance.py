"""Scoped written-policy comparisons for the governed banking corpus."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Literal, TypeVar

from pydantic import Field

from bankintel.documents.identity import Contract, Key, Sha256
from bankintel.documents.manifest import AccessClassification, DateState, EffectiveDates

from .evidence import AnalysisEvidenceUnavailable, Evidence, SyntheticSource
from .identity import digest
from .parties import CustomerType
from .quantities import Amount, Count, Duration, Percentage
from .regulatory_contracts import ExtractionDisposition, ObligationExtraction, Temporal
from .requirements import (
    Applicability,
    Operator,
    PolicyRequirement,
    RegulatoryObligation,
    Threshold,
)

COMPARISON_VERSION: Literal["written-policy-v1"] = "written-policy-v1"
RegulatoryRecord = RegulatoryObligation | ObligationExtraction
_Ordered = TypeVar("_Ordered", int, date)


class ComparisonStatus(StrEnum):
    ALIGNED = "aligned"
    STRICTER = "more_restrictive"
    GAP = "potential_gap"
    MISSING = "missing_policy_evidence"
    CONFLICT = "conflicting_evidence"
    NOT_APPLICABLE = "not_applicable"
    REVIEW = "review_required"


class ComparisonRequest(Contract):
    obligation_id: Sha256
    as_of: date
    category: CustomerType | None = None
    product: Key | None = None


class PolicySelection(Contract):
    requirement: PolicyRequirement = Field(repr=False)
    schedule: Temporal | None = Field(default=None, repr=False)


@dataclass(frozen=True)
class TrustedComplianceScope:
    """Server-selected inventory for one analyst scope, with exact reviewed extractions."""

    permitted_access: frozenset[AccessClassification]
    obligations: tuple[RegulatoryRecord, ...]
    policies: tuple[PolicySelection, ...]
    reviewed_extractions: frozenset[str] = frozenset()


class ComparisonField(Contract):
    field: Key
    status: ComparisonStatus
    code: Key


class PolicyComparison(Contract):
    request: ComparisonRequest = Field(repr=False)
    status: ComparisonStatus
    rule_version: Literal["written-policy-v1"] = COMPARISON_VERSION
    fields: tuple[ComparisonField, ...]
    regulation: RegulatoryRecord = Field(repr=False)
    policies: tuple[PolicySelection, ...] = Field(repr=False)
    access: AccessClassification
    review_required: Literal[True] = True


def obligation_key(record: RegulatoryRecord) -> str:
    if isinstance(record, ObligationExtraction):
        return record.identity
    return record.version.version_id


def extraction_review_key(record: ObligationExtraction) -> str:
    """Bind the trusted review decision to the entire immutable extraction result."""
    return digest(("bankintel-comparison-review-v1", record.model_dump(mode="json")))


def _boundaries(threshold: Threshold) -> tuple[tuple[Decimal, bool] | None, ...]:
    quantity = threshold.quantity
    if isinstance(quantity, Amount):
        value = quantity.units
    elif isinstance(quantity, Percentage):
        value = quantity.points
    else:
        value = Decimal(quantity.value)
    op = threshold.operator
    # Strict count and duration limits can be expressed as inclusive integer limits.
    if isinstance(quantity, (Count, Duration)):
        if op is Operator.GREATER:
            value, op = Decimal(quantity.value + 1), Operator.AT_LEAST
        elif op is Operator.LESS:
            value, op = Decimal(quantity.value - 1), Operator.AT_MOST
    return (
        (value, op is Operator.GREATER)
        if op in {Operator.GREATER, Operator.AT_LEAST, Operator.EQUAL}
        else None,
        (value.copy_negate(), op is Operator.LESS)
        if op in {Operator.LESS, Operator.AT_MOST, Operator.EQUAL}
        else None,
    )


def _dimension(threshold: Threshold) -> tuple[str, ...]:
    quantity = threshold.quantity
    if isinstance(quantity, Amount):
        return (quantity.kind, quantity.currency)
    if isinstance(quantity, Duration):
        return (quantity.kind, quantity.unit)
    return (quantity.kind,)


def _compare_thresholds(left: Threshold, right: Threshold) -> ComparisonStatus:
    if _dimension(left) != _dimension(right):
        return ComparisonStatus.REVIEW
    a, b = _boundaries(left), _boundaries(right)
    if tuple(item is None for item in a) != tuple(item is None for item in b):
        return ComparisonStatus.REVIEW
    if a == b:
        return ComparisonStatus.ALIGNED
    # Equality operands describe exact points. Distinct points do not establish strictness.
    if left.operator is Operator.EQUAL:
        return ComparisonStatus.CONFLICT
    first = next(item for item in a if item is not None)
    second = next(item for item in b if item is not None)
    return ComparisonStatus.STRICTER if second > first else ComparisonStatus.GAP


def _interval(dates: EffectiveDates, instant: date) -> bool | None:
    if dates.effective_from.state is DateState.NOT_APPLICABLE:
        return True
    start, end = dates.effective_from.value, dates.effective_until.value
    if (start is not None and start > instant) or (end is not None and end <= instant):
        return False
    return True if start is not None else None


def _applies(rule: Applicability, request: ComparisonRequest) -> bool | None:
    if rule.state != "known" or rule.conditions:
        return None
    dimensions = (
        (rule.entity_categories, request.category),
        (rule.products, request.product),
    )
    if any(
        options and target is not None and target not in options for options, target in dimensions
    ):
        return False
    return None if any(options and target is None for options, target in dimensions) else True


def _literal(action: str) -> str:
    return " ".join(action.split()).casefold()


def _shorter(expected: _Ordered, actual: _Ordered) -> ComparisonStatus:
    if expected == actual:
        return ComparisonStatus.ALIGNED
    return ComparisonStatus.STRICTER if actual < expected else ComparisonStatus.GAP


def _evidence_allowed(evidence: tuple[Evidence, ...], scope: TrustedComplianceScope) -> bool:
    return all(item.access in scope.permitted_access for item in evidence)


def _selected(request: ComparisonRequest, scope: TrustedComplianceScope) -> RegulatoryRecord:
    matches = [item for item in scope.obligations if obligation_key(item) == request.obligation_id]
    if len(matches) != 1:
        raise AnalysisEvidenceUnavailable()
    record = matches[0]
    if isinstance(record, ObligationExtraction):
        if record.scope.access not in scope.permitted_access or any(
            item.citation.scope.access not in scope.permitted_access for item in record.support
        ):
            raise AnalysisEvidenceUnavailable()
        obligation = record.obligation
    else:
        obligation = record
    if obligation is not None and not _evidence_allowed(obligation.terms.evidence, scope):
        raise AnalysisEvidenceUnavailable()
    return record


def _policy_allowed(policy: PolicySelection, scope: TrustedComplianceScope) -> bool:
    requirement = policy.requirement
    return requirement.access in scope.permitted_access and _evidence_allowed(
        requirement.terms.evidence, scope
    )


def _field(field: str, status: ComparisonStatus, code: str) -> ComparisonField:
    return ComparisonField(field=field, status=status, code=code)


def _schedule(
    regulatory: Temporal | None, policy: Temporal | None
) -> tuple[ComparisonStatus, str] | None:
    if regulatory is None and policy is None:
        return None
    if regulatory is None or policy is None:
        return ComparisonStatus.REVIEW, "schedule_mapping_unconfirmed"
    if (
        regulatory.kind != policy.kind
        or regulatory.event != policy.event
        or regulatory.duration.unit != policy.duration.unit
        or regulatory.kind != "deadline"
        or not regulatory.event
    ):
        return ComparisonStatus.REVIEW, "incompatible_schedule"
    return (
        _shorter(regulatory.duration.value, policy.duration.value),
        "same_trigger_and_duration_unit",
    )


def _assess_fields(
    obligation: RegulatoryObligation,
    policy: PolicySelection,
    request: ComparisonRequest,
    extraction: ObligationExtraction | None,
) -> tuple[ComparisonField, ...]:
    left, right = obligation.terms, policy.requirement.terms
    if right.exceptions or right.review != "reference_only" or right.applicability.conditions:
        return (_field("policy", ComparisonStatus.REVIEW, "policy_qualification"),)
    if policy.requirement.evidence_role == "implementation_observation" or not all(
        isinstance(source, SyntheticSource) for source in right.evidence
    ):
        return (_field("policy", ComparisonStatus.REVIEW, "written_policy_unconfirmed"),)
    left_action, right_action = _literal(left.action), _literal(right.action)
    if left.subject != right.subject or left_action != right_action:
        is_approval = left_action.startswith("obtain approval from ") and right_action.startswith(
            "obtain approval from "
        )
        status = ComparisonStatus.REVIEW if is_approval else ComparisonStatus.MISSING
        code = "approval_authority_differs" if is_approval else "literal_action_not_evidenced"
        return (_field("approval" if is_approval else "action", status, code),)
    policy_applies = _applies(right.applicability, request)
    if policy_applies is None:
        return (_field("applicability", ComparisonStatus.REVIEW, "policy_scope_unconfirmed"),)
    if not policy_applies:
        return (_field("applicability", ComparisonStatus.GAP, "target_outside_policy_scope"),)
    right_date = _interval(right.effective_dates, request.as_of)
    if right_date is None:
        return (_field("effective-date", ComparisonStatus.REVIEW, "policy_date_unconfirmed"),)
    if not right_date:
        return (_field("effective-date", ComparisonStatus.MISSING, "no_policy_on_selected_date"),)

    if left.modality != right.modality:
        if {left.modality, right.modality} == {"required", "prohibited"}:
            status = ComparisonStatus.CONFLICT
        elif right.modality in {"recommended", "permitted"}:
            status = ComparisonStatus.GAP
        else:
            status = ComparisonStatus.REVIEW
        return (_field("modality", status, "different_policy_modality"),)

    action_field = "approval" if left_action.startswith("obtain approval from ") else "action"
    fields = [
        _field(action_field, ComparisonStatus.ALIGNED, "same_literal_action_and_modality"),
        _field("applicability", ComparisonStatus.ALIGNED, "same_explicit_target"),
        _field("effective-date", ComparisonStatus.ALIGNED, "selected_editions_overlap_as_of"),
    ]
    if left.threshold is not None:
        status = (
            _compare_thresholds(left.threshold, right.threshold)
            if right.threshold is not None and left.modality == "required"
            else ComparisonStatus.REVIEW
        )
        fields.append(_field("threshold", status, "numeric_constraint"))
    elif right.threshold is not None:
        fields.append(_field("threshold", ComparisonStatus.REVIEW, "additional_policy_threshold"))
    if left.review_frequency is not None or right.review_frequency is not None:
        expected, actual = left.review_frequency, right.review_frequency
        freq_status = (
            _shorter(expected.value, actual.value)
            if expected is not None and actual is not None and expected.unit == actual.unit
            else ComparisonStatus.REVIEW
        )
        fields.append(_field("review-frequency", freq_status, "same_unit_required"))
    if left.deadline.value is not None or right.deadline.value is not None:
        expected_date, actual_date = left.deadline.value, right.deadline.value
        deadline_status = (
            _shorter(expected_date, actual_date)
            if expected_date is not None and actual_date is not None
            else ComparisonStatus.REVIEW
        )
        fields.append(_field("deadline", deadline_status, "exact_calendar_date_required"))
    elif left.deadline.state is not right.deadline.state:
        fields.append(_field("deadline", ComparisonStatus.REVIEW, "deadline_state_differs"))
    temporal = extraction.temporal if extraction is not None else None
    if temporal is not None and temporal.kind == "frequency":
        temporal = None
    schedule = _schedule(temporal, policy.schedule)
    if schedule is not None:
        fields.append(_field("schedule", *schedule))
    return tuple(fields)


def _compare(
    request: ComparisonRequest,
    scope: TrustedComplianceScope,
    policy_id: str | None,
) -> PolicyComparison:
    record = _selected(request, scope)
    extraction = record if isinstance(record, ObligationExtraction) else None
    obligation = record if isinstance(record, RegulatoryObligation) else record.obligation
    access = (
        extraction.scope.access
        if extraction is not None
        else AccessClassification.INTERNAL
        if obligation is not None
        and any(
            source.access is AccessClassification.INTERNAL for source in obligation.terms.evidence
        )
        else AccessClassification.PUBLIC
    )
    selected = tuple(
        sorted(
            (item for item in scope.policies if _policy_allowed(item, scope)),
            key=lambda item: item.requirement.version.version_id,
        )
    )
    if policy_id is not None:
        selected = tuple(
            item for item in selected if item.requirement.version.version_id == policy_id
        )
        if len(selected) != 1:
            raise AnalysisEvidenceUnavailable()

    def result(
        fields: tuple[ComparisonField, ...], policies: tuple[PolicySelection, ...] = ()
    ) -> PolicyComparison:
        statuses = {field.status for field in fields}
        priority = (
            ComparisonStatus.CONFLICT,
            ComparisonStatus.REVIEW,
            ComparisonStatus.NOT_APPLICABLE,
            ComparisonStatus.GAP,
            ComparisonStatus.MISSING,
            ComparisonStatus.STRICTER,
        )
        return PolicyComparison(
            request=request,
            status=next((item for item in priority if item in statuses), ComparisonStatus.ALIGNED),
            fields=fields,
            regulation=record,
            policies=policies,
            access=AccessClassification.INTERNAL if policies else access,
        )

    if (
        obligation is None
        or not obligation.synthetic
        or (
            extraction is not None
            and (
                extraction.disposition is not ExtractionDisposition.SUPPORTED
                or extraction.references
                or extraction_review_key(extraction) not in scope.reviewed_extractions
            )
        )
    ):
        return result((_field("regulation", ComparisonStatus.REVIEW, "regulatory_review_pending"),))
    left = obligation.terms
    if left.exceptions or (
        extraction is None
        and (
            left.review != "reference_only"
            or not all(isinstance(item, SyntheticSource) for item in left.evidence)
        )
    ):
        return result((_field("regulation", ComparisonStatus.REVIEW, "regulatory_qualification"),))
    if left.modality not in {"required", "prohibited"}:
        return result((_field("modality", ComparisonStatus.REVIEW, "no_explicit_duty"),))
    applies = _applies(left.applicability, request)
    in_force = _interval(left.effective_dates, request.as_of)
    if applies is False or in_force is False:
        return result((_field("scope", ComparisonStatus.NOT_APPLICABLE, "outside_declared_scope"),))
    if applies is None or in_force is None:
        return result((_field("scope", ComparisonStatus.REVIEW, "regulatory_scope_unconfirmed"),))

    if policy_id is None:
        selected = tuple(
            item for item in selected if item.requirement.terms.subject == left.subject
        )
        action = _literal(left.action)
        selected = tuple(
            item
            for item in selected
            if _literal(item.requirement.terms.action) == action
            or (
                action.startswith("obtain approval from ")
                and _literal(item.requirement.terms.action).startswith("obtain approval from ")
            )
        )
        dated = tuple(
            item
            for item in selected
            if _interval(item.requirement.terms.effective_dates, request.as_of) is not False
        )
        if selected and not dated:
            return result(
                (_field("effective-date", ComparisonStatus.MISSING, "no_policy_on_selected_date"),),
                selected,
            )
        applicable = tuple(
            item
            for item in dated
            if item.requirement.terms.exceptions
            or _applies(item.requirement.terms.applicability, request) is not False
        )
        if dated and not applicable:
            return result(
                (_field("applicability", ComparisonStatus.GAP, "target_outside_policy_scope"),),
                dated,
            )
        selected = applicable
    if not selected:
        return result((_field("policy", ComparisonStatus.MISSING, "authorized_policy_absent"),))
    if len(selected) > 1:
        first = selected[0]
        if any(
            field.status is ComparisonStatus.REVIEW
            for item in selected
            for field in _assess_fields(obligation, item, request, extraction)
        ):
            return result(
                (_field("policy", ComparisonStatus.REVIEW, "policy_candidates_require_review"),),
                selected,
            )
        identical = all(
            (
                first.requirement.terms.model_dump(exclude={"evidence"}),
                first.requirement.evidence_role,
                first.schedule,
            )
            == (
                item.requirement.terms.model_dump(exclude={"evidence"}),
                item.requirement.evidence_role,
                item.schedule,
            )
            and all(
                isinstance(source, SyntheticSource) for source in item.requirement.terms.evidence
            )
            for item in selected[1:]
        )
        if identical:
            return result(_assess_fields(obligation, first, request, extraction), selected)
        return result(
            (_field("policy", ComparisonStatus.CONFLICT, "multiple_selected_policy_records"),),
            selected,
        )
    return result(_assess_fields(obligation, selected[0], request, extraction), selected)


def compare_policy_requirements(
    request: ComparisonRequest, policy_id: Sha256, scope: TrustedComplianceScope
) -> PolicyComparison:
    """Compare a specifically selected pair after server authorization."""
    return _compare(request, scope, policy_id)


def assess_compliance_gaps(
    request: ComparisonRequest, scope: TrustedComplianceScope
) -> PolicyComparison:
    """Review the server-scoped inventory for one obligation and explicit target."""
    return _compare(request, scope, None)
