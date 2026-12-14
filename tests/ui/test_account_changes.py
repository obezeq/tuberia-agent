"""Everything together: the page, the agent, the confirmation and a TuberIA account over HTTP."""

import re
from collections.abc import Iterator
from html import unescape
from pathlib import Path
from typing import Any

import pytest
import streamlit as st
from account_fakes import READ, FakeTuberia
from account_server import ANA, LUIS, account, account_server
from app_fakes import (
    FlowModel,
    _call,
    ask,
    every_page_is_a_session,
    labels,
    page,
    press,
    start,
    without_paid_models,
)
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from test_visitor import connect

from tuberia_agent import bootstrap


class ProposingModel(FlowModel):
    """Proposes to follow whatever it reads after "Follow"."""

    def _generate(self, messages: list[BaseMessage], *_: Any, **__: Any) -> ChatResult:
        asked = next(message.text for message in messages if isinstance(message, HumanMessage))
        step = _call("propose_follow", channels=re.findall(r"@\w+", asked), left_over="")
        if isinstance(messages[-1], AIMessage):
            step = AIMessage("Done.")
        return ChatResult(generations=[ChatGeneration(message=step)])


@pytest.fixture
def people(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[tuple[FakeTuberia, FakeTuberia]]:
    ana, luis = FakeTuberia(account("Ana")), FakeTuberia(account("Luis"), scopes=READ)
    with account_server({ANA: ana, LUIS: luis}) as server:
        without_paid_models(monkeypatch, tmp_path, TUBERIA_MCP_URL=server.url, ACCOUNT_CHANGES="true")
        monkeypatch.setattr(bootstrap, "build_model", lambda *_, **__: ProposingModel())
        every_page_is_a_session(monkeypatch)
        yield ana, luis
        st.cache_resource.clear()


def test_nothing_changes_until_the_person_confirms_and_then_once(
    people: tuple[FakeTuberia, FakeTuberia],
) -> None:
    ana, luis = people
    at = ask(connect(start(), ANA), "Follow @newchannel please")

    assert "@newchannel" in page(at)
    assert ana.writes == []
    assert {"Confirm", "Cancel"} <= {label.split()[0] for label in labels(at)}

    at = press(at, next(label for label in labels(at) if label.startswith("Confirm")))
    at.run()

    assert [tool for tool, _ in ana.writes] == ["follow_channel"]
    assert luis.writes == []


def test_cancel_changes_nothing(people: tuple[FakeTuberia, FakeTuberia]) -> None:
    ana, _ = people
    at = ask(connect(start(), ANA), "Follow @newchannel please")

    press(at, "Cancel").run()

    assert ana.writes == []
    assert not any(tool == "follow_channel" for tool, _ in ana.calls)


def test_a_read_only_key_can_not_follow_and_the_page_says_what_is_missing(
    people: tuple[FakeTuberia, FakeTuberia],
) -> None:
    _, luis = people
    at = ask(connect(start(), LUIS), "Follow @newchannel please")

    at = press(at, next(label for label in labels(at) if label.startswith("Confirm")))

    assert luis.writes == []
    assert "Follow and unfollow channels" in page(at)


def test_with_changes_off_the_account_is_only_read(
    people: tuple[FakeTuberia, FakeTuberia], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ACCOUNT_CHANGES", "false")
    ana, _ = people
    first = press(start(), "Connect your TuberIA")
    assert "Follow and unfollow channels" not in page(first)

    at = ask(connect(start(), ANA), "Follow @newchannel please")

    assert "This app only reads your TuberIA" in page(at)
    assert not any(label.startswith("Confirm") for label in labels(at))
    assert ana.writes == []


def test_the_page_shows_the_calls_that_reached_the_server(
    people: tuple[FakeTuberia, FakeTuberia], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Through the real composition: what the page says is what the account of this visitor received."""
    monkeypatch.setattr(bootstrap, "build_model", lambda *_, **__: FlowModel())
    ana, luis = people
    at = connect(start(), ANA)
    ana.calls.clear()
    luis.calls.clear()
    ana.fail("search_moments", "SERVICE_UNAVAILABLE: Not now.")

    told = " ".join(unescape(re.sub(r"<[^>]+>", "", page(ask(at, "How is bread made?")))).split())

    received = [tool for tool, _ in ana.calls if tool.startswith("search")]
    assert received == ["search_moments", "search_moments", "search_summaries"]
    assert "search_library called→ search_moments after 1 failed call, search_summaries" in told
    assert "check_brief called→ 1 claim to test-judge" in told
    assert "save_brief, under 0.1 s" in told
    assert ANA not in told
    assert luis.calls == []
