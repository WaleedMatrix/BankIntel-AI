# Run BankIntel MCP locally

Use Python 3.11 and the platform constraint file. From the repository root, use the matching Linux or Windows install command.

```bash
python -m pip install -c constraints-linux-py311.txt -e ".[mcp]"
python -m pip install -c constraints-windows-py311.txt -e ".[mcp]"
```

Create an operator-owned profile outside Git. A discovery-only profile can contain the following.

```json
{
  "schema_version": 1,
  "retrieval": {
    "permitted_access": ["public"],
    "targets": []
  }
}
```

For a populated profile, serialize `OperatorProfile` with the exact granted synthetic versions, extraction runs and published default lexical generations. Add governed fixture obligations, policies and financial selections for the operations the client needs. An explicit Internal grant is required for Internal fixture records. The selection ID for a financial record is its `FinancialSelection.key`. For compliance, use `obligation_key` and the policy requirement's `version.version_id`. Use the existing database environment variables with the selected PostgreSQL database. The artifact root must be the corresponding existing local store.

```bash
python -m bankintel.mcp_tools --profile /private/task501/profile.json --artifact-root /private/task501/artifacts
```

An MCP host that accepts a subprocess entry can use this example with local absolute paths for its platform. Keep credentials in the host's environment configuration.

```json
{
  "mcpServers": {
    "bankintel": {
      "command": "/workspace/BankIntel-AI/.venv/bin/python",
      "args": [
        "-m", "bankintel.mcp_tools",
        "--profile", "/private/task501/profile.json",
        "--artifact-root", "/private/task501/artifacts"
      ]
    }
  }
}
```

On Windows use the environment's `.venv\\Scripts\\python.exe` path with JSON escaping. To enable grounded questions, launch from the trusted repository checkout and add `--generation-root` with the existing verified Qwen artifact directory. The server loads the pinned registry from the checkout and verifies the locally provisioned artifacts. [Local generation runbook](local-development.md)

## Example client calls

After initialization, call `tools/list` to discover schemas. The examples use selectors supplied by the operator for the current profile.

```text
search_evidence {"query":"Cedar reserve floor","limit":3}
get_document_page {"version_id":"<version-sha256>","run_id":"<run-uuid>","page_number":1}
answer_banking_question {"question":"What is the Cedar reserve floor?"}
compare_policy_requirements {"obligation_id":"<obligation-id>","policy_id":"<requirement-version-id>","as_of":"2026-06-01","category":"small_business"}
calculate_financial_ratios {"selection_id":"<selection-id>"}
assess_financial_risk {"selection_id":"<selection-id>","include_deterioration":true}
create_analytical_report {"analysis":{"kind":"financial","selection_id":"<selection-id>","include_deterioration":true}}
```

The review flag appears on draft reports and in each completion trace. Stderr is the local diagnostics stream. The protocol uses stdout. Closing the client session closes the stdio process and its owned resources.

Run the fixture workflow with disposable PostgreSQL through the existing test harness. It creates and selects a synthetic source, then drives search, page access, calculations, risk and report creation over the official SDK client.

```bash
python -m pytest tests/unit/test_mcp_tools.py -q --no-cov
python -m pytest tests/integration/test_mcp_postgres.py --database --require-database -q --no-cov
```

Use `--database-service` when the disposable Compose PostgreSQL service is already running. [MCP architecture](../architecture/25-mcp-server.md) · [Validation evidence](../../reports/mcp-integration-validation.md)
