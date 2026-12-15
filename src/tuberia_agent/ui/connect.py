"""The part of the page where a visitor connects their own TuberIA account, and leaves it."""

import logging
from html import escape as esc
from typing import Literal

import streamlit as st
from pydantic import SecretStr

from tuberia_agent.connection import Account, ConnectionRefused, Reason
from tuberia_agent.ui.labels import (
    FOLLOW_CHANNELS,
    READ_CHANNELS,
    READ_SUMMARIES,
    SUMMARIZE_VIDEOS,
    count,
)
from tuberia_agent.ui.markup import note_html
from tuberia_agent.ui.state import DEMO, App, Session, demo_is_open
from tuberia_agent.ui.tapes import opening_library_html, your_library_html

CONNECT = "Connect your TuberIA"

_log = logging.getLogger(__name__)

_REFUSALS = {
    Reason.NOT_A_KEY: (
        "That is not a TuberIA key.",
        "A key starts with tbr_live_. Copy it whole. Nothing was sent.",
    ),
    Reason.WRONG_KEY: (
        "TuberIA did not accept that key.",
        "It may be incomplete or deleted. Create a new one under Settings, Developer.",
    ),
    Reason.MISSING_CHANNELS: (
        "That key cannot read your channels.",
        f"Create another one with “{READ_CHANNELS}” and “{READ_SUMMARIES}” ticked.",
    ),
    Reason.MISSING_SUMMARIES: (
        "That key cannot read your summaries.",
        f"Create another one with “{READ_CHANNELS}” and “{READ_SUMMARIES}” ticked.",
    ),
    Reason.NO_PLAN: (
        "Your TuberIA plan does not let this key connect.",
        "The account needs a plan with MCP access, and no more keys than the plan allows.",
    ),
    Reason.RATE_LIMITED: (
        "TuberIA is receiving too many requests from this key.",
        "Wait a minute and try again.",
    ),
    Reason.UNREACHABLE: (
        "TuberIA cannot be reached right now.",
        "It may be down, or not open to the public yet. Your key may be fine. Try again later.",
    ),
}


def connect_button(
    session: Session, *, key: str, kind: Literal["primary", "secondary", "tertiary"] = "secondary"
) -> None:
    st.button(CONNECT, key=key, type=kind, on_click=_open, args=(session,))


def disconnect_button(app: App, session: Session) -> None:
    if app.account:
        st.button(
            "Disconnect",
            key="disconnect",
            type="tertiary",
            help="Forgets your key here and the runs on your library",
            on_click=_disconnect,
            args=(app.account(), session),
        )


def _open(session: Session) -> None:
    session.connecting, session.refused = True, None


def _back(session: Session) -> None:
    session.connecting, session.refused = False, None


def _disconnect(account: Account, session: Session) -> None:
    account.disconnect()
    session.connected, session.opened, session.question = None, None, ""
    session.connecting, session.disconnected = False, True
    session.finished = [item for item in session.finished if item.space == DEMO]
    st.session_state.pop("question", None)


def _field(session: Session) -> str:
    """A new name for each try. The browser keeps what was typed in a field for as long as its name lives."""
    return f"tuberia-key-{session.offers}"


def _offer(session: Session) -> None:
    """Runs before the page is drawn again, so the key leaves the state of the field before anything else."""
    if (field := _field(session)) not in st.session_state:
        return  # The second half of a double click. The first one took the key.
    session.offered = SecretStr(st.session_state.pop(field))
    session.offers += 1


def connect_view(app: App, session: Session, account: Account) -> None:
    """What will happen to the key and to the data, and then the field."""
    with st.container(key="desk"):
        with st.container(key="left"):
            back = "Back to the demo" if demo_is_open(app, session) else "Back"
            st.button(back, type="tertiary", on_click=_back, args=(session,), key="leave-connect")
            # A new name after each try moves the page to its top, where the reason is.
            tried = session.offers
            st.html(f'<h1 class="tr-head" tabindex="-1" data-tr-focus="connect-{tried}">{CONNECT}</h1>')
            if session.refused:
                _refusal(session.refused)
            st.html(_how_html(account.host, account.changes))
            with st.form("connect", border=False):
                st.text_input("TuberIA key", type="password", key=_field(session), autocomplete="off")
                st.form_submit_button("Connect", type="primary", on_click=_offer, args=(session,))
        with st.container(key="library"):
            st.html(your_library_html())


def _how_html(host: str, changes: bool) -> str:
    for_changes = (
        f"Tick <b>{FOLLOW_CHANNELS}</b> only if you want to follow channels from here, and "
        f"<b>{SUMMARIZE_VIDEOS}</b> only to summarize new videos. You confirm each change before it happens.",
    )
    steps = (
        "In TuberIA, open Settings, then Developer, and choose Create API key. You need a plan with MCP "
        "access, such as Pro or Power.",
        f"Under Permissions, tick <b>{READ_SUMMARIES}</b> and <b>{READ_CHANNELS}</b>. Those two are "
        "enough to research, and with them nothing in your account can change.",
        *(for_changes if changes else ()),
        "Copy the key and paste it below. To change its permissions later, create a new one.",
    )
    facts = (
        f"Your key goes to the server of this app, which sends it only to {esc(host)}. It is kept in memory. "
        "Reloading the page or disconnecting forgets it.",
        "Your questions, and the passages the agent reads, go to AI models through OpenRouter.",
        "If you ask for a quick answer, TuberIA writes it. It counts as one of your questions of the day.",
        "Runs on your library are not recorded, and their briefs are not stored. Download the ones you want.",
    )
    return (
        '<p class="tr-why">The agent will research the channels you follow and their summaries.</p>'
        f'<ol class="tr-how">{_items(steps)}</ol>'
        f'<h2 class="tr-sub">Before you connect</h2><ul class="tr-facts">{_items(facts)}</ul>'
    )


def _items(texts: tuple[str, ...]) -> str:
    return "".join(f"<li>{text}</li>" for text in texts)


def _refusal(refused: ConnectionRefused) -> None:
    title, advice = _REFUSALS[refused.reason]
    if refused.reason is Reason.RATE_LIMITED and refused.wait_sec:
        advice = f"Wait {count(refused.wait_sec, 'second')} and try again."
    st.html(note_html("bad", title, advice, role="alert"))


def connecting_view(session: Session, account: Account, key: SecretStr) -> None:
    """Opens the account while the page says so, and draws the page again with how it went."""
    with st.container(key="desk"):
        with st.container(key="left"):
            st.html(
                '<h1 class="tr-head" tabindex="-1" data-tr-focus="connecting">Connecting to your TuberIA</h1>'
                f'<p class="tr-why" data-tr-say="1">Reading your channels and your newest summaries from '
                f"{esc(account.host)}. This takes a few seconds.</p>"
            )
        with st.container(key="library"):
            st.html(opening_library_html("Opening your library"))
    try:
        connection = account.connect(key)
    except ConnectionRefused as refused:
        # A new one: an exception that was raised holds the variables of its functions, so also the key.
        session.refused = ConnectionRefused(refused.reason, refused.wait_sec)
    except Exception as error:
        # Only the type: the text could hold something about the account.
        _log.error("An account could not be opened (%s).", type(error).__name__)
        session.refused = ConnectionRefused(Reason.UNREACHABLE)
    else:
        session.connected = connection.id
        session.connecting, session.refused, session.disconnected = False, None, False
        session.opened, session.question = None, ""
        st.session_state.pop("question", None)
    st.rerun()
