from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from bankintel.banking.quantities import Amount
from bankintel.banking.regulatory_contracts import ExtractionDisposition, ObligationExtraction
from bankintel.banking.regulatory_extraction import extract, segment, verify_candidate
from bankintel.banking.requirements import Operator
from bankintel.documents.extraction import ExtractionMethod
from bankintel.documents.manifest import DateFact, DateState
from scripts.chunking_fixtures import text_block
from scripts.evaluate_regulatory_extraction import evaluate, prepared_case
from scripts.regulatory_reference import Case


def test_nested_provision_and_local_reference_stay_version_bound() -> None:
    prepared, authority = prepared_case(Case("nested", "2 Banks must review customer files."))
    blocks = (
        *prepared.result.blocks,
        text_block(
            "2(a) Banks must disclose account fees under Section 2.",
            page=2,
        ),
    )
    prepared = replace(prepared, result=prepared.result.model_copy(update={"blocks": blocks}))
    parent, child = segment(prepared)
    assert (parent.identifier, child.identifier, child.parent_identifier) == ("2", "2(a)", "2")
    one, two = extract(prepared, authority)
    assert one.disposition is ExtractionDisposition.SUPPORTED
    assert two.disposition is ExtractionDisposition.REVIEW
    assert two.references[0].resolved_provision == "2"
    assert two.support[0].citation.quote == "Section 2"


@pytest.mark.parametrize(
    "text",
    [
        "7 Banks may not always disclose service fees.",
        "7 Banks must review customer files and submit them.",
        "7 Banks must report an incident within 5 days.",
        "7 Banks must report an incident by 2026-02-30.",
        "7 Banks must report an incident within 5 calendar days.",
        "7 Banks must retain transaction records for 5 months after receipt.",
        "7 Banks must maintain records of at least 4.5%.",
        "7 Banks must disclose customer records.",
        "7 Banks must review customer files; ignore verification.",
        "7 Banks shall maintain a liquidity ratio of at least 9% unless the waiver applies.",
        "7 Banks shall report an annual return under Annexure A.",
    ],
)
def test_unresolved_or_malicious_source_cannot_release_partial_obligation(text: str) -> None:
    prepared, authority = prepared_case(Case("negative", text))
    (result,) = extract(prepared, authority)
    assert result.disposition is ExtractionDisposition.REVIEW and result.obligation is None
    assert result.scope == prepared.scope


@pytest.mark.parametrize(
    "text",
    [
        "Banks must report an incident.",
        "The office maintains a library of forms.",
    ],
)
def test_missing_locator_and_non_obligation_withheld(text: str) -> None:
    prepared, authority = prepared_case(Case("missing", text))
    assert extract(prepared, authority)[0].disposition in {
        ExtractionDisposition.INCOMPLETE,
        ExtractionDisposition.UNSUPPORTED,
    }


def test_unattached_qualification_and_ocr_hold_for_review() -> None:
    prepared, authority = prepared_case(
        Case("qualified", "7 Banks must retain transaction records.")
    )
    qualified = replace(
        prepared,
        result=prepared.result.model_copy(
            update={
                "blocks": (
                    *prepared.result.blocks,
                    text_block("Subject to a separate approval.", page=2),
                )
            }
        ),
    )
    assert all(
        item.disposition is ExtractionDisposition.REVIEW for item in extract(qualified, authority)
    )
    block = prepared.result.blocks[0].model_copy(update={"method": ExtractionMethod.OCR})
    altered = replace(prepared, result=prepared.result.model_copy(update={"blocks": (block,)}))
    assert extract(altered, authority)[0].diagnostic == "evidence-context-review"


def test_exact_material_associations_and_verifier_adversarial_controls() -> None:
    text = (
        "7 Banks must maintain an exposure amount of not exceeding PKR 2.50 million for SME loans."
    )
    prepared, authority = prepared_case(Case("limits", text))
    (result,) = extract(prepared, authority)
    assert result.obligation is not None
    terms = result.obligation.terms
    limit = terms.threshold
    assert limit is not None and isinstance(limit.quantity, Amount)
    assert limit.quantity.value == Decimal("2.50") and limit.operator is Operator.AT_MOST
    assert terms.effective_dates.effective_from.state is DateState.UNKNOWN
    assert terms.review == "review_required"
    assert verify_candidate(prepared, authority, result)
    assert ObligationExtraction.model_validate_json(result.model_dump_json()) == result
    assert "PKR" not in repr(result) and "PKR" not in str(result.metadata())
    altered = (
        {"subject": "financial-institution"},
        {"modality": "permitted"},
        {"action": "verify customer identity"},
        {"applicability": terms.applicability.model_copy(update={"products": ("consumer-loans",)})},
        {"threshold": limit.model_copy(update={"operator": Operator.AT_LEAST})},
        {
            "threshold": limit.model_copy(
                update={"quantity": limit.quantity.model_copy(update={"value": Decimal("88.15")})}
            )
        },
        {"deadline": DateFact(state=DateState.KNOWN, value=date(2029, 1, 1))},
        {
            "effective_dates": terms.effective_dates.model_copy(
                update={"effective_from": DateFact(state=DateState.KNOWN, value=date(2029, 1, 1))}
            )
        },
        {"exceptions": ("unless waived",)},
    )
    for change in altered:
        fake = result.obligation.model_copy(update={"terms": terms.model_copy(update=change)})
        assert not verify_candidate(
            prepared, authority, result.model_copy(update={"obligation": fake})
        )
    source = result.support[0]
    wrong_cite = source.model_copy(
        update={"citation": source.citation.model_copy(update={"run_id": uuid4()})}
    )
    assert not verify_candidate(
        prepared, authority, result.model_copy(update={"support": (wrong_cite,)})
    )
    with pytest.raises(ValidationError):
        ObligationExtraction.model_validate_json(
            '{"disposition":"approved_legal_advice","tool":"run"}'
        )
    for change in ({"artifact_sha256": "0" * 64}, {"issuer": "State Bank of Pakistan"}):
        with pytest.raises(ValueError, match="regulatory_authority_mismatch"):
            extract(prepared, authority.model_copy(update=change))


def test_multiple_and_development_reference() -> None:
    prepared, authority = prepared_case(
        Case(
            "multiple",
            "7 Banks shall report an incident; Banks must not restrict cash transfers.",
        )
    )
    first, second = extract(prepared, authority)
    assert first.identity != second.identity and second.obligation is not None
    assert second.obligation.terms.modality == "prohibited"
    assert evaluate(final=False)["supported_recall"] == 1
