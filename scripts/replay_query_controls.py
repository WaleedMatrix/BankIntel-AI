"""Replay Task 307 controls from their recorded authoritative parent selections."""

import argparse
import json
from collections import Counter
from pathlib import Path

from bankintel.retrieval.search_contracts import RetrievalResult
from scripts.score_final_rag import fresh_controls


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--requests", type=Path, required=True)
    cli.add_argument("--observed", type=Path, required=True)
    cli.add_argument("--metrics", type=Path, required=True)
    args = cli.parse_args()
    requests = {
        row["id"]: row["text"] for row in json.loads(args.requests.read_bytes())["requests"]
    }
    cases = {
        row["id"]: row["fresh_controls"]
        for row in json.loads(args.metrics.read_bytes())["cases"]
        if row["fresh_controls"]
    }
    replayed = {}
    with args.observed.open(encoding="utf-8") as input_file:
        for record in input_file:
            row = json.loads(record)
            if row.get("id") not in cases:
                continue
            selected = {parent for _, _, _, parent in row["selected"]}
            parents = tuple(
                RetrievalResult.model_validate_json(json.dumps(candidate))
                for candidate in row["ranked"]
                if candidate["parent_chunk_id"] in selected
            )
            key = row["id"]
            results = fresh_controls(parents, requests[key])
            if Counter(c["control"] for c in results) != Counter(c["control"] for c in cases[key]):
                raise ValueError(f"Historic control identity mismatch for {key}")
            replayed[key] = results
    if replayed.keys() != cases.keys():
        raise ValueError("Historic control cases missing from the observation log")
    results = [c for controls in replayed.values() for c in controls]
    print(
        json.dumps(
            {
                "controls": len(results),
                "accepted": sum(c["accepted"] for c in results),
                "by_type": dict(Counter(c["control"] for c in results)),
            }
        )
    )
    if any(c["accepted"] for c in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
