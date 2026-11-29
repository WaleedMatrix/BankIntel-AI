# Internal RAG generation and citations

`GroundedGeneration.answer(request, scope)` uses the existing catalog and selected-generation interfaces. The trusted caller authorizes the scope and supplies the request separately from question text. E5 is the default. A caller may explicitly select lexical, RRF or a configured optional reranker.

```mermaid
flowchart LR
    Q["Question and separately authorized scope"] --> R["Existing evidence retriever"]
    R --> S["Verify selected evidence and assemble bounded prompt"]
    S --> C["Pinned local CPU model and output grammar"]
    C --> V["Application citation and literal record verification"]
    V --> A["Verified claims or typed abstention"]
```

## Runtime and prompt

The operator provisions pinned GGUF and llama.cpp CPU archives in private ignored storage. The application streams each file through SHA-256 verification before the native child can load it. Runtime launch uses an explicit local file and a private authenticated loopback port. The process gets a bounded context of 4,096 tokens, at most four CPU threads and one inference slot. Requests reserve up to 256 output tokens and carry a deadline. Expired native completions terminate the child. The FastAPI application import remains lightweight.

The selected GGUF's embedded chat template formats the fixed system and user messages. The actual tokenizer counts the complete prompt. Evidence appears in JSON with distinct original and derived fields, and angle brackets in untrusted data are escaped so chat role markers remain data. Only whole observable text fragments or table rows are packed. Physical page, version, run, exact offsets, source quality, applicable dates and table coordinates remain server-owned. Repeated original evidence can be referenced by source ID. Budget and mapping omissions have explicit diagnostics. Constrained decoding permits a closed status and claim array, followed by strict parsing and application checks without repair.

## Citation and claim support

A request-local source ID maps to a precise source span or one cell in an unambiguous titled column. The original financial strings are preserved. The verifier accepts exact values for the requested subject and field with all required claims sourced. Optional quotations must equal the original verified quotation. The answer uses the application's physical page and run metadata. Effective-date answers additionally require the literal value to agree with trusted manifest dates. Unknown dates remain distinct. Competing retrieved values cause conflict irrespective of rank. Authority is rechecked before preparation, again before inference and for cited results before release.

Supported slots cover literal recorded floors, balances, deadlines, periods, effective dates, owners and filing steps in recognized records. This recognition supplies an explicit semantic relation for that restricted subset. General paraphrases, inference, legal precedence and arbitrary semantic entailment remain outside the accepted answer boundary. Conflicts that never enter the retrieved candidate pool are a retrieval limitation. Real banking policies require independent review and a wider validation corpus.

## Task 307 handoff

Use the structured answer, independently authored development references, and stage counters to build a fresh frozen evaluation. Keep raw model outputs and verified results separate, exercise recall failures and stale authorization, and expand human-reviewed statement support before adding new accepted claim forms. [Architecture decision](../adr/0016-grounded-generation-and-verification.md) · [Evaluation](../../reports/grounded-generation-evaluation.md)

## Final evaluation boundary

Task 307 runs the production retrieval and generation services on frozen synthetic requests. The request's question text drives bounded slot parsing. The trusted scope carries classification, effective date and selected versions/runs. Authoritative checks apply to retrieved, packed and release evidence. The inference environment receives read-only PDF and request files, with separate annotations scored afterward. The [configuration ADR](../adr/0017-phase-03-rag-configuration.md) records the limits and selected settings.
