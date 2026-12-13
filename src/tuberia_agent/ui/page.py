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
from tuberia_agent.domain.run import Outcome, RunResult
from tuberia_agent.ports import Researcher
from tuberia_agent.ui.export import file_name, plain, to_markdown
from tuberia_agent.ui.render import (
    LibraryOverview,
    Step,
    brief_html,
    count,
    follow,
    library_html,
    problems_html,
    review_html,
    run_html,
    steps_html,
)

MAX_RUNS = 3
MAX_REQUEST_CHARS = 600
EXAMPLES = (
    "Compare what Karpathy and Kurzgesagt say about letting AI work without supervision.",
    "Prepárame un informe en español sobre Jev: precio, puntos fuertes y fallos.",
    "Explain how lithium batteries lose capacity.",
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
    demo: bool = False


@dataclass
class Finished:
    result: RunResult
    steps: tuple[Step, ...]


@dataclass
class Session:
    session_id: str = field(default_factory=lambda: uuid4().hex)
    unlocked: bool = False
    started: int = 0
    pending: str | None = None
    crashed: bool = False
    finished: list[Finished] = field(default_factory=list)
    opened: int | None = None


def render_page(app: App) -> None:
    st.set_page_config(page_title="TuberIA Research", page_icon=":material/play_circle:")
    st.html(Path(__file__).with_name("style.css"))
    session: Session = st.session_state.setdefault("session", Session())
    if app.demo:
        st.html(
            '<p class="tr-demo"><strong>Demo without a model.</strong> '
            "The steps, the briefs and the verdicts are scripted.</p>"
        )
    view = st.empty()
    if session.pending is not None:
        view.empty()
        _run(app, session)
        return
    with view.container():
        if session.opened is not None:
            _read(app, session, session.finished[session.opened])
        else:
            _ask(app, session)


def _ask(app: App, session: Session) -> None:
    st.html(
        '<header class="tr-page"><h1>TuberIA Research</h1>'
        "<p>Ask for a brief. An AI agent reads a library of AI-written video summaries, has each claim "
        "checked against its evidence, and leaves you a draft to approve or reject.</p></header>"
    )
    _library(app)
    if session.crashed:
        _notice("The run stopped because of an error, and no brief came back.")
    if not app.model_ready:
        _notice(
            "This app has no model key, so it cannot write a brief. "
            "Set OPENROUTER_API_KEY in the environment or the app secrets, then restart it."
        )
    elif app.access_code and not session.unlocked:
        _unlock(app.access_code, session)
    elif session.started >= MAX_RUNS:
        _notice(f"You have used the {MAX_RUNS} runs of this session.")
    else:
        _request_form(app, session)
    if session.finished:
        st.html('<h2 class="tr-page tr-heading">Runs in this session</h2>')
        with st.container(key="finished"):
            for index, item in enumerate(session.finished):
                st.button(
                    _label(item), key=f"open-{index}", type="tertiary", on_click=_open, args=(session, index)
                )


def _library(app: App) -> None:
    try:
        overview = app.library()
    except Exception:
        _log.exception("The library could not be read")
        _notice("The library did not answer, so its contents are not shown. A run may fail too.")
        return
    st.html(library_html(overview))


def _unlock(access_code: str, session: Session) -> None:
    with st.form("access"):
        typed = st.text_input("Access code", type="password", key="access-code")
        if not st.form_submit_button("Continue", type="primary"):
            return
    if hmac.compare_digest(typed.encode(), access_code.encode()):
        session.unlocked = True
        st.rerun()
    _notice("That code is not right. Ask the person who shared this app.")


def _request_form(app: App, session: Session) -> None:
    with st.form("request"):
        question = st.text_area(
            "What should the brief be about?", key="question", max_chars=MAX_REQUEST_CHARS, height=110
        )
        if app.recording:
            st.html(f'<p class="tr-page tr-recording">{_RECORDING_NOTICE[app.recording]}</p>')
        left = MAX_RUNS - session.started
        asked = st.form_submit_button("Write the brief", type="primary")
        st.html(
            f'<p class="tr-page tr-small">{count(left, "run")} left in this session. '
            "Each one can take a few minutes.</p>"
        )
    st.html('<p class="tr-page tr-small">Or start from an example. Choosing one fills in the box.</p>')
    with st.container(key="examples"):
        for text in EXAMPLES:
            st.button(text, type="tertiary", on_click=_fill, args=(text,))
    if asked and not question.strip():
        _notice("Write what the brief should be about first.")
    elif asked:
        session.pending = question.strip()
        st.rerun()


def _fill(text: str) -> None:
    st.session_state["question"] = text


def _open(session: Session, index: int | None) -> None:
    session.opened = index


def _run(app: App, session: Session) -> None:
    """No widget is on screen here: touching one would restart the script and lose the run."""
    question, session.pending, session.crashed = session.pending or "", None, False
    session.started += 1
    st.html(
        '<header class="tr-page"><h1>Working on your brief</h1>'
        f'<p class="tr-request">Request: {esc(question)}</p>'
        '<p class="tr-small">Keep this page open. Closing or reloading it stops the run.</p></header>'
    )
    live = st.empty()
    live.html('<p class="tr-page tr-small">Starting.</p>')
    steps: tuple[Step, ...] = ()
    result: RunResult | None = None
    try:
        for event in app.researcher().run(question, session_id=session.session_id):
            if isinstance(event, RunResult):
                result = event
            else:
                steps = follow(steps, event)
                live.html(steps_html(steps))
    except Exception:
        _log.exception("The run failed")
    if result is None:
        session.crashed = True
    else:
        session.finished.append(Finished(result, steps))
        session.opened = len(session.finished) - 1
    st.rerun()


def _read(app: App, session: Session, item: Finished) -> None:
    result = item.result
    st.button(
        "Back to requests",
        icon=":material/arrow_back:",
        type="tertiary",
        on_click=_open,
        args=(session, None),
    )
    if result.brief is not None:
        if result.outcome is Outcome.SAVED_NOT_COVERED:
            _notice("The agent did not find an answer in the library. The draft lists what is missing.")
        st.html(brief_html(result.brief, trace_url=result.trace_url, usage=result.usage))
        _decide(app, item, result.brief)
        st.download_button(
            "Download as Markdown",
            to_markdown(result.brief, model=app.agent_model, trace_url=result.trace_url, demo=app.demo),
            file_name(result.brief),
            "text/markdown",
            on_click="ignore",
        )
    else:
        _explain_no_brief(result)
    if item.steps:
        st.html(
            f'<details class="tr-page"><summary>What the agent did, in {count(len(item.steps), "step")}'
            f"</summary>{steps_html(item.steps)}</details>"
        )


def _explain_no_brief(result: RunResult) -> None:
    failed = result.outcome is Outcome.CHECK_FAILED
    title = "The draft did not pass its check" if failed else "The run stopped before the brief was ready"
    reason = (
        "Nothing was saved, because these claims are not backed by their evidence. "
        "Ask for something narrower, or try again."
        if failed
        else "Nothing was saved. Ask for something narrower, or try again."
    )
    message = f"<p>{esc(result.message)}</p>" if result.message else ""
    st.html(
        f'<header class="tr-page"><h1>{title}</h1><p class="tr-request">Request: {esc(result.question)}</p>'
        f"{message}<p>{reason}</p></header>"
    )
    if result.report is not None:
        st.html(problems_html(result.report) or "<p></p>")
    st.html(run_html(result.usage, result.trace_url))


def _decide(app: App, item: Finished, brief: Brief) -> None:
    if brief.review is not None:
        return
    if claims := review_html(brief):
        st.html(claims)
    # Enter would press the first button, Approve, also for someone typing why they reject.
    with st.form("review", enter_to_submit=False):
        st.markdown("**Your decision**")
        typed = st.text_input("Note (to reject, say why)", max_chars=500, key=f"note-{brief.brief_id}")
        with st.container(horizontal=True):
            approve = st.form_submit_button("Approve", type="primary")
            reject = st.form_submit_button("Reject")
    if not (approve or reject):
        return
    note = typed.strip()
    if reject and not note:
        _notice("Write a short reason to reject this draft.")
        return
    try:
        reviewed = app.researcher().review(brief.brief_id, approved=approve, note=note)
    except Exception:
        _log.exception("The review failed")
        _notice("Your decision was not recorded. Try again.")
        return
    item.result = item.result.model_copy(update={"brief": reviewed})
    st.rerun()


def _label(item: Finished) -> str:
    """Button labels are read as Markdown."""
    brief = item.result.brief
    return plain(brief.draft.title if brief else f"{item.result.question[:100]} (no brief)")


def _notice(text: str) -> None:
    """Our own alert: Streamlit's are blue, yellow and pink. Takes fixed text only."""
    st.html(f'<p class="tr-page tr-alert" role="alert">{esc(text)}</p>')
