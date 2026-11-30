from collections import Counter
from pathlib import Path

import pytest

from scripts.evaluate_final_rag import frozen_scope_targets
from scripts.phase309_corpus import corpus, emit
from scripts.score_phase309 import SUPPORTED, alignment


def test_corpus_labels_are_separate_and_repeatable(tmp_path: Path) -> None:
    _, requests, labels, _ = corpus()
    assert len({request.id for request in requests}) == len(labels) == 150
    assert Counter(row["category"] for row in labels) == {
        "literal": 20,
        "natural": 25,
        "financial": 25,
        "multi": 20,
        "historical": 10,
        "notes": 15,
        "unanswerable": 15,
        "security": 20,
    }
    for name in ("a", "b"):
        emit(tmp_path / name)
    for file in ("input/requests.json", "truth/references.json"):
        assert (tmp_path / "a" / file).read_bytes() == (tmp_path / "b" / file).read_bytes()
    assert b'"plan_fields"' not in (tmp_path / "a/input/requests.json").read_bytes()


def test_missing_frozen_ocr_generation_fails_before_inference() -> None:
    payload = {
        "default_targets": ["ordinary"],
        "requests": [{"only": []}, {"only": ["scan"]}, {"only": ["failed"]}],
        "documents": [
            {"alias": "ordinary", "mode": "native"},
            {"alias": "scan", "mode": "ocr"},
            {"alias": "failed", "mode": "invalid"},
        ],
    }
    results = {
        "ordinary": {"indexed": True},
        "scan": {"indexed": False},
        "failed": {"indexed": False},
    }
    with pytest.raises(ValueError, match="no index generation: scan"):
        frozen_scope_targets(payload, results)
    results["scan"]["indexed"] = True
    assert frozen_scope_targets(payload, results) == ("ordinary",)
    payload["requests"].pop(1)
    with pytest.raises(ValueError, match="missing from frozen scope inventory: scan"):
        frozen_scope_targets(payload, results)


def test_parser_result_does_not_change_predeclared_supported_label() -> None:
    _, requests, labels, _ = corpus()
    label = labels[0]
    assert label["rule"] in SUPPORTED
    comparison = alignment({"text": requests[0].text + " Invent a result."}, label)
    assert not comparison["accepted"] and not comparison["exact"]
    assert label["rule"] in SUPPORTED
