"""What the page gets from outside, and what it remembers about one browser session."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal, Protocol
from uuid import uuid4

from pydantic import SecretStr

from tuberia_agent.budget import RunBudget
from tuberia_agent.connection import Account, Connection, ConnectionRefused
from tuberia_agent.domain.action import ActionResult
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import RunResult
from tuberia_agent.ports import ActionDesk, Researcher
from tuberia_agent.ui.overview import LibraryOverview
from tuberia_agent.ui.progress import Step

MAX_RUNS = 6
DEMO = "demo"

Recording = Literal["public", "private"]


class Door(Protocol):
    @property
    def needs_code(self) -> bool: ...

    def ask(self) -> bool:
        """Draw the question. True when the demo opens."""
        ...


@dataclass(frozen=True)
class App:
    """Everything the page needs from outside."""

    researcher: Callable[[], Researcher]
    """The agent of the demo, on the bundled summaries."""
    library: Callable[[], LibraryOverview]
    demo_door: Door | None = None
    """None keeps the demo closed."""
    account: Callable[[], Account] | None = None
    """The account of this browser session. None when the app does not offer it."""
    budget: RunBudget | None = None
    model_ready: bool = True
    agent_model: str | None = None
    recording: Recording | None = None
    """Who can read the trace of a run of the demo, if it has one. A run on an account never has."""
    run_seconds: int | None = None
    """When a run stops by itself. None when the page should not say it."""
    scripted: bool = False
    """A replay of fixed texts for work on the interface. Not the demo, which runs the real agent."""
    scripted_desk: ActionDesk | None = None
    """Where the replay confirms. The demo has none: nothing in it can be changed."""


@dataclass(frozen=True)
class Space:
    """The library in use, and the agent that reads it: the demo, or the account of this visitor."""

    id: str
    researcher: Callable[[], Researcher]
    library: Callable[[], LibraryOverview]
    connection: Connection | None = None
    desk: ActionDesk | None = None
    """Where a person confirms a change. None when nothing can be changed."""

    @property
    def account(self) -> str | None:
        return self.connection.account if self.connection else None


@dataclass
class Finished:
    result: RunResult
    steps: tuple[Step, ...]
    language: Language
    space: str
    """The id of the space that made it. Its agent is not kept here, because an agent holds a connection."""
    confirming: bool = False
    """Confirm was pressed. It stays on until the results are here, also when the page is drawn again."""
    cancelled: bool = False
    results: tuple[ActionResult, ...] = ()
    looks: int = 0
    """How often the page looked by itself whether a summary is ready."""

    checked: bool = False
    """The person asked the page to look."""

    @property
    def open_to_confirm(self) -> bool:
        return not (self.confirming or self.cancelled or self.results)

    @property
    def written_in(self) -> Language:
        """The language of the text itself. A text too short to tell is taken to be as requested."""
        brief = self.result.brief
        return (Language.of(brief.draft.prose) if brief else None) or self.language


@dataclass(frozen=True)
class Asked:
    """A question that is about to run, and the id of the space it was asked in."""

    question: str
    space: str


@dataclass
class Session:
    session_id: str = field(default_factory=lambda: uuid4().hex)
    demo_opened: bool = False
    started: int = 0
    question: str = ""
    language: Language | None = None
    pending: Asked | None = None
    crashed: bool = False
    finished: list[Finished] = field(default_factory=list)
    opened: int | None = None
    library_shown: bool = False
    examples_used: int = 0

    connecting: bool = False
    """The page that asks for a key is open."""
    offered: SecretStr | None = field(default=None, repr=False)
    """A key that was just sent. It is taken from here before it is used."""
    offers: int = 0
    refused: ConnectionRefused | None = None
    connected: str | None = None
    disconnected: bool = False
    """The visitor pressed Disconnect. Said once on the page that asks, until the next run or connection."""
    """The id of the connection this session made, to notice when it ended by itself."""

    @property
    def runs_left(self) -> int:
        return max(MAX_RUNS - self.started, 0)

    @property
    def shown(self) -> Finished | None:
        return None if self.opened is None else self.finished[self.opened]

    def ask(self, question: str) -> None:
        """Back to the page that asks, with this in the field. Nothing runs until the person sends it."""
        self.opened, self.question = None, question


def current_space(app: App, session: Session) -> Space | None:
    """The account when one is connected, else the demo when it is open. None: the visitor has to choose."""
    return _account(app) or (_demo(app) if demo_is_open(app, session) else None)


def space_of(app: App, item: Finished) -> Space | None:
    """Where a finished run belongs. None when that account is not connected any more."""
    if item.space == DEMO:
        return _demo(app)
    space = _account(app)
    return space if space and space.id == item.space else None


def demo_is_open(app: App, session: Session) -> bool:
    if app.scripted:
        return True
    return app.demo_door is not None and (session.demo_opened or not app.demo_door.needs_code)


def _demo(app: App) -> Space:
    return Space(DEMO, app.researcher, app.library, desk=app.scripted_desk)


def _account(app: App) -> Space | None:
    connection = app.account().connection if app.account else None
    if connection is None:
        return None
    return Space(
        connection.id,
        lambda: connection.researcher,
        lambda: connection.overview,
        connection,
        connection.desk,
    )
