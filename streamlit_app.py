"""Entry point of the web app: `streamlit run streamlit_app.py`."""

import logging
import os
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from traceback import format_tb
from types import ModuleType
from typing import Any

import streamlit as st

from tuberia_agent.agent.limits import AgentLimits
from tuberia_agent.budget import RunBudget
from tuberia_agent.config import Settings
from tuberia_agent.connection import Account, Connector
from tuberia_agent.ports import Researcher
from tuberia_agent.ui.demo_door import demo_door
from tuberia_agent.ui.overview import LibraryOverview
from tuberia_agent.ui.page import render_page
from tuberia_agent.ui.scripted import ScriptedDesk, ScriptedResearcher
from tuberia_agent.ui.snapshot import chapter_starts, snapshot_overview
from tuberia_agent.ui.state import App, Recording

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
    return App(scripted_researcher, scripted_library, scripted=True, scripted_desk=ScriptedDesk())


@st.cache_resource(show_spinner=False)
def settings() -> Settings:
    """Read once, so what the page says about a run is what the cached agent really does.

    The TuberIA key of the settings is for the command line. It is dropped here, so the account of the owner
    is never lent to a visitor.
    """
    return Settings().model_copy(update={"tuberia_api_key": None})


def recording(settings: Settings) -> Recording | None:
    """Only the demo is traced. A run on an account never is."""
    if not settings.tracing_enabled:
        return None
    return "public" if settings.share_traces else "private"


@st.cache_resource(show_spinner=False)
def parts() -> Any:
    """The model and the judge. Every agent of the process uses these."""
    return bootstrap().build_parts(settings())


@st.cache_resource(show_spinner="Opening the library")
def researcher() -> Researcher:
    """The agent of the demo. One for all sessions: the search model would not fit in memory twice."""
    built: Researcher = bootstrap().build_researcher(settings(), parts())
    return built


@st.cache_resource(show_spinner=False, ttl=3600)
def library() -> LibraryOverview:
    overview: LibraryOverview = bootstrap().describe_snapshot(settings())
    try:
        return replace(overview, chapters=chapter_starts(settings().data_dir))
    except OSError as error:
        log.warning("The bars are drawn without chapters (%s).", type(error).__name__)
        return overview


@st.cache_resource(show_spinner=False)
def budget() -> RunBudget:
    current = settings()
    return RunBudget(per_account=current.runs_per_account_per_day, per_day=current.runs_per_day)


@st.cache_resource(show_spinner=False)
def connector() -> Connector:
    built: Connector = bootstrap().build_connector(settings(), parts())
    return built


@st.cache_resource(show_spinner=False, scope="session", on_release=Account.release)
def account() -> Account:
    """One for each browser session. It takes no argument, so nothing about the visitor is a cache key."""
    return Account(connector())


def bootstrap() -> ModuleType:
    """Imported late, so the replay starts without the agent."""
    return import_module("tuberia_agent.bootstrap")


def real_app() -> App:
    current = settings()
    ready = current.openrouter_api_key is not None
    return App(
        researcher,
        library,
        demo_door=demo_door(current),
        account=account if ready else None,
        budget=budget(),
        model_ready=ready,
        agent_model=current.agent_model,
        recording=recording(current),
        run_seconds=round(AgentLimits().run_seconds),
    )


def main() -> None:
    """Community Cloud shows tracebacks to visitors whatever config.toml says, so every error stops here."""
    try:
        render_page(scripted_app() if os.environ.get("TUBERIA_UI_SCRIPTED") == "1" else real_app())
    except Exception as error:
        # Where it broke and not its text, which can hold something about an account.
        place = "".join(format_tb(error.__traceback__))
        log.error("The page could not be shown (%s)\n%s", type(error).__name__, place)
        st.error("This page could not be shown. Reload it to try again.")


main()
