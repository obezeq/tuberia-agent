"""The two ways into the app, through the real page, against a TuberIA server on this machine."""

import logging
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import streamlit as st
from account_server import (
    ANA,
    LUIS,
    AccountServer,
    Empty,
    Problem,
    Refuses,
    account,
    account_server,
    holds,
    key,
    settled,
)
from app_fakes import (
    FlowModel,
    ask,
    every_page_is_a_session,
    healthy,
    labels,
    page,
    press,
    start,
    without_paid_models,
)
from pydantic import SecretStr
from streamlit.testing.v1 import AppTest

from tuberia_agent import bootstrap
from tuberia_agent.ui import connect as connect_page
from tuberia_agent.ui.examples import ACCOUNT_EXAMPLES, EXAMPLES
from tuberia_agent.ui.page import HOME
from tuberia_agent.ui.state import Session

CONNECT = "Connect your TuberIA"
NO_MCP, BUSY, NEW, WORDS, NO_SUMMARIES = (key(name) for name in ("nomcp", "busy", "new", "words", "nosum"))


@pytest.fixture(scope="module")
def tuberia() -> Iterator[AccountServer]:
    ana = account("Ana")
    accounts: dict[str, Any] = {
        ANA: ana,
        LUIS: account("Luis"),
        NEW: Empty(),
        WORDS: account("Words", by_meaning=False),
        NO_SUMMARIES: Refuses("INSUFFICIENT_SCOPE", only=("latest",), otherwise=ana),
        NO_MCP: Problem(403, {"code": "FEATURE_NOT_IN_PLAN", "detail": "secret detail"}),
        BUSY: Problem(429, {"code": "RATE_LIMITED", "detail": "secret detail"}, {"Retry-After": "41"}),
    }
    with account_server(accounts) as running:
        yield running


