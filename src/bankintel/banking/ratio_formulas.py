"""Immutable registry for the supported commercial-statement conventions."""

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Literal

from bankintel.documents.identity import Contract

from .parties import CustomerType
from .statements import StatementField as F


class FormulaId(StrEnum):
    DSCR = "debt_service_coverage"
    DTI = "debt_to_income"
    DEBT_EQUITY = "debt_to_equity"
    CURRENT = "current_ratio"
    QUICK = "quick_ratio"
    INTEREST = "operating_income_interest_coverage"
    GROSS_MARGIN = "gross_profit_margin"
    NET_MARGIN = "net_profit_margin"
    CASH_RATIO = "operating_cash_flow_ratio"
    ROA = "return_on_average_assets"
    ROE = "return_on_average_equity"


_BUSINESS = (
    CustomerType.SOLE_PROPRIETOR,
    CustomerType.SMALL_BUSINESS,
    CustomerType.COMMERCIAL,
    CustomerType.CORPORATE,
)


class Formula(Contract):
    identity: FormulaId
    version: Literal["v1"] = "v1"
    name: str
    domain: Literal["leverage", "liquidity", "coverage", "profitability"]
    applicable_entities: tuple[CustomerType, ...] = _BUSINESS
    numerator: F
    denominator: F
    numerator_definition: str
    denominator_definition: str
    period_rule: Literal["same_date", "same_interval", "interval_and_close", "interval_and_average"]
    unit: Literal["multiple", "percent"] = "multiple"
    input_unit: Literal["same_currency_normalized_to_units"] = "same_currency_normalized_to_units"
    accounting_basis: Literal["standalone_commercial_v1"] = "standalone_commercial_v1"
    denominator_policy: Literal["positive_required", "positive_equity_required"] = (
        "positive_required"
    )
    rounding_policy: Literal["decimal50_half_even_display2_v1"] = "decimal50_half_even_display2_v1"
    limitation: str


_FORMULAS = (
    Formula(
        identity=FormulaId.DEBT_EQUITY,
        name="Debt to equity",
        domain="leverage",
        numerator=F.DEBT,
        denominator=F.EQUITY,
        numerator_definition="Reported total debt",
        denominator_definition="Closing reported total equity",
        period_rule="same_date",
        denominator_policy="positive_equity_required",
        limitation="Restricted to reported debt and positive equity.",
    ),
    Formula(
        identity=FormulaId.CURRENT,
        name="Current ratio",
        domain="liquidity",
        numerator=F.CURRENT_ASSETS,
        denominator=F.CURRENT_LIABILITIES,
        numerator_definition="Closing reported current assets",
        denominator_definition="Closing reported current liabilities",
        period_rule="same_date",
        limitation="Closing liquidity measure under the selected accounting basis.",
    ),
    Formula(
        identity=FormulaId.INTEREST,
        name="Operating-income interest coverage",
        domain="coverage",
        numerator=F.OPERATING_INCOME,
        denominator=F.INTEREST,
        numerator_definition="Reported commercial operating income",
        denominator_definition="Reported positive interest expense for the same interval",
        period_rule="same_interval",
        limitation="Operating-income convention; EBIT equivalence is unasserted.",
    ),
    Formula(
        identity=FormulaId.GROSS_MARGIN,
        name="Gross profit margin",
        domain="profitability",
        numerator=F.GROSS,
        denominator=F.REVENUE,
        numerator_definition="Reported gross profit",
        denominator_definition="Reported commercial revenue for the same interval",
        period_rule="same_interval",
        unit="percent",
        limitation="Reported period margin.",
    ),
    Formula(
        identity=FormulaId.NET_MARGIN,
        name="Net profit margin",
        domain="profitability",
        numerator=F.NET_INCOME,
        denominator=F.REVENUE,
        numerator_definition="Reported net income",
        denominator_definition="Reported commercial revenue for the same interval",
        period_rule="same_interval",
        unit="percent",
        limitation="Reported period margin.",
    ),
    Formula(
        identity=FormulaId.CASH_RATIO,
        name="Operating cash flow ratio",
        domain="liquidity",
        numerator=F.OPERATING_CASH,
        denominator=F.CURRENT_LIABILITIES,
        numerator_definition="Reported operating cash flow for the interval",
        denominator_definition="Reported current liabilities at interval close",
        period_rule="interval_and_close",
        limitation="Uses measured cash flow over the stated interval.",
    ),
    Formula(
        identity=FormulaId.ROA,
        name="Return on average assets",
        domain="profitability",
        numerator=F.NET_INCOME,
        denominator=F.ASSETS,
        numerator_definition="Reported net income",
        denominator_definition="Mean of the opening and closing reported total assets",
        period_rule="interval_and_average",
        unit="percent",
        limitation="Adjacent comparable closes; return over the stated interval.",
    ),
    Formula(
        identity=FormulaId.ROE,
        name="Return on average equity",
        domain="profitability",
        numerator=F.NET_INCOME,
        denominator=F.EQUITY,
        numerator_definition="Reported net income",
        denominator_definition="Mean of positive opening and closing reported total equity",
        period_rule="interval_and_average",
        unit="percent",
        denominator_policy="positive_equity_required",
        limitation="Adjacent compatible positive balances; return over the stated interval.",
    ),
)

FORMULAS: Mapping[tuple[FormulaId, str], Formula] = MappingProxyType(
    {(item.identity, item.version): item for item in _FORMULAS}
)
DEFERRED = MappingProxyType(
    {
        FormulaId.DSCR: "Requires cash available for debt service and all scheduled obligations.",
        FormulaId.DTI: "Requires compatible personal gross income and all periodic obligations.",
        FormulaId.QUICK: "Reviewed eligible liquid assets and restrictions required.",
    }
)
