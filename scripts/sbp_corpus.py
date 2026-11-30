"""Validate tracked metadata, or operate on one explicitly approved private capture."""

import argparse
import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from bankintel.banking.public_acquisition import Receipt, acquire, import_local, replay
from bankintel.banking.public_inventory import AcquisitionApproval, Format, Inventory
from bankintel.banking.public_observations import Mapping, read_observations
from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.ingestion_contracts import JobStatus
from bankintel.documents.manifest import (
    AccessClassification,
    DateFact,
    DateState,
    EffectiveDates,
    IngestionManifest,
    Lifecycle,
    MediaType,
    PublicProvenance,
    RightsReview,
    RightsStatus,
)
from scripts.evaluate_public_documents import Case, Corpus


def _private_write(path: Path, data: bytes) -> None:
    try:
        with path.open("xb") as file:
            file.write(data)
    except FileExistsError:
        if path.stat().st_size != len(data) or path.read_bytes() != data:
            raise ValueError("private_output_conflict") from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, default=Path("reports/sbp-source-inventory.json"))
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("validate")
    for mode in ("capture", "import-local", "replay", "structured", "pdf-case"):
        item = sub.add_parser(mode)
        item.add_argument("--approval", type=Path, required=True)
        item.add_argument("--root", type=Path, required=True)
        if mode == "import-local":
            item.add_argument("--input", type=Path, required=True)
            item.add_argument("--receipt", type=Path, required=True)
        elif mode == "structured":
            item.add_argument("--mapping", type=Path, required=True)
        elif mode == "pdf-case":
            item.add_argument("--physical-pages", type=int, required=True)
            item.add_argument("--lifecycle", choices=tuple(Lifecycle), required=True)
            item.add_argument("--expected-job", choices=("completed", "failed"), required=True)
    args = parser.parse_args()
    payload = args.inventory.read_bytes()
    inventory = Inventory.model_validate_json(payload)
    if args.action == "validate":
        print(
            json.dumps(
                {
                    "metadata_sha256": hashlib.sha256(payload).hexdigest(),
                    "candidates": len(inventory.candidates),
                    "categories": dict(
                        Counter(candidate.category for candidate in inventory.candidates)
                    ),
                    "sources": len(inventory.sources),
                    "relationships": len(inventory.relationships),
                    "candidates_with_artifact_url": sum(
                        c.artifact_url is not None for c in inventory.candidates
                    ),
                    "local_use_approved": sum(
                        c.local_use.status is RightsStatus.APPROVED for c in inventory.candidates
                    ),
                },
                sort_keys=True,
            )
        )
        return
    approval = AcquisitionApproval.model_validate_json(args.approval.read_bytes())
    candidates = {c.version: c for c in inventory.candidates}
    candidate = candidates.get(approval.version)
    if candidate is None:
        raise ValueError("candidate_not_registered")
    root = args.root.absolute()
    today = datetime.now(UTC).date()
    if args.action == "capture":
        receipt = acquire(candidate, approval, root)
    elif args.action == "import-local":
        evidence = Receipt.model_validate_json(args.receipt.read_bytes())
        receipt = import_local(candidate, approval, root, args.input, evidence)
    else:
        receipt = replay(candidate, approval, root, today)
    if args.action == "structured":
        mapping = Mapping.model_validate_json(args.mapping.read_bytes())
        observations = read_observations(candidate, approval, root, mapping, today)
        data = json.dumps(
            [item.model_dump(mode="json") for item in observations], ensure_ascii=True
        )
        name = f"observations-{receipt.version.version_id}.json"
        _private_write(root / name, data.encode("ascii"))
        print(json.dumps(dict(Counter(item.state for item in observations)), sort_keys=True))
    elif args.action == "pdf-case":
        if candidate.format is not Format.PDF:
            raise ValueError("pdf_selection_required")
        source = next(
            s for s in inventory.sources if s.source_id == approval.version.document.source_id
        )
        file = f"{approval.version.version_id}.pdf"
        manifest = IngestionManifest(
            schema_version=1,
            version=approval.version,
            title=candidate.title,
            institution=source.institution,
            access=AccessClassification.PUBLIC,
            rights=RightsReview(status=RightsStatus.UNREVIEWED),
            provenance=PublicProvenance(
                kind="public", source_url=str(receipt.final_url), retrieved_at=receipt.retrieved_at
            ),
            dates=EffectiveDates(
                published=candidate.published,
                effective_from=candidate.effective,
                effective_until=DateFact(
                    state=DateState.NOT_APPLICABLE
                    if candidate.effective.state is DateState.NOT_APPLICABLE
                    else DateState.UNKNOWN
                ),
            ),
            lifecycle=Lifecycle(args.lifecycle),
            relative_path=file,
            media_type=MediaType.PDF,
            content_sha256=receipt.content_sha256,
        )
        batch = Corpus(
            sources=(source,),
            cases=(
                Case(
                    manifest=manifest,
                    local_rights_ref=str(approval.permission_url),
                    expected_job=JobStatus.COMPLETED
                    if args.expected_job == "completed"
                    else JobStatus.FAILED,
                    physical_pages=args.physical_pages,
                ),
            ),
        )
        _private_write(root / file, LocalArtifactStore(root).read(receipt.content_sha256))
        _private_write(
            root / f"pdf-case-{approval.version.version_id}.json",
            batch.model_dump_json(indent=2).encode("utf-8"),
        )
        print(receipt.version.version_id)
    else:
        print(
            json.dumps(
                {
                    "sha256": receipt.content_sha256,
                    "bytes": receipt.size_bytes,
                    "storage_ref": receipt.storage_ref,
                },
                sort_keys=True,
            )
        )


if __name__ == "__main__":
    main()
