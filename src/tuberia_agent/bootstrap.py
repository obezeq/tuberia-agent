"""The composition root: the only module that chooses concrete classes and connects them."""

import atexit
import datetime as dt

from pydantic import SecretStr

from tuberia_agent.agent.limits import AgentLimits
from tuberia_agent.agent.model import build_model
from tuberia_agent.agent.prompt import PROMPT_VERSION
from tuberia_agent.agent.runner import AgentResearcher
from tuberia_agent.config import Settings
from tuberia_agent.data.manifest import load_manifest
from tuberia_agent.judges import JevJudge
from tuberia_agent.library.client import McpLibrary, live_target
from tuberia_agent.library.meaning import LocalQueryEmbedder
from tuberia_agent.library.server import build_snapshot_server
from tuberia_agent.observability.judge import TracedJudge, report_judge_call
from tuberia_agent.observability.tracer import create_tracer
from tuberia_agent.ports import ClaimJudge
from tuberia_agent.research.checking import BriefChecker
from tuberia_agent.research.saving import BriefSaver
from tuberia_agent.storage import FileBriefStore
from tuberia_agent.ui.overview import LibraryOverview

# Longer than any bundled summary is old, so a snapshot lists everything it holds.
WHOLE_SNAPSHOT_DAYS = 36_500
LIVE_OVERVIEW_DAYS = 90


class MissingKey(Exception):
    """A setting the agent can not run without."""


def build_researcher(settings: Settings | None = None) -> AgentResearcher:
    """Everything a run needs. Build it once per process: it serves any number of sessions."""
    settings = settings or Settings()
    key = _openrouter_key(settings)
    tracer = create_tracer(settings, prompt_version=PROMPT_VERSION, share=settings.share_traces)
    atexit.register(tracer.close)
    judge = TracedJudge(_judge(settings, key), tracer)
    store = FileBriefStore(settings.briefs_dir)
    return AgentResearcher(
        model=build_model(settings.agent_model, key, effort=settings.agent_effort),
        library=_opened(build_library(settings)),
        checker_factory=lambda: BriefChecker(judge, settings.judge_threshold),
        saver=BriefSaver(store),
        store=store,
        tracer=tracer,
        limits=AgentLimits(),
    )


def build_judge(settings: Settings | None = None) -> ClaimJudge:
    settings = settings or Settings()
    return _judge(settings, _openrouter_key(settings))


def build_library(settings: Settings) -> McpLibrary:
    """The live account when it is configured, the bundled snapshot otherwise. Same client for both."""
    if settings.tuberia_mcp_url and settings.tuberia_api_key:
        preview = settings.tuberia_preview_key
        target = live_target(
            settings.tuberia_mcp_url,
            settings.tuberia_api_key.get_secret_value(),
            preview.get_secret_value() if preview else None,
        )
        return McpLibrary(target, mode="live", as_of=_today, search_by_meaning=settings.semantic_search)
    embedder = None
    if settings.semantic_search:
        embedder = LocalQueryEmbedder()
        embedder.load()
    server = build_snapshot_server(settings.data_dir, embedder)
    as_of = load_manifest(settings.data_dir).snapshot_date
    return McpLibrary(server, mode="snapshot", as_of=as_of, search_by_meaning=settings.semantic_search)


def _today() -> dt.date:
    return dt.datetime.now(dt.UTC).date()


def describe_library(settings: Settings | None = None) -> LibraryOverview:
    """What the page shows about the library before anyone asks. Needs no model."""
    settings = settings or Settings()
    days = LIVE_OVERVIEW_DAYS if settings.live else WHOLE_SNAPSHOT_DAYS
    with build_library(settings.model_copy(update={"semantic_search": False})) as library:
        return LibraryOverview(library.info(), tuple(library.latest(days=days)))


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
