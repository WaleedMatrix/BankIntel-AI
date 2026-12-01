"""Extract from selected authoritative blocks and verify by exact semantic replay."""

import re
from collections import Counter
from collections.abc import Iterable
from typing import Literal

from bankintel.documents.catalog import DocumentCatalog
from bankintel.documents.extraction import (
    BlockType,
    ExtractionMethod,
    ExtractionStatus,
    QualityFlag,
)
from bankintel.documents.extraction_history import ExtractionHistory
from bankintel.generation.contracts import Citation
from bankintel.retrieval.contracts import SourceReference, Span
from bankintel.retrieval.evidence import PreparedEvidence
from bankintel.retrieval.scope import ScopeResolver
from bankintel.retrieval.search_contracts import CandidateSelection, TrustedRetrievalScope

from .evidence import DocumentSource
from .identity import Identity, ObligationVersion, digest
from .regulatory_contracts import (
    STRATEGY,
    FieldSupport,
    ObligationExtraction,
    Provision,
    Reference,
    RegulatoryAuthority,
)
from .regulatory_contracts import ExtractionDisposition as Status
from .regulatory_grammar import MODAL, PROVISION_ID, QUALIFIER, REFERENCE, recognize
from .requirements import RegulatoryObligation, RequirementTerms

_NUMBERED = re.compile(rf"^(?:Regulation |Section )?(?P<id>{PROVISION_ID})\.?[ \t]+", re.I)
_CONTINUATION = re.compile(r"^(?:and|or|except|unless|subject to|provided that|however)\b", re.I)
_RUNNING = {QualityFlag.RUNNING_HEADER, QualityFlag.RUNNING_FOOTER}


def segment(prepared: PreparedEvidence) -> tuple[Provision, ...]:
    blocks = prepared.result.blocks
    page_flags = {page.page_number: page.quality_flags for page in prepared.result.pages}
    identifiers = Counter(
        match["id"].casefold()
        for block in blocks
        if (match := _NUMBERED.match((block.text or "").lstrip())) is not None
    )
    unattached_qualification = any(
        block.text
        and block.block_type is not BlockType.HEADING
        and QUALIFIER.match(_NUMBERED.sub("", block.text.lstrip(), count=1))
        for block in blocks
    )
    provisions = []
    for index, block in enumerate(blocks):
        text = block.text
        if (
            not text
            or block.block_type is BlockType.HEADING
            or _RUNNING.intersection(block.quality_flags)
        ):
            continue
        left, right = len(text) - len(text.lstrip()), len(text.rstrip())
        source = text[left:right]
        if not source:
            continue
        printed = _NUMBERED.match(source)
        identifier = printed["id"] if printed else None
        neighbors = blocks[max(0, index - 1) : index] + blocks[index + 1 : index + 2]
        uncertain = any(
            item.text
            and item.block_type is not BlockType.HEADING
            and (QUALIFIER.search(item.text) or _CONTINUATION.match(item.text.lstrip()))
            and not _NUMBERED.match(item.text.lstrip())
            for item in neighbors
        )
        parent = None
        if identifier:
            base = (
                identifier.rsplit("(", 1)[0] if "(" in identifier else identifier.rpartition(".")[0]
            )
            parent = base if identifiers[base.casefold()] == 1 else None
        provisions.append(
            Provision(
                identifier=identifier,
                parent_identifier=parent,
                hierarchy=block.section_path,
                reference=SourceReference(
                    block_index=index,
                    page=block.source_page,
                    section_path=block.section_path,
                    block_type=block.block_type,
                    method=block.method,
                    block_flags=block.quality_flags,
                    page_flags=page_flags.get(block.source_page.page_number, ()),
                    confidence=block.confidence,
                ),
                span=Span(start=left, end=right),
                text=source,
                context_uncertain=uncertain or unattached_qualification,
            )
        )
    return tuple(provisions)


