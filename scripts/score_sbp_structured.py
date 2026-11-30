"""Score a private coordinate reference set separately from structured ingestion."""

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter

from bankintel.banking.public_observations import Coordinate, Observation
from bankintel.documents.identity import Contract
from bankintel.documents.manifest import Label


class Judgment(Contract):
    coordinate: Coordinate
    original: str | None
    state: Literal["present", "missing", "suppressed", "review_required"]
    unit: Label
    period_label: Label


def score(observations: tuple[Observation, ...], truth: tuple[Judgment, ...]) -> dict[str, int]:
    if not truth:
        raise ValueError("missing_reference_judgments")
    actual = {item.definition.coordinate: item for item in observations}
    if len(actual) != len(observations) or len({item.coordinate for item in truth}) != len(truth):
        raise ValueError("duplicate_reference_coordinate")
    counts = Counter({"expected": len(truth), "coordinates": 0, "values": 0, "units_periods": 0})
    for ref in truth:
        row = actual.get(ref.coordinate)
        if row is None:
            continue
        counts["coordinates"] += 1
        counts["values"] += row.original == ref.original and row.state == ref.state
        counts["units_periods"] += (
            row.definition.unit_cell.original == ref.unit
            and row.definition.period.label == ref.period_label
        )
    return dict(counts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observations", type=Path, required=True)
    parser.add_argument("--truth", type=Path, required=True)
    args = parser.parse_args()
    observations = TypeAdapter(tuple[Observation, ...]).validate_json(
        args.observations.read_bytes()
    )
    truth = TypeAdapter(tuple[Judgment, ...]).validate_json(args.truth.read_bytes())
    result = score(observations, truth)
    print(json.dumps(result, sort_keys=True))
    if any(value != result["expected"] for value in result.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
