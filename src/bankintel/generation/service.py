"""Internal retrieval, bounded generation and authoritative answer workflow."""

import asyncio
from dataclasses import dataclass
from time import monotonic, perf_counter

from pydantic import ValidationError

from bankintel.retrieval.rerank import RerankingService, verification_rows
from bankintel.retrieval.rerank_contracts import Candidate, RerankConfiguration, RerankError
from bankintel.retrieval.search_contracts import (
    LexicalConfiguration,
    RetrievalError,
    RetrievalIssue,
    TrustedRetrievalScope,
)
from bankintel.retrieval.service import RetrievalService, validate_scope

from .context import assemble
from .contracts import (
    Abstention,
    AnswerDiagnostics,
    AnswerStatus,
    Completion,
    GenerationError,
    GenerationIssue,
    GroundedAnswer,
    LocalGenerator,
    ModelDraft,
    RagRequest,
    VerifiedClaim,
)
from .query_plan import QueryPlan, plan_question
from .verification import parse, verify


@dataclass(frozen=True)
class AnswerEvaluation:
    """Private instrumentation for the synthetic evaluator. Never returned by answer()."""

    answer: GroundedAnswer
    draft: ModelDraft | None = None
    selected: tuple[tuple[str, str, str, str], ...] = ()
    generated: bool = False


class GroundedGeneration:
    def __init__(
        self,
        retrieval: RetrievalService,
        generator: LocalGenerator,
        reranking: RerankingService | None = None,
    ) -> None:
        self._retrieval = retrieval
        self._generator = generator
        self._candidates = RerankingService(retrieval, None)
        self._reranking = reranking
        self._slot = asyncio.Lock()

    async def answer(
        self, request: RagRequest, scope: TrustedRetrievalScope | None
    ) -> GroundedAnswer:
        return (await self._evaluate(request, scope)).answer

    async def _evaluate(
        self,
        request: RagRequest,
        scope: TrustedRetrievalScope | None,
    ) -> AnswerEvaluation:
        scope = validate_scope(scope)
        try:
            request = RagRequest.model_validate(request.model_dump())
        except ValidationError:
            raise GenerationError(GenerationIssue.INVALID_CONFIGURATION) from None
        started = perf_counter()
        diagnostics = AnswerDiagnostics(model=self._generator.model)
        plan = plan_question(request.question.text)
        diagnostics = diagnostics.model_copy(
            update={"planning_ms": (perf_counter() - started) * 1000}
        )
        if not plan.fields or (plan.as_of is not None and plan.as_of != scope.as_of):
            return AnswerEvaluation(
                _result(request, diagnostics, started, Abstention.UNSUPPORTED_QUESTION)
            )
        config = RerankConfiguration(
            strategy=request.strategy, depth=request.max_candidates, limit=request.max_candidates
        )
        try:
            if request.rerank:
                if self._reranking is None:
                    raise GenerationError(GenerationIssue.INVALID_CONFIGURATION)
                ranked = await self._reranking.search(request.question, scope, config)
                candidates = tuple(hit.original for hit in ranked.results)
                diagnostics = diagnostics.model_copy(update={"retrieval": ranked.first_stage})
            else:
                original = await self._candidates.generate(request.question, scope, config)
                candidates = original.results
                diagnostics = diagnostics.model_copy(update={"retrieval": original.diagnostics})
        except RetrievalError as error:
            return AnswerEvaluation(_result(request, diagnostics, started, _retrieval_error(error)))
        except (RerankError, GenerationError):
            metadata = diagnostics.model_copy(
                update={"failure": GenerationIssue.INVALID_CONFIGURATION}
            )
            return AnswerEvaluation(
                _result(request, metadata, started, Abstention.GENERATION_FAILURE)
            )
        diagnostics = diagnostics.model_copy(
            update={"retrieval_ms": (perf_counter() - started) * 1000}
        )
        return await self._answer_candidates(request, scope, candidates, diagnostics, started, plan)

    async def _answer_candidates(
        self,
        request: RagRequest,
        scope: TrustedRetrievalScope,
        candidates: tuple[Candidate, ...],
        diagnostics: AnswerDiagnostics,
        started: float,
        plan: QueryPlan | None = None,
    ) -> AnswerEvaluation:
        if not candidates:
            return AnswerEvaluation(
                _result(request, diagnostics, started, Abstention.NONE_ELIGIBLE)
            )
        if self._slot.locked():
            metadata = diagnostics.model_copy(update={"failure": GenerationIssue.BUSY})
            return AnswerEvaluation(
                _result(request, metadata, started, Abstention.GENERATION_FAILURE)
            )
        async with self._slot:
            return await self._run(
                request,
                scope,
                candidates,
                diagnostics,
                started,
                plan or plan_question(request.question.text),
            )

    async def _run(
        self,
        request: RagRequest,
        scope: TrustedRetrievalScope,
        candidates: tuple[Candidate, ...],
        diagnostics: AnswerDiagnostics,
        started: float,
        plan: QueryPlan,
    ) -> AnswerEvaluation:
        slots = plan.fields
        if not slots or (plan.as_of is not None and plan.as_of != scope.as_of):
            return AnswerEvaluation(
                _result(request, diagnostics, started, Abstention.UNSUPPORTED_QUESTION)
            )
        deadline = monotonic() + request.generation.timeout_seconds
        selected: tuple[tuple[str, str, str, str], ...] = ()
        generated = False
        draft = None
        try:
            await self._retrieval.verify_evidence(
                scope, verification_rows(candidates, LexicalConfiguration())
            )
            if plan.document_key is not None:
                candidates = tuple(
                    item
                    for item in candidates
                    if item.evidence.scope.version.document.document_key == plan.document_key
                )
            stage = perf_counter()
            assembled = await asyncio.to_thread(
                assemble,
                request,
                candidates,
                slots,
                self._generator,
                deadline,
                period=plan.reporting_period,
                table_required=plan.table_required,
            )
            selected = tuple(
                (key, fact.slot[0], fact.slot[1], fact.candidate.parent_chunk_id)
                for key, fact in assembled.sources.items()
            )
            diagnostics = diagnostics.model_copy(
                update={
                    "context_ms": (perf_counter() - stage) * 1000,
                    "omitted": assembled.omitted,
                    "sources": len(assembled.sources),
                }
            )
            if assembled.reason is not None:
                return AnswerEvaluation(
                    _result(request, diagnostics, started, assembled.reason), selected=selected
                )
            prompt = assembled.prompt
            assert prompt is not None
            # The final model handoff checks every packed source after context preparation.
            packed = {
                fact.candidate.parent_chunk_id: fact.candidate
                for fact in assembled.sources.values()
            }
            await self._retrieval.verify_evidence(
                scope, verification_rows(tuple(packed.values()), LexicalConfiguration())
            )
            remaining = deadline - monotonic()
            if remaining < 0.05:
                raise GenerationError(GenerationIssue.TIMEOUT)
            config = request.generation.model_copy(update={"timeout_seconds": remaining})
            generated = True
            completion = await asyncio.to_thread(self._generator.complete, prompt, config)
            diagnostics = _completed(diagnostics, completion, prompt.template_sha256)
            if completion.truncated or completion.output_tokens > config.output_tokens:
                raise GenerationError(GenerationIssue.OUTPUT_LIMIT)
            if completion.input_tokens != len(prompt.tokens):
                raise GenerationError(GenerationIssue.RUNTIME_FAILURE)
            check = perf_counter()
            draft = parse(completion.raw)
            claims, reason = verify(draft, slots, assembled.sources)
            if claims:
                used = {claim.citation.parent_id for claim in claims}
                await self._retrieval.verify_evidence(
                    scope,
                    verification_rows(
                        tuple(packed[key] for key in sorted(used)), LexicalConfiguration()
                    ),
                )
            diagnostics = diagnostics.model_copy(
                update={"verification_ms": (perf_counter() - check) * 1000}
            )
            return AnswerEvaluation(
                _result(request, diagnostics, started, reason, claims), draft, selected, generated
            )
        except RetrievalError as error:
            return AnswerEvaluation(
                _result(request, diagnostics, started, _retrieval_error(error)),
                draft,
                selected,
                generated,
            )
        except GenerationError as error:
            info = diagnostics.model_copy(update={"failure": error.issue})
            return AnswerEvaluation(
                _result(request, info, started, Abstention.GENERATION_FAILURE),
                draft,
                selected,
                generated,
            )


