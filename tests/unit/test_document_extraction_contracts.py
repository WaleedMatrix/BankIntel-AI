import json
from typing import Any

import pytest
from pydantic import ValidationError

from bankintel.documents.extraction import ExtractionResult


def example() -> dict[str, Any]:
    return {
        "version": {
            "document": {"source_id": "synthetic-bankintel-lab", "document_key": "policy"},
            "version_key": "rev-1",
        },
        "page_count": 2,
        "status": "complete",
        "blocks": [
            {
                "source_page": {"page_number": 1},
                "section_path": ["SYNTHETIC training policy", "Review"],
                "block_type": "paragraph",
                "method": "native",
                "text": "SYNTHETIC evidence review",
            },
            {
                "source_page": {
                    "page_number": 2,
                    "region": {"left": 0.2, "top": 0.3, "right": 0.8, "bottom": 0.6},
                },
                "section_path": ["SYNTHETIC training policy", "Review"],
                "block_type": "table",
                "method": "native",
                "table": {
                    "rows": [["Team", "Days"], ["SYNTHETIC training team", "30"]],
                    "header_rows": 1,
                },
                "quality_flags": ["table_structure_uncertain"],
            },
        ],
        "errors": [],
    }


def test_serialization_preserves_provenance_and_unknown_confidence() -> None:
    result = ExtractionResult.model_validate_json(json.dumps(example()))
    assert result.blocks[0].confidence is None
    assert result.blocks[1].source_page.page_number == 2
    assert result.blocks[1].table is not None
    assert result.blocks[1].table.rows[1][1] == "30"
    assert result.version.document.document_key == "policy"
    assert ExtractionResult.model_validate_json(result.model_dump_json()) == result


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("blocks", 0, "source_page", "page_number"), 0),
        (("blocks", 0, "source_page", "page_number"), 3),
        (("blocks", 0, "text"), " "),
        (("blocks", 0, "confidence"), 1.01),
        (("blocks", 1, "table", "rows"), [["SYNTHETIC a"], ["SYNTHETIC b", "2"]]),
        (("blocks", 1, "table", "rows"), [[]]),
        (("blocks", 1, "table", "header_rows"), 3),
        (("blocks", 1, "source_page", "region", "right"), 0.1),
        (("blocks", 1, "table"), None),
        (("blocks", 1, "text"), "SYNTHETIC unexpected table text"),
        (("blocks", 0, "section_path"), [""]),
        (("blocks",), []),
    ],
)
def test_invalid_extraction_contract(path: tuple[str | int, ...], value: object) -> None:
    data = example()
    node: Any = data
    for segment in path[:-1]:
        node = node[segment]
    node[path[-1]] = value
    with pytest.raises(ValidationError):
        ExtractionResult.model_validate_json(json.dumps(data))


def test_partial_and_failed_results_require_explicit_errors() -> None:
    data = example()
    data["status"] = "partial"
    with pytest.raises(ValidationError):
        ExtractionResult.model_validate_json(json.dumps(data))
    data["errors"] = [{"code": "unreadable_page", "page_number": 2}]
    assert ExtractionResult.model_validate_json(json.dumps(data)).status == "partial"
    data["status"] = "failed"
    with pytest.raises(ValidationError):
        ExtractionResult.model_validate_json(json.dumps(data))
    data["blocks"] = []
    assert ExtractionResult.model_validate_json(json.dumps(data)).status == "failed"
    data["errors"][0]["page_number"] = 3
    with pytest.raises(ValidationError):
        ExtractionResult.model_validate_json(json.dumps(data))
