"""Deterministic fictional financial records for Task 401."""

from datetime import date
from decimal import Decimal
from random import Random

from bankintel.banking.evidence import AttributedAmount, SyntheticSource
from bankintel.banking.facilities import ContractualRate, DebtService, FacilityType, LoanFacility
from bankintel.banking.identity import (
    CustomerId,
    EntityId,
    FacilityVersion,
    Identity,
    PeriodId,
    StatementVersion,
)
from bankintel.banking.parties import Customer, CustomerType
from bankintel.banking.periods import ReportingPeriod
from bankintel.banking.quantities import Amount, Currency, Percentage
from bankintel.banking.statements import FinancialStatement, StatementLine
from bankintel.banking.statements import StatementField as F
from bankintel.documents.manifest import AccessClassification, DateFact, DateState

DATASET = "bankintel-task401"
VERSION = "v1"
SEED = 4012026


def source(
    key: str, access: AccessClassification = AccessClassification.INTERNAL
) -> SyntheticSource:
    return SyntheticSource.model_validate_json(
        f'{{"dataset":"{DATASET}","generator_version":"{VERSION}",'
        f'"record_key":"{key}","access":"{access}"}}'
    )


def known(year: int, month: int, day: int) -> DateFact:
    return DateFact(state=DateState.KNOWN, value=date(year, month, day))


def attributed(value: int | str, currency: Currency, key: str) -> AttributedAmount:
    return AttributedAmount(
        amount=Amount(value=Decimal(value), currency=currency), evidence=source(key)
    )


def _statement_lines(
    rng: Random, index: int, year: int, key: str, currency: Currency, other_period: PeriodId
) -> tuple[StatementLine, ...]:
    cash = rng.randrange(1200, 5000)
    receivables, inventory, equipment = 1500, 1800, 15000
    current_assets = cash + receivables + inventory
    assets = current_assets + equipment
    current_liab, noncurrent_liab = 2500, 6500
    if index in (3, 4):
        noncurrent_liab = 25000
    elif index == 5:
        current_liab = noncurrent_liab = 0
    liabilities = current_liab + noncurrent_liab
    revenue = 36000 if index == 11 and year == 2025 else rng.randrange(11000, 28000)
    cost = 29000 if index == 2 else 6300
    gross = revenue - cost
    operating = gross - 2700
    cash_in, cash_inv, cash_fin = operating + 1400, -1600, -800
    values = {
        F.CASH: cash,
        F.RECEIVABLES: receivables,
        F.INVENTORY: inventory,
        F.CURRENT_ASSETS: current_assets,
        F.NONCURRENT_ASSETS: equipment,
        F.ASSETS: assets + (1 if index == 7 and year == 2026 else 0),
        F.CURRENT_LIABILITIES: current_liab,
        F.NONCURRENT_LIABILITIES: noncurrent_liab,
        F.LIABILITIES: liabilities,
        F.EQUITY: assets - liabilities,
        F.DEBT: min(liabilities, 22000 if index == 4 else 5000),
        F.REVENUE: revenue,
        F.COST: cost,
        F.GROSS: gross,
        F.EXPENSES: 2700,
        F.OPERATING_INCOME: operating,
        F.INTEREST: 850,
        F.TAX: 150,
        F.NET_INCOME: operating - 1000,
        F.OPERATING_CASH: cash_in,
        F.INVESTING_CASH: cash_inv,
        F.FINANCING_CASH: cash_fin,
        F.CAPEX: -1600 if index == 12 and year == 2026 else 1600,
        F.NET_CASH: cash_in + cash_inv + cash_fin,
    }
    if index == 6 and year == 2026:
        del values[F.EQUITY]
    lines = tuple(
        StatementLine(
            field=field,
            value=attributed(
                value,
                Currency.EUR if index == 8 and year == 2026 and field is F.REVENUE else currency,
                f"{key}-{field}",
            ),
            period=other_period if index == 9 and year == 2026 and field is F.NET_INCOME else None,
        )
        for field, value in values.items()
    )
    return lines + (lines[0],) if index == 10 and year == 2026 else lines


def financial_corpus() -> tuple[
    tuple[Customer, ...],
    tuple[ReportingPeriod, ...],
    tuple[FinancialStatement, ...],
    tuple[LoanFacility, ...],
]:
    rng = Random(SEED)
    customers = tuple(
        Customer(
            identity=CustomerId(kind="customer", key=f"customer-{i:02}"),
            entity=EntityId(kind="entity", key=f"entity-{i:02}"),
            customer_type=tuple(CustomerType)[i % len(CustomerType)],
            display_name=f"Fictional Cedar Customer {i:02}",
            sector=("manufacturing", "logistics", "retail", "services", "agriculture")[i % 5],
            jurisdiction="fictional-north",
            reporting_currency=(
                Currency.GBP,
                Currency.EUR,
                Currency.USD,
                Currency.PKR,
                Currency.JPY,
            )[i % 5],
            source=source(f"customer-{i:02}"),
        )
        for i in range(30)
    )
    periods = tuple(
        ReportingPeriod(
            identity=PeriodId(kind="period", key=f"fy-{year}"),
            frequency="annual",
            basis="fiscal",
            fiscal_label=f"fy-{year}",
            start=known(year - 1, 10, 1),
            end=known(year, 9, 30),
            source=source(f"fy-{year}"),
        )
        for year in (2025, 2026)
    )
    statements: list[FinancialStatement] = []
    for index, customer in enumerate(customers):
        for p, period in enumerate(periods):
            year = 2025 + p
            key = f"statement-{index:02}-{year}"
            statements.append(
                FinancialStatement(
                    version=StatementVersion(
                        logical=Identity(kind="statement", key=f"snapshot-{index:02}-{year}"),
                        edition="v1",
                    ),
                    customer=customer.identity,
                    entity=customer.entity,
                    period=period.identity,
                    currency=customer.reporting_currency,
                    source=source(key),
                    lines=_statement_lines(
                        rng,
                        index,
                        year,
                        key,
                        customer.reporting_currency,
                        periods[1 - p].identity,
                    ),
                )
            )
    facilities = tuple(
        _facility(index, customers[index % len(customers)], periods) for index in range(36)
    )
    return customers, periods, tuple(statements), facilities


def _facility(index: int, customer: Customer, periods: tuple[ReportingPeriod, ...]) -> LoanFacility:
    key = f"facility-{index:02}"
    currency = customer.reporting_currency
    period = periods[1].identity
    return LoanFacility(
        version=FacilityVersion(logical=Identity(kind="facility", key=key), edition="v1"),
        borrower=CustomerId(kind="customer", key="unrelated-borrower")
        if index == 14
        else customer.identity,
        entity=customer.entity,
        facility_type=tuple(FacilityType)[index % len(FacilityType)],
        currency=currency,
        principal=attributed(26000, currency, f"{key}-principal"),
        outstanding=attributed(
            -1 if index == 17 else 21500 if index == 4 else 9000,
            Currency.GBP if index == 16 else currency,
            f"{key}-outstanding",
        ),
        originated=known(2024, 10, 1),
        matures=known(2023 if index == 13 else 2029, 10, 1),
        payment_frequency="quarterly",
        rate=ContractualRate(
            annual_rate=Percentage(points=Decimal("5.25")),
            basis="nominal",
        ),
        period=period,
        source=source(key),
        debt_service=DebtService(
            period=periods[0].identity if index == 15 else period,
            principal=attributed(0 if index == 5 else 1600, currency, f"{key}-principal-due"),
            interest=attributed(0 if index == 5 else 250, currency, f"{key}-interest-due"),
        ),
    )
