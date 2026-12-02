"""Evaluate first-specialist selection with the existing verified local model."""

import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter

from bankintel.banking.financial_risk import FinancialAnalysisRequest
from bankintel.generation.runtime import open_local
from bankintel.mcp_tools.contracts import ComparisonInput, QuestionInput
from bankintel.orchestration.contracts import Specialist, WorkflowRequest
from bankintel.orchestration.routing import LocalRouteModel, plan
from scripts.provision_generation import registry

CASES: tuple[tuple[str, Specialist], ...] = (
    ("Start with compliance, then include the other analyses.", "compliance"),
    ("Open the review with the ratios and financial indicators.", "financial"),
    ("Give the policy requirements and potential gaps first priority.", "compliance"),
    ("Start with research and include both other analyses.", "research"),
)


async def evaluate(root: Path) -> None:
    pins = registry()
    with open_local(pins.model("qwen"), pins.runtime(), root) as model:
        selector = LocalRouteModel(model)
        for objective, expected in CASES:
            request = WorkflowRequest(
                objective=objective,
                research=QuestionInput(question="What is the fictional reserve floor?"),
                financial=FinancialAnalysisRequest(selection_id="0" * 64),
                compliance=ComparisonInput.model_validate_strings(
                    {
                        "obligation_id": "0" * 64,
                        "policy_id": "0" * 64,
                        "as_of": "2026-06-01",
                    }
                ),
            )
            start = perf_counter()
            result = await plan(request, selector)
            print(
                json.dumps(
                    {
                        "expected": expected,
                        "baseline": result.baseline[0],
                        "selected": result.specialists[0],
                        "method": result.method,
                        "issue": result.issue,
                        "seconds": round(perf_counter() - start, 3),
                    }
                ),
                flush=True,
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args()
    asyncio.run(evaluate(args.root.resolve()))


if __name__ == "__main__":
    main()
