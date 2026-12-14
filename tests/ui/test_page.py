"""Flows through the real page with scripted researchers."""

import re
import sys
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from tuberia_agent.config import Settings
from tuberia_agent.domain.brief import Brief
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Outcome, RunEvent, RunResult
from tuberia_agent.ui.overview import LibraryOverview
from tuberia_agent.ui.page import EXAMPLES
from tuberia_agent.ui.scripted import ScriptedResearcher
from tuberia_agent.ui.snapshot import snapshot_overview
from tuberia_agent.ui.tapes import opening_library_html

ROOT = Path(__file__).parents[2]
ENTRY = str(ROOT / "streamlit_app.py")
DATA = ROOT / "data"
OVERSIGHT = "What do Karpathy and Kurzgesagt say about supervision?"


class Spy(ScriptedResearcher):
    def __init__(self) -> None:
        super().__init__(DATA, pause=0)
        self.questions: list[str] = []
        self.languages: list[Language | None] = []
        self.sessions: set[str] = set()
        self.decisions: list[tuple[bool, str]] = []
        self.review_fails = False

    def run(self, question: str, *, session_id: str, language: Language | None = None) -> Iterator[RunEvent]:
        self.questions.append(question)
        self.languages.append(language)
        self.sessions.add(session_id)
        yield from super().run(question, session_id=session_id, language=language)

    def review(self, brief_id: str, *, approved: bool, note: str = "") -> Brief:
        if self.review_fails:
            raise ConnectionError("secret detail")
        self.decisions.append((approved, note))
        return super().review(brief_id, approved=approved, note=note)


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Spy:
    """The real entry point, with a fake bootstrap module and no .env in sight."""
    researcher = Spy()

    def describe_snapshot(settings: Settings) -> LibraryOverview:
        return replace(snapshot_overview(DATA), chapters={})

    fake: Any = ModuleType("tuberia_agent.bootstrap")
    fake.build_researcher = lambda settings: researcher
    fake.describe_snapshot = describe_snapshot
    monkeypatch.setitem(sys.modules, "tuberia_agent.bootstrap", fake)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TUBERIA_UI_SCRIPTED", raising=False)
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
    assert not at.error
    return at


def page(at: AppTest) -> str:
    """What our own HTML says, without the style and the script."""
    return "\n".join(item.value for item in at.html if not item.value.startswith(("<style", "<script")))


def press(at: AppTest, label: str) -> AppTest:
    at = next(button for button in at.button if button.label == label).click().run()
    assert not at.exception
    assert not at.error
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
    at = press(at, EXAMPLES[1].text)
    assert at.text_area(key="question").value == EXAMPLES[1].text
    assert spy.questions == []


def test_an_empty_request_does_not_start_a_run(spy: Spy) -> None:
    at = ask(start(), "   ")
    assert "Write what the brief should answer first." in page(at)
    assert spy.questions == []


def test_a_long_request_is_kept_and_not_sent(spy: Spy) -> None:
    """Streamlit's own limit throws a longer pasted text away without a word."""
    at = start()
    assert at.text_area(key="question").max_chars == 0
    at = ask(at, "a" * 601)
    assert "Your request has 601 characters. Shorten it to 600." in page(at)
    assert at.text_area(key="question").value == "a" * 601
    assert spy.questions == []
    ask(at, "a" * 600)
    assert spy.questions == ["a" * 600]


def test_a_long_note_is_kept_and_not_recorded(spy: Spy) -> None:
    at = ask(start(), OVERSIGHT)
    at.text_area[0].input("b" * 501)
    at = press(at, "Reject brief")
    assert "Your note has 501 characters. Shorten it to 500." in page(at)
    assert at.text_area[0].value == "b" * 501
    assert spy.decisions == []


def test_ask_read_and_approve(spy: Spy) -> None:
    at = ask(start(), OVERSIGHT)
    assert spy.questions == [OVERSIGHT]
    assert "Draft, not reviewed" in page(at)
    assert "Searched the library" in page(at)
    assert len(at.download_button) == 1
    at.text_area[0].input("Good enough")
    at = press(at, "Approve brief")
    assert spy.decisions == [(True, "Good enough")]
    assert "Approved on" in page(at)
    assert "Approve brief" not in labels(at)
    at = press(at, "New request")
    assert "Letting AI work without supervision: Karpathy and Kurzgesagt" in labels(at)


def test_approving_needs_no_note(spy: Spy) -> None:
    press(ask(start(), OVERSIGHT), "Approve brief")
    assert spy.decisions == [(True, "")]


def test_rejecting_needs_a_reason(spy: Spy) -> None:
    at = press(ask(start(), OVERSIGHT), "Reject brief")
    assert spy.decisions == []
    assert "Write a short reason" in page(at)
    at.text_area[0].input("The second claim is too strong")
    at = press(at, "Reject brief")
    assert spy.decisions == [(False, "The second claim is too strong")]
    assert "Rejected on" in page(at)
    assert "The second claim is too strong" in page(at)


