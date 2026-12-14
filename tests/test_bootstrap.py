"""The real pieces connected by the composition root, with only the paid and remote ends replaced."""

import json
import re
from collections.abc import Callable, Iterator, Sequence
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import numpy as np
import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from numpy.typing import NDArray
from pydantic import SecretStr

from observability.conftest import Recorder
from tuberia_agent import bootstrap
from tuberia_agent.agent.prompt import PROMPT_VERSION
from tuberia_agent.config import Settings
from tuberia_agent.data.embedding import DEFAULT_MODEL
from tuberia_agent.data.gold import load_gold
from tuberia_agent.domain.run import Outcome, RunResult
from tuberia_agent.judges import JevJudge
from tuberia_agent.library.server import build_snapshot_server
from tuberia_agent.observability.tracer import create_tracer
from tuberia_agent.research.retrieval import search_library

DATA = Path(__file__).parents[1] / "data"


class FakeEmbedder:
    """Stands in for the model that would be downloaded. Every question points the same way."""

    model_name = DEFAULT_MODEL
    loads = 0

    def load(self) -> None:
        type(self).loads += 1

    def embed(self, texts: Sequence[str]) -> NDArray[np.float32]:
        width = load_gold(DATA / "gold").vectors.shape[1]
        return np.eye(1, width, dtype=np.float32).repeat(len(texts), axis=0)


class ScriptedModel(BaseChatModel):
    script: list[Any]

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def _get_ls_params(self, stop: Any = None, **kwargs: Any) -> Any:
        return {"ls_provider": "openrouter", "ls_model_name": "scripted", "ls_model_type": "chat"}

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self

    def _generate(self, messages: list[BaseMessage], *_: Any, **__: Any) -> ChatResult:
        step = self.script.pop(0)
        return ChatResult(generations=[ChatGeneration(message=step(messages) if callable(step) else step)])


def call(tool: str, **args: Any) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": tool, "args": args, "id": f"call-{tool}"}])


def save_checked(messages: list[BaseMessage]) -> AIMessage:
    found = re.search(r"draft_id: (\w+)", messages[-1].text)
    assert found is not None, messages[-1].text
    return call("save_brief", draft_id=found[1])


