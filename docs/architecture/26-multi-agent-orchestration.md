# Multi-agent orchestration

Task 502 uses LangGraph 1.2.25 and the official MCP Python SDK 2.3.0. A supervisor dispatches three sequential specialists inside a bounded graph. The specialist nodes use the Task 501 stdio client session and preserve domain contracts end to end. [LangGraph release](https://pypi.org/project/langgraph/1.2.25/) · [MCP tools](25-mcp-server.md)

| Agent | Responsibilities | Tools |
| --- | --- | --- |
| Supervisor | Validate the requested workflow, choose execution order and enforce budgets | Planner and graph dispatch |
| Research | Search, open a physical page from a ranked result and request an independently verified answer | `search_evidence`, `get_document_page`, `answer_banking_question` |
| Financial | Calculate, assess and collect a draft | `calculate_financial_ratios`, `assess_financial_risk`, `create_analytical_report` |
| Compliance | Compare, assess and collect a draft | `compare_policy_requirements`, `assess_compliance_gaps`, `create_analytical_report` |

The request carries a bounded objective and explicit typed selectors. The selected specialists come from those selectors. Deterministic routing honors an explicit first-specialist phrase and otherwise uses research, financial, then compliance order. Optional local Qwen inference selects a first specialist through a fixed JSON grammar. Its choice can reorder selected specialists. The schema permits a single priority field. Invalid, ineligible or unavailable output falls back to the deterministic plan. Tool names, arguments, MCP launch settings, scopes and review remain controlled by the service.

The graph allows at most nine tool calls, four routing steps and a configured deadline capped at 180 seconds. A typed checkpoint contains the request, a server-side scope reference, planned and executed steps, validated results, evidence, errors, limitations and draft. The authenticated principal, launcher, MCP session and routing provider live outside the checkpoint. The draft preserves the highest applicable evidence classification. Task 501 applies exact evidence and calculation verification. Its result contracts are validated again at the workflow boundary.

## Review and integration contracts

A report-bearing run saves a draft and pauses with LangGraph `interrupt`. The review challenge identifies the run, checkpoint, interrupt, draft version and digest. The service checks those values and a server-authorized human reviewer before invoking `Command(resume=...)`. Approval and rejection record separate run outcomes and a review receipt. The draft remains immutable. The review node makes no tool calls. Checkpoints remain available for the lifetime of the service process. Process restart requires a new run. [Interrupt and resume API](https://docs.langchain.com/oss/python/langgraph/interrupts)

| Service interface | Result |
| --- | --- |
| `start(request, principal)` | Serializable summary ending in completion, failure or review |
| `get_status(run_id, principal)` | Current status, budget usage and review challenge |
| `get_trace(run_id, principal)` | Metadata-only trace events with MCP execution identifiers |
| `get_draft(run_id, principal)` | Protected exact draft revision and evidence |
| `submit_review(submission, principal)` | Authorized decision and resume of the exact pending interrupt |
| `get_outcome(run_id, principal)` | Final summary and validated domain results |

A future FastAPI adapter supplies the principal and scope reference from its authorization layer. The local service binds each run to its owner and scoped reviewer inventory and keeps at most 16 runs per process. Tool calls are serialized and stop on failure. An unavailable model leaves authorized evidence visible with an explicit limitation. A grounded abstention stays visible as an abstention. Traces contain timing, call identity and safe disposition. LangSmith tracing is disabled.
