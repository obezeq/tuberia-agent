"""A visitor's own TuberIA account in the web app: open it with their key, say why it did not open, forget it.

How to open a library and how to build an agent on it come from the composition root. A key is only held by
the library it opened, so it is gone when that library is closed.
"""

import hashlib
import hmac
import logging
import re
import secrets
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from enum import Enum, auto
from threading import Lock, Thread
from typing import Protocol
from uuid import uuid4

from pydantic import SecretStr

from tuberia_agent.ports import ActionDesk, Library, LibraryError, Researcher
from tuberia_agent.ui.overview import LibraryOverview

NEWEST = 25
"""Summaries read to draw the library. One page of the contract, so connecting costs few requests."""
_LOOK_BACK_DAYS = 3650
_KEY = re.compile(r"tbr_(?:live|test)_[A-Za-z0-9_-]{16,128}")
_RETRY_IN = re.compile(r"Retry in (\d+) s")

log = logging.getLogger(__name__)


class Reason(Enum):
    NOT_A_KEY = auto()
    WRONG_KEY = auto()
    MISSING_CHANNELS = auto()
    MISSING_SUMMARIES = auto()
    NO_PLAN = auto()
    RATE_LIMITED = auto()
    UNREACHABLE = auto()


_REASONS = {
    "API_KEY_INVALID": Reason.WRONG_KEY,
    "FEATURE_NOT_IN_PLAN": Reason.NO_PLAN,
    "RESOURCE_OVER_PLAN_LIMIT": Reason.NO_PLAN,
    "RATE_LIMITED": Reason.RATE_LIMITED,
}


class ConnectionRefused(Exception):
    """Why an account did not open. Never holds the key or the words of the server."""

    def __init__(self, reason: Reason, wait_sec: int | None = None) -> None:
        super().__init__(reason.name)
        self.reason = reason
        self.wait_sec = wait_sec


class AccountLibrary(Library, Protocol):
    def impatient(self) -> AbstractContextManager[None]: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class Connection:
    """One open account: its library, and an agent that reads only that library."""

    account: str
    """The same for the same key while the process runs. The key can not be read from it."""
    overview: LibraryOverview = field(repr=False)
    by_meaning: bool
    """Whether search by meaning answered. Without it the agent searches by words and says so."""
    library: AccountLibrary = field(repr=False)
    researcher: Researcher = field(repr=False)
    desk: ActionDesk | None = field(default=None, repr=False)
    """Where the person confirms changes to this account."""
    id: str = field(default_factory=lambda: uuid4().hex)

    def close(self) -> None:
        """Returns at once: ending the session talks to the server, and the caller may serve every visitor."""
        if self.desk:
            self.desk.close()  # first, so nothing is sent to an account that is being forgotten
        Thread(target=self.library.close, name="close-account", daemon=True).start()


class Connector:
    """Opens accounts. One for the process: it holds nothing about any visitor."""

    def __init__(
        self,
        open_library: Callable[[SecretStr], AccountLibrary],
        build_agent: Callable[[AccountLibrary], tuple[Researcher, ActionDesk | None]],
        *,
        host: str,
        changes: bool = False,
    ) -> None:
        self.host = host
        """Where keys are sent, to say it on the page."""
        self.changes = changes
        """Whether a person can change their account from here, to say it on the page."""
        self._open_library = open_library
        self._build_agent = build_agent
        self._salt = secrets.token_bytes(32)

    def connect(self, typed: SecretStr) -> Connection:
        """Read a little of everything the agent needs, so a key that will not do is found here."""
        secret = typed.get_secret_value().strip()
        if not _KEY.fullmatch(secret):
            raise ConnectionRefused(Reason.NOT_A_KEY)
        library = self._open_library(SecretStr(secret))
        try:
            with library.impatient():
                overview, by_meaning = _look(library)
            researcher, desk = self._build_agent(library)
            return Connection(
                account=hmac.new(self._salt, secret.encode(), hashlib.sha256).hexdigest(),
                overview=overview,
                by_meaning=by_meaning,
                library=library,
                researcher=researcher,
                desk=desk,
            )
        except BaseException:
            Thread(target=library.close, name="close-account", daemon=True).start()
            raise


def _look(library: AccountLibrary) -> tuple[LibraryOverview, bool]:
    try:
        info = library.info()
    except LibraryError as error:
        raise _refusal(error, Reason.MISSING_CHANNELS) from None
    try:
        videos = tuple(library.latest(days=_LOOK_BACK_DAYS, limit=NEWEST))
    except LibraryError as error:
        raise _refusal(error, Reason.MISSING_SUMMARIES) from None
    by_meaning = True
    if videos:
        try:
            library.search_moments("main idea", limit=1)
        except LibraryError as error:
            log.info("Search by meaning did not answer for an account (%s).", error.code)
            by_meaning = False
    return LibraryOverview(info, videos), by_meaning


def _refusal(error: LibraryError, missing: Reason) -> ConnectionRefused:
    log.info("An account did not open (%s).", error.code)
    if error.code == "INSUFFICIENT_SCOPE":
        return ConnectionRefused(missing)
    wait = _RETRY_IN.search(error.detail)
    return ConnectionRefused(_REASONS.get(error.code, Reason.UNREACHABLE), int(wait[1]) if wait else None)


class Account:
    """The account of one browser session, or none. Give every session its own."""

    def __init__(self, connector: Connector) -> None:
        self._connector = connector
        self._lock = Lock()
        self._connection: Connection | None = None
        self._released = False

    @property
    def host(self) -> str:
        return self._connector.host

    @property
    def changes(self) -> bool:
        return self._connector.changes

    @property
    def connection(self) -> Connection | None:
        return self._connection

    def connect(self, key: SecretStr) -> Connection:
        connection = self._connector.connect(key)
        with self._lock:
            released = self._released
            before, self._connection = self._connection, None if released else connection
        if before:
            before.close()
        if released:
            # The visitor left while the account was opening.
            connection.close()
            raise ConnectionRefused(Reason.UNREACHABLE)
        return connection

    def disconnect(self) -> None:
        """Forget the key and everything that was read with it."""
        with self._lock:
            before, self._connection = self._connection, None
        if before:
            before.close()

    def release(self) -> None:
        """The browser session ended, so this account can not be used again."""
        with self._lock:
            self._released = True
        self.disconnect()
