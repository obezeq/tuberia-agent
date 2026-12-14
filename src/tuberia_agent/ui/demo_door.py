"""The door of the demo: who may run the agent on the bundled summaries.

Everything about the code is here. To remove the demo, delete this module, its import and the `demo_door` line
in `streamlit_app.py`. Without a door, the page offers only the connection to a TuberIA account.
"""

import hashlib
import hmac
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from math import ceil
from threading import Lock

import streamlit as st

from tuberia_agent.config import Settings
from tuberia_agent.ui.labels import count
from tuberia_agent.ui.markup import note_html

_WAIT_FROM = 3
"""The wrong attempt that starts the waits. The ones before are free, for typing mistakes."""
_LONGEST_WAIT_SEC = 30
_FORGET_AFTER_SEC = 600


@dataclass(frozen=True)
class Attempt:
    opened: bool
    wait_sec: int = 0


class DemoDoor:
    """One for the process, so opening many sessions does not give more guesses."""

    def __init__(self, codes: Iterable[str], *, clock: Callable[[], float] = time.monotonic) -> None:
        self._codes = [_digest(code) for code in codes]
        self._clock = clock
        self._lock = Lock()
        self._mistakes = 0
        self._last_mistake = 0.0
        self._closed_until = 0.0

    @property
    def needs_code(self) -> bool:
        return bool(self._codes)

    def unlock(self, typed: str) -> Attempt:
        with self._lock:
            now = self._clock()
            if now < self._closed_until:
                return Attempt(False, ceil(self._closed_until - now))
            # Every code is compared, and by its digest, so the time says nothing about any of them.
            given = _digest(typed.strip())
            if any([hmac.compare_digest(given, code) for code in self._codes]):
                return Attempt(True)
            if now - self._last_mistake > _FORGET_AFTER_SEC:
                self._mistakes = 0
            self._mistakes += 1
            self._last_mistake = now
            extra = self._mistakes - _WAIT_FROM
            wait = min(2**extra, _LONGEST_WAIT_SEC) if extra >= 0 else 0
            self._closed_until = now + wait
            return Attempt(False, wait)

    def ask(self) -> bool:
        """Draw the form. True once, when the right code was sent."""
        with st.form("demo-door", border=False):
            typed = st.text_input("App code", type="password", key="app-code")
            sent = st.form_submit_button("Open the demo", type="primary")
        if not sent:
            return False
        if not typed.strip():
            st.html(note_html("bad", "Type the code first.", role="alert"))
            return False
        attempt = self.unlock(typed)
        if attempt.wait_sec:
            told = f"Too many wrong codes were tried. Wait {count(attempt.wait_sec, 'second')} and try again."
            st.html(note_html("bad", "The demo did not open.", told, role="alert"))
        elif not attempt.opened:
            told = "Ask the person who shared this app."
            st.html(note_html("bad", "That code is not right.", told, role="alert"))
        return attempt.opened


@st.cache_resource(show_spinner=False)
def demo_door(_settings: Settings) -> DemoDoor | None:
    """The one door of the process, so its waits are the same for every session."""
    return build_door(_settings)


def build_door(settings: Settings) -> DemoDoor | None:
    """None keeps the demo closed. That is the case when no code is set."""
    secret = settings.app_access_code
    codes = [code.strip() for code in secret.get_secret_value().split(",")] if secret else []
    if any(codes):
        return DemoDoor(filter(None, codes))
    return DemoDoor(()) if settings.demo_without_code else None


def _digest(text: str) -> bytes:
    return hashlib.sha256(text.encode()).digest()
