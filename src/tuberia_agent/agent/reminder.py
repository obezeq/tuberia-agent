"""A model can stop by only saying something. The person would get nothing, so it is asked once more."""

from collections.abc import Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.messages import AIMessage, HumanMessage

REMINDER = """\
You stopped, but the person has not received anything: they can not see your messages. Finish with a tool.
If you found no answer in the library, send a draft with no sections and only `not_covered` to check_brief,
then call save_brief. If a draft passed its check, call save_brief. Keep the language you were asked for."""


class FinishReminder(AgentMiddleware[Any, Any, Any]):
    """Sends the model back one time when it ends a run that has no result. Give every run its own."""

    def __init__(self, has_result: Callable[[], bool]) -> None:
        super().__init__()
        self._has_result = has_result
        self._reminded = False

    @hook_config(can_jump_to=["model"])
    def after_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        last = state["messages"][-1]
        if self._reminded or self._has_result() or not isinstance(last, AIMessage) or last.tool_calls:
            return None
        self._reminded = True
        return {"messages": [HumanMessage(REMINDER)], "jump_to": "model"}