def test_the_review_shows_the_least_certain_claims_until_it_is_done(spy: Spy) -> None:
    at = ask(start(), OVERSIGHT)
    assert "Least certain claims first." in page(at)
    at = press(at, "Approve brief")
    assert "Least certain claims first." not in page(at)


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
    at = press(ask(start(), OVERSIGHT), "Approve brief")
    assert "not recorded" in page(at)
    assert "secret detail" not in page(at)
    assert "Approve brief" in labels(at)


def test_not_covered(spy: Spy) -> None:
    at = ask(start(), "What should I eat to control type 2 diabetes?")
    assert "did not find an answer" in page(at)
    assert "What the agent did not find" in page(at)
    assert "Approve brief" in labels(at)


def test_check_failed_shows_the_claims_and_offers_no_decision(spy: Spy) -> None:
    at = ask(start(), "unchecked")
    assert "did not pass its check" in page(at)
    assert "Some claims did not pass the check, so nothing was saved." in page(at)
    assert "The agent was told: Remove the part of this claim that the evidence does not state." in page(at)
    assert "Approve brief" not in labels(at)
    assert len(at.download_button) == 0


def test_incomplete(spy: Spy) -> None:
    at = ask(start(), "incomplete")
    assert "The run stopped early" in page(at)
    assert "limit of 16 model calls" in page(at)


def test_a_run_without_steps_does_not_list_them(spy: Spy, monkeypatch: pytest.MonkeyPatch) -> None:
    def unreachable(question: str, **_: object) -> Iterator[RunEvent]:
        yield RunResult(run_id="r", question=question, outcome=Outcome.INCOMPLETE, message="No library.")

    monkeypatch.setattr(spy, "run", unreachable)
    text = page(ask(start(), OVERSIGHT))
    assert "No library. Try again in a few minutes." in text
    assert "narrower" not in text
    assert "What the agent did" not in text


def test_a_crash_says_so_without_details(spy: Spy) -> None:
    at = ask(start(), "crash")
    assert "no brief came back" in page(at)
    assert "scripted failure" not in page(at)
    assert "Write the brief" in labels(at)


def test_three_runs_per_session(spy: Spy) -> None:
    at = start()
    for back in ("New request", "New request", "Back to your runs"):
        at = press(ask(at, OVERSIGHT), back)
    assert "Write the brief" not in labels(at)
    assert "used the 3 runs" in page(at)
    assert len(spy.sessions) == 1


def test_nothing_offers_a_request_when_the_runs_are_used(spy: Spy) -> None:
    at = press(ask(start(), "incomplete"), "Run it again")
    at = press(at, "Run it again")
    assert "Change the request" not in labels(at)
    assert "narrower" not in page(at)
    at = press(at, "Back to your runs")
    assert "used the 3 runs" in page(at)


def test_a_used_up_brief_leads_back_to_the_runs(spy: Spy) -> None:
    at = start()
    for _ in range(2):
        at = press(ask(at, OVERSIGHT), "New request")
    at = press(ask(at, OVERSIGHT), "Reject brief")
    assert "New request" not in labels(at)
    at.text_area[0].input("Too short")
    at = press(at, "Reject brief")
    assert "Change the request" not in labels(at)
    at = press(at, "Back to your runs")
    assert "Letting AI work without supervision: Karpathy and Kurzgesagt" in labels(at)
    assert "Reloading or closing this page clears this list" in page(at)


def test_a_crash_in_the_last_run_does_not_offer_to_send_it_again(spy: Spy) -> None:
    at = ask(ask(ask(start(), "crash"), "crash"), "crash")
    assert "no brief came back" in page(at)
    assert "send it again" not in page(at)
    assert "used the 3 runs" in page(at)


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

    monkeypatch.setattr(sys.modules["tuberia_agent.bootstrap"], "describe_snapshot", broken)
    at = start()
    assert "did not answer" in page(at)
    assert "secret detail" not in page(at)
    assert "Write the brief" in labels(at)


