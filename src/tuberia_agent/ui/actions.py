"""Where a person confirms a change to their account, and sees what came of it.

The page only passes the proposal to the desk. The desk sends each one at most once, so pressing twice, a
page that is drawn again and an interrupted page are all safe.
"""

import logging
from collections.abc import Callable
from functools import partial

import streamlit as st

from tuberia_agent.domain.action import ActionResult, ActionStatus, Proposal
from tuberia_agent.domain.evidence import Video
from tuberia_agent.ports import ActionDesk
from tuberia_agent.ui.action_texts import proposal_html, results_html, what_is_left, working_html
from tuberia_agent.ui.markup import note_html
from tuberia_agent.ui.state import Finished, Session

BACK = "Back to your runs"
LOOK_EVERY_SEC = 15
MOST_LOOKS = 16
"""Four minutes. After that the person asks with a button."""

_log = logging.getLogger(__name__)


def proposal_of(item: Finished) -> Proposal | None:
    return item.result.answer if isinstance(item.result.answer, Proposal) else None


# Before


def decide_view(session: Session, item: Finished, proposal: Proposal, desk: ActionDesk | None) -> None:
    """The proposal with Confirm and Cancel, or what came of it."""
    if item.results:
        _results(session, item, proposal, desk)
        return
    rest = what_is_left(None, item.result.message)
    st.html(proposal_html(proposal, question=item.result.question, rest=rest))
    if item.cancelled:
        st.html(note_html("plain", "You cancelled it.", "Nothing changed in your TuberIA.", role="status"))
        _go_on(session, item, change=True)
    elif desk is None:
        told = "Nothing was changed. Connect again, then repeat your request."
        title = "Your TuberIA is not connected any more, so this cannot be confirmed."
        st.html(note_html("plain", title, told, role="alert"))
        _go_on(session, item, change=True)
    else:
        with st.container(key="confirm", horizontal=True, vertical_alignment="center"):
            st.button("Confirm", type="primary", key="confirm-yes", on_click=_confirm, args=(item,))
            st.button("Cancel", key="confirm-no", on_click=_cancel, args=(item, proposal, desk))


def _confirm(item: Finished) -> None:
    if item.open_to_confirm:
        item.confirming = True


def _cancel(item: Finished, proposal: Proposal, desk: ActionDesk) -> None:
    if item.open_to_confirm:
        desk.cancel(proposal.proposal_id)
        item.cancelled = True


# While it happens


def confirming_view(item: Finished, proposal: Proposal, desk: ActionDesk) -> None:
    """Sends it while the page says so. No widget is on screen, so nothing here can be pressed twice."""
    st.html(working_html(proposal))
    # True until the desk says more, also for a browser that comes back when the account is already gone.
    item.results = tuple(
        ActionResult(target=target, status=ActionStatus.UNKNOWN) for target in proposal.targets
    )
    try:
        item.results = desk.confirm(proposal)
    except Exception as error:
        # Only the type: the text could hold something about the account.
        _log.error("A confirmed change gave no result (%s).", type(error).__name__)
    item.confirming = False
    st.rerun()


# After


def ready_result(item: Finished) -> ActionResult | None:
    """The result that brought a summary. The page shows that summary instead of a line about it."""
    return next((result for result in item.results if result.summary), None)


def _results(session: Session, item: Finished, proposal: Proposal, desk: ActionDesk | None) -> None:
    st.html(results_html(proposal, item.results, question=item.result.question))
    waiting = [result for result in item.results if result.status is ActionStatus.PROCESSING]
    again = None
    if waiting and desk:
        by_itself = item.looks < MOST_LOOKS and not any(result.ready_at for result in waiting)
        if by_itself:
            st.html(
                '<p class="tr-small tr-quiet">This page looks again by itself. You can also leave it.</p>'
            )
            _look(item, proposal, desk)
        else:
            again = partial(_check, item, proposal, desk)
            if item.checked:
                st.html(
                    '<p class="tr-small tr-quiet" data-tr-say="1">No news yet. TuberIA is asked at most once '
                    "every two minutes.</p>"
                )
    changed = any(
        result.status in (ActionStatus.FOLLOWED, ActionStatus.ALREADY_FOLLOWED, ActionStatus.PROCESSING)
        for result in item.results
    )
    _go_on(session, item, change=not changed, check=again)


@st.fragment(run_every=LOOK_EVERY_SEC)
def _look(item: Finished, proposal: Proposal, desk: ActionDesk) -> None:
    """Draws nothing. When there is news, or after the last look, the whole page is drawn again."""
    item.looks += 1
    if _look_now(item, proposal, desk) or item.looks >= MOST_LOOKS:
        st.rerun()


def _check(item: Finished, proposal: Proposal, desk: ActionDesk) -> None:
    item.checked = True
    _look_now(item, proposal, desk)


def _look_now(item: Finished, proposal: Proposal, desk: ActionDesk) -> bool:
    """True when something changed. The desk decides whether it is time to ask TuberIA."""
    try:
        results = desk.refresh(proposal.proposal_id)
    except Exception as error:
        _log.error("A summary in progress could not be read (%s).", type(error).__name__)
        return False
    if not results or results == item.results:
        return False
    item.results = results
    return True


def _go_on(
    session: Session, item: Finished, *, change: bool, check: Callable[[], None] | None = None
) -> None:
    go_on(session, item, check=check, also="Change the request" if change else "New request")


def go_on(
    session: Session,
    item: Finished,
    *,
    check: Callable[[], None] | None = None,
    video: Video | None = None,
    also: str = "",
) -> None:
    """What to do next. The field is filled and nothing is sent, because every request uses a run."""
    rest = "" if item.cancelled else what_is_left(proposal_of(item), item.result.message)
    if not session.runs_left:
        rest, video, also = "", None, also and BACK
    if not (check or rest or video or also):
        return
    with st.container(key="go-on", horizontal=True, vertical_alignment="center"):
        if check:
            st.button("Check again", key="go-check", on_click=check, type="primary")
        if rest:
            st.button("Ask for the rest", key="go-rest", on_click=session.ask, args=(rest,), type="primary")
        if video:
            # The link and not the title: a title would reach the agent as the words of the person.
            about = f"Write a brief on the main claims of this video: {video.link()}"
            st.button("Ask about this video", key="go-video", on_click=session.ask, args=(about,))
        if also:
            text = item.result.question if also == "Change the request" else ""
            st.button(also, key="go-also", on_click=session.ask, args=(text,))
