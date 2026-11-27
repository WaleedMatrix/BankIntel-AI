"""Explicit operator command for the reviewed embedding artifact registry."""

import argparse
from pathlib import Path

from bankintel.embeddings.artifacts import ModelRegistry, provision
from bankintel.embeddings.contracts import EmbeddingError

REGISTRY = Path(__file__).resolve().parents[1] / "configs" / "embedding-models.json"


def models() -> ModelRegistry:
    return ModelRegistry.model_validate_json(REGISTRY.read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--root", type=Path, default=Path("models/task302"))
    args = parser.parse_args()
    try:
        model = models().resolve(args.model)
        provision(args.root, model)
    except EmbeddingError as exc:
        parser.exit(1, f"Model provisioning failed ({exc.issue.value})\n")
    except OSError:
        parser.exit(1, "Model provisioning could not read or fetch required artifacts\n")
    print(f"Verified {model.key} {model.revision} {model.artifact_manifest_sha256}")


if __name__ == "__main__":
    main()
