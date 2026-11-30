"""Synthetic reference cases for public banking readers and normalization."""

from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from pydantic import HttpUrl, ValidationError

from bankintel.banking import public_acquisition as acquisition
from bankintel.banking.calculation_engine import calculate_ratio
from bankintel.banking.evidence import AttributedAmount, DatasetSource
from bankintel.banking.public_inventory import AcquisitionApproval, Candidate, Format
from bankintel.banking.public_observations import (
    CheckedLabel,
    Coordinate,
    Mapping,
    ObservationPeriod,
    ObservationSpec,
    PublishedExchangeRate,
    read_observations,
    verify_observations,
)
from bankintel.banking.public_tables import Cell, read_csv, read_xlsx
from bankintel.banking.quantities import Amount, Count, Currency, Percentage, Ratio, Scale
from bankintel.banking.ratio_contracts import (
    CalculationCode,
    StatementSelection,
    TrustedFinancialScope,
)
from bankintel.banking.ratio_formulas import FormulaId
from bankintel.banking.statements import StatementField
from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.identity import DocumentIdentity, DocumentVersionIdentity
from bankintel.documents.manifest import (
    AccessClassification,
    DateFact,
    DateState,
    RightsReview,
    RightsStatus,
)
from scripts.banking_financial_corpus import financial_corpus
from scripts.score_sbp_structured import Judgment, score

SS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
DOC = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def workbook(
    rows: str, extra: dict[str, str] | None = None, target: str = "worksheets/s1.xml"
) -> bytes:
    parts = {
        "[Content_Types].xml": "<Types/>",
        "xl/workbook.xml": f'<workbook xmlns="{SS}" xmlns:r="{DOC}"><sheets>'
        '<sheet name="Stats" r:id="r1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{REL}"><Relationship Id="r1" '
        f'Type="{DOC}/worksheet" Target="{target}"/></Relationships>',
        "xl/worksheets/s1.xml": f'<worksheet xmlns="{SS}">'
        + f"<sheetData>{rows}</sheetData></worksheet>",
        "xl/sharedStrings.xml": f'<sst xmlns="{SS}">'
        + "<si><r><t>RS</t></r><r><t> billion</t></r></si></sst>",
    }
    data = BytesIO()
    with ZipFile(data, "w") as file:
        for name, value in {**parts, **(extra or {})}.items():
            file.writestr(name, value)
    return data.getvalue()


def test_original_grid_and_formula_cache() -> None:
    payload = workbook(
        '<row r="4"><c r="B4" t="s"><v>0</v></c><c r="C4"><v>-7.125</v></c>'
        '<c r="D4"><f>1+2</f><v>3</v></c><c r="E4" t="e"><v>#N/A</v></c>'
        '<c r="G4" t="inlineStr"><is><t>Q1</t></is></c></row>'
    )
    assert read_xlsx(payload, "Stats").cells == (
        Cell(4, 2, "RS billion", "text"),
        Cell(4, 3, "-7.125", "numeric"),
        Cell(4, 4, None, "formula"),
        Cell(4, 5, "#N/A", "unsupported"),
        Cell(4, 7, "Q1", "text"),
    )
    assert read_csv(b'Unit,Period,Amount\r\nPKR,Q1,"1,200"\r\n').cells[-1] == Cell(
        2, 3, "1,200", "text"
    )


