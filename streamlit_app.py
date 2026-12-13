"""Entry point of the web app: `streamlit run streamlit_app.py`."""

import os
from importlib import import_module
from types import ModuleType

import streamlit as st

from tuberia_agent.config import Settings
from tuberia_agent.ports import Researcher
from tuberia_agent.ui.demo import DemoResearcher, demo_library
from tuberia_agent.ui.page import App, Recording, render_page
from tuberia_agent.ui.render import LibraryOverview


@st.cache_resource(show_spinner=False)
def demo_researcher() -> DemoResearcher:
    return DemoResearcher()


def demo_app() -> App:
    code = Settings(_env_file=None).app_access_code
    return App(demo_researcher, demo_library, code.get_secret_value() if code else None, demo=True)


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
    overview: LibraryOverview = bootstrap().describe_library(settings())
    return overview


def bootstrap() -> ModuleType:
    """Imported late, so the demo starts without the agent."""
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
    )


render_page(demo_app() if os.environ.get("TUBERIA_UI_DEMO") == "1" else real_app())