@pytest.fixture(autouse=True)
def closed_afterwards(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No setting comes from this machine, no model is loaded, and what opens is closed with the test."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setattr(bootstrap, "LocalQueryEmbedder", FakeEmbedder)
    monkeypatch.setattr(FakeEmbedder, "loads", 0)
    closing: list[Callable[[], None]] = []
    later = SimpleNamespace(register=lambda close, *args: closing.append(partial(close, *args)))
    monkeypatch.setattr(bootstrap, "atexit", later)
    yield
    for close in reversed(closing):
        close()


def settings(**changes: Any) -> Settings:
    return Settings(_env_file=None, **{"data_dir": DATA} | changes)


@pytest.mark.parametrize("build", [bootstrap.build_researcher, bootstrap.build_judge])
def test_without_a_model_key_it_says_which_one_is_missing(build: Callable[[Settings], Any]) -> None:
    with pytest.raises(bootstrap.MissingKey, match="OPENROUTER_API_KEY"):
        build(settings())


def test_the_page_can_describe_all_twelve_videos_without_a_key_or_a_model() -> None:
    overview = bootstrap.describe_library(settings())

    assert overview.info.mode == "snapshot"
    assert len({video.video_id for video in overview.videos}) == len(overview.videos) == 12
    assert {video.channel for video in overview.videos} == {c.title for c in overview.info.channels}
    assert FakeEmbedder.loads == 0


@pytest.mark.parametrize(
    ("live", "mode"),
    [
        ({}, "snapshot"),
        ({"tuberia_mcp_url": "https://example.test/mcp"}, "snapshot"),
        ({"tuberia_api_key": "k"}, "snapshot"),
        ({"tuberia_mcp_url": "https://example.test/mcp", "tuberia_api_key": "k"}, "live"),
    ],
)
def test_the_live_account_is_used_only_when_address_and_key_are_set(
    live: dict[str, str], mode: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[str, str]] = []

    def live_target(url: str, key: str, preview_key: str | None) -> Any:
        asked.append((url, key))
        return build_snapshot_server(DATA)

    monkeypatch.setattr(bootstrap, "live_target", live_target)
    with bootstrap.build_library(settings(semantic_search=False, **live)) as library:
        assert library.info().mode == mode
    assert asked == ([("https://example.test/mcp", "k")] if mode == "live" else [])


@pytest.mark.parametrize("on", [True, False])
def test_search_by_meaning_follows_the_setting_and_off_is_not_a_failure(on: bool) -> None:
    with bootstrap.build_library(settings(semantic_search=on)) as library:
        assert bool(library.search_moments("how is bread made")) is on
        result = search_library(library, "how is bread made", ["bread"])
    assert result.hits
    assert result.warning is None
    assert FakeEmbedder.loads == on


@pytest.mark.parametrize(("threshold", "outcome"), [(0.8, Outcome.SAVED), (0.9, Outcome.CHECK_FAILED)])
def test_a_whole_run_goes_through_every_piece_the_settings_chose(
    threshold: float, outcome: Outcome, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    claim = {"text": "Bread needs time.", "evidence_ids": ["E1"]}
    draft = {"title": "Bread", "sections": [{"heading": "Dough", "claims": [claim]}]}
    script = [call("search_library", query="bread", keywords=["bread"]), call("check_brief", draft=draft)]
    script += [save_checked] if outcome is Outcome.SAVED else []  # type: ignore[list-item]
    built: list[tuple[str, str, str]] = []
    judged: list[dict[str, Any]] = []

    def build_model(name: str, key: SecretStr, *, effort: str) -> BaseChatModel:
        built.append((name, key.get_secret_value(), effort))
        return ScriptedModel(script=[*script, AIMessage("Done.")])

    def decide(request: httpx.Request) -> httpx.Response:
        judged.append(json.loads(request.content))
        answer = {"type": "choice", "choice": "supported", "confidence": 0.85}
        usage = {"input_tokens": 90, "output_tokens": 1, "cost": 0.00001}
        return httpx.Response(200, json={"answers": {"support": answer}, "usage": usage})

    recorder = Recorder()
    remote: dict[str, Any] = {"span_exporter": recorder.exporter, "tracer_provider": recorder.provider}
    remote["httpx_client"] = httpx.Client(transport=httpx.MockTransport(recorder.answer))
    monkeypatch.setattr(bootstrap, "build_model", build_model)
    monkeypatch.setattr(bootstrap, "JevJudge", partial(JevJudge, transport=httpx.MockTransport(decide)))
    monkeypatch.setattr(bootstrap, "create_tracer", partial(create_tracer, **remote))

    researcher = bootstrap.build_researcher(
        settings(
            openrouter_api_key="sk-or-test",
            agent_model="some/agent",
            agent_effort="medium",
            judge_model="some/judge",
            judge_threshold=threshold,
            langfuse_public_key=f"project-{threshold}",
            langfuse_secret_key="sk-lf-test",  # noqa: S106
            share_traces=True,
            semantic_search=False,
            briefs_dir=tmp_path / "briefs",
        )
    )
    *_, result = researcher.run("How is bread made?", session_id="s1")

    assert isinstance(result, RunResult)
    assert result.outcome is outcome
    assert built == [("some/agent", "sk-or-test", "medium")]
    assert [body["model"] for body in judged] == ["some/judge"]
    assert len(list((tmp_path / "briefs").glob("*.json"))) == (outcome is Outcome.SAVED)

    recorder.provider.force_flush()
    spans = {span.name: dict(span.attributes or {}) for span in recorder.exporter.get_finished_spans()}
    root, judge = spans["research-question"], spans["judge-model"]
    assert json.loads(str(judge["langfuse.observation.cost_details"])) == {"total": 0.00001}
    assert root["langfuse.version"] == PROMPT_VERSION
    assert root["langfuse.trace.tags"] == ("snapshot", "some/agent")
    assert root["langfuse.trace.public"] is True
