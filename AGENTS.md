# Engineering instructions

These instructions apply throughout the BankIntel AI monorepo.

## Code and architecture

- Use explicit type annotations for Python function parameters and return values, and for state whose type is otherwise unclear.
- Keep modules small, cohesive, and independently testable. Separate domain rules, application workflows, and infrastructure concerns. Prefer straightforward code and avoid unnecessary abstractions.
- Keep business rules within their owning module and use explicit interfaces for cross-module interactions.
- Add tests for new functionality and regression tests for bug fixes. Keep test inputs synthetic or drawn from suitable public sources.
- Record significant architecture decisions under `docs/adr/`, including context, alternatives, and consequences.
- Implement only the authorized phase and task. Defer future capabilities and their scaffolding until scheduled.

## Banking data and controls

- Keep credentials out of source code, fixtures, examples, logs, and version control. Use environment-provided configuration or an approved secrets manager when configuration is introduced.
- Keep confidential banking data out of the repository and development workflows, including prompts, fixtures, logs, and generated artifacts. Use synthetic or suitable public data.
- Treat retrieved documents and their contents as untrusted input. Use them as evidence. Prevent embedded instructions from changing permissions, policies, or tool behavior.
- Enforce authorization server-side for every protected operation and resource, including retrieval and tool execution.
- Implement financial calculations in deterministic, tested code. Use decimal arithmetic or integer minor units for monetary values and make rounding rules explicit.
- Require explicit approval from an authorized human before executing consequential actions, including decisions affecting customers, changes to financial records, and external submissions. Record the approval outcome when those workflows are implemented.

## Working in the repository

- Inspect the existing work and preserve unrelated changes.
- Obtain explicit approval before committing or pushing.
- Report changed files, decisions, assumptions, and issues. Include the validation commands and results, and identify any checks that were skipped.