def test_the_library_is_not_blanked_when_the_page_is_drawn_again(
    spy: Spy, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[bool] = []

    def opening() -> str:
        opened.append(True)
        return opening_library_html()

    monkeypatch.setattr("tuberia_agent.ui.page.opening_library_html", opening)
    at = start()
    at.selectbox(key="language").select(Language.FRENCH).run()
    assert opened == [True]


def test_an_example_brings_the_request_back_into_view(spy: Spy) -> None:
    def view(at: AppTest) -> str:
        return re.findall(r'data-tr-focus="([^"]+)"', page(at))[0]

    at = start()
    before = view(at)
    at = press(at, EXAMPLES[0].text)
    assert view(at) != before, "the script moves to a heading with a new name"
    after = view(at)
    assert view(at.selectbox(key="language").select(Language.FRENCH).run()) == after


def test_an_unexpected_error_shows_no_traceback(spy: Spy, monkeypatch: pytest.MonkeyPatch) -> None:
    """Community Cloud overrides `showErrorDetails`, so the entry point has to catch it."""
    monkeypatch.setenv("JUDGE_THRESHOLD", "secret detail")
    at = AppTest.from_file(ENTRY, default_timeout=20).run()
    assert not at.exception
    assert [item.value for item in at.error] == ["This page could not be shown. Reload it to try again."]


def test_the_scripted_replay_is_explicit_and_labelled(spy: Spy, monkeypatch: pytest.MonkeyPatch) -> None:
    assert "Scripted replay without a model" not in page(start())
    monkeypatch.setenv("TUBERIA_UI_SCRIPTED", "1")
    monkeypatch.delenv("OPENROUTER_API_KEY")
    at = start()
    assert "Scripted replay without a model" in page(at)
    assert "Write the brief" in labels(at)


def test_the_brief_is_written_in_the_language_shown(spy: Spy) -> None:
    at = start()
    assert at.selectbox(key="language").value is Language.ENGLISH
    assert "The brief will be written in English." in page(at)
    at = at.selectbox(key="language").select(Language.FRENCH).run()
    assert "The brief will be written in French." in page(at)
    ask(at, OVERSIGHT)
    assert spy.languages == [Language.FRENCH]


def test_the_languages_have_a_flag_and_their_own_name(spy: Spy) -> None:
    assert start().selectbox(key="language").options == [
        "🇬🇧 English",
        "🇪🇸 Español",
        "🇧🇷 Português",
        "🇫🇷 Français",
        "🇩🇪 Deutsch",
        "🇮🇹 Italiano",
    ]


@pytest.mark.parametrize(
    ("locale", "language"),
    [("es-MX", Language.SPANISH), ("pt-PT", Language.PORTUGUESE), ("ja-JP", Language.ENGLISH)],
)
def test_the_language_starts_as_the_browser_speaks(
    spy: Spy, monkeypatch: pytest.MonkeyPatch, locale: str, language: Language
) -> None:
    monkeypatch.setattr(type(st.context), "locale", property(lambda self: locale))
    assert start().selectbox(key="language").value is language


def test_an_example_sets_its_language_and_the_choice_is_remembered(spy: Spy) -> None:
    at = press(start(), EXAMPLES[1].text)
    assert at.selectbox(key="language").value is Language.SPANISH
    at = press(at, "Write the brief")
    assert spy.languages == [Language.SPANISH]
    assert "Written in 🇪🇸 Español" in page(at)
    at = press(at, "New request")
    assert at.selectbox(key="language").value is Language.SPANISH
    assert at.text_area(key="question").value == ""


def test_the_result_says_the_language_of_its_text(spy: Spy) -> None:
    """The scripted brief is in English whatever was asked, so the page must not repeat the request."""
    at = start().selectbox(key="language").select(Language.GERMAN).run()
    assert "Written in 🇬🇧 English" in page(ask(at, OVERSIGHT))


def test_a_crash_keeps_the_request_and_its_language(spy: Spy) -> None:
    at = start().selectbox(key="language").select(Language.ITALIAN).run()
    at = ask(at, "crash")
    assert at.text_area(key="question").value == "crash"
    assert at.selectbox(key="language").value is Language.ITALIAN


def test_a_failed_claim_is_shown_with_the_passages_it_cites(spy: Spy) -> None:
    text = page(ask(start(), "unchecked"))
    assert "1 of 4 claims did not hold" in text
    assert "adjustable user control" in text
    assert "&amp;t=1133s" in text


def test_a_stopped_run_can_be_changed_or_run_again(spy: Spy) -> None:
    at = press(ask(start(), "incomplete"), "Run it again")
    assert spy.questions == ["incomplete", "incomplete"]
    at = press(at, "Change the request")
    assert at.text_area(key="question").value == "incomplete"
    at = press(at, "Write the brief")
    assert "Run it again" not in labels(at), "three runs are used"


def test_a_brief_shows_where_it_is_said_and_one_without_claims_what_was_searched(spy: Spy) -> None:
    cited = page(ask(start(), OVERSIGHT))
    assert "Where it is said" in cited
    assert 'href="#claim-1"' in cited
    searched = page(ask(start(), "diabetes"))
    assert "What was searched" in searched
    assert "tr-rest" not in searched


def test_the_bars_are_cut_where_chapters_change(spy: Spy, monkeypatch: pytest.MonkeyPatch) -> None:
    assert "cut where its chapters change" not in page(start()), "there are no files in this folder"
    st.cache_resource.clear()
    monkeypatch.setenv("DATA_DIR", str(DATA))
    assert "cut where its chapters change" in page(start())


def test_the_only_script_is_the_fixed_file(spy: Spy) -> None:
    at = ask(start(), "<script>alert(1)</script>")
    scripts = [item.value for item in at.html if "<script" in item.value]
    fixed = (ROOT / "src/tuberia_agent/ui/page.js").read_text(encoding="utf-8")
    assert scripts == [f"<script>{fixed}</script>"]
