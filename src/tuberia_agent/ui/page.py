"""The page: choose a library, ask, watch, read, decide. All state lives in the Streamlit session."""

import logging
from html import escape as esc
from pathlib import Path

import streamlit as st

from tuberia_agent.budget import Limit
from tuberia_agent.connection import Connection
from tuberia_agent.domain.action import Proposal
from tuberia_agent.domain.answer import LimitTopic, NotAvailable, SummaryView
from tuberia_agent.domain.brief import Brief
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Outcome, RunResult
from tuberia_agent.ui.action_texts import ready_text
from tuberia_agent.ui.actions import BACK, confirming_view, decide_view, go_on, proposal_of, ready_result
from tuberia_agent.ui.answers import Shown, answer_html, not_available_html
from tuberia_agent.ui.connect import connect_button, connect_view, connecting_view, disconnect_button
from tuberia_agent.ui.examples import EXAMPLES, Example, examples_for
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
from tuberia_agent.ui.state import (
    DEMO,
    MAX_RUNS,
    App,
    Asked,
    Finished,
    Recording,
    Session,
    Space,
    current_space,
    space_of,
)
from tuberia_agent.ui.tapes import (
    cited_html,
    library_html,
    library_top_html,
    no_library_html,
    opening_library_html,
    searched_html,
    tapes,
    your_library_html,
)

MAX_REQUEST_CHARS = 600
MAX_NOTE_CHARS = 500

_RECORDING_NOTICE: dict[Recording, str] = {
    "public": "Your question and the whole run will be published: anyone with the link can read them. "
    "Leave out anything personal or confidential.",
    "private": "Your question and the run are recorded privately, for the people who maintain this app.",
}

_LOGO = (
    '<div class="tr-bar"><p class="tr-logo" translate="no"><i aria-hidden="true"></i>'
    "<strong>TuberIA</strong> <span>Research</span></p></div>"
)
_CONNECTED = '<p class="tr-account"><i aria-hidden="true"></i>Connected to your TuberIA</p>'
"""Beside the logo on every page while a key is in use, so the way out is always in reach."""
HOME = "TuberIA Research, start page"

_log = logging.getLogger(__name__)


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
            '<p class="tr-scripted"><strong>Scripted replay without a model.</strong> The steps, their calls '
            "and times, the briefs and the verdicts are scripted. The videos and the passages are real. A "
            "request without a script of its own gets the brief about supervision.</p>"
        )
    connected = bool(app.account and app.account().connection)
    bar = st.empty()
    # A picture first. The buttons come only when nothing runs: touching one during a run would stop it.
    bar.html(f'<div class="tr-masthead">{_LOGO}{_CONNECTED if connected else ""}</div>')
    view = st.empty()
    account = app.account() if app.account else None
    if account and session.offered is not None:
        key, session.offered = session.offered, None
        view.empty()
        connecting_view(session, account, key)
        return
    space = current_space(app, session)
    if session.pending is not None:
        asked, session.pending = session.pending, None
        session.disconnected = False
        session.question = asked.question
        # An account can be gone by now, and its question must not reach the demo, which may be traced.
        if space and space.id == asked.space and _may_start(app, session, space):
            # Not inside `view`: the old widgets would stay on screen, and touching one would stop the run.
            view.empty()
            _run(app, session, space, asked.question)
            return
    item = session.shown
    if item and item.confirming:
        view.empty()
        _confirming(app, item)
        return
    # Only now: during a run or a change, touching a button would restart the script.
    with bar.container(), st.container(key="masthead"):
        with st.container(key="logo"):
            st.html(_LOGO)
            st.button(HOME, key="home", on_click=_go_home, args=(session,))
        if connected:
            with st.container(key="account"):
                st.html(_CONNECTED)
                disconnect_button(app, session)
    with view.container():
        if account and session.connecting:
            connect_view(app, session, account)
        elif item is None:
            _ask(app, session, space)
        elif item.result.brief is not None:
            _read(app, session, item, item.result.brief)
        else:
            _without_a_brief(app, session, item)


