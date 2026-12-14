"""The page: ask, watch, read, decide. All state lives in the Streamlit session."""

import hmac
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from html import escape as esc
from pathlib import Path
from typing import Literal
from uuid import uuid4

import streamlit as st

from tuberia_agent.domain.brief import Brief
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Outcome, RunResult
from tuberia_agent.ports import Researcher
from tuberia_agent.ui.export import file_name, plain, to_markdown
from tuberia_agent.ui.labels import count, language_label, time_label
from tuberia_agent.ui.markup import note_html
from tuberia_agent.ui.overview import LibraryOverview
from tuberia_agent.ui.progress import Step, follow, now_label, seen, steps_html
from tuberia_agent.ui.render import (
    brief_html,
    decided_html,
    decision_html,
    leads_html,
    problems_html,
    run_html,
)
from tuberia_agent.ui.tapes import (
    cited_html,
    library_html,
    no_library_html,
    opening_library_html,
    searched_html,
    tapes,
)

MAX_RUNS = 3
MAX_REQUEST_CHARS = 600
MAX_NOTE_CHARS = 500
BACK = "Back to your runs"


@dataclass(frozen=True)
class Example:
    text: str
    shows: str
    language: Language


EXAMPLES = (
    Example(
        "Compare what Karpathy and Kurzgesagt say about letting AI work without supervision.",
        "Compares two videos",
        Language.ENGLISH,
    ),
    Example(
        "Prepárame un informe en español sobre Jev: precio, puntos fuertes y fallos.",
        "Reports on one video, in Spanish",
        Language.SPANISH,
    ),
    Example(
        "What do the videos recommend eating to control type 2 diabetes?",
        "Shows what happens when the agent finds no answer",
        Language.ENGLISH,
    ),
)

Recording = Literal["public", "private"]
_RECORDING_NOTICE: dict[Recording, str] = {
    "public": "Your question and the whole run will be published: anyone with the link can read them. "
    "Leave out anything personal or confidential.",
    "private": "Your question and the run are recorded privately, for the people who maintain this app.",
}

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class App:
    """Everything the page needs from outside."""

    researcher: Callable[[], Researcher]
    library: Callable[[], LibraryOverview]
    access_code: str | None = None
    model_ready: bool = True
    agent_model: str | None = None
    recording: Recording | None = None
    """Who can read the trace of a run. None when runs are not traced."""
    run_seconds: int | None = None
    """When a run stops by itself. None when the page should not say it."""
    scripted: bool = False
    """A replay of fixed texts for work on the interface. Not the demo, which runs the real agent."""


@dataclass
class Finished:
    result: RunResult
    steps: tuple[Step, ...]
    language: Language

    @property
    def written_in(self) -> Language:
        """The language of the text itself. A text too short to tell is taken to be as requested."""
        brief = self.result.brief
        return (Language.of(brief.draft.prose) if brief else None) or self.language


@dataclass
class Session:
    session_id: str = field(default_factory=lambda: uuid4().hex)
    unlocked: bool = False
    started: int = 0
    question: str = ""
    language: Language | None = None
    pending: str | None = None
    crashed: bool = False
    finished: list[Finished] = field(default_factory=list)
    opened: int | None = None
    library_shown: bool = False
    examples_used: int = 0

    @property
    def runs_left(self) -> int:
        return max(MAX_RUNS - self.started, 0)


def render_page(app: App) -> None:
    st.set_page_config(page_title="TuberIA Research", page_icon=":material/play_circle:", layout="wide")
    here = Path(__file__)
    st.html(here.with_name("style.css"))
    # The only script of the page. It is a fixed file: no text from outside is ever added to it.
    script = here.with_name("page.js").read_text(encoding="utf-8")
    st.html(f"<script>{script}</script>", unsafe_allow_javascript=True)
    session: Session = st.session_state.setdefault("session", Session())
    if app.scripted:
        st.html(
            '<p class="tr-scripted"><strong>Scripted replay without a model.</strong> The steps, the briefs and '
            "the verdicts are scripted. The videos and the passages are real.</p>"
        )
    st.html(
        '<div class="tr-bar"><p class="tr-logo" translate="no"><i aria-hidden="true"></i>'
        "<strong>TuberIA</strong> <span>Research</span></p></div>"
    )
    view = st.empty()
    if session.pending is not None:
        # Not inside `view`: the old widgets would stay on screen, and touching one would stop the run.
        view.empty()
        _run(app, session, session.pending)
        return
    with view.container():
        if session.opened is None:
            _ask(app, session)
        elif (item := session.finished[session.opened]).result.brief is None:
            _stopped(app, session, item)
        else:
            _read(app, session, item, item.result.brief)