def _completed(
    diagnostics: AnswerDiagnostics, completion: Completion, template: str
) -> AnswerDiagnostics:
    return diagnostics.model_copy(
        update={
            "template_sha256": template,
            "input_tokens": completion.input_tokens,
            "output_tokens": completion.output_tokens,
            "inference_ms": completion.inference_ms,
            "prompt_ms": completion.prompt_ms,
        }
    )


def _retrieval_error(error: RetrievalError) -> Abstention:
    if error.issue is RetrievalIssue.GENERATION_MISSING:
        return Abstention.MISSING_VERSION
    return Abstention.EVIDENCE_CHANGED


def _result(
    request: RagRequest,
    diagnostics: AnswerDiagnostics,
    started: float,
    reason: Abstention | None,
    claims: tuple[VerifiedClaim, ...] = (),
) -> GroundedAnswer:
    status: AnswerStatus
    if reason is None:
        status = "answered"
    elif reason is Abstention.CONFLICT:
        status = "conflicting_evidence"
    elif reason is Abstention.GENERATION_FAILURE:
        status = "generation_failed"
    elif reason in {
        Abstention.BAD_CITATION,
        Abstention.BAD_QUOTE,
        Abstention.UNSUPPORTED_CLAIM,
        Abstention.EVIDENCE_CHANGED,
        Abstention.AMBIGUOUS_TABLE,
        Abstention.UNKNOWN_EFFECTIVE_DATE,
    }:
        status = "review_required"
    else:
        status = "insufficient_evidence"
    return GroundedAnswer(
        correlation_id=request.correlation_id,
        status=status,
        claims=claims,
        reason=reason,
        diagnostics=diagnostics.model_copy(update={"total_ms": (perf_counter() - started) * 1000}),
    )