def _may_start(app: App, session: Session, space: Space) -> bool:
    """Counts the run. When a limit is reached, the page that asks says which one."""
    return session.runs_left > 0 and (app.budget is None or app.budget.take(space.account) is None)


def _report(space: Space | None, what: str, error: Exception) -> None:
    """An error about an account can hold its titles, so only its type is logged."""
    if space and space.connection:
        _log.error("%s (%s)", what, type(error).__name__)
    else:
        _log.error(what, exc_info=error)


def _overview(space: Space | None) -> LibraryOverview | None:
    if space is None:
        return None
    try:
        return space.library()
    except Exception as error:
        _report(space, "The library could not be read", error)
        return None


def _show_library(app: App, session: Session, space: Space | None) -> None:
    """The panel of the page that asks, with the control that changes the library beside its title."""
    with st.container(key="library"):
        if space is None and app.demo_door is None:
            st.html(your_library_html())
            return
        with st.container(key="library-top", horizontal=True, vertical_alignment="top"):
            top = st.empty()
            if space and app.account and not space.connection:
                connect_button(session, key="connect-quiet", kind="tertiary")
        bars = st.empty()
        if not session.library_shown:
            # The first visitor after a start waits for it, with the form already in reach.
            bars.html(opening_library_html())
        # The library of the demo can be seen before its door is opened.
        overview = _overview(space or Space("", app.researcher, app.library))
        session.library_shown = True
        top.html(library_top_html(overview))
        bars.html(no_library_html() if overview is None else library_html(overview, top=False))


# Ask


def _ask(app: App, session: Session, space: Space | None) -> None:
    with st.container(key="desk"):
        with st.container(key="left"):
            # A new name moves the page to its top, where an example has just filled the request.
            view = f"{space.id if space else 'choose'}-{len(session.finished)}-{session.examples_used}"
            whose, what = "these", "a library of AI-written video summaries"
            connected = ""
            if space and space.connection:
                channels = count(len(space.connection.overview.info.channels), "channel")
                whose, what = "your", "your summaries"
                connected = f'<span data-tr-say="1">Connected to your TuberIA, with {channels}.</span> '
            st.html(
                f'<h1 class="tr-head" tabindex="-1" data-tr-focus="ask-{view}">What do you need from {whose} '
                f'videos?</h1><p class="tr-why">{connected}An AI agent looks things up in {what}, or '
                "writes you a brief: each claim checked against its evidence, for you to approve or reject."
                "</p>"
            )
            if session.crashed:
                _notice(
                    "The run stopped because of an error, and nothing came back.",
                    "Your request is still here, so you can send it again." if session.runs_left else "",
                )
            if session.disconnected:
                _notice(
                    "Disconnected. This page no longer holds your key.",
                    "To stop the key working anywhere, delete it in TuberIA, under Settings, Developer.",
                    kind="plain",
                )
            if session.connected and not (space and space.connection):
                _notice(
                    "The connection to your TuberIA ended, so your key was forgotten.",
                    "Connect again to go on. The runs below can still be read." if session.finished else "",
                    kind="plain",
                )
            if not app.model_ready:
                _notice(
                    "This app has no model key, so it cannot answer.",
                    "Set OPENROUTER_API_KEY in the environment or the app secrets, then restart it.",
                )
            elif space is None:
                _choose(app, session)
            else:
                _ask_or_say_why_not(app, session, space)
            if session.finished:
                _finished_runs(session, space)
        _show_library(app, session, space)


