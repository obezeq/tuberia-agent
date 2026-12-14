"""Confirming a change, through the real page. Each visitor has an account with a fake agent and desk."""

import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import streamlit as st
from app_fakes import ask, every_page_is_a_session, healthy, labels, page, press, start
from pydantic import SecretStr
from streamlit.testing.v1 import AppTest
from test_answer_pages import quick, summary

from tuberia_agent.connection import Connection
from tuberia_agent.domain.action import ActionKind, ActionResult, ActionStatus, Proposal
from tuberia_agent.domain.answer import Answer, LimitTopic, NotAvailable, SummaryView
from tuberia_agent.domain.evidence import LibraryInfo
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Outcome, RunEvent, RunResult
from tuberia_agent.ui.actions import MOST_LOOKS
from tuberia_agent.ui.examples import ACCOUNT_EXAMPLES, ACTION_EXAMPLES
from tuberia_agent.ui.overview import LibraryOverview

S = ActionStatus
VIDEO = "https://www.youtube.com/watch?v=Ab3dEf6hIj9"


class FakeDesk:
    """Keeps the one promise of the real one: a proposal is sent once."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.sent: list[str] = []
        self.cancelled: list[str] = []
        self.closed = False
        self.known: dict[str, tuple[ActionResult, ...]] = {}
        self.outcome: tuple[ActionResult, ...] | None = None
        self.later: tuple[ActionResult, ...] = ()
        self.breaks = False

    def confirm(self, proposal: Proposal) -> tuple[ActionResult, ...]:
        self.calls.append(proposal.proposal_id)
        if self.breaks:
            raise ConnectionError("secret detail")
        if proposal.proposal_id not in self.known:
            self.sent += proposal.targets
            self.known[proposal.proposal_id] = self.outcome or tuple(
                ActionResult(target=target, status=S.FOLLOWED) for target in proposal.targets
            )
        return self.known[proposal.proposal_id]

    def refresh(self, proposal_id: str) -> tuple[ActionResult, ...]:
        return self.later or self.known.get(proposal_id, ())

    def cancel(self, proposal_id: str) -> None:
        self.cancelled.append(proposal_id)

    def close(self) -> None:
        self.closed = True


@dataclass(frozen=True)
class DeskConnection(Connection):
    """A connection that can make changes."""

    desk: FakeDesk | None = None

    def close(self) -> None:
        if self.desk:
            self.desk.close()


@dataclass
class Visitor:
    """The account behind one key: what its agent answers, and its desk."""

    answer: Answer | None = None
    message: str = ""
    desk: FakeDesk = field(default_factory=FakeDesk)
    with_videos: bool = True
    questions: list[str] = field(default_factory=list)

    def run(self, question: str, *, session_id: str, language: Language | None = None) -> Iterator[RunEvent]:
        self.questions.append(question)
        outcome = Outcome.NEEDS_CONFIRMATION if isinstance(self.answer, Proposal) else Outcome.ANSWERED
        run_id = f"run-{len(self.questions)}"
        yield RunResult(
            run_id=run_id, question=question, outcome=outcome, answer=self.answer, message=self.message
        )


class World:
    host = "tuberia.app"
    changes = True

    def __init__(self) -> None:
        self.visitors = {"ana": Visitor(), "luis": Visitor()}

    def connect(self, key: SecretStr) -> Connection:
        name = key.get_secret_value()
        visitor = self.visitors[name]
        info = LibraryInfo(mode="live", as_of="2026-12-14", channels=())
        videos = (summary().video,) if visitor.with_videos else ()
        return DeskConnection(
            account=name,
            overview=LibraryOverview(info, videos),
            by_meaning=True,
            library=None,  # type: ignore[arg-type]
            researcher=visitor,  # type: ignore[arg-type]
            desk=visitor.desk,
        )


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[World]:
    built = World()
    fake: Any = ModuleType("tuberia_agent.bootstrap")
    fake.build_parts = lambda settings: None
    fake.build_connector = lambda settings, parts: built
    monkeypatch.setitem(sys.modules, "tuberia_agent.bootstrap", fake)
    monkeypatch.chdir(tmp_path)
    for name in ("APP_ACCESS_CODE", "DEMO_WITHOUT_CODE", "TUBERIA_UI_SCRIPTED", "TUBERIA_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    every_page_is_a_session(monkeypatch)
    st.cache_resource.clear()
    yield built
    st.cache_resource.clear()


def connected(name: str = "ana") -> AppTest:
    at = press(start(), "Connect your TuberIA")
    at.text_input[0].input(name)
    return press(at, "Connect")


def follow(*targets: str, left_out: tuple[str, ...] = (), run_id: str = "r1") -> Proposal:
    return Proposal(run_id=run_id, action=ActionKind.FOLLOW, targets=targets, left_out=left_out)


def asked(world: World, answer: Answer, message: str = "", *, name: str = "ana") -> AppTest:
    world.visitors[name].answer, world.visitors[name].message = answer, message
    return ask(connected(name), "my request")


SUMMARIZE = Proposal(run_id="r1", action=ActionKind.SUMMARIZE, targets=(VIDEO,))


def job(status: S, **more: Any) -> tuple[ActionResult, ...]:
    return (ActionResult(target=VIDEO, status=status, **more),)


# Before


def test_nothing_is_sent_until_the_person_confirms(world: World) -> None:
    desk = world.visitors["ana"].desk
    at = asked(world, follow("@clay", "@boats"))
    assert "Follow 2 channels?" in page(at)
    assert desk.calls == []
    at = press(at, "Confirm")
    assert desk.sent == ["@clay", "@boats"]
    assert "You follow these 2 channels now" in page(at)
    assert {"Confirm", "Cancel"}.isdisjoint(labels(at))


def test_a_double_click_sends_it_once(world: World) -> None:
    desk = world.visitors["ana"].desk
    at = asked(world, follow("@clay"))
    button = next(button for button in at.button if button.label == "Confirm")
    healthy(button.click().run())
    healthy(button.click().run())
    assert desk.sent == ["@clay"]
    assert desk.calls == [follow("@clay").proposal_id]


def test_an_interrupted_page_asks_the_desk_again_instead_of_forgetting(world: World) -> None:
    at = asked(world, follow("@clay"))
    item = at.session_state["session"].shown
    item.confirming = True  # as it stays when the script is stopped in the middle
    at = healthy(at.run())
    assert "You follow this channel now" in page(at)
    assert not item.confirming


def test_a_connection_lost_while_it_is_sent_is_never_told_as_nothing_changed(world: World) -> None:
    """The browser comes back while the change is still on its way, and the account is gone."""
    desk = world.visitors["ana"].desk
    at = asked(world, follow("@clay"))
    item = at.session_state["session"].shown
    during: list[tuple[ActionResult, ...]] = []
    sent = desk.confirm

    def confirm(proposal: Proposal) -> tuple[ActionResult, ...]:
        during.append(item.results)
        return sent(proposal)

    desk.confirm = confirm  # type: ignore[method-assign]
    at = press(at, "Confirm")
    assert [one.status for one in during[0]] == [S.UNKNOWN]
    assert "You follow this channel now" in page(at)

    item.results, item.confirming = during[0], True
    st.cache_resource.clear()
    at = healthy(at.run())
    assert "TuberIA gave no clear answer" in page(at)
    assert "Nothing was changed" not in page(at)


def test_cancel_changes_nothing_and_is_final(world: World) -> None:
    desk = world.visitors["ana"].desk
    at = press(asked(world, follow("@clay")), "Cancel")
    assert desk.cancelled == [follow("@clay").proposal_id]
    assert "Nothing changed in your TuberIA" in page(at)
    assert "Confirm" not in labels(at)
    at = press(at, "Change the request")
    assert at.text_area(key="question").value == "my request"
    assert "my request (cancelled)" in labels(at)
    assert desk.sent == []


def test_a_connection_that_ended_before_the_click_sends_nothing(world: World) -> None:
    desk = world.visitors["ana"].desk
    at = asked(world, follow("@clay"))
    button = next(button for button in at.button if button.label == "Confirm")
    st.cache_resource.clear()
    at = healthy(button.click().run())
    assert desk.calls == []
    assert "cannot be confirmed" in page(at)
    assert "Confirm" not in labels(at)


def test_disconnecting_forgets_what_was_not_confirmed(world: World) -> None:
    at = press(press(asked(world, follow("@clay")), "Cancel"), "Change the request")
    at = press(at, "Disconnect")
    assert world.visitors["ana"].desk.closed
    assert "my request" not in repr(at.session_state["session"])


def test_two_sessions_confirm_only_their_own(world: World) -> None:
    ana = asked(world, follow("@clay"))
    luis = asked(world, follow("@boats"), name="luis")
    luis = press(luis, "Confirm")
    assert world.visitors["luis"].desk.sent == ["@boats"]
    assert world.visitors["ana"].desk.calls == []
    assert "@clay" not in page(luis)
    ana = press(ana, "Confirm")
    assert world.visitors["ana"].desk.sent == ["@clay"]
    assert "@boats" not in page(ana)


# After


def test_an_unexpected_error_is_not_called_a_failure(world: World, caplog: pytest.LogCaptureFixture) -> None:
    world.visitors["ana"].desk.breaks = True
    at = press(asked(world, follow("@clay")), "Confirm")
    assert "TuberIA gave no clear answer" in page(at)
    assert "secret detail" not in page(at) + caplog.text
    assert "Confirm" not in labels(at)


def test_the_rest_of_the_request_comes_back_in_the_field(world: World) -> None:
    proposal = follow("@clay", left_out=("Veritasium",))
    at = asked(world, proposal, "Nothing has changed. Not done yet: compare both")
    assert "compare both" in page(at)
    assert "Ask for the rest" not in labels(at)
    at = press(press(at, "Confirm"), "Ask for the rest")
    assert at.text_area(key="question").value == "Follow Veritasium\ncompare both"
    assert world.visitors["ana"].questions == ["my request"], "nothing runs by itself"


def test_a_summary_that_is_ready_is_shown_and_can_be_asked_about(world: World) -> None:
    world.visitors["ana"].desk.outcome = job(S.READY, credits=1, summary=summary())
    at = press(asked(world, SUMMARIZE), "Confirm")
    assert "Slow heat wins" in page(at)
    assert "1 credit used." in page(at)
    at = press(at, "Ask about this video")
    assert VIDEO in at.text_area(key="question").value
    assert "Kilns" not in at.text_area(key="question").value


def test_the_page_finds_out_by_itself_that_a_summary_is_ready(world: World) -> None:
    desk = world.visitors["ana"].desk
    desk.outcome = job(S.PROCESSING)
    at = press(asked(world, SUMMARIZE), "Confirm")
    assert "TuberIA is summarizing the video" in page(at)
    assert "looks again by itself" in page(at)
    desk.later = job(S.READY, summary=summary())
    assert "Slow heat wins" in page(healthy(at.run()))
    assert desk.sent == [VIDEO]


def test_it_stops_looking_after_a_while_and_offers_a_button(world: World) -> None:
    desk = world.visitors["ana"].desk
    desk.outcome = job(S.PROCESSING)
    at = press(asked(world, SUMMARIZE), "Confirm")
    at.session_state["session"].shown.looks = MOST_LOOKS
    at = healthy(at.run())
    assert "looks again by itself" not in page(at)
    assert "No news yet" not in page(at)
    at = press(at, "Check again")
    assert "No news yet" in page(at)
    desk.later = job(S.READY, summary=summary())
    assert "Slow heat wins" in page(press(at, "Check again"))


def test_with_a_time_from_tuberia_it_does_not_keep_asking(world: World) -> None:
    world.visitors["ana"].desk.outcome = job(S.PROCESSING, ready_at="2026-12-14T18:30:00Z")
    at = press(asked(world, SUMMARIZE), "Confirm")
    assert "18:30 UTC" in page(at)
    assert "looks again by itself" not in page(at)
    assert "Check again" in labels(at)


# Other answers


def test_an_answer_is_shown_without_a_decision_and_keeps_its_place_in_the_list(world: World) -> None:
    at = asked(world, SummaryView(summary=summary()))
    assert "The rest of the summary" in page(at)
    assert {"Approve brief", "Confirm"}.isdisjoint(labels(at))
    assert "Ask about this video" in labels(at)
    assert "my request" in labels(press(at, "New request"))


def test_a_quick_answer_is_labelled(world: World) -> None:
    assert "This agent did not check it" in page(asked(world, quick()))


def test_a_request_without_an_address_can_be_changed(world: World) -> None:
    at = asked(world, NotAvailable(topic=LimitTopic.NEEDS_CHANNEL_ADDRESS, names=("Veritasium",)))
    assert "Which channel do you mean?" in page(at)
    at = press(at, "Change the request")
    assert at.text_area(key="question").value == "my request"


# The page that asks


def test_an_account_that_can_change_things_says_so(world: World) -> None:
    at = connected()
    assert at.text_area(key="question").placeholder == "Ask, look something up, or name a channel to follow"
    assert {ACCOUNT_EXAMPLES[0].text, ACTION_EXAMPLES[0].text} <= set(labels(at))
    at = press(at, ACTION_EXAMPLES[0].text)
    assert at.text_area(key="question").value == "Follow @"


def test_an_empty_account_can_follow_its_first_channel(world: World) -> None:
    world.visitors["ana"].with_videos = False
    at = connected()
    assert "no summaries to read yet" in page(at)
    assert "Send the request" in labels(at)


def test_the_replay_shows_a_list_a_confirmation_and_a_result(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TUBERIA_UI_SCRIPTED", "1")
    monkeypatch.setattr("time.sleep", lambda _: None)
    at = ask(start(), "Which channels are in this library?")
    assert "The demo library has 9 channels" in page(at)
    at = ask(press(at, "New request"), "Follow @ycombinator and @kurzgesagt")
    assert "Follow 2 channels?" in page(at)
    at = press(at, "Confirm")
    assert "You already followed it" in page(at)


def test_a_page_that_breaks_does_not_write_the_account_in_the_log(
    world: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    title = summary().headline

    def broken(*_: object, **__: object) -> str:
        raise ValueError(title)

    monkeypatch.setattr("tuberia_agent.ui.page.answer_html", broken)
    world.visitors["ana"].answer = SummaryView(summary=summary())
    at = connected()
    at.text_area(key="question").input("my request")
    next(button for button in at.button if button.label == "Send the request").click().run()
    assert "could not be shown" in caplog.text
    assert "page.py" in caplog.text, "where it broke"
    assert title
    assert title not in caplog.text