@pytest.fixture
def world(
    tuberia: AccountServer, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[pytest.MonkeyPatch]:
    without_paid_models(monkeypatch, tmp_path, TUBERIA_MCP_URL=tuberia.url, APP_ACCESS_CODE="open, sesame")
    every_page_is_a_session(monkeypatch)
    yield monkeypatch
    st.cache_resource.clear()


def unlock(at: AppTest, code: str) -> AppTest:
    at.text_input(key="app-code").input(code)
    return press(at, "Open the demo")


def connect(at: AppTest, typed: str) -> AppTest:
    if CONNECT in labels(at):
        at = press(at, CONNECT)
    key_field(at).input(typed)
    return press(at, "Connect")


def key_field(at: AppTest) -> Any:
    [field] = [field for field in at.text_input if field.label == "TuberIA key"]
    return field


def everything(at: AppTest) -> str:
    """All that the browser was sent, and all that Streamlit remembers, also about widgets that are gone."""
    sent = "".join(str(message) for message in at._last_run_msgs or [])
    state = at._session_state._state
    remembered = "".join(map(repr, (state._old_state, state._new_session_state, state.get_widget_states())))
    return sent + remembered + repr(vars(at.session_state["session"])) + page(at)


# The first screen


def test_the_first_screen_offers_both_ways_and_hides_nothing(world: pytest.MonkeyPatch) -> None:
    at = start()
    assert {"Open the demo", CONNECT} <= set(labels(at))
    assert "Send the request" not in labels(at)
    assert "The demo library" in page(at)
    assert "12 videos from 9 channels" in page(at)
    assert all(example.shows in page(at) for example in EXAMPLES)


def test_any_code_of_the_list_opens_the_demo(world: pytest.MonkeyPatch) -> None:
    for code in ("open", "sesame"):
        assert "Send the request" in labels(unlock(start(), code))


def test_a_wrong_code_says_so_and_then_makes_every_session_wait(world: pytest.MonkeyPatch) -> None:
    at = start()
    for _ in range(2):
        at = unlock(at, "wrong")
        assert "That code is not right." in page(at)
    assert "Wait 1 second and try again." in page(unlock(at, "wrong"))
    assert "Wait 1 second" in page(unlock(start(), "open"))


def test_without_a_code_the_demo_is_closed_and_only_the_connection_is_offered(
    world: pytest.MonkeyPatch,
) -> None:
    world.delenv("APP_ACCESS_CODE")
    at = start()
    assert labels(at) == [HOME, CONNECT]
    assert "demo" not in page(at).lower()
    assert "videos from" not in page(at)
    assert "Your newest videos appear here" in page(at)


def test_development_can_open_the_demo_without_a_code(world: pytest.MonkeyPatch) -> None:
    world.delenv("APP_ACCESS_CODE")
    world.setenv("DEMO_WITHOUT_CODE", "true")
    assert "Send the request" in labels(start())


def test_without_a_model_key_no_way_is_offered(world: pytest.MonkeyPatch) -> None:
    world.delenv("OPENROUTER_API_KEY")
    at = start()
    assert labels(at) == [HOME]
    assert "OPENROUTER_API_KEY" in page(at)


def test_the_account_of_the_owner_is_never_lent(world: pytest.MonkeyPatch, tuberia: AccountServer) -> None:
    world.setenv("TUBERIA_API_KEY", ANA)
    before = tuberia.requests_with(ANA)
    at = ask(unlock(start(), "open"), "How is bread made?")
    assert "Ana" not in page(at)
    assert tuberia.requests_with(ANA) == before


# Connecting


def test_before_connecting_the_page_says_what_it_needs_and_what_leaves(world: pytest.MonkeyPatch) -> None:
    world.setenv("ACCOUNT_CHANGES", "true")
    at = press(start(), CONNECT)
    text = page(at)
    for said in (
        "Read followed channels",
        "Read summaries and ask about them",
        "Follow and unfollow channels",
        "Summarize videos (uses allowance)",
        "MCP access",
        "Settings, then Developer",
        "OpenRouter",
    ):
        assert said in text
    assert "sends it only to 127.0.0.1:" in text
    assert "Reloading the page or disconnecting forgets it" in text
    assert "not recorded" in text
    assert "Open the demo" in labels(press(at, "Back"))


def test_a_connected_visitor_sees_and_asks_their_own_library(world: pytest.MonkeyPatch) -> None:
    at = connect(start(), ANA)
    text = page(at)
    assert "Your TuberIA" in text
    assert "3 videos and 2 channels" in text
    assert "Ana: Bread at home" in text
    assert "Connected to your TuberIA, with 2 channels." in text
    assert "This run is not recorded." in text
    assert {ACCOUNT_EXAMPLES[0].text, "Disconnect", "Send the request"} <= set(labels(at))
    assert EXAMPLES[0].text not in labels(at)
    at = ask(at, "How is bread made?")
    assert "The video says it: Ana: Bread at home" in page(at)
    assert "Open the full trace" not in page(at)
    at = press(at, "Approve brief")
    assert "Approved on" in page(at)


def test_nothing_of_a_connected_run_is_written_to_disk(world: pytest.MonkeyPatch, tmp_path: Path) -> None:
    press(ask(connect(start(), ANA), "How is bread made?"), "Approve brief")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("typed", "told"),
    [
        ("my password", "That is not a TuberIA key."),
        (key("nobody"), "TuberIA did not accept that key."),
        (NO_SUMMARIES, "That key cannot read your summaries."),
        (NO_MCP, "Your TuberIA plan does not let this key connect."),
        (BUSY, "Wait 41 seconds and try again."),
    ],
)
def test_a_refused_key_is_explained_and_the_field_is_empty(
    world: pytest.MonkeyPatch, typed: str, told: str
) -> None:
    at = press(start(), CONNECT)
    first = key_field(at).key
    at = connect(at, typed)
    assert told in page(at)
    assert "secret detail" not in page(at)
    assert key_field(at).value == ""
    assert key_field(at).key != first, "a browser keeps the text of a field that keeps its name"
    assert typed not in everything(at)
    assert "Disconnect" in labels(connect(at, ANA)), "the visitor can try again at once"


def test_a_site_that_does_not_answer_is_not_blamed_on_the_key(world: pytest.MonkeyPatch) -> None:
    world.setenv("TUBERIA_MCP_URL", "http://127.0.0.1:9/mcp")
    assert "TuberIA cannot be reached right now." in page(connect(start(), ANA))


