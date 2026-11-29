"""Fingerprint the paired Task 306C corpus and scoring inputs before inference."""

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from scripts.generation_exchange import FACTORIAL, Bundle, digest, load
from scripts.generation_fixtures import judgments

ROOT = Path(__file__).resolve().parents[1]
PINNED_FILES = (
    "configs/generation-comparison.json",
    "configs/generation-models.json",
    "configs/generation-gpu-evaluation.json",
    "scripts/generation_fixtures.py",
    "scripts/evaluate_generation_bundle.py",
    "scripts/generation_study.py",
    "scripts/generation_exchange.py",
    "scripts/generation_bundle.py",
    "scripts/generation_gpu.py",
    "scripts/run_generation_bundle.py",
    "scripts/freeze_generation_comparison.py",
    "src/bankintel/generation/context.py",
    "src/bankintel/generation/evidence.py",
    "src/bankintel/generation/service.py",
    "src/bankintel/generation/verification.py",
    "src/bankintel/generation/contracts.py",
)


def manifest(original: Bundle, requested: Bundle) -> dict[str, Any]:
    questions = judgments()
    expected = tuple(q.id for q in questions if not q.internal)
    for bundle, packing in ((original, "baseline"), (requested, "requested-only")):
        if (
            bundle.format != FACTORIAL
            or bundle.packing != packing
            or tuple(c.id for c in bundle.cases) != expected
            or any(c.mode != "retrieved" for c in bundle.cases)
        ):
            raise ValueError("Bundle does not match the predeclared paired corpus")
    if (
        original.configuration != requested.configuration
        or original.packing_model_sha256 != requested.packing_model_sha256
        or original.packing_template_sha256 != requested.packing_template_sha256
        or original.prompt != requested.prompt
        or original.draft != requested.draft
    ):
        raise ValueError("Paired runs require identical model-independent settings")
    reference_bytes = json.dumps(
        [asdict(q) for q in questions], sort_keys=True, separators=(",", ":"), default=str
    ).encode("ascii")
    approvals = json.loads((ROOT / PINNED_FILES[0]).read_text(encoding="utf-8"))
    return {
        "format": approvals["format"],
        "approval": approvals["approval"],
        "references_sha256": hashlib.sha256(reference_bytes).hexdigest(),
        "configuration_sha256": digest(original.configuration),
        "configuration": original.configuration.model_dump(mode="json"),
        "packing_template_sha256": original.packing_template_sha256,
        "prompt": original.prompt,
        "draft_schema": original.draft,
        "portable_cases": expected,
        "local_only_cases": [q.id for q in questions if q.internal],
        "case_inventories": {
            bundle.packing: {
                "bundle_sha256": digest(bundle),
                "authority_sha256": bundle.authority_sha256,
                "contexts_sha256": {c.id: digest(c) for c in bundle.cases},
            }
            for bundle in (original, requested)
        },
        "files": {
            key: hashlib.sha256((ROOT / key).read_bytes()).hexdigest() for key in PINNED_FILES
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--requested-only", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    value = manifest(load(args.baseline, Bundle), load(args.requested_only, Bundle))
    with args.output.open("x", encoding="ascii", newline="\n") as stream:
        json.dump(value, stream, sort_keys=True, separators=(",", ":"))
        stream.write("\n")


if __name__ == "__main__":
    main()
