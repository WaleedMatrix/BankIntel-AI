"""Provisional analytical outputs for future deterministic services."""

from enum import StrEnum
from typing import Literal

from bankintel.documents.identity import Contract, Key

from .evidence import Evidence
from .identity import CustomerId, EntityId, FacilityVersion, FindingVersion, StatementVersion
from .quantities import SourceLiteral


class FindingCategory(StrEnum):
    CALCULATION = "financial_calculation"
    RISK_INDICATOR = "risk_indicator"
    COMPARISON = "regulatory_comparison"
    POTENTIAL_GAP = "potential_compliance_gap"
    MISSING_EVIDENCE = "missing_evidence"
    CONFLICTING_EVIDENCE = "conflicting_evidence"


class AnalyticalFinding(Contract):
    version: FindingVersion
    category: FindingCategory
    subject: CustomerId | EntityId | StatementVersion | FacilityVersion
    status: Literal["provisional", "insufficient_evidence", "review_required"]
    evidence: tuple[Evidence, ...] = ()
    calculation_refs: tuple[Key, ...] = ()
    rule_version: Key
    explanation: SourceLiteral
    limitations: tuple[SourceLiteral, ...] = ()
    review_required: Literal[True] = True
