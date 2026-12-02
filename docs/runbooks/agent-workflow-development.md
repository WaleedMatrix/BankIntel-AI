# Run local agent workflows

Install the workflow extra in the repository's Python 3.11 environment using the matching platform constraint file.

```bash
python -m pip install -c constraints-linux-py311.txt -e ".[workflow]"
python -m pip install -c constraints-windows-py311.txt -e ".[workflow]"
```

Use the Task 501 operator-owned profile and artifact root. Pass a factory based on `local_mcp` to `WorkflowService` with the server's scope reference and authorized reviewer IDs. Start with a typed `WorkflowRequest`. Supply the host's `TrustedPrincipal` separately from the request. The result is an inspectable run summary. [MCP profile setup](mcp-local-development.md)

For an analytical run, retrieve the draft and display its classification, results and review challenge in the trusted operator client. Use the challenge fields unchanged when constructing a `ReviewSubmission`. The operator selects `approve` or `reject` and submits it under the authorized human identity. The service checks the run and resumes the matching checkpoint. Retrieve the outcome and trace using the same scope. Keep the service process alive from creation through review.

The controlled demonstrations exercise the actual MCP protocol using synthetic fixtures and disposable PostgreSQL.

```bash
python -m pytest tests/unit/test_workflows.py -q --no-cov
python -m pytest tests/integration/test_agent_postgres.py --database --require-database -q -s --no-cov
python -m scripts.evaluate_agent_routing --root models/task306
```

Set `TEST_WORKFLOW_QWEN_ROOT` to an absolute path to the already provisioned Qwen bundle for the verified-answer demonstration, then rerun the integration test. Leave the variable unset to exercise the explicit model-unavailable outcome. Use `--database-service` on the disposable Linux service-backed harness. The routing evaluator uses the local model for four fixed objectives and prints only expected and selected priorities, outcomes and timings.

The service keeps draft evidence and checkpoints in process memory. Use its typed status, trace, draft, review and outcome methods for the frontend handoff. [Workflow architecture](../architecture/26-multi-agent-orchestration.md) · [Validation](../../reports/agent-orchestration-validation.md)
