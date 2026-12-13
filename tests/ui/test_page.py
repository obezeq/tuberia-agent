"""Flows through the real page with scripted researchers."""

import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from tuberia_agent.config import Settings
from tuberia_agent.domain.brief import Brief
from tuberia_agent.domain.run import RunEvent
from tuberia_agent.ui.demo import DemoResearcher, demo_library
from tuberia_agent.ui.page import EXAMPLES
from tuberia_agent.ui.render import LibraryOverview

ENTRY = str(Path(__file__).parents[2] / "streamlit_app.py")
OVERSIGHT = "What do Karpathy and Kurzgesagt say about supervision?"


class Spy(DemoResearcher):
    def __init__(self) -> None:
        super().__init__(pause=0)
        self.questions: list[str] = []
        self.sessions: set[str] = set()
        self.decisions: list[tuple[bool, str]] = []
        self.review_fails = False

    def run(self, question: str, *, session_id: str) -> Iterator[RunEvent]:
        self.questions.append(question)
        self.sessions.add(session_id)
        yield from super().run(question, session_id=session_id)

    def review(self, brief_id: str, *, approved: bool, note: str = "") -> Brief:
        if self.review_fails:
            raise ConnectionError("secret detail")
        self.decisions.append((approved, note))
        return super().review(brief_id, approved=approved, note=note)


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Spy:
    """The real entry point, with a fake bootstrap module and no .env in sight."""
    researcher = Spy()

    def describe_library(settings: Settings) -> LibraryOverview:
        return demo_library()

    fake: Any = ModuleType("tuberia_agent.bootstrap")
    fake.build_researcher = lambda settings: researcher
    fake.describe_library = describe_library
    monkeypatch.setitem(sys.modules, "tuberia_agent.bootstrap", fake)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TUBERIA_UI_DEMO", raising=False)
    for name in (
        "APP_ACCESS_CODE",
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "SHARE_TRACES",
        "TUBERIA_MCP_URL",
        "TUBERIA_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    st.cache_resource.clear()
    return researcher


def start() -> AppTest:
    at = AppTest.from_file(ENTRY, default_timeout=20).run()
    assert not at.exception
    return at


def page(at: AppTest) -> str:
    return "\n".join(item.value for item in at.html if not item.value.lstrip().startswith("<style"))


def press(at: AppTest, label: str) -> AppTest:
    at = next(button for button in at.button if button.label == label).click().run()
    assert not at.exception
    return at


def ask(at: AppTest, question: str) -> AppTest:
    at.text_area(key="question").input(question)
    return press(at, "Write the brief")


def labels(at: AppTest) -> list[str]:
    return [button.label for button in at.button]


def test_empty_page_shows_the_library_and_the_examples(spy: Spy) -> None:
    at = start()
    assert "Snapshot" in page(at)
    assert "24 October 2026" in page(at)
    at = press(at, EXAMPLES[1])
    assert at.text_area(key="question").value == EXAMPLES[1]
    assert spy.questions == []


def test_an_empty_request_does_not_start_a_run(spy: Spy) -> None:
    at = ask(start(), "   ")
    assert "Write what the brief" in page(at)
    assert spy.questions == []


def test_ask_read_and_approve(spy: Spy) -> None:
    at = ask(start(), OVERSIGHT)
    assert spy.questions == [OVERSIGHT]
    assert "Draft, not reviewed" in page(at)
    assert "Searched the library" in page(at)
    assert len(at.download_button) == 1
    at.text_input[0].input("Good enough")
    at = press(at, "Approve")
    assert spy.decisions == [(True, "Good enough")]
    assert "Approved on" in page(at)
    assert "Approve" not in labels(at)
    at = press(at, "Back to requests")
    assert "Letting AI work without supervision: Karpathy and Kurzgesagt" in labels(at)


def test_approving_needs_no_note(spy: Spy) -> None:
    press(ask(start(), OVERSIGHT), "Approve")
    assert spy.decisions == [(True, "")]


def test_rejecting_needs_a_reason(spy: Spy) -> None:
    at = press(ask(start(), OVERSIGHT), "Reject")
    assert spy.decisions == []
    assert "Write a short reason" in page(at)
    at.text_input[0].input("The second claim is too strong")
    at = press(at, "Reject")
    assert spy.decisions == [(False, "The second claim is too strong")]
    assert "Rejected on" in page(at)
    assert "The second claim is too strong" in page(at)


def test_the_review_shows_the_least_certain_claims_until_it_is_done(spy: Spy) -> None:
    at = ask(start(), OVERSIGHT)
    assert "Least certain claims first" in page(at)
    at = press(at, "Approve")
    assert "Least certain claims first" not in page(at)


def trace(monkeypatch: pytest.MonkeyPatch, *, share: bool) -> None:
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "test-public")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "test-secret")
    monkeypatch.setenv("SHARE_TRACES", str(share))


