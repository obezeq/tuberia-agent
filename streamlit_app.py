"""Entry point of the web app: `streamlit run streamlit_app.py`."""

import logging
import os
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from types import ModuleType

import streamlit as st

from tuberia_agent.agent.limits import AgentLimits
from tuberia_agent.config import Settings
from tuberia_agent.ports import Researcher
from tuberia_agent.ui.overview import LibraryOverview
from tuberia_agent.ui.page import App, Recording, render_page
from tuberia_agent.ui.scripted import ScriptedResearcher
from tuberia_agent.ui.snapshot import chapter_starts, snapshot_overview

log = logging.getLogger(__name__)


@st.cache_resource(show_spinner=False)
def scripted_researcher() -> ScriptedResearcher:
    return ScriptedResearcher(bundled_data())


@st.cache_resource(show_spinner=False)
def scripted_library() -> LibraryOverview:
    return snapshot_overview(bundled_data())


def bundled_data() -> Path:
    """Beside this file, so the replay starts from any folder."""
    return Path(__file__).parent / "data"


def scripted_app() -> App:
    code = Settings(_env_file=None).app_access_code
    access_code = code.get_secret_value() if code else None
    return App(scripted_researcher, scripted_library, access_code, scripted=True)


@st.cache_resource(show_spinner=False)
def settings() -> Settings:
    """Read once, so what the page says about a run is what the cached agent really does."""
    return Settings()


def recording(settings: Settings) -> Recording | None:
    """The same rule as the tracer: only a run on the snapshot is ever published."""
    if not settings.tracing_enabled:
        return None
    return "public" if settings.share_traces and not settings.live else "private"


@st.cache_resource(show_spinner="Opening the library")
def researcher() -> Researcher:
    """One for every session: loading the search model twice would not fit in memory."""
    built: Researcher = bootstrap().build_researcher(settings())
    return built


@st.cache_resource(show_spinner=False, ttl=3600)
def library() -> LibraryOverview:
    overview: LibraryOverview = bootstrap().describe_snapshot(settings())
    if settings().live:
        return overview
    try:
        return replace(overview, chapters=chapter_starts(settings().data_dir))
    except OSError as error:
        log.warning("The bars are drawn without chapters (%s).", type(error).__name__)
        return overview


def bootstrap() -> ModuleType:
    """Imported late, so the replay starts without the agent."""
    return import_module("tuberia_agent.bootstrap")


def real_app() -> App:
    current = settings()
    code = current.app_access_code
    return App(
        researcher,
        library,
        access_code=code.get_secret_value() if code else None,
        model_ready=current.openrouter_api_key is not None,
        agent_model=current.agent_model,
        recording=recording(current),
        run_seconds=round(AgentLimits().run_seconds),
    )


def main() -> None:
    """Community Cloud shows tracebacks to visitors whatever config.toml says, so every error stops here."""
    try:
        render_page(scripted_app() if os.environ.get("TUBERIA_UI_SCRIPTED") == "1" else real_app())
    except Exception:
        log.exception("The page could not be shown")
        st.error("This page could not be shown. Reload it to try again.")


main()
