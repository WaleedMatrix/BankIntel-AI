"""Run the reviewed native profile on one approved local PDF in disposable PostgreSQL."""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from bankintel.banking.public_acquisition import replay
from bankintel.banking.public_inventory import AcquisitionApproval, Inventory
from bankintel.core.config import Settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory
from bankintel.documents.extraction_history import ExtractionAttempt
from bankintel.documents.pdf_ranges import ReviewedPdf
from scripts.evaluate_public_documents import Corpus, evaluate


async def run(
    approval_path: Path,
    inventory_path: Path,
    staging: Path,
    root: Path,
    *,
    retain_private_run: bool = False,
) -> dict[str, object]:
    approval = AcquisitionApproval.model_validate_json(approval_path.read_bytes())
    inventory = Inventory.model_validate_json(inventory_path.read_bytes())
    candidate = next(item for item in inventory.candidates if item.version == approval.version)
    receipt = replay(candidate, approval, staging, datetime.now(UTC).date())
    if approval.expected_sha256 != receipt.content_sha256:
        raise ValueError("The reviewed profile requires an exact approved digest")
    path = staging / f"pdf-case-{approval.version.version_id}.json"
    corpus = Corpus.model_validate_json(path.read_bytes())
    if len(corpus.cases) != 1:
        raise ValueError("Select exactly one approved original")
    case = corpus.cases[0]
    if (
        case.manifest.version != receipt.version
        or case.manifest.content_sha256 != receipt.content_sha256
        or case.local_rights_ref != str(approval.permission_url)
    ):
        raise ValueError("The reviewed case differs from the approved acquisition")
    reviewed = ReviewedPdf(content_sha256=receipt.content_sha256, page_count=case.physical_pages)

    def retain(attempt: ExtractionAttempt) -> None:
        with (root / "extraction-run.private.json").open("x", encoding="utf-8") as output:
            output.write(attempt.model_dump_json())

    engine = create_database_engine(Settings(environment="test", _env_file=None))
    try:
        report = await evaluate(
            corpus,
            staging,
            root,
            create_session_factory(engine),
            reviewed_pdfs={approval.version.version_id: reviewed},
            observe_attempt=retain if retain_private_run else None,
        )
    finally:
        await engine.dispose()
    report["source"] = {
        "version_id": receipt.version.version_id,
        "content_sha256": receipt.content_sha256,
        "size_bytes": receipt.size_bytes,
        "official_url": str(receipt.request_url),
        "retention_deadline": str(approval.retain_until),
        "local_embedding_approved": approval.local_embedding,
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approval", required=True, type=Path)
    parser.add_argument("--inventory", type=Path, default=Path("reports/sbp-source-inventory.json"))
    parser.add_argument("--staging", required=True, type=Path)
    parser.add_argument("--private-root", required=True, type=Path)
    parser.add_argument("--retain-private-run", action="store_true")
    args = parser.parse_args()
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        result = runner.run(
            run(
                args.approval,
                args.inventory,
                args.staging,
                args.private_root,
                retain_private_run=args.retain_private_run,
            )
        )
    print(json.dumps(result, sort_keys=True, indent=2, default=str))


if __name__ == "__main__":
    main()