def test_a_shared_run_is_announced_before_asking(spy: Spy, monkeypatch: pytest.MonkeyPatch) -> None:
    trace(monkeypatch, share=True)
    text = page(start())
    assert "will be published" in text
    assert "recorded privately" not in text


def test_a_private_recording_is_announced_before_asking(spy: Spy, monkeypatch: pytest.MonkeyPatch) -> None:
    trace(monkeypatch, share=False)
    text = page(start())
    assert "recorded privately" in text
    assert "will be published" not in text


def test_a_live_library_is_never_announced_as_published(spy: Spy, monkeypatch: pytest.MonkeyPatch) -> None:
    trace(monkeypatch, share=True)
    monkeypatch.setenv("TUBERIA_MCP_URL", "https://library.test/mcp")
    monkeypatch.setenv("TUBERIA_API_KEY", "test-key")
    text = page(start())
    assert "recorded privately" in text
    assert "will be published" not in text


def test_nothing_is_said_about_recording_when_tracing_is_off(
    spy: Spy, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SHARE_TRACES", "true")
    text = page(start())
    assert "will be published" not in text
    assert "recorded privately" not in text


def test_a_failed_review_keeps_the_choice_open(spy: Spy) -> None:
    spy.review_fails = True
    at = press(ask(start(), OVERSIGHT), "Approve")
    assert "not recorded" in page(at)
    assert "secret detail" not in page(at)
    assert "Approve" in labels(at)


def test_not_covered(spy: Spy) -> None:
    at = ask(start(), "How do lithium batteries lose capacity?")
    assert "did not find an answer" in page(at)
    assert "What the agent did not find" in page(at)
    assert "Approve" in labels(at)


def test_check_failed_shows_the_claims_and_offers_no_decision(spy: Spy) -> None:
    at = ask(start(), "unchecked")
    assert "did not pass its check" in page(at)
    assert "supports only part of this claim" in page(at)
    assert "Approve" not in labels(at)
    assert len(at.download_button) == 0


def test_incomplete(spy: Spy) -> None:
    at = ask(start(), "incomplete")
    assert "stopped before the brief was ready" in page(at)
    assert "limit of 16 model calls" in page(at)


def test_a_crash_says_so_without_details(spy: Spy) -> None:
    at = ask(start(), "crash")
    assert "no brief came back" in page(at)
    assert "scripted failure" not in page(at)
    assert "Write the brief" in labels(at)


def test_three_runs_per_session(spy: Spy) -> None:
    at = start()
    for _ in range(3):
        at = press(ask(at, OVERSIGHT), "Back to requests")
    assert "Write the brief" not in labels(at)
    assert "used the 3 runs" in page(at)
    assert len(spy.sessions) == 1


def test_access_code(spy: Spy, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ACCESS_CODE", "señal")
    at = start()
    assert "Write the brief" not in labels(at)
    at.text_input(key="access-code").input("wrong")
    at = press(at, "Continue")
    assert "not right" in page(at)
    at.text_input(key="access-code").input("señal")
    at = press(at, "Continue")
    assert "Write the brief" in labels(at)


def test_missing_key(spy: Spy, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY")
    at = start()
    assert "OPENROUTER_API_KEY" in page(at)
    assert "Write the brief" not in labels(at)


def test_library_failure_is_reported(spy: Spy, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(settings: Settings) -> LibraryOverview:
        raise ConnectionError("secret detail")

    monkeypatch.setattr(sys.modules["tuberia_agent.bootstrap"], "describe_library", broken)
    at = start()
    assert "did not answer" in page(at)
    assert "Write the brief" in labels(at)


def test_the_demo_is_explicit_and_labelled(spy: Spy, monkeypatch: pytest.MonkeyPatch) -> None:
    assert "Demo without a model" not in page(start())
    monkeypatch.setenv("TUBERIA_UI_DEMO", "1")
    monkeypatch.delenv("OPENROUTER_API_KEY")
    at = start()
    assert "Demo without a model" in page(at)
    assert "Write the brief" in labels(at)