def _overview(app: App) -> LibraryOverview | None:
    try:
        return app.library()
    except Exception:
        _log.exception("The library could not be read")
        return None


def _show_library(app: App, session: Session, steps: tuple[Step, ...] = ()) -> None:
    place = st.empty()
    if not session.library_shown:
        # The first visitor after a start waits for it, with the form already in reach.
        place.html(opening_library_html())
    overview = _overview(app)
    session.library_shown = True
    place.html(no_library_html() if overview is None else library_html(overview, tapes(steps)))


# Ask


def _ask(app: App, session: Session) -> None:
    with st.container(key="desk"):
        with st.container(key="left"):
            # A new name moves the page to its top, where an example has just filled the request.
            view = f"{len(session.finished)}-{session.examples_used}"
            st.html(
                f'<h1 class="tr-head" tabindex="-1" data-tr-focus="ask-{view}">What should the brief answer?'
                '</h1><p class="tr-why">An AI agent reads a library of AI-written video summaries, has each '
                "claim checked against its evidence, and leaves you a draft to approve or reject.</p>"
            )
            if session.crashed:
                _notice(
                    "The run stopped because of an error, and no brief came back.",
                    "Your request is still here, so you can send it again." if session.runs_left else "",
                )
            _ask_or_say_why_not(app, session)
            if session.finished:
                _finished_runs(session)
        _show_library(app, session)


def _ask_or_say_why_not(app: App, session: Session) -> None:
    if not app.model_ready:
        _notice(
            "This app has no model key, so it cannot write a brief.",
            "Set OPENROUTER_API_KEY in the environment or the app secrets, then restart it.",
        )
    elif app.access_code and not session.unlocked:
        _unlock(app.access_code, session)
    elif not session.runs_left:
        _notice(f"You have used the {MAX_RUNS} runs of this session.", kind="plain")
    else:
        _request(app, session)


def _finished_runs(session: Session) -> None:
    st.html('<h2 class="tr-sub">Runs in this session</h2>')
    with st.container(key="finished"):
        for index, item in enumerate(session.finished):
            st.button(
                _label(item), key=f"open-{index}", type="tertiary", on_click=_open, args=(session, index)
            )
    st.html(
        '<p class="tr-small tr-quiet">Reloading or closing this page clears this list. '
        "Download what you want to keep.</p>"
    )


def _unlock(access_code: str, session: Session) -> None:
    with st.form("access"):
        typed = st.text_input("Access code", type="password", key="access-code")
        if not st.form_submit_button("Continue", type="primary"):
            return
    if hmac.compare_digest(typed.encode(), access_code.encode()):
        session.unlocked = True
        st.rerun()
    _notice("That code is not right.", "Ask the person who shared this app.")


