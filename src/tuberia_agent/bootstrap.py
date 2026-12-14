"""The composition root: the only module that chooses concrete classes and connects them."""

import atexit
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from langchain_core.language_models import BaseChatModel
from pydantic import SecretStr

from tuberia_agent.actions.confirmations import Confirmations
from tuberia_agent.agent.limits import AgentLimits
from tuberia_agent.agent.model import build_model
from tuberia_agent.agent.prompt import PROMPT_VERSION
from tuberia_agent.agent.recorder import NotedJudge, note_call
from tuberia_agent.agent.runner import AgentResearcher
from tuberia_agent.agent.tracing import Tracer
from tuberia_agent.budget import utc_today
from tuberia_agent.config import Settings
from tuberia_agent.connection import AccountLibrary, Connector
from tuberia_agent.data.manifest import load_manifest
from tuberia_agent.judges import JevJudge
from tuberia_agent.library.account import McpAccount
from tuberia_agent.library.client import McpLibrary, live_target
from tuberia_agent.library.meaning import LocalQueryEmbedder
from tuberia_agent.library.server import build_snapshot_server
from tuberia_agent.observability.judge import TracedJudge, report_judge_call
from tuberia_agent.observability.tracer import NullTracer, create_tracer
from tuberia_agent.ports import ActionDesk, BriefStore, ClaimJudge, Library, QuickAnswers, Researcher
from tuberia_agent.research.checking import BriefChecker
from tuberia_agent.research.saving import BriefSaver
from tuberia_agent.storage import FileBriefStore, InMemoryBriefStore
from tuberia_agent.ui.overview import LibraryOverview

# Longer than any bundled summary is old, so a snapshot lists everything it holds.
WHOLE_SNAPSHOT_DAYS = 36_500


class MissingKey(Exception):
    """A setting the agent can not run without."""


@dataclass(frozen=True)
class AgentParts:
    """What every agent of the process shares. It holds nothing about a library or a visitor."""

    model: BaseChatModel = field(repr=False)
    judge: ClaimJudge
    judge_threshold: float


def build_parts(settings: Settings) -> AgentParts:
    key = _openrouter_key(settings)
    model = build_model(settings.agent_model, key, effort=settings.agent_effort)
    return AgentParts(model, _judge(settings, key), settings.judge_threshold)


def build_researcher(settings: Settings | None = None, parts: AgentParts | None = None) -> AgentResearcher:
    """Everything a run needs. Build it once per process: it serves any number of sessions."""
    settings = settings or Settings()
    parts = parts or build_parts(settings)
    tracer = create_tracer(settings, prompt_version=PROMPT_VERSION, share=settings.share_traces)
    atexit.register(tracer.close)
    library = _opened(build_library(settings))
    store = FileBriefStore(settings.briefs_dir)
    return _researcher(parts, library, TracedJudge(parts.judge, tracer), store, tracer)


def build_connector(settings: Settings, parts: AgentParts) -> Connector:
    """Opens the accounts of visitors. Their runs are not traced, and their briefs are never written."""

    def open_library(key: SecretStr) -> McpLibrary:
        return _account_library(settings, key, private=True).__enter__()

    def build(library: AccountLibrary) -> tuple[Researcher, ActionDesk | None]:
        assert isinstance(library, McpLibrary)
        account = McpAccount(library)
        agent = _researcher(
            parts,
            library,
            parts.judge,
            InMemoryBriefStore(),
            NullTracer(),
            quick=account,
            can_propose=settings.account_changes,
        )
        # Only the desk can change the account. The agent gets no more than questions.
        return agent, Confirmations(account) if settings.account_changes else None

    host = urlsplit(settings.tuberia_mcp_url).netloc
    return Connector(open_library, build, host=host, changes=settings.account_changes)


def _researcher(
    parts: AgentParts,
    library: Library,
    judge: ClaimJudge,
    store: BriefStore,
    tracer: Tracer,
    *,
    quick: QuickAnswers | None = None,
    can_propose: bool = False,
) -> AgentResearcher:
    return AgentResearcher(
        model=parts.model,
        library=library,
        checker_factory=lambda: BriefChecker(NotedJudge(judge), parts.judge_threshold),
        saver=BriefSaver(store),
        store=store,
        tracer=tracer,
        limits=AgentLimits(),
        quick=quick,
        can_propose=can_propose,
    )


def build_judge(settings: Settings | None = None) -> ClaimJudge:
    settings = settings or Settings()
    return _judge(settings, _openrouter_key(settings))


def build_library(settings: Settings) -> McpLibrary:
    """The live account when there is a key, the bundled snapshot otherwise. Same client for both."""
    if settings.tuberia_api_key:
        return _account_library(settings, settings.tuberia_api_key, by_meaning=settings.semantic_search)
    embedder = None
    if settings.semantic_search:
        embedder = LocalQueryEmbedder()
        embedder.load()
    server = build_snapshot_server(settings.data_dir, embedder)
    as_of = load_manifest(settings.data_dir).snapshot_date
    return McpLibrary(
        server,
        mode="snapshot",
        as_of=as_of,
        search_by_meaning=settings.semantic_search,
        observer=note_call,
    )


def _account_library(
    settings: Settings, key: SecretStr, *, by_meaning: bool = True, private: bool = False
) -> McpLibrary:
    preview = settings.tuberia_preview_key
    target = live_target(
        settings.tuberia_mcp_url, key.get_secret_value(), preview.get_secret_value() if preview else None
    )
    return McpLibrary(
        target,
        mode="live",
        as_of=utc_today,
        search_by_meaning=by_meaning,
        private=private,
        observer=note_call,
    )


def describe_snapshot(settings: Settings) -> LibraryOverview:
    """What the page shows about the bundled library before anyone asks. Needs no model and no key."""
    bundled = settings.model_copy(update={"semantic_search": False, "tuberia_api_key": None})
    with build_library(bundled) as library:
        return LibraryOverview(library.info(), tuple(library.latest(days=WHOLE_SNAPSHOT_DAYS)))


def _judge(settings: Settings, key: SecretStr) -> ClaimJudge:
    return JevJudge(key, model=settings.judge_model, observer=report_judge_call)


def _openrouter_key(settings: Settings) -> SecretStr:
    if settings.openrouter_api_key is None:
        raise MissingKey("OPENROUTER_API_KEY is not set. Copy .env.example to .env and fill it in.")
    return settings.openrouter_api_key


def _opened(library: McpLibrary) -> McpLibrary:
    """Open for the life of the process: one session serves every run."""
    library.__enter__()
    atexit.register(library.__exit__, None, None, None)
    return library