def _authorized(prepared: PreparedEvidence, authority: RegulatoryAuthority) -> bool:
    scope = prepared.scope
    return (
        scope.version == authority.document
        and scope.artifact_sha256 == authority.artifact_sha256
        and prepared.result.version == scope.version
        and prepared.result.status is not ExtractionStatus.FAILED
        and (not scope.review_required or scope.review_confirmed)
        and (
            (scope.provenance.kind == "synthetic" and authority.issuer.startswith("Fictional "))
            or (
                scope.provenance.kind == "public"
                and not authority.issuer.startswith("Fictional ")
                and authority.regulation.logical.namespace == "bankintel-regulatory-v1"
            )
        )
        and all(
            item.source == authority.document or item.target == authority.document
            for item in authority.relationships
        )
    )


def _citation(
    prepared: PreparedEvidence,
    provision: Provision,
    left: int,
    right: int,
) -> Citation:
    start, end = provision.span.start + left, provision.span.start + right
    scope = prepared.scope
    block = prepared.result.blocks[provision.reference.block_index]
    assert block.text is not None and block.text[start:end] == provision.text[left:right]
    return Citation(
        source_id="S1",
        parent_id=digest(
            (
                scope.version.version_id,
                str(scope.extraction_run_id),
                provision.reference.block_index,
            )
        ),
        version_id=scope.version.version_id,
        run_id=scope.extraction_run_id,
        scope=scope,
        reference=provision.reference,
        span=Span(start=start, end=end),
        quote=block.text[start:end],
    )


def _extract_provision(
    prepared: PreparedEvidence,
    authority: RegulatoryAuthority,
    provision: Provision,
    counts: Counter[str],
) -> Iterable[ObligationExtraction]:
    text = provision.text
    prefix = _NUMBERED.match(text)
    heading_end = prefix.end() if prefix else 0
    scope = prepared.scope

    def identifier(offset: int) -> str:
        return digest(
            (
                STRATEGY,
                authority.model_dump(mode="json"),
                str(scope.extraction_run_id),
                scope.extraction_configuration_sha256,
                scope.as_of.isoformat() if scope.as_of else None,
                scope.review_confirmed,
                provision.reference.block_index,
                provision.span.start + offset,
            )
        )

    def withheld(
        code: str,
        disposition: Status = Status.REVIEW,
        support: tuple[FieldSupport, ...] = (),
        references: tuple[Reference, ...] = (),
    ) -> ObligationExtraction:
        return ObligationExtraction(
            identity=identifier(0),
            authority=authority,
            scope=scope,
            provision=provision,
            disposition=disposition,
            diagnostic=code,
            support=support,
            references=references,
        )

    refs = tuple(REFERENCE.finditer(text, heading_end))
    qualifier = QUALIFIER.search(text, heading_end)
    if refs or qualifier:
        exact = tuple(
            FieldSupport(
                field="cross-reference", citation=_citation(prepared, provision, *ref.span())
            )
            for ref in refs
        )
        references = tuple(
            Reference(
                label=ref[0],
                resolved_provision=(
                    ref[0].split()[-1]
                    if ref[0].lower().startswith(("section ", "subsection "))
                    and counts[ref[0].split()[-1].casefold()] == 1
                    else None
                ),
            )
            for ref in refs
        )
        if qualifier is not None:
            exact += (
                FieldSupport(
                    field="qualification",
                    citation=_citation(prepared, provision, qualifier.start(), len(text)),
                ),
            )
        yield withheld(
            "material-qualification" if qualifier else "cross-reference-review",
            support=exact,
            references=references,
        )
        return
    if not MODAL.search(text, heading_end):
        yield withheld("no-explicit-modality", Status.UNSUPPORTED)
        return
    if (
        scope.review_required
        or provision.context_uncertain
        or provision.reference.method is not ExtractionMethod.NATIVE
        or provision.reference.block_flags
        or provision.reference.page_flags
    ):
        yield withheld("evidence-context-review")
        return
    if (
        prefix is None
        or provision.identifier is None
        or counts[provision.identifier.casefold()] != 1
    ):
        yield withheld("unresolved-provision", Status.INCOMPLETE)
        return
    clause_matches = tuple(re.finditer(r"[^;]+", text[heading_end:]))
    if not clause_matches or len(clause_matches) > 2 or text.count(";") != len(clause_matches) - 1:
        yield withheld("ambiguous-clause")
        return
    parsed_clauses = []
    for item in clause_matches:
        phrase = item[0].strip().removesuffix(".").rstrip()
        offset = heading_end + item.start() + len(item[0]) - len(item[0].lstrip())
        parsed = recognize(phrase) if len(phrase) <= 320 else None
        if parsed is None:
            yield withheld("outside-literal-grammar")
            return
        parsed_clauses.append((phrase, offset, parsed))
    for phrase, offset, parsed in parsed_clauses:
        whole = _citation(prepared, provision, offset, offset + len(phrase))
        items = tuple(
            FieldSupport(
                field=key, citation=_citation(prepared, provision, offset + start, offset + end)
            )
            for key, (start, end) in parsed.spans.items()
        )
        items += (
            FieldSupport(
                field="provision-id",
                citation=_citation(prepared, provision, prefix.start("id"), prefix.end("id")),
            ),
        )
        synthetic = scope.provenance.kind == "synthetic"
        namespace: Literal["bankintel-synthetic-v1", "bankintel-regulatory-v1"] = (
            "bankintel-synthetic-v1" if synthetic else "bankintel-regulatory-v1"
        )
        result_id = identifier(offset)
        logical = digest((authority.document.version_id, provision.identifier, offset))
        obligation = RegulatoryObligation(
            synthetic=synthetic,
            issuer=authority.issuer,
            jurisdiction=authority.jurisdiction,
            regulation=authority.regulation,
            version=ObligationVersion(
                logical=Identity(namespace=namespace, kind="obligation", key=logical),
                edition=result_id,
            ),
            terms=RequirementTerms(
                subject=parsed.actor,
                action=parsed.action,
                modality=parsed.modality,
                applicability=parsed.applicability,
                effective_dates=scope.dates,
                deadline=parsed.deadline,
                threshold=parsed.threshold,
                review_frequency=parsed.temporal.duration
                if parsed.temporal is not None and parsed.temporal.kind == "frequency"
                else None,
                review="review_required",
                evidence=(
                    DocumentSource(
                        citation=whole,
                        subject=parsed.actor,
                        field="regulatory clause",
                        value=phrase,
                    ),
                ),
            ),
        )
        yield ObligationExtraction(
            identity=result_id,
            authority=authority,
            scope=scope,
            provision=provision,
            disposition=Status.SUPPORTED,
            diagnostic="literal-evidence",
            obligation=obligation,
            support=items,
            temporal=parsed.temporal,
        )


