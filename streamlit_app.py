"""Entry point of the web app: `streamlit run streamlit_app.py`."""

import os
from importlib import import_module
from types import ModuleType

import streamlit as st

from tuberia_agent.config import Settings
from tuberia_agent.ports import Researcher
from tuberia_agent.ui.demo import DemoResearcher, demo_library
from tuberia_agent.ui.page import App, render_page
from tuberia_agent.ui.render import LibraryOverview


@st.cache_resource(show_spinner=False)
def demo_researcher() -> DemoResearcher:
    return DemoResearcher()


def demo_app() -> App:
    code = Settings(_env_file=None).app_access_code
    return App(demo_researcher, demo_library, code.get_secret_value() if code else None, demo=True)


@st.cache_resource(show_spinner="Opening the library")
def researcher() -> Researcher:
    """One for every session: loading the search model twice would not fit in memory."""
    built: Researcher = bootstrap().build_researcher(Settings())
    return built


@st.cache_resource(show_spinner=False, ttl=3600)
def library() -> LibraryOverview:
    overview: LibraryOverview = bootstrap().describe_library(Settings())
    return overview


def bootstrap() -> ModuleType:
    """Imported late, so the demo starts without the agent."""
    return import_module("tuberia_agent.bootstrap")


def real_app() -> App:
    settings = Settings()
    code = settings.app_access_code
    return App(
        researcher,
        library,
        access_code=code.get_secret_value() if code else None,
        model_ready=settings.openrouter_api_key is not None,
    )


render_page(demo_app() if os.environ.get("TUBERIA_UI_DEMO") == "1" else real_app())