def _request(app: App, session: Session) -> None:
    """Not a form: a form would keep the chosen language to itself until it is sent."""
    # Streamlit forgets a widget that was not on the last page, so the session remembers what it held.
    st.session_state.setdefault("question", session.question)
    st.session_state.setdefault("language", session.language or _browser_language())
    languages = list(Language)
    with st.container(key="request"):
        session.question = st.text_area(
            "Your request",
            key="question",
            height=136,
            placeholder="Ask about one video, or compare several",
            label_visibility="collapsed",
        )
        with st.container(key="send", horizontal=True, vertical_alignment="center"):
            language = st.selectbox(
                "Write it in", languages, key="language", format_func=language_label, filter_mode=None
            )
            asked = st.button("Write the brief", type="primary")
        session.language = language
        fixed = "This replay has fixed texts, so the language does not change them."
        spoken = f"The brief will be written in {language.english_name}."
        st.html(
            f'<p class="tr-tongue">{fixed if app.scripted else spoken}</p>'
            '<p class="tr-small tr-quiet">It takes a minute or two. You approve or reject the result. '
            f"{count(session.runs_left, 'run')} left in this session.</p>"
        )
        if app.recording:
            st.html(f'<p class="tr-small tr-recording">{_RECORDING_NOTICE[app.recording]}</p>')
        question = session.question.strip()
        if len(question) > MAX_REQUEST_CHARS:
            _too_long("request", question, MAX_REQUEST_CHARS)
        elif asked and not question:
            _notice("Write what the brief should answer first.")
        elif asked:
            session.pending = question
            st.rerun()
    st.html('<h2 class="tr-sub">Try one of these</h2>')
    with st.container(key="examples"):
        for example in EXAMPLES:
            st.button(example.text, type="tertiary", on_click=_fill, args=(session, example))
            st.html(f'<p class="tr-small tr-quiet">{example.shows}</p>')


def _browser_language() -> Language:
    return Language.from_locale(st.context.locale) or Language.ENGLISH


def _fill(session: Session, example: Example) -> None:
    session.examples_used += 1
    st.session_state["question"] = example.text
    st.session_state["language"] = example.language


def _open(session: Session, index: int | None) -> None:
    session.opened = index


def _new(session: Session) -> None:
    session.opened, session.question = None, ""


def _again(session: Session, question: str) -> None:
    session.opened, session.pending = None, question


# Watch


def _run(app: App, session: Session, question: str) -> None:
    """No widget is on screen here: touching one would restart the script and lose the run."""
    language = session.language or Language.ENGLISH
    session.pending, session.crashed = None, False
    session.started += 1
    overview = _overview(app)
    stops = f" so far. Stops by itself at {time_label(app.run_seconds)}." if app.run_seconds else " so far."
    with st.container(key="desk"):
        with st.container(key="left"):
            st.html(
                f'<h1 class="tr-request" tabindex="-1" data-tr-focus="run-{session.started}">'
                f'<span class="tr-sr">Working on: </span>{esc(question)}</h1>'
                '<p class="tr-small tr-quiet"><span data-tr-clock="0" aria-hidden="true">0:00</span>'
                f"{stops} Keep this page open: closing or reloading it stops the run.</p>"
            )
            now = st.empty()
        library = st.empty()
        log = st.empty()

    def draw(steps: tuple[Step, ...], newest: str | None = None) -> None:
        now.html(f'<p class="tr-now-line" data-tr-say="1" aria-hidden="true">{esc(now_label(steps))}</p>')
        log.html(steps_html(steps))
        if overview is None:
            library.html(no_library_html())
        else:
            library.html(library_html(overview, tapes(steps, newest=newest), links=False))

    steps: tuple[Step, ...] = ()
    draw(steps)
    result: RunResult | None = None
    try:
        for event in app.researcher().run(question, session_id=session.session_id, language=language):
            if isinstance(event, RunResult):
                result = event
            else:
                steps = follow(steps, event)
                draw(steps, newest=event.step_id)
    except Exception:
        _log.exception("The run failed")
    if result is None:
        session.crashed = True
    else:
        session.finished.append(Finished(result, steps, language))
        session.opened = len(session.finished) - 1
    st.rerun()


# Read and decide


def _read(app: App, session: Session, item: Finished, brief: Brief) -> None:
    with st.container(key="back"):
        back = "New request" if session.runs_left else BACK
        st.button(back, type="tertiary", on_click=_new, args=(session,), key="new")
    result, language = item.result, item.written_in
    st.html(
        brief_html(
            brief,
            language=language,
            band=_band(app, item, brief),
            steps=steps_html(item.steps),
            trace_url=result.trace_url,
            usage=result.usage,
        )
    )
    with st.container(key="decide"), st.container(key="decide-page"):
        st.html(decision_html(brief, language))
        with st.container(key="verdict"):
            if brief.review is None:
                _decide(app, item, brief)
            else:
                st.html(decided_html(brief))
            with st.container(horizontal=True, vertical_alignment="center"):
                approved = brief.review is not None and brief.review.approved
                if brief.review is not None and not approved and session.runs_left:
                    st.button("Change the request", type="primary", on_click=_open, args=(session, None))
                st.download_button(
                    "Download as Markdown" if approved else "Download the draft as Markdown",
                    to_markdown(
                        brief, model=app.agent_model, trace_url=result.trace_url, scripted=app.scripted
                    ),
                    file_name(brief),
                    "text/markdown",
                    on_click="ignore",
                    type="primary" if approved else "tertiary",
                )


