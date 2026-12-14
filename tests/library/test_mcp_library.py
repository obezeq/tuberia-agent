"""What the client sends, and what it does when a server fails."""

import datetime as dt
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from typing import Any

import pytest
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult
from library_fakes import BRIDGES, EXAMPLES, SNAPSHOT_DATE, http_server, snapshot
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from tuberia_agent.library.client import McpLibrary, live_target
from tuberia_agent.library.server import create_server
from tuberia_agent.ports import LibraryError
from tuberia_agent.research.retrieval import search_library

Answer = dict[str, Any] | Exception


class Scripted(Middleware):
    """A server that records the arguments of every call and plays a list of answers."""

    def __init__(self, *answers: Answer) -> None:
        self.calls: list[dict[str, Any] | None] = []
        self.server = FastMCP("scripted", middleware=[self])
        self._answers = iter(answers)

    async def on_call_tool(self, context: MiddlewareContext[Any], call_next: Any) -> ToolResult:
        self.calls.append(context.message.arguments)
        answer = next(self._answers)
        if isinstance(answer, Exception):
            raise answer
        return ToolResult(structured_content=answer)


@contextmanager
def opened(target: Any, waits: list[float] | None = None, **options: Any) -> Iterator[McpLibrary]:
    sleep: Callable[[float], None] = (waits if waits is not None else []).append
    with McpLibrary(target, mode="live", as_of=dt.date(2026, 12, 13), sleep=sleep, **options) as library:
        yield library


def test_latest_sends_one_fixed_since_on_every_page_and_no_nulls() -> None:
    item = EXAMPLES["get_latest_summaries"]["items"][0]
    server = Scripted(
        {"items": [item] * 25, "nextCursor": "next"},
        {"items": [item] * 5, "nextCursor": "more"},
    )
    with opened(server.server) as library:
        assert len(library.latest(days=7, limit=30)) == 30
    since = "2026-12-06T00:00:00.000Z"
    assert server.calls == [{"since": since, "limit": 25}, {"since": since, "limit": 5, "cursor": "next"}]


def test_without_search_by_meaning_the_server_is_not_asked_and_nobody_is_warned() -> None:
    server = Scripted(EXAMPLES["search_summaries"])
    with opened(server.server, search_by_meaning=False) as library:
        result = search_library(library, "solar panels", ["panels"])
    assert result.hits
    assert result.warning is None
    assert server.calls == [{"query": "panels", "limit": 25}]


def test_channels_are_read_once_page_by_page() -> None:
    page = EXAMPLES["list_followed_channels"]
    server = Scripted(page | {"nextCursor": "next"}, page)
    with opened(server.server) as library:
        assert len(library.info().channels) == len(library.info().channels) == 2
    assert server.calls == [{"limit": 100}, {"limit": 100, "cursor": "next"}]


@pytest.mark.parametrize(
    ("detail", "expected"),
    [("Too many requests. Retry in 17 s.", [17.0]), ("Two questions are already being answered.", [5.0])],
)
def test_a_rate_limit_waits_as_long_as_the_server_asks(detail: str, expected: list[float]) -> None:
    server = Scripted(ToolError(f"RATE_LIMITED: {detail}"), EXAMPLES["get_summary"])
    waits: list[float] = []
    with opened(server.server, waits) as library:
        assert library.get_summary("Ab3dEf6hIj9").video.channel == "Solar Lab"
    assert waits == expected


@pytest.mark.parametrize(
    ("error", "calls"),
    [
        ("INTERNAL_ERROR: Something broke.", 3),
        ("SERVICE_UNAVAILABLE: Moment search is off.", 2),
        ("RATE_LIMITED: Too many requests. Retry in 55 s.", 1),
        ("VIDEO_NOT_FOUND: No such video.", 1),
        ("INSUFFICIENT_SCOPE: The key can not read.", 1),
    ],
)
def test_only_passing_errors_are_retried(error: str, calls: int) -> None:
    server = Scripted(*[ToolError(error)] * 4)
    with opened(server.server) as library, pytest.raises(LibraryError) as caught:
        library.get_summary("Ab3dEf6hIj9")
    assert str(caught.value) == error
    assert len(server.calls) == calls


def test_an_answer_in_an_unknown_shape_is_reported_once() -> None:
    server = Scripted({"unexpected": True})
    with opened(server.server) as library, pytest.raises(LibraryError) as caught:
        library.get_summary("Ab3dEf6hIj9")
    assert caught.value.code == "INVALID_RESPONSE"


def test_a_server_that_is_down_is_a_connection_error() -> None:
    waits: list[float] = []
    with (
        opened(live_target("http://127.0.0.1:9/mcp", "key"), waits) as library,
        pytest.raises(LibraryError) as caught,
    ):
        library.info()
    assert caught.value.code == "CONNECTION_FAILED"
    assert waits == [0.5, 1.0]


def test_a_wrong_key_says_so() -> None:
    server = create_server(snapshot())
    server.auth = StaticTokenVerifier(tokens={"right": {"client_id": "test", "scopes": []}})
    with (
        http_server(server.http_app(stateless_http=True, json_response=True)) as url,
        opened(live_target(f"{url}/mcp", "wrong")) as library,
        pytest.raises(LibraryError) as caught,
    ):
        library.info()
    assert caught.value.code == "API_KEY_INVALID"


def test_a_problem_before_mcp_starts_keeps_its_code_and_wait() -> None:
    requests: list[str | None] = []

    async def refuse(request: Request) -> Response:
        requests.append(request.headers.get("authorization"))
        problem = {"code": "RATE_LIMITED", "detail": "Too many requests."}
        return JSONResponse(problem, 429, {"Retry-After": "7", "Content-Type": "application/problem+json"})

    waits: list[float] = []
    with (
        http_server(Starlette(routes=[Route("/mcp", refuse, methods=["POST"])])) as url,
        opened(live_target(f"{url}/mcp", "key"), waits) as library,
        pytest.raises(LibraryError, match=r"RATE_LIMITED: Too many requests\. Retry in 7 s\."),
    ):
        library.info()
    assert waits == [7.0, 7.0]
    assert requests == ["Bearer key"] * 3


def test_a_lost_connection_is_opened_again() -> None:
    server = create_server(snapshot())

    def app() -> Any:
        return server.http_app(stateless_http=True, json_response=True)

    with ExitStack() as later:
        with http_server(app()) as url:
            port = int(url.rpartition(":")[2])

            def restart(_: float) -> None:
                later.enter_context(http_server(app(), port))

            library = later.enter_context(
                McpLibrary(live_target(f"{url}/mcp", "key"), mode="live", as_of=SNAPSHOT_DATE, sleep=restart)
            )
            library.info()
        assert library.get_summary(BRIDGES).video.youtube_id == BRIDGES


def test_the_preview_key_is_sent_only_when_there_is_one() -> None:
    assert live_target("https://example.test/mcp", "key", "open").headers == {"X-Preview-Key": "open"}
    assert live_target("https://example.test/mcp", "key").headers == {}
