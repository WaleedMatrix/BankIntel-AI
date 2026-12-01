"""Task 401 author-specified expectations, frozen before evaluator execution.

All other financial records are intended valid. Diagnostics are shown in emission order.
These are engineering fixture annotations, with no independent human review.
"""

FINANCIAL_ISSUES: dict[str, tuple[tuple[str, str | None], ...]] = {
    "statement-06-2026": (("missing_field", "total_equity"),),
    "statement-07-2026": (
        ("inconsistent_total", "total_assets"),
        ("inconsistent_total", "total_assets"),
    ),
    "statement-08-2026": (("currency_mismatch", "revenue"),),
    "statement-09-2026": (("period_mismatch", "net_income"),),
    "statement-10-2026": (("duplicate_field", "cash_and_cash_equivalents"),),
    "statement-12-2026": (("invalid_sign", "capital_expenditure"),),
    "facility-13": (("reversed_dates", None),),
    "facility-14": (("customer_mismatch", None),),
    "facility-15": (("period_mismatch", "debt_service"),),
    "facility-16": (("currency_mismatch", "outstanding_balance"),),
    "facility-17": (("invalid_sign", "outstanding_balance"),),
}

DOCUMENT_CELLS = {
    "financial": (1, 1, 1, "GBP 2,501.25", "GBP", "FY-2026"),
}
REVIEW_DOCUMENTS = ("qualified",)
OCR_SPANS = {"review-policy": "The marlow filing step is file pilot records."}
