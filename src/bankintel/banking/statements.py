"""Versioned financial snapshots with individually attributed statement lines."""

from enum import StrEnum
from typing import Annotated

from pydantic import Field

from bankintel.documents.identity import Contract

from .evidence import AttributedAmount, Evidence
from .identity import CustomerId, EntityId, PeriodId, StatementVersion
from .quantities import Currency


class StatementField(StrEnum):
    CASH = "cash_and_cash_equivalents"
    RECEIVABLES = "accounts_receivable"
    INVENTORY = "inventory"
    CURRENT_ASSETS = "current_assets"
    NONCURRENT_ASSETS = "noncurrent_assets"
    ASSETS = "total_assets"
    CURRENT_LIABILITIES = "current_liabilities"
    NONCURRENT_LIABILITIES = "noncurrent_liabilities"
    LIABILITIES = "total_liabilities"
    EQUITY = "total_equity"
    DEBT = "total_debt"
    REVENUE = "revenue"
    COST = "cost_of_revenue"
    GROSS = "gross_profit"
    EXPENSES = "operating_expenses"
    OPERATING_INCOME = "operating_income"
    INTEREST = "interest_expense"
    TAX = "income_tax_expense"
    NET_INCOME = "net_income"
    OPERATING_CASH = "operating_cash_flow"
    INVESTING_CASH = "investing_cash_flow"
    FINANCING_CASH = "financing_cash_flow"
    CAPEX = "capital_expenditure"
    NET_CASH = "net_cash_movement"


class StatementLine(Contract):
    field: StatementField
    value: AttributedAmount
    period: PeriodId | None = None


class FinancialStatement(Contract):
    version: StatementVersion
    customer: CustomerId
    entity: EntityId
    period: PeriodId
    currency: Currency
    source: Evidence
    lines: Annotated[tuple[StatementLine, ...], Field(max_length=128)]
