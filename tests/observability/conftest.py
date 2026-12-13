"""A real Langfuse client whose network is replaced: spans stay in memory, HTTP calls are answered here."""

import itertools
import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from tuberia_agent.config import Settings
from tuberia_agent.observability.tracer import LangfuseTracer, create_tracer

_numbers = itertools.count(1)


@dataclass
class Recorder:
    """What would have reached Langfuse."""

    down: bool = False
    exporter: InMemorySpanExporter = field(default_factory=InMemorySpanExporter)
    provider: TracerProvider = field(default_factory=TracerProvider)
    score_requests: list[Any] = field(default_factory=list)
    tracers: list[LangfuseTracer] = field(default_factory=list)

    def answer(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("Langfuse is down", request=request)
        if request.url.path.endswith("/projects"):
            project = {"id": "project-1", "name": "demo", "metadata": {}}
            project["organization"] = {"id": "org-1", "name": "demo"}
            return httpx.Response(200, json={"data": [project]})
        if request.url.path.endswith("/scores"):
            self.score_requests.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "ok"})

    def flush(self) -> None:
        for tracer in self.tracers:
            assert tracer.client is not None
            tracer.client.flush()

    @property
    def spans(self) -> dict[str, ReadableSpan]:
        self.flush()
        return {span.name: span for span in self.exporter.get_finished_spans()}

    @property
    def scores(self) -> list[dict[str, Any]]:
        self.flush()
        found: list[dict[str, Any]] = []
        for body in self.score_requests:
            items = body if isinstance(body, list) else body.get("data", body.get("scores", [body]))
            found.extend(items)
        return found

    @property
    def everything(self) -> str:
        """All text that would leave the machine, for searching."""
        self.flush()
        spans = [span.to_json() for span in self.exporter.get_finished_spans()]
        return "\n".join([*spans, json.dumps(self.score_requests)])


TracerFactory = Callable[..., LangfuseTracer]


@pytest.fixture
def recorder() -> Recorder:
    return Recorder()


@pytest.fixture
def make_tracer(recorder: Recorder) -> Iterator[TracerFactory]:
    def make(*, share: bool = False) -> LangfuseTracer:
        settings = Settings(
            _env_file=None,
            langfuse_public_key=f"pk-lf-test-{next(_numbers)}",
            langfuse_secret_key="sk-lf-test",  # noqa: S106
            langfuse_base_url="https://langfuse.test",
            agent_model="test/model-1",
        )
        tracer = create_tracer(
            settings,
            prompt_version="prompt-7",
            share=share,
            span_exporter=recorder.exporter,
            tracer_provider=recorder.provider,
            httpx_client=httpx.Client(transport=httpx.MockTransport(recorder.answer)),
        )
        assert isinstance(tracer, LangfuseTracer)
        recorder.tracers.append(tracer)
        return tracer

    yield make
    recorder.provider.shutdown()


@pytest.fixture
def tracer(make_tracer: TracerFactory) -> LangfuseTracer:
    return make_tracer()