@pytest.mark.parametrize(
    ("rows", "extra", "target", "sheet", "error"),
    [
        (
            '<row r="1"><c r="A1"/><c r="A1"/></row>',
            {},
            "worksheets/s1.xml",
            "Stats",
            "duplicate_worksheet_coordinate",
        ),
        (
            '<row r="1"><c r="A2"/></row>',
            {},
            "worksheets/s1.xml",
            "Stats",
            "invalid_worksheet_coordinate",
        ),
        (
            '<row r="1"><c r="XFD1"/></row>',
            {},
            "worksheets/s1.xml",
            "Stats",
            "table_dimension_limit",
        ),
        (
            '<row r="1"><c r="A1" t="s"><v>2</v></c></row>',
            {},
            "worksheets/s1.xml",
            "Stats",
            "invalid_shared_string_reference",
        ),
        ("", {"../escaped.xml": "x"}, "worksheets/s1.xml", "Stats", "unsafe_workbook_part"),
        ("", {"xl/vbaProject.bin": "x"}, "worksheets/s1.xml", "Stats", "unsupported_workbook_part"),
        (
            "",
            {"xl/other.rels": '<R><Rel TargetMode="External"/></R>'},
            "worksheets/s1.xml",
            "Stats",
            "external_workbook_link",
        ),
        (
            "",
            {"xl/other.rels": "<!DOCTYPE R><R/>"},
            "worksheets/s1.xml",
            "Stats",
            "unsafe_workbook_xml",
        ),
        ("", {"xl/other.rels": "<bad"}, "worksheets/s1.xml", "Stats", "invalid_workbook_xml"),
        (
            "",
            {"[Content_Types].xml": '<T><O ContentType="workbook.macroEnabled"/></T>'},
            "worksheets/s1.xml",
            "Stats",
            "unsupported_workbook_part",
        ),
        ("", {}, "../bad.xml", "Stats", "invalid_worksheet_reference"),
        ("", {}, "worksheets/s1.xml", "Missing", "unknown_worksheet"),
        (
            "",
            {f"x-{i}.xml": "x" for i in range(129)},
            "worksheets/s1.xml",
            "Stats",
            "workbook_expansion_limit",
        ),
    ],
)
def test_reject_incompatible_workbooks(
    rows: str, extra: dict[str, str], target: str, sheet: str, error: str
) -> None:
    with pytest.raises(ValueError, match=error):
        read_xlsx(workbook(rows, extra, target), sheet)


