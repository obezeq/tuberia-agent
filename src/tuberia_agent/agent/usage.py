"""Counts what a run consumed. A callback, because it also sees calls of a run that later failed."""

from threading import Lock
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from tuberia_agent.domain.run import Usage


class UsageCounter(BaseCallbackHandler):
    def __init__(self) -> None:
        self._total = Usage()
        self._lock = Lock()

    def total(self, seconds: float) -> Usage:
        return self._total.model_copy(update={"seconds": round(seconds, 1)})

    def on_tool_start(self, *args: Any, **kwargs: Any) -> None:
        self._add(tool_calls=1)

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        generation = response.generations[0][0]
        if not isinstance(generation, ChatGeneration) or not isinstance(generation.message, AIMessage):
            return
        tokens = generation.message.usage_metadata
        cost = generation.message.response_metadata.get("cost")
        self._add(
            model_calls=1,
            input_tokens=tokens["input_tokens"] if tokens else 0,
            output_tokens=tokens["output_tokens"] if tokens else 0,
            cost_usd=None if cost is None else float(cost),
        )

    def _add(self, *, cost_usd: float | None = None, **counts: int) -> None:
        with self._lock:
            total = self._total
            changed: dict[str, float] = {name: getattr(total, name) + n for name, n in counts.items()}
            if cost_usd is not None:
                changed["cost_usd"] = (total.cost_usd or 0) + cost_usd
            self._total = total.model_copy(update=changed)