def _choose(app: App, session: Session) -> None:
    """The two ways in. Nothing here hides the library or what can be asked."""
    with st.container(key="ways"):
        if app.demo_door:
            with st.container(key="way-demo"):
                st.html(
                    '<h2 class="tr-sub">Try the demo</h2><p>The library you see here. Nothing to connect, '
                    "but you need the code from the person who shared this app.</p>"
                )
                if app.demo_door.ask():
                    session.demo_opened = True
                    st.rerun()
        if app.account:
            with st.container(key="way-account"):
                other = "Or use" if app.demo_door else "Use"
                st.html(
                    f'<h2 class="tr-sub">{other} your own library</h2><p>The channels you follow on TuberIA '
                    "and their summaries. You need a TuberIA key, and no code.</p>"
                )
                connect_button(session, key="connect", kind="secondary" if app.demo_door else "primary")
    if app.demo_door:
        asked = "".join(f"<li>{esc(one.text)}<span>{esc(one.shows)}</span></li>" for one in EXAMPLES)
        st.html(f'<h2 class="tr-sub">What you can ask in the demo</h2><ul class="tr-asks">{asked}</ul>')


def _ask_or_say_why_not(app: App, session: Session, space: Space) -> None:
    limit = app.budget.reached(space.account) if app.budget else None
    empty = space.connection is not None and not space.connection.overview.videos
    if empty and space.connection and not space.desk:
        follows = space.connection.overview.info.channels
        _notice(
            "Your TuberIA has no summaries to read yet.",
            "Connect again when the first ones are ready."
            if follows
            else "You do not follow any channel. Follow one in TuberIA, then connect again.",
            kind="plain",
        )
    elif not session.runs_left:
        _notice(
            f"You have used the {MAX_RUNS} runs of this session.",
            "Download what you want to keep, then reload the page to start again.",
            kind="plain",
        )
    elif limit:
        who = "This app has" if limit is Limit.APP else "Your TuberIA key has"
        told = f"{who} reached its limit of runs for today."
        _notice(told, "It starts again at midnight UTC.", kind="plain")
    else:
        if empty:
            _notice(
                "Your TuberIA has no summaries to read yet.",
                "You can already follow a channel or summarize a video.",
                kind="plain",
            )
        _request(app, session, space)


def _finished_runs(session: Session, space: Space | None) -> None:
    st.html('<h2 class="tr-sub">Runs in this session</h2>')
    with st.container(key="finished"):
        for index, item in enumerate(session.finished):
            st.button(
                _label(item), key=f"open-{index}", type="tertiary", on_click=_open, args=(session, index)
            )
    account = space is not None and space.connection is not None
    ways = "Reloading the page or disconnecting" if account else "Reloading or closing this page"
    st.html(f'<p class="tr-small tr-quiet">{ways} clears this list. Download what you want to keep.</p>')


def _request(app: App, session: Session, space: Space) -> None:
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
            placeholder="Ask, look something up, or name a channel to follow"
            if space.desk
            else "Ask, compare, or look something up",
            label_visibility="collapsed",
        )
        with st.container(key="send", horizontal=True, vertical_alignment="center"):
            language = st.selectbox(
                "Answer in", languages, key="language", format_func=language_label, filter_mode=None
            )
            # Named after the library, so a click made for one is not taken as a click for another.
            asked = st.button("Send the request", type="primary", key=f"write-{space.id}")
        session.language = language
        fixed = "This replay has fixed texts, so the language does not change them."
        spoken = (
            f"Briefs and answers will be in {language.english_name}. Lists and summaries stay as they are in "
            "the library."
        )
        left = min(session.runs_left, app.budget.left(space.account)) if app.budget else session.runs_left
        st.html(
            f'<p class="tr-tongue">{fixed if app.scripted else spoken}</p>'
            '<p class="tr-small tr-quiet">A brief takes a minute or two. '
            f"{count(left, 'run')} left in this session.</p>"
        )
        if space.connection:
            st.html(f'<p class="tr-small tr-recording">{_account_notice(space.connection)}</p>')
        elif app.recording:
            st.html(f'<p class="tr-small tr-recording">{_RECORDING_NOTICE[app.recording]}</p>')
        question = session.question.strip()
        if len(question) > MAX_REQUEST_CHARS:
            _too_long("request", question, MAX_REQUEST_CHARS)
        elif asked and not question:
            _notice("Write your request first.")
        elif asked:
            session.pending = Asked(question, space.id)
            st.rerun()
    st.html('<h2 class="tr-sub">Try one of these</h2>')
    with st.container(key="examples"):
        for example in examples_for(space):
            st.button(example.text, type="tertiary", on_click=_fill, args=(session, example))
            st.html(f'<p class="tr-small tr-quiet">{example.shows}</p>')