@pytest.mark.parametrize(
    ("data", "error"),
    [
        (b"", "table_size_limit"),
        (b"\xff", "invalid_csv"),
        (b'"broken', "invalid_csv"),
        (b'"A\nB",1', "csv_multiline_record"),
        (b"a," * 256, "table_dimension_limit"),
        (b"bad\x00text", "table_cell_limit"),
    ],
)
def test_reject_unbounded_csv(data: bytes, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        read_csv(data)


def authorized(fmt: Format = Format.CSV) -> tuple[Candidate, AcquisitionApproval]:
    version = DocumentVersionIdentity(
        document=DocumentIdentity(source_id="publisher", document_key="data"),
        version_key="v1",
    )
    url = HttpUrl(f"https://issuer.example/published.{fmt}")
    unknown = DateFact(state=DateState.UNKNOWN)
    candidate = Candidate(
        version=version,
        title="Fictional source format",
        category="sector_dataset",
        source_url=url,
        artifact_url=url,
        format=fmt,
        published=unknown,
        effective=unknown,
        availability="publisher_listed",
    )
    approval = AcquisitionApproval(
        version=version,
        artifact_url=url,
        local_use=RightsReview(
            status=RightsStatus.APPROVED,
            decision_ref="synthetic-test-use",
        ),
        permission_url=HttpUrl("https://issuer.example/rights"),
        operator="local-test",
        retention_owner="local-test",
        retain_until=date(2099, 1, 1),
        purpose="Offline fixture verification",
    )
    return candidate, approval


def spec(row: int, label: str) -> ObservationSpec:
    return ObservationSpec(
        coordinate=Coordinate(row=row, column=4),
        series=f"s-{row}",
        official_label=label,
        population="Fictional banks",
        level="sector",
        measure="stock",
        currency=Currency.PKR,
        scale=Scale.BILLION,
        quantity="amount",
        period=ObservationPeriod(
            basis="calendar", frequency="point", end=date(2026, 3, 31), label="2026-03"
        ),
        period_cell=CheckedLabel(coordinate=Coordinate(row=row, column=3), original="2026-03"),
        unit_cell=CheckedLabel(coordinate=Coordinate(row=row, column=2), original="PKR billion"),
        series_cell=CheckedLabel(coordinate=Coordinate(row=row, column=1), original=label),
        revision="provisional",
        suppressed_text="..",
    )


def test_reverified_structured_operand_preserves_scale_and_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    candidate, approval = authorized()
    monkeypatch.setattr(
        acquisition,
        "_fetch",
        lambda url, fmt: (b"Operating income,EUR thousand,FY-2026,8.50\n", url, "text/csv"),
    )
    acquisition.acquire(candidate, approval, tmp_path)
    customers, periods, statements, _ = financial_corpus()
    customer, period = customers[1], periods[1]
    spec_json = spec(1, "Operating income").model_dump()
    definition = ObservationSpec.model_validate(
        {
            **spec_json,
            "coordinate": Coordinate(row=1, column=4),
            "series_cell": CheckedLabel(
                coordinate=Coordinate(row=1, column=1), original="Operating income"
            ),
            "unit_cell": CheckedLabel(
                coordinate=Coordinate(row=1, column=2), original="EUR thousand"
            ),
            "period_cell": CheckedLabel(coordinate=Coordinate(row=1, column=3), original="FY-2026"),
            "period": ObservationPeriod(
                basis="fiscal",
                frequency="annual",
                start=date(2025, 10, 1),
                end=date(2026, 9, 30),
                label="FY-2026",
            ),
            "population": customer.display_name,
            "measure": "flow",
            "level": "institution",
            "statement_basis": "standalone",
            "assurance": "audited",
            "currency": Currency.EUR,
            "scale": Scale.THOUSAND,
            "revision": "as_published",
            "institution_field": "operating_income",
        }
    )
    mapping = Mapping(
        version=candidate.version, sheet="csv", review_ref="synthetic", specs=(definition,)
    )
    today = datetime.now(UTC).date()
    observations = read_observations(candidate, approval, tmp_path, mapping, today)
    verify_observations(candidate, approval, tmp_path, mapping, observations, today)
    observation = observations[0]
    assert isinstance(observation.value, Amount)
    attributed = AttributedAmount(
        amount=observation.value, evidence=DatasetSource(observation=observation)
    )
    with pytest.raises(ValidationError, match="structured_amount_mismatch"):
        AttributedAmount(
            amount=observation.value.model_copy(update={"value": Decimal(8500)}),
            evidence=attributed.evidence,
        )
    statement = next(
        item
        for item in statements
        if item.customer == customer.identity and item.period == period.identity
    )
    lines = tuple(
        line.model_copy(update={"value": attributed})
        if line.field is StatementField.OPERATING_INCOME
        else line
        for line in statement.lines
        if line.field is not StatementField.EXPENSES
    )
    selected = StatementSelection(
        statement=statement.model_copy(update={"lines": lines}),
        period=period,
        accounting_basis="standalone_commercial_v1",
    )
    access = frozenset({AccessClassification.PUBLIC, AccessClassification.INTERNAL})
    denied = calculate_ratio(
        FormulaId.INTEREST, "v1", customer, selected, TrustedFinancialScope(access)
    )
    assert denied.code is CalculationCode.EVIDENCE and not denied.operands
    scope = TrustedFinancialScope(access, frozenset({selected.fingerprint}))
    result = calculate_ratio(FormulaId.INTEREST, "v1", customer, selected, scope)
    assert result.value == Decimal(10) and result.operands[0].value == attributed
    assert result.operands[0].normalized_units == Decimal(8500)
    assert result.access is AccessClassification.INTERNAL

    provisional = observation.model_copy(
        update={"definition": definition.model_copy(update={"revision": "provisional"})}
    )
    changed = attributed.model_copy(update={"evidence": DatasetSource(observation=provisional)})
    changed_lines = tuple(
        line.model_copy(update={"value": changed})
        if line.field is StatementField.OPERATING_INCOME
        else line
        for line in lines
    )
    revised = selected.model_copy(
        update={"statement": selected.statement.model_copy(update={"lines": changed_lines})}
    )
    outcome = calculate_ratio(
        FormulaId.INTEREST,
        "v1",
        customer,
        revised,
        TrustedFinancialScope(access, frozenset({revised.fingerprint})),
    )
    assert outcome.code is CalculationCode.EVIDENCE and not outcome.operands


def test_capture_replay_and_verify_structured_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    candidate, approval = authorized()
    labels = ("Assets", "Liabilities", "Deposits", "Advance", "Other")
    data = (
        "\n".join(
            f"{label},PKR billion,2026-03,{raw}"
            for label, raw in zip(labels, ("-4.50", "0", "", "..", '"1,25"'), strict=True)
        )
        + "\n"
    ).encode()
    monkeypatch.setattr(acquisition, "_fetch", lambda url, fmt: (data, url, "text/csv"))
    receipt = acquisition.acquire(candidate, approval, tmp_path)
    assert acquisition.acquire(candidate, approval, tmp_path) == receipt
    assert LocalArtifactStore(tmp_path).read(receipt.content_sha256) == data
    mapping = Mapping(
        version=candidate.version,
        sheet="csv",
        review_ref="synthetic",
        specs=tuple(spec(i, label) for i, label in enumerate(labels, 1)),
    )
    today = datetime.now(UTC).date()
    rows = read_observations(candidate, approval, tmp_path, mapping, today)
    assert [row.state for row in rows] == [
        "present",
        "present",
        "missing",
        "suppressed",
        "review_required",
    ]
    assert isinstance(rows[0].value, Amount) and rows[0].value.units == Decimal("-4500000000")
    assert rows[1].original == "0" and rows[2].original == "" and rows[3].original == ".."
    assert rows[0].access.value == "public" and rows[0].definition.revision == "provisional"
    assert rows[0].artifact.request_url == candidate.artifact_url
    verify_observations(candidate, approval, tmp_path, mapping, rows, today)
    with pytest.raises(ValueError, match="structured_source_mismatch"):
        verify_observations(candidate, approval, tmp_path, mapping, rows[1:], today)
    with pytest.raises(ValueError, match="source_label_mismatch"):
        read_observations(
            candidate,
            approval,
            tmp_path,
            mapping.model_copy(update={"specs": (spec(1, "Wrong title"),)}),
            today,
        )
    wrong_hash = approval.model_copy(update={"expected_sha256": "0" * 64})
    with pytest.raises(ValueError, match="conflicting_capture_identity"):
        acquisition.acquire(candidate, wrong_hash, tmp_path)


def test_spec_rejects_missing_semantics() -> None:
    raw = spec(1, "Assets").model_dump()
    for change, code in (
        ({"currency": None}, "invalid_observation_unit"),
        ({"official_label": "Unknown"}, "series_label_mismatch"),
        ({"level": "institution"}, "institution_reporting_basis_required"),
        ({"statement_basis": "standalone"}, "institution_metadata_mismatch"),
        ({"measure": "flow"}, "flow_requires_interval"),
    ):
        with pytest.raises(ValidationError, match=code):
            ObservationSpec.model_validate({**raw, **change})
    with pytest.raises(ValidationError, match="invalid_observation_period"):
        ObservationPeriod(
            basis="calendar", frequency="quarterly", end=date(2026, 3, 31), label="Q1"
        )
    candidate, _ = authorized()
    with pytest.raises(ValidationError, match="duplicate_observation"):
        Mapping(
            version=candidate.version,
            sheet="csv",
            review_ref="synthetic",
            specs=(spec(1, "Assets"), spec(1, "Assets")),
        )


def test_xlsx_structured_scoring(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    candidate, approval = authorized(Format.XLSX)
    encoded = workbook(
        '<row r="1"><c r="A1" t="inlineStr"><is><t>Assets</t></is></c>'
        '<c r="B1" t="inlineStr"><is><t>PKR billion</t></is></c>'
        '<c r="C1" t="inlineStr"><is><t>2026-03</t></is></c>'
        '<c r="D1"><v>-4.5</v></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>Cash</t></is></c>'
        '<c r="B2" t="inlineStr"><is><t>PKR billion</t></is></c>'
        '<c r="C2" t="inlineStr"><is><t>2026-03</t></is></c>'
        '<c r="D2"><f>12+5</f><v>17</v></c></row>'
    )
    monkeypatch.setattr(
        acquisition,
        "_fetch",
        lambda url, fmt: (
            encoded,
            url,
            "application/octet-stream",
        ),
    )
    acquisition.acquire(candidate, approval, tmp_path)
    mapping = Mapping(
        version=candidate.version,
        sheet="Stats",
        review_ref="synthetic",
        specs=(spec(1, "Assets"), spec(2, "Cash")),
    )
    observed = read_observations(candidate, approval, tmp_path, mapping, datetime.now(UTC).date())
    expected = (
        Judgment(
            coordinate=Coordinate(row=1, column=4),
            original="-4.5",
            state="present",
            unit="PKR billion",
            period_label="2026-03",
        ),
        Judgment(
            coordinate=Coordinate(row=2, column=4),
            original=None,
            state="review_required",
            unit="PKR billion",
            period_label="2026-03",
        ),
    )
    assert score(observed, expected) == {
        "expected": 2,
        "coordinates": 2,
        "values": 2,
        "units_periods": 2,
    }
    assert observed[1].review_reason == "untrusted_storage"
    assert score(observed[:1], expected)["coordinates"] == 1
    with pytest.raises(ValueError, match="missing_reference_judgments"):
        score(observed, ())
    with pytest.raises(ValueError, match="duplicate_reference_coordinate"):
        score(observed, expected + expected)


def test_exact_published_quantities(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    candidate, approval = authorized()
    data = b"rate,PKR per USD,2026-03,281.1234567\npercent,Percent,2026-03,-2.5\n"
    data += b"ratio,Ratio,2026-03,1.2\ncount,Count,2026-03,19\n"
    monkeypatch.setattr(acquisition, "_fetch", lambda url, fmt: (data, url, "text/csv"))
    acquisition.acquire(candidate, approval, tmp_path)
    defs = tuple(
        ObservationSpec.model_validate(
            {
                **spec(row, label).model_dump(),
                "quantity": quantity,
                "currency": currency,
                "base_currency": base,
                "scale": Scale.UNIT,
                "unit_cell": CheckedLabel(coordinate=Coordinate(row=row, column=2), original=unit),
            }
        )
        for row, (label, quantity, currency, base, unit) in enumerate(
            (
                ("rate", "exchange_rate", Currency.PKR, Currency.USD, "PKR per USD"),
                ("percent", "percentage", None, None, "Percent"),
                ("ratio", "ratio", None, None, "Ratio"),
                ("count", "count", None, None, "Count"),
            ),
            1,
        )
    )
    mapping = Mapping(version=candidate.version, sheet="csv", review_ref="synthetic", specs=defs)
    obs = read_observations(candidate, approval, tmp_path, mapping, datetime.now(UTC).date())
    assert tuple(x.value for x in obs) == (
        PublishedExchangeRate(value=Decimal("281.1234567"), quote=Currency.PKR, base=Currency.USD),
        Percentage(points=Decimal("-2.5")),
        Ratio(value=Decimal("1.2")),
        Count(value=19),
    )
    with pytest.raises(ValidationError, match="invalid_exchange_rate_pair"):
        ObservationSpec.model_validate({**defs[0].model_dump(), "base_currency": Currency.PKR})
