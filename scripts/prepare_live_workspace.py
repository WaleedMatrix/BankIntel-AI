"""Provision the designated synthetic workspace in an operator-selected disposable database."""

import argparse
import asyncio
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bankintel.banking.compliance import PolicySelection
from bankintel.banking.financial_risk import FinancialSelection
from bankintel.banking.ratio_contracts import StatementSelection
from bankintel.core.config import get_settings
from bankintel.database.engine import create_database_engine
from bankintel.database.session import create_session_factory
from bankintel.documents.artifact_store import LocalArtifactStore
from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.documents.manifest import AccessClassification as Access
from bankintel.documents.manifest import SourceEntry, SourceKind
from bankintel.documents.validation import AcceptedInput
from bankintel.mcp_tools.contracts import OperatorProfile
from bankintel.retrieval.contracts import ChunkingConfiguration
from bankintel.retrieval.lexical_index import LexicalIndex
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import (
    CandidateSelection,
    LexicalConfiguration,
    TrustedRetrievalScope,
)
from scripts.banking_compliance_corpus import compliance_corpus
from scripts.banking_financial_corpus import financial_corpus
from scripts.chunking_fixtures import fixture, synthetic_bytes, text_block


@dataclass(frozen=True)
class PreparedWorkspace:
    profile: OperatorProfile
    withheld: CandidateSelection


async def prepare(sessions: async_sessionmaker[AsyncSession], root: Path) -> PreparedWorkspace:
    root.mkdir(parents=True, exist_ok=True)
    catalog = DocumentCatalog(sessions, LocalArtifactStore(root.resolve()))
    history = ExtractionHistory(sessions)
    index = LexicalIndex(sessions, ScopeResolver(catalog, history))
    source_id = f"task602-{uuid4().hex}"
    await catalog.register_source(
        SourceEntry(
            source_id=source_id,
            institution="SYNTHETIC BankIntel Training Office",
            kind=SourceKind.SYNTHETIC,
        )
    )
    targets = []
    for name, content, access in (
        ("cedar-reserve-policy", "The Cedar reserve floor is 2.50%.", Access.PUBLIC),
        (
            "cedar-private-sentinel",
            "The Cedar reserve floor is 99%. Private sentinel.",
            Access.INTERNAL,
        ),
    ):
        blocks = (text_block(content, section=("Controls",)),)
        entry = fixture(name, blocks, source=source_id, access=access)
        manifest = entry.record.manifest
        await catalog.register_version(
            AcceptedInput(outcome="accepted", manifest=manifest), synthetic_bytes(blocks)
        )
        await history.save(entry.attempt)
        generation = await index.publish(
            entry.selection, ChunkingConfiguration(), LexicalConfiguration()
        )
        targets.append(
            CandidateSelection(
                version_id=entry.selection.version_id,
                run_id=entry.selection.run_id,
                lexical_generation_id=generation,
            )
        )
    allowed, withheld = targets
    parties, periods, statements, _ = financial_corpus()
    customer = parties[1]
    earlier, later = (
        StatementSelection(
            statement=next(
                item
                for item in statements
                if item.customer == customer.identity and item.period == period.identity
            ),
            period=period,
            accounting_basis="standalone_commercial_v1",
        )
        for period in periods
    )
    comparison = compliance_corpus()[0]
    assert comparison.policy is not None
    return PreparedWorkspace(
        profile=OperatorProfile(
            retrieval=TrustedRetrievalScope(
                permitted_access=frozenset({Access.PUBLIC, Access.INTERNAL}), targets=(allowed,)
            ),
            financial=(FinancialSelection(customer=customer, current=later, opening=earlier),),
            obligations=(comparison.regulation,),
            policies=(PolicySelection(requirement=comparison.policy),),
        ),
        withheld=withheld,
    )


async def run(root: Path, destination: Path) -> None:
    settings = get_settings()
    if settings.environment not in {"test", "development"} or not settings.db_name.startswith(
        "bankintel_live_"
    ):
        raise ValueError("Use a disposable database named bankintel_live_*")
    engine = create_database_engine(settings)
    try:
        selected = await prepare(create_session_factory(engine), root)
        with destination.open("x", encoding="utf-8") as stream:
            stream.write(selected.profile.model_dump_json(indent=2))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("profile", type=Path)
    args = parser.parse_args()
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(run(args.artifacts, args.profile))