def _account_notice(connection: Connection) -> str:
    told = (
        "This run is not recorded. Your question and the passages the agent reads go to AI models through "
        "OpenRouter."
    )
    if not connection.by_meaning:
        told += (
            " Search by meaning did not answer for your account, so the agent may have only search by words. "
            "Each search says so."
        )
    return told


def _browser_language() -> Language:
    return Language.from_locale(st.context.locale) or Language.ENGLISH


def _fill(session: Session, example: Example) -> None:
    session.examples_used += 1
    st.session_state["question"] = example.fills or example.text
    if example.language:
        st.session_state["language"] = example.language


def _open(session: Session, index: int | None) -> None:
    session.opened = index


def _go_home(session: Session) -> None:
    """Not a link: loading the page again would forget the code, the key and the runs."""
    session.opened, session.connecting, session.refused = None, False, None


def _again(session: Session, item: Finished) -> None:
    session.opened, session.pending = None, Asked(item.result.question, item.space)


# Watch


def _run(app: App, session: Session, space: Space, question: str) -> None:
    """No widget is on screen here: touching one would restart the script and lose the run."""
    language = session.language or Language.ENGLISH
    session.crashed = False
    session.started += 1
    overview = _overview(space)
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
        for event in space.researcher().run(question, session_id=session.session_id, language=language):
            if isinstance(event, RunResult):
                result = event
            else:
                steps = follow(steps, event)
                draw(steps, newest=event.step_id)
    except Exception as error:
        _report(space, "The run failed", error)
    if result is None:
        session.crashed = True
    else:
        session.finished.append(Finished(result, steps, language, space.id))
        session.opened = len(session.finished) - 1
    st.rerun()


# Read and decide


def _back(session: Session) -> None:
    with st.container(key="back"):
        back = "New request" if session.runs_left else BACK
        st.button(back, type="tertiary", on_click=session.ask, args=("",), key="new")