def _band(app: App, item: Finished, brief: Brief) -> str:
    overview = _overview(app)
    if brief.draft.claims:
        return cited_html(brief, overview.chapters if overview else {}, item.steps)
    return searched_html(overview, tapes(item.steps)) if overview else ""


def _decide(app: App, item: Finished, brief: Brief) -> None:
    # Enter would press the first button, Approve, also for someone typing why they reject.
    with st.form("review", enter_to_submit=False, border=False):
        typed = st.text_area("Note (to reject, say why)", height=76, key=f"note-{brief.brief_id}")
        with st.container(horizontal=True):
            approve = st.form_submit_button("Approve brief", type="primary")
            reject = st.form_submit_button("Reject brief")
    if not (approve or reject):
        return
    note = typed.strip()
    if len(note) > MAX_NOTE_CHARS:
        _too_long("note", note, MAX_NOTE_CHARS)
        return
    if reject and not note:
        _notice("Write a short reason to reject this draft.")
        return
    try:
        reviewed = app.researcher().review(brief.brief_id, approved=approve, note=note)
    except Exception:
        _log.exception("The review failed")
        _notice("Your decision was not recorded.", "Try again.")
        return
    item.result = item.result.model_copy(update={"brief": reviewed})
    st.rerun()


# A run that left no brief


def _stopped(app: App, session: Session, item: Finished) -> None:
    result = item.result
    failed = result.outcome is Outcome.CHECK_FAILED
    title = "The draft did not pass its check" if failed else "The run stopped early"
    if not session.runs_left:
        advice = ""
    elif item.steps:
        advice = "Ask for something narrower, or try again."
    else:
        advice = "Try again in a few minutes."
    with st.container(key="desk"):
        with st.container(key="left"):
            st.html(
                f'<h1 class="tr-head" tabindex="-1" data-tr-focus="{esc(result.run_id)}">{title}</h1>'
                f'<p class="tr-why">{esc(result.message or "Nothing was saved.")} {advice}</p>'
                f'<p class="tr-asked">You asked: {esc(result.question)}</p>'
            )
            with st.container(key="next", horizontal=True):
                back = "Change the request" if session.runs_left else BACK
                st.button(back, type="primary", on_click=_open, args=(session, None))
                if session.runs_left:
                    st.button("Run it again", on_click=_again, args=(session, result.question))
            if result.report is not None:
                found = problems_html(result.report, seen(item.steps))
            else:
                matches = seen(step for step in item.steps if step.tool == "search_library")
                found = leads_html(matches.values())
            if item.steps:
                found += (
                    '<details class="tr-made"><summary>What the agent did, in '
                    f"{count(len(item.steps), 'step')}</summary>{run_html(result.usage, result.trace_url)}"
                    f"{steps_html(item.steps)}</details>"
                )
            if found:
                st.html(found)
        _show_library(app, session, item.steps)


def _label(item: Finished) -> str:
    """Button labels are read as Markdown."""
    brief = item.result.brief
    return plain(brief.draft.title if brief else f"{item.result.question[:100]} (no brief)")


def _too_long(name: str, text: str, most: int) -> None:
    """Not `max_chars`: the field would throw away a longer text that someone pastes, and say nothing."""
    _notice(f"Your {name} has {len(text)} characters. Shorten it to {most}.")


def _notice(title: str, text: str = "", *, kind: str = "bad") -> None:
    """Our own alert: Streamlit's have other colours. Takes fixed text only."""
    st.html(note_html(kind, title, text, role="alert"))