def test_an_unexpected_error_while_connecting_shows_and_logs_no_detail(
    world: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*_: object, **__: object) -> None:
        raise RuntimeError("secret detail")

    world.setattr("tuberia_agent.connection._look", broken)
    at = connect(start(), ANA)
    assert "TuberIA cannot be reached right now." in page(at)
    assert "secret detail" not in page(at) + caplog.text


def test_an_empty_account_that_can_only_be_read_spends_no_run(world: pytest.MonkeyPatch) -> None:
    at = connect(start(), NEW)
    assert "Your TuberIA has no summaries to read yet." in page(at)
    assert "You do not follow any channel." in page(at)
    assert "Send the request" not in labels(at)


def test_an_empty_account_can_still_follow_its_first_channel(world: pytest.MonkeyPatch) -> None:
    world.setenv("ACCOUNT_CHANGES", "true")
    at = connect(start(), NEW)
    assert "Your TuberIA has no summaries to read yet." in page(at)
    assert "You can already follow a channel or summarize a video." in page(at)
    assert "Send the request" in labels(at)


def test_without_search_by_meaning_the_page_and_the_steps_say_so(world: pytest.MonkeyPatch) -> None:
    at = connect(start(), WORDS)
    assert "Search by meaning did not answer for your account" in page(at)
    at = ask(at, "How is bread made?")
    assert "one of the two searches failed" in page(at)
    assert "The video says it: Words: Bread at home" in page(at)


# The key