def extract(
    prepared: PreparedEvidence, authority: RegulatoryAuthority
) -> tuple[ObligationExtraction, ...]:
    """Internal boundary for a snapshot prepared from trusted catalog/history records."""
    if not _authorized(prepared, authority):
        raise ValueError("regulatory_authority_mismatch")
    provisions = segment(prepared)
    counts = Counter(
        item.identifier.casefold() for item in provisions if item.identifier is not None
    )
    return tuple(
        result
        for provision in provisions
        for result in _extract_provision(prepared, authority, provision, counts)
    )


def verify_candidate(
    prepared: PreparedEvidence,
    authority: RegulatoryAuthority,
    candidate: ObligationExtraction,
) -> bool:
    """Reconstruct interpretation and all material source spans from the selected run."""
    return candidate.disposition is Status.SUPPORTED and candidate in extract(prepared, authority)


class RegulatoryExtractionService:
    def __init__(self, catalog: DocumentCatalog, history: ExtractionHistory) -> None:
        self._catalog = catalog
        self._resolver = ScopeResolver(catalog, history)

    async def extract(
        self,
        authority: RegulatoryAuthority,
        scope: TrustedRetrievalScope,
        target: CandidateSelection,
    ) -> tuple[ObligationExtraction, ...]:
        if target not in scope.targets or authority.document.version_id != target.version_id:
            raise ValueError("regulatory_scope_mismatch")
        resolved = await self._resolver.resolve_one(scope, target)
        if resolved is None or not _authorized(resolved.prepared, authority):
            raise ValueError("regulatory_authority_mismatch")
        if resolved.prepared.scope.provenance.kind == "public":
            publisher = await self._catalog.get_source(authority.document.document.source_id)
            if publisher is None or publisher.institution != authority.issuer:
                raise ValueError("regulatory_issuer_mismatch")
        await self._catalog.read_verified_artifact(resolved.version)
        return extract(resolved.prepared, authority)
