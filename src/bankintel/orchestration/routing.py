"""Bounded model priority selection over a deterministic execution plan."""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable

from bankintel.generation.contracts import ChatMessage
from bankintel.generation.runtime import LlamaLocal

from .contracts import RouteChoice, RoutePlan, Specialist, WorkflowRequest

RouteSelector = Callable[[str], Awaitable[str]]


def _ordered(agents: tuple[Specialist, ...], first: Specialist) -> tuple[Specialist, ...]:
    return (first, *(agent for agent in agents if agent != first))


async def plan(request: WorkflowRequest, selector: RouteSelector | None = None) -> RoutePlan:
    candidates: tuple[tuple[Specialist, bool], ...] = (
        ("research", request.research is not None),
        ("financial", request.financial is not None),
        ("compliance", request.compliance is not None),
    )
    agents = tuple(agent for agent, selected in candidates if selected)
    baseline = agents
    prefix = re.match(
        r"start with (research|finance|financial|compliance)\b", request.objective, re.I
    )
    if prefix:
        priority = prefix[1].lower().replace("finance", "financial")
        baseline = next((_ordered(agents, agent) for agent in agents if agent == priority), agents)
    if selector is None or len(agents) < 2:
        return RoutePlan(specialists=baseline, baseline=baseline, method="deterministic")
    try:
        async with asyncio.timeout(20):
            raw = await selector(request.objective)
        if len(raw.encode("utf-8")) > 256:
            raise ValueError("routing_output_limit")
        selected = RouteChoice.model_validate_json(raw)
        if selected.priority not in agents:
            raise ValueError("unsupported_priority")
    except ValueError:
        return RoutePlan(
            specialists=baseline, baseline=baseline, method="fallback", issue="invalid_model_route"
        )
    except Exception:
        return RoutePlan(
            specialists=baseline,
            baseline=baseline,
            method="fallback",
            issue="model_route_unavailable",
        )
    return RoutePlan(
        specialists=_ordered(agents, selected.priority), baseline=baseline, method="model"
    )


class LocalRouteModel:
    def __init__(self, model: LlamaLocal) -> None:
        self._model = model

    def _predict(self, objective: str) -> str:
        prepared = self._model.prepare(
            (
                ChatMessage(
                    role="system",
                    content=(
                        "Choose the first analyst specialist requested in the objective. "
                        "Research means evidence, sources, or documents. Financial means ratios, "
                        "statements, or risk indicators. Compliance means policies, requirements, "
                        "or regulatory gaps. Default to research without a priority. "
                        "Output one JSON object with priority: research, financial, or compliance."
                    ),
                ),
                ChatMessage(role="user", content=json.dumps({"objective": objective})),
            ),
            4.0,
        )
        result = self._model.complete_route(prepared)
        if result.truncated:
            raise ValueError("truncated_model_route")
        return result.raw

    async def __call__(self, objective: str) -> str:
        return await asyncio.to_thread(self._predict, objective)
