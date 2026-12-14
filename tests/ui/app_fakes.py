"""The real entry point and the real composition root, with only the paid models replaced."""

import re
from pathlib import Path
from typing import Any

import pytest
import streamlit as st
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.local_script_runner import LocalScriptRunner

from tuberia_agent import bootstrap
from tuberia_agent.config import Settings
from tuberia_agent.domain.brief import Claim, Support, Verdict
from tuberia_agent.domain.evidence import Evidence

ROOT = Path(__file__).parents[2]
ENTRY = str(ROOT / "streamlit_app.py")


class FlowModel(BaseChatModel):
    """Searches, claims the first passage it was shown, saves and stops. It keeps nothing between calls."""

    @property
    def _llm_type(self) -> str:
        return "flow"

    def _get_ls_params(self, stop: Any = None, **kwargs: Any) -> Any:
        return {"ls_provider": "openrouter", "ls_model_name": "flow", "ls_model_type": "chat"}

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self

    def _generate(self, messages: list[BaseMessage], *_: Any, **__: Any) -> ChatResult:
        turn, last = sum(isinstance(message, AIMessage) for message in messages), messages[-1].text
        if turn == 0:
            step = _call("search_library", query="how bread is made at home", keywords=["bread"])
        elif turn == 1:
            title = re.search(r"Video: ([^|\n]+)", last)
            claim = {"text": f"The video says it: {title[1] if title else '?'}", "evidence_ids": ["E1"]}
            draft = {"title": "What the bread says", "sections": [{"heading": "Bread", "claims": [claim]}]}
            step = _call("check_brief", draft=draft)
        elif turn == 2 and (found := re.search(r"draft_id: (\w+)", last)):
            step = _call("save_brief", draft_id=found[1])
        else:
            step = AIMessage("Done.")
        return ChatResult(generations=[ChatGeneration(message=step)])


def _call(tool: str, **args: Any) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": tool, "args": args, "id": f"call-{tool}"}])


class KindJudge:
    name = "test-judge"

    def __init__(self, *_: Any, **__: Any) -> None:
        pass

    def judge(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Verdict:
        return Verdict(support=Support.SUPPORTED, confidence=0.95, judge=self.name)


def without_paid_models(monkeypatch: pytest.MonkeyPatch, folder: Path, **environment: str) -> None:
    """No setting of this machine, no paid model, no search model, and a folder of its own to write in."""
    for name in (*Settings.model_fields, "tuberia_ui_scripted"):
        monkeypatch.delenv(name.upper(), raising=False)
    defaults = {"OPENROUTER_API_KEY": "test", "SEMANTIC_SEARCH": "false", "DATA_DIR": str(ROOT / "data")}
    for name, value in (defaults | environment).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(bootstrap, "build_model", lambda *_, **__: FlowModel())
    monkeypatch.setattr(bootstrap, "JevJudge", KindJudge)
    monkeypatch.chdir(folder)
    st.cache_resource.clear()


def every_page_is_a_session(monkeypatch: pytest.MonkeyPatch) -> None:
    """AppTest gives all its pages the same session id, so caches for one session would be shared."""
    prepare = LocalScriptRunner.__init__

    def init(self: Any, script_path: str, session_state: Any, *args: Any, **kwargs: Any) -> None:
        prepare(self, script_path, session_state, *args, **kwargs)
        self._session_id = f"session-{id(session_state)}"

    monkeypatch.setattr(LocalScriptRunner, "__init__", init)


def start() -> AppTest:
    return healthy(AppTest.from_file(ENTRY, default_timeout=30).run())


def healthy(at: AppTest) -> AppTest:
    assert not at.exception
    assert not at.error
    return at


def page(at: AppTest) -> str:
    """What our own HTML says, without the style and the script."""
    return "\n".join(item.value for item in at.html if not item.value.startswith(("<style", "<script")))


def labels(at: AppTest) -> list[str]:
    return [button.label for button in at.button]


def press(at: AppTest, label: str) -> AppTest:
    return healthy(next(button for button in at.button if button.label == label).click().run())


def ask(at: AppTest, question: str) -> AppTest:
    at.text_area(key="question").input(question)
    return press(at, "Send the request")
