"""Token cost, session budget and a JSONL event log without secrets."""

import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from agents import RunHooks

# Rubles per 1000 tokens, synchronous mode. There is no API for current prices: update by hand.
PRICING = {
    # Planning reserve, not a published tariff. Keep it separate in usage reports.
    "qwen4-35b-a3b": {"input": 1.0, "cached": 1.0, "output": 1.0},
    "qwen3.6-35b-a3b": {"input": 0.20, "cached": 0.05, "output": 0.30},
    # YandexGPT 5.1 Pro after the price cut; check the AI Studio price list before reporting costs.
    "yandexgpt": {"input": 0.40, "cached": 0.40, "output": 0.40},
    "yandexgpt-lite": {"input": 0.20, "cached": 0.20, "output": 0.20},
}
PRICING_DATE = "2026-12-17"
DEFAULT_LOG_PATH = Path("logs/ancestory.jsonl")
_SECRET_HEADERS = re.compile(r"\b(Api-Key|Bearer)\s+[^\s\"']+", re.IGNORECASE)


def model_name(model: str) -> str:
    return model.rstrip("/").removesuffix("/latest").removesuffix("/rc").split("/")[-1]


def estimate_cost(model: str, input_tokens: int, cached_tokens: int, output_tokens: int) -> float | None:
    rates = PRICING.get(model_name(model))
    if rates is None:
        return None
    if not 0 <= cached_tokens <= input_tokens or output_tokens < 0:
        raise ValueError("Неверные счётчики токенов")
    return (
        (input_tokens - cached_tokens) * rates["input"]
        + cached_tokens * rates["cached"]
        + output_tokens * rates["output"]
    ) / 1000


def redact(text: str) -> str:
    key = os.environ.get("YANDEX_API_KEY", "").strip()
    if key:
        text = text.replace(key, "***")
    return _SECRET_HEADERS.sub(lambda match: f"{match[1]} ***", text)


class EventLog:
    def __init__(self, path: Path = DEFAULT_LOG_PATH) -> None:
        self.path = path

    def write(self, event: str, **fields: Any) -> None:
        record = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "event": event, **fields}
        line = redact(json.dumps(record, ensure_ascii=False, default=str))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")


class BudgetExceeded(RuntimeError):
    """Known spending reached the budget, or a call had an unknown cost."""


def _cached(usage: Any) -> int:
    details = getattr(usage, "input_tokens_details", None)
    return getattr(details, "cached_tokens", 0) or 0


@dataclass
class SessionMonitor:
    budget_rub: float
    total_cost_rub: float = 0.0
    unknown_cost_calls: int = 0
    calls: list[dict] = field(default_factory=list)

    def record(self, agent: str, model: str, usage: Any) -> float | None:
        input_tokens = getattr(usage, "input_tokens", None)
        output_tokens = getattr(usage, "output_tokens", None)
        cost = None
        if input_tokens is not None and output_tokens is not None:
            cost = estimate_cost(model, input_tokens, _cached(usage), output_tokens)
        if cost is None:
            self.unknown_cost_calls += 1
        else:
            self.total_cost_rub += cost
        self.calls.append({"agent": agent, "model": model_name(model), "cost_rub": cost})
        return cost

    def check_budget(self) -> None:
        if self.unknown_cost_calls or self.total_cost_rub >= self.budget_rub:
            raise BudgetExceeded("Расход неизвестен или достигнут бюджет сессии")


class LoggingHooks(RunHooks):
    """Log agent, tool and model calls; stop new model calls past the budget."""

    def __init__(self, monitor: SessionMonitor, log: EventLog, model: str, request_id: str) -> None:
        self.monitor, self.log, self.model, self.request_id = monitor, log, model, request_id
        self.input_tokens = self.output_tokens = 0
        self.cost_rub: float | None = 0.0
        self.reserve = False
        self._tool_started: dict[str, float] = {}

    async def on_agent_start(self, context, agent) -> None:
        self.log.write("agent_start", request_id=self.request_id, agent=agent.name)

    async def on_agent_end(self, context, agent, output) -> None:
        self.log.write("agent_end", request_id=self.request_id, agent=agent.name)

    async def on_llm_start(self, context, agent, system_prompt, input_items) -> None:
        self.monitor.check_budget()

    def _model_of(self, agent: Any) -> str:
        return getattr(getattr(agent, "model", None), "model", None) or self.model

    async def on_llm_end(self, context, agent, response) -> None:
        usage = response.usage
        model = self._model_of(agent)
        self.reserve |= model_name(model) == "qwen4-35b-a3b"
        cost = self.monitor.record(agent.name, model, usage)
        self.input_tokens += getattr(usage, "input_tokens", 0) or 0
        self.output_tokens += getattr(usage, "output_tokens", 0) or 0
        self.cost_rub = None if cost is None or self.cost_rub is None else self.cost_rub + cost
        self.log.write(
            "llm_call", request_id=self.request_id, agent=agent.name, model=model_name(model),
            input_tokens=getattr(usage, "input_tokens", None), cached_tokens=_cached(usage),
            output_tokens=getattr(usage, "output_tokens", None), cost_rub=cost,
            reserve=model_name(model) == "qwen4-35b-a3b",
        )

    def record_completion(self, agent: str, usage: Any, model: str | None = None) -> None:
        """Record a direct chat.completions call (e.g. the guard) made outside the agent loop.

        The call is already paid for: record it first; the budget is checked before the next call.
        """
        details = getattr(usage, "prompt_tokens_details", None)
        converted = None if usage is None else SimpleNamespace(
            input_tokens=getattr(usage, "prompt_tokens", None), output_tokens=getattr(usage, "completion_tokens", None),
            input_tokens_details=SimpleNamespace(cached_tokens=getattr(details, "cached_tokens", 0) or 0),
        )
        model = model or self.model
        self.reserve |= model_name(model) == "qwen4-35b-a3b"
        cost = self.monitor.record(agent, model, converted)
        if converted is not None and converted.input_tokens is not None:
            self.input_tokens += converted.input_tokens
            self.output_tokens += converted.output_tokens or 0
        self.cost_rub = None if cost is None or self.cost_rub is None else self.cost_rub + cost
        self.log.write("llm_call", request_id=self.request_id, agent=agent, model=model_name(model),
                       input_tokens=getattr(converted, "input_tokens", None),
                       output_tokens=getattr(converted, "output_tokens", None), cost_rub=cost,
                       reserve=model_name(model) == "qwen4-35b-a3b")

    async def on_tool_start(self, context, agent, tool) -> None:
        self._tool_started[tool.name] = time.monotonic()

    async def on_tool_end(self, context, agent, tool, result) -> None:
        started = self._tool_started.pop(tool.name, time.monotonic())
        self.log.write(
            "tool_call", request_id=self.request_id, agent=agent.name, tool=tool.name,
            duration_ms=round((time.monotonic() - started) * 1000),
        )
