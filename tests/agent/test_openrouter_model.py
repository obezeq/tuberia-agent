"""The model factory against a local stand-in for OpenRouter."""

import json
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import Any

import httpx
import pytest
from openrouter.errors import OpenRouterError
from pydantic import SecretStr

from tuberia_agent.agent.model import build_model, is_refused, is_transient
from tuberia_agent.deadline import TotalDeadline


class Busy(BaseHTTPRequestHandler):
    requests: list[dict[str, Any]]

    def do_POST(self) -> None:
        self.requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        body = b'{"error": {"code": 503, "message": "busy"}}'
        self.send_response(503)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        pass


@pytest.fixture
def busy(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, Any]]]:
    Busy.requests = []
    server = HTTPServer(("127.0.0.1", 0), Busy)
    Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("OPENROUTER_API_BASE", f"http://127.0.0.1:{server.server_port}")
    yield Busy.requests
    server.shutdown()
    server.server_close()


def test_a_busy_provider_is_asked_once_and_the_agent_decides_about_retries(
    busy: list[dict[str, Any]],
) -> None:
    with pytest.raises(OpenRouterError) as raised:
        build_model("some/model", SecretStr("not-a-key"), effort="low").invoke("hi")

    assert len(busy) == 1
    assert busy[0]["model"] == "some/model"
    assert busy[0]["provider"] == {"require_parameters": True}
    assert "temperature" not in busy[0]
    assert is_transient(raised.value)


@pytest.mark.parametrize(
    ("status", "again"), [(400, False), (401, False), (402, False), (429, True), (502, True)]
)
def test_only_passing_problems_are_retried(status: int, again: bool) -> None:
    assert is_transient(OpenRouterError("x", httpx.Response(status, text="x"))) is again


@pytest.mark.parametrize(("status", "refused"), [(401, True), (402, True), (429, False), (502, False)])
def test_a_refused_key_is_told_apart_from_a_busy_provider(status: int, refused: bool) -> None:
    assert is_refused(OpenRouterError("x", httpx.Response(status, text="x"))) is refused


def test_network_errors_are_retried_and_bugs_are_not() -> None:
    assert is_transient(httpx.ReadTimeout("slow"))
    assert not is_transient(KeyError("bug"))


def test_every_request_has_a_total_time_limit() -> None:
    model = build_model("some/model", SecretStr("not-a-key"), effort="low")

    assert isinstance(model.client.sdk_configuration.client._transport, TotalDeadline)
