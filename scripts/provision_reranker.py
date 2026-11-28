"""Operator-only provisioning of reviewed cross-encoder artifacts."""

import argparse
from pathlib import Path

from bankintel.documents.identity import Contract
from bankintel.embeddings.artifacts import provision
from bankintel.embeddings.contracts import EmbeddingError
from bankintel.retrieval.rerank_contracts import CrossEncoderSpec, RerankError, RerankIssue

REGISTRY = Path(__file__).resolve().parents[1] / "configs" / "reranker-models.json"


class RerankerRegistry(Contract):
    models: tuple[CrossEncoderSpec, ...]

    def resolve(self, key: str) -> CrossEncoderSpec:
        matches = [model for model in self.models if model.key == key]
        if len(matches) != 1:
            raise RerankError(RerankIssue.INVALID_CONFIGURATION)
        return matches[0]


def models() -> RerankerRegistry:
    return RerankerRegistry.model_validate_json(REGISTRY.read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--root", type=Path, default=Path("models/task305"))
    args = parser.parse_args()
    try:
        model = models().resolve(args.model)
        provision(args.root, model)
    except (EmbeddingError, RerankError) as error:
        parser.exit(1, f"Reranker provisioning failed ({error.issue.value})\n")
    except OSError:
        parser.exit(1, "Reranker provisioning could not read or fetch required artifacts\n")
    print(f"Verified {model.key} {model.revision} {model.artifact_manifest_sha256}")


if __name__ == "__main__":
    main()