def _read(app: App, session: Session, item: Finished, brief: Brief) -> None:
    _back(session)
    result, language = item.result, item.written_in
    st.html(
        brief_html(
            brief,
            language=language,
            band=_band(app, item, brief),
            steps=steps_html(item.steps, finished=True),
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
    overview = _overview(space_of(app, item))
    if brief.draft.claims:
        return cited_html(brief, overview.chapters if overview else {}, item.steps)
    return searched_html(overview, tapes(item.steps)) if overview else ""


def _decide(app: App, item: Finished, brief: Brief) -> None:
    space = space_of(app, item)
    if space is None:
        _notice(
            "Your TuberIA is not connected any more, so this draft cannot be approved or rejected.",
            "You can still read it and download it.",
            kind="plain",
        )
        return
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
        reviewed = space.researcher().review(brief.brief_id, approved=approve, note=note)
    except Exception as error:
        _report(space, "The review failed", error)
        _notice("Your decision was not recorded.", "Try again.")
        return
    item.result = item.result.model_copy(update={"brief": reviewed})
    st.rerun()


# An answer that is not a brief


def _without_a_brief(app: App, session: Session, item: Finished) -> None:
    answer = item.result.answer
    if answer is None:
        _stopped(app, session, item)
    elif isinstance(answer, Proposal):
        if (made := ready_result(item)) and made.summary:
            note = note_html("good", "The summary is ready.", ready_text(made), role="status")
            _answered(app, session, item, SummaryView(summary=made.summary), note)
            return
        with st.container(key="desk"):
            with st.container(key="left"):
                space = space_of(app, item)
                decide_view(session, item, answer, space.desk if space else None)
            _library_beside(app, item)
    elif isinstance(answer, NotAvailable):
        _not_available(app, session, item, answer)
    else:
        _answered(app, session, item, answer)


def _confirming(app: App, item: Finished) -> None:
    space, proposal = space_of(app, item), proposal_of(item)
    if proposal is None or space is None or space.desk is None:
        # The account ended after the click. Without results nothing was sent, and the page says so.
        item.confirming = False
        st.rerun()
        return
    with st.container(key="desk"):
        left = st.container(key="left")
        _library_beside(app, item)
        with left:  # last, because it waits for TuberIA and then draws the page again
            confirming_view(item, proposal, space.desk)


def _answered(app: App, session: Session, item: Finished, answer: Shown, note: str = "") -> None:
    _back(session)
    overview = _overview(space_of(app, item))
    st.html(
        answer_html(
            answer,
            question=item.result.question,
            run_id=f"{item.result.run_id}{'-made' if note else ''}",
            connected=item.space != DEMO,
            chapters=overview.chapters if overview else None,
            note=note,
            made=_how_it_went(item),
        )
    )
    with st.container(key="after"):
        go_on(session, item, video=answer.summary.video if isinstance(answer, SummaryView) else None)


def _not_available(app: App, session: Session, item: Finished, answer: NotAvailable) -> None:
    with st.container(key="desk"):
        with st.container(key="left"):
            st.html(not_available_html(answer, question=item.result.question, run_id=item.result.run_id))
            if answer.topic is LimitTopic.NEEDS_ACCOUNT and app.account:
                connect_button(session, key="connect-for-this", kind="primary")
            go_on(session, item, also="Change the request")
        _library_beside(app, item)


def _library_beside(app: App, item: Finished) -> None:
    with st.container(key="library"):
        overview = _overview(space_of(app, item))
        st.html(library_html(overview, tapes(item.steps)) if overview else your_library_html())


def _how_it_went(item: Finished) -> tuple[str, str]:
    """A label and the steps of the run. Both are empty when there were none."""
    if not item.steps:
        return "", ""
    result = item.result
    steps = f"{run_html(result.usage, result.trace_url)}{steps_html(item.steps, finished=True)}"
    return f"What the agent did, in {count(len(item.steps), 'step')}", steps


# A run that left nothing


def _stopped(app: App, session: Session, item: Finished) -> None:
    result = item.result
    failed = result.outcome is Outcome.CHECK_FAILED
    title = "The draft did not pass its check" if failed else "The run stopped early"
    if not session.runs_left:
        advice = ""
    elif item.steps:
        advice = "Ask for something narrower, or try again."
    else:
        advice = "If it happens again, tell the person who runs this app."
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
                    st.button("Run it again", on_click=_again, args=(session, item))
            if result.report is not None:
                found = problems_html(result.report, seen(item.steps))
            else:
                matches = seen(step for step in item.steps if step.tool == "search_library")
                found = leads_html(matches.values())
            label, steps = _how_it_went(item)
            if steps:
                found += f'<details class="tr-made"><summary>{label}</summary>{steps}</details>'
            if found:
                st.html(found)
        with st.container(key="library"):
            overview = _overview(space_of(app, item))
            if overview:
                st.html(library_html(overview, tapes(item.steps)))


def _label(item: Finished) -> str:
    """Button labels are read as Markdown."""
    brief, asked = item.result.brief, item.result.question[:100]
    if brief:
        return plain(brief.draft.title)
    if proposal_of(item):
        state = "confirmed" if item.results else "cancelled" if item.cancelled else "not confirmed"
        return plain(f"{asked} ({state})")
    return plain(asked if item.result.answer else f"{asked} (no brief)")


def _too_long(name: str, text: str, most: int) -> None:
    """Not `max_chars`: the field would throw away a longer text that someone pastes, and say nothing."""
    _notice(f"Your {name} has {len(text)} characters. Shorten it to {most}.")


def _notice(title: str, text: str = "", *, kind: str = "bad") -> None:
    """Our own alert: Streamlit's have other colours. Takes fixed text only."""
    st.html(note_html(kind, title, text, role="alert"))
