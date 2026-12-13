"""The LangChain callback of one run: model calls with their cost, tool calls, and nothing else."""

import contextlib
from collections import Counter
from typing import Any
from uuid import UUID

from langchain_core.outputs import LLMResult
from langfuse.langchain import CallbackHandler


class RunCallback(CallbackHandler):
    def __init__(self, *, public_key: str) -> None:
        super().__init__(public_key=public_key)
        self.tool_calls: Counter[str] = Counter()

    @property
    def ignore_chain(self) -> bool:
        """Graph steps and middleware are noise. Without them, calls hang directly from the run."""
        return True

    def on_tool_start(self, serialized: dict[str, Any] | None, input_str: str, **kwargs: Any) -> Any:
        self.tool_calls[kwargs.get("name") or (serialized or {}).get("name", "")] += 1
        return super().on_tool_start(serialized, input_str, **kwargs)

    def on_llm_end(
        self, response: LLMResult, *, run_id: UUID, parent_run_id: UUID | None = None, **kwargs: Any
    ) -> Any:
        """Add the price OpenRouter charged, which the stock handler leaves out.

        `_runs` is private to Langfuse. If it changes the cost is missing and test_run_callback.py fails.
        """
        with contextlib.suppress(Exception):
            metadata = response.generations[-1][-1].message.response_metadata  # type: ignore[union-attr]
            if (cost := metadata.get("cost")) is not None:
                self._runs[run_id].update(cost_details={"total": float(cost)})
        return super().on_llm_end(response, run_id=run_id, parent_run_id=parent_run_id, **kwargs)