def test_the_key_is_nowhere_after_connecting(
    world: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    ordinary = "what an ordinary field leaves behind"
    assert ordinary in everything(unlock(start(), ordinary)), "the search below finds what a field keeps"

    caplog.set_level(logging.DEBUG)
    at = connect(start(), ANA)
    assert not [name for name in at.session_state._state.filtered_state if "tuberia-key" in name]
    seen = everything(at)
    at = ask(at, "How is bread made?")
    seen += everything(at) + at.download_button[0].proto.url
    at = press(at, "New request")
    seen += everything(at) + everything(press(at, "Disconnect"))
    assert ANA not in seen
    assert ANA not in caplog.text
    assert not at.query_params


@pytest.mark.parametrize("typed", [BUSY, NO_SUMMARIES])
def test_a_refused_key_is_forgotten_while_the_page_says_why(world: pytest.MonkeyPatch, typed: str) -> None:
    """An exception that was raised keeps the variables of every function it went through."""
    at = connect(start(), typed)
    assert at.session_state["session"].refused
    assert settled(lambda: not holds(typed))


def test_a_double_click_offers_the_key_once(monkeypatch: pytest.MonkeyPatch) -> None:
    fields = {"tuberia-key-0": ANA}
    monkeypatch.setattr(connect_page, "st", SimpleNamespace(session_state=fields))
    session = Session()
    for _ in range(2):
        connect_page._offer(session)
    assert session.offered == SecretStr(ANA)
    assert fields == {}


def test_disconnecting_forgets_the_runs_on_the_account_and_keeps_the_demo(world: pytest.MonkeyPatch) -> None:
    at = press(ask(unlock(start(), "open"), "How is bread made?"), "New request")
    at = press(ask(connect(at, ANA), "How is bread made at home?"), "New request")
    assert labels(at).count("What the bread says") == 2
    at = press(at, "Disconnect")
    assert labels(at).count("What the bread says") == 1
    assert "Ana" not in page(at) + repr(vars(at.session_state["session"]))
    assert "Send the request" in labels(at), "the demo stays open"
    assert CONNECT in labels(at)


def test_the_way_out_is_on_every_page_while_connected_and_says_what_it_did(world: pytest.MonkeyPatch) -> None:
    at = ask(connect(start(), ANA), "How is bread made at home?")
    assert "What the bread says" in page(at)
    assert "Connected to your TuberIA" in page(at)
    assert "Disconnect" in labels(at), "also on the page of a result, not only on the page that asks"

    at = press(at, "Disconnect")
    assert "Disconnected. This page no longer holds your key." in page(at)
    assert "delete it in TuberIA" in page(at)
    assert "Connected to your TuberIA" not in page(at)
    assert "Disconnect" not in labels(at)

    assert "Disconnected." not in page(connect(at, ANA)), "said once, until the next connection"


def test_a_connection_that_ends_by_itself_is_explained_and_the_draft_can_be_read(
    world: pytest.MonkeyPatch,
) -> None:
    """Streamlit ends what belongs to a session when the browser loses its connection for a moment."""
    at = ask(connect(start(), ANA), "How is bread made?")
    st.cache_resource.clear()
    at = at.run()
    assert "The video says it: Ana: Bread at home" in page(at)
    assert "not connected any more" in page(at)
    assert "Approve brief" not in labels(at)
    assert len(at.download_button) == 1
    at = press(at, "New request")
    assert "The connection to your TuberIA ended, so your key was forgotten." in page(at)
    assert CONNECT in labels(at)


def test_a_question_for_an_account_that_has_gone_never_runs_on_the_demo(world: pytest.MonkeyPatch) -> None:
    """The demo can be traced, also in public. The click was made beside a promise that it is not."""
    at = connect(unlock(start(), "open"), ANA)
    at.text_area(key="question").input("Something private?")
    send = next(button for button in at.button if button.label == "Send the request")
    st.cache_resource.clear()
    at = healthy(send.click().run())
    assert at.session_state["session"].started == 0
    assert "The connection to your TuberIA ended" in page(at)
    assert at.text_area(key="question").value == "Something private?"


def test_running_again_never_moves_a_question_to_another_library(world: pytest.MonkeyPatch) -> None:
    class Broken(FlowModel):
        def _generate(self, *_: Any, **__: Any) -> Any:
            raise RuntimeError

    world.setattr(bootstrap, "build_model", lambda *_, **__: Broken())
    at = ask(connect(unlock(start(), "open"), ANA), "Something private?")
    assert "The run stopped early" in page(at)
    st.cache_resource.clear()
    at = press(at.run(), "Run it again")
    assert at.session_state["session"].started == 1
    assert at.text_area(key="question").value == "Something private?"


# Isolation


def test_two_visitors_at_once_never_see_each_other(world: pytest.MonkeyPatch, tuberia: AccountServer) -> None:
    ana, luis, nobody = start(), start(), start()
    ana, luis = connect(ana, ANA), connect(luis, LUIS)
    ana.run()
    for at, own, other in ((ana, "Ana", "Luis"), (luis, "Luis", "Ana")):
        assert f"{own}: Bread at home" in page(at)
        assert other not in everything(at)

    ana = ask(ana, "How is bread made, for one?")
    luis = ask(luis, "How is bread made, for two?")
    ana = healthy(ana.run())
    for at, own, other, secret in ((ana, "Ana", "Luis", LUIS), (luis, "Luis", "Ana", ANA)):
        seen = everything(at)
        assert f"The video says it: {own}: Bread at home" in page(at)
        assert other not in seen
        assert secret not in seen
    assert "for two" not in everything(ana)
    assert "for one" not in everything(luis)

    assert "Ana" not in everything(nobody.run()) + everything(start())
    assert "Disconnect" not in labels(nobody)

    ana = press(press(ana, "New request"), "Disconnect")
    assert "Ana" not in everything(ana)
    luis = press(luis, "Approve brief")
    assert "Approved on" in page(luis), "one visitor leaving does not touch the other"


# Limits


def test_an_account_has_its_own_limit_in_every_session(world: pytest.MonkeyPatch) -> None:
    world.setenv("RUNS_PER_ACCOUNT_PER_DAY", "1")
    at = connect(start(), ANA)
    assert "1 run left in this session." in page(at)
    press(ask(at, "How is bread made?"), "New request")
    again = connect(start(), ANA)
    assert "Your TuberIA key has reached its limit of runs for today." in page(again)
    assert "Send the request" not in labels(again)
    assert "Send the request" in labels(connect(start(), LUIS))
    assert "Send the request" in labels(unlock(start(), "open"))


def test_the_whole_app_has_a_limit_for_both_ways_in(world: pytest.MonkeyPatch) -> None:
    world.setenv("RUNS_PER_DAY", "1")
    late = connect(start(), LUIS)
    ask(unlock(start(), "open"), "How is bread made?")
    late = ask(late, "Too late?")
    assert "This app has reached its limit of runs for today." in page(late)
    assert "midnight UTC" in page(late)
    assert late.session_state["session"].started == 0, "a run that did not start is not counted"
