"""What the model receives in a whole run, word for word.

The results in docs/evaluation.md belong to these texts. `model_input.json` was written before the page showed
the tools, so this test proves that showing them changed nothing for the model. A change that does touch what
the model reads needs a new evaluation first, and then a new file:

    WRITE_MODEL_INPUT=1 uv run pytest tests/agent/test_model_input.py
"""

import datetime as dt
import json
import os
import re
from pathlib import Path
from typing import Any

from account_fakes import FakeTuberia
from agent_fakes import FakeJudge, FakeTracer, ScriptedChatModel, last_result
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from library_fakes import BRIDGES, TopicEmbedder, snapshot
from pydantic import Field

from tuberia_agent.agent.runner import AgentResearcher
from tuberia_agent.domain.run import Outcome
from tuberia_agent.library.client import McpLibrary
from tuberia_agent.research.checking import BriefChecker
from tuberia_agent.research.saving import BriefSaver
from tuberia_agent.storage.briefs import InMemoryBriefStore

EXPECTED = Path(__file__).with_name("model_input.json")
_RANDOM_ID = re.compile(r"\b[0-9a-f]{32}\b")


class Listening(ScriptedChatModel):
    """Also keeps the whole description of every tool."""

    tools: list[Any] = Field(default_factory=list)

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        self.tools = [convert_to_openai_tool(tool) for tool in tools]
        return super().bind_tools(tools, **kwargs)


def step(number: int, tool: str, **args: Any) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": tool, "args": args, "id": f"call-{number}"}])


def draft(number: int, *claims: str) -> AIMessage:
    cited = [{"text": text, "evidence_ids": ["E1"]} for text in claims]
    sections = [{"heading": "Bridges", "claims": cited}]
    return step(number, "check_brief", draft={"title": "Bridges", "sections": sections})


def save(messages: list[BaseMessage]) -> AIMessage:
    found = re.search(r"draft_id: (\w+)", last_result(messages).text)
    assert found is not None
    return step(8, "save_brief", draft_id=found[1])


def test_the_model_receives_exactly_what_was_evaluated() -> None:
    tuberia = FakeTuberia(snapshot(TopicEmbedder()))
    tuberia.fail("search_moments", "INSUFFICIENT_SCOPE: This key can not search.")
    model = Listening(
        script=[
            step(1, "read_file", file_path="/skills/research-brief/SKILL.md"),
            step(2, "search_library", query="how a bridge stands", keywords=["bridge"]),  # one search fails
            step(3, "search_library", query="what a bridge is made of"),
            step(4, "get_summary", video="no-such-video"),
            step(5, "get_summary", video=BRIDGES),
            draft(6, "An arch holds a bridge up.", "A bridge never falls."),
            draft(7, "An arch holds a bridge up.", "A bridge uses an arch."),
            save,
            AIMessage("Done."),
        ]
    )
    with McpLibrary(
        tuberia.server, mode="live", as_of=dt.date(2026, 10, 24), sleep=lambda _: None
    ) as library:
        store = InMemoryBriefStore()
        researcher = AgentResearcher(
            model=model,
            library=library,
            checker_factory=lambda: BriefChecker(FakeJudge(reject="never"), threshold=0.8),
            saver=BriefSaver(store),
            store=store,
            tracer=FakeTracer(),
        )
        *_, result = researcher.run("How does a bridge stand?", session_id="s1")

    assert getattr(result, "outcome", None) is Outcome.SAVED
    # Every call repeats the messages before it, so the last one holds them all.
    received = {"tools": model.tools, "messages": [_plain(message) for message in model.calls[-1]]}
    if os.environ.get("WRITE_MODEL_INPUT"):
        EXPECTED.write_text(json.dumps(received, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    assert received == json.loads(EXPECTED.read_text(encoding="utf-8"))
    assert [len(call) for call in model.calls] == sorted({len(call) for call in model.calls})


def _plain(message: BaseMessage) -> dict[str, Any]:
    text = _RANDOM_ID.sub("<id>", json.dumps(message.content, ensure_ascii=False))
    shown = {"type": message.type, "content": json.loads(text)}
    for name in ("tool_calls", "tool_call_id", "status"):
        if value := getattr(message, name, None):
            shown[name] = value
    return shown
