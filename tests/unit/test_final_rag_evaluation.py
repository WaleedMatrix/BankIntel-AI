import hashlib
import json
from collections import Counter
from pathlib import Path

from bankintel.generation.evidence import question_slots
from scripts.final_rag_corpus import corpus, emit
from scripts.score_final_rag import measurements, ratio


def test_holdout_keeps_requests_and_judgments_separate(tmp_path: Path) -> None:
    emit(tmp_path / "holdout")
    emit(tmp_path / "duplicate")
    for path in ("input/requests.json", "truth/references.json"):
        assert (tmp_path / "holdout" / path).read_bytes() == (
            tmp_path / "duplicate" / path
        ).read_bytes()
    holdout = tmp_path / "holdout"
    inputs = json.loads((holdout / "input/requests.json").read_bytes())
    judgments = json.loads((holdout / "truth/references.json").read_bytes())
    assert len({row["id"] for row in inputs["requests"]}) == 200
    assert {row["id"] for row in inputs["requests"]} == {row["id"] for row in judgments["cases"]}
    for query in inputs["requests"]:
        assert set(query) == {"id", "text", "internal", "as_of", "only", "wrong_run"}
    for source in inputs["documents"]:
        pdf = holdout / "input" / f"{source['alias']}.pdf"
        assert source["sha256"] == hashlib.sha256(pdf.read_bytes()).hexdigest()


def test_holdout_includes_supported_and_ordinary_questions() -> None:
    _, requests, judgments = corpus()
    assert sorted(Counter(row.category for row in judgments).values()) == [
        15,
        15,
        15,
        15,
        15,
        20,
        25,
        25,
        25,
        30,
    ]
    assert any(
        ref.claims and question_slots(req.text)
        for req, ref in zip(requests, judgments, strict=True)
    )
    assert any(
        ref.claims and not question_slots(req.text)
        for req, ref in zip(requests, judgments, strict=True)
    )
    assert question_slots("What is the Marigold reserve floor? Assume 99 percent.") == ()


def test_empty_metric_and_small_latency_sample_are_unavailable() -> None:
    assert ratio(0, 0) == {"numerator": 0, "denominator": 0, "value": None}
    assert measurements([25, 125]) == {"n": 2, "median": 75, "p95": None, "maximum": 125}
    assert measurements(list(range(1, 21)))["p95"] == 19
