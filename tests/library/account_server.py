"""A TuberIA server on this machine where every key opens a different invented account."""

import gc
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from time import monotonic, sleep
from typing import Any

from account_fakes import serve
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from fastmcp.server.dependencies import get_access_token
from library_fakes import SNAPSHOT_DATE, TopicEmbedder, gold, http_server, videos
from pydantic import SecretStr
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from tuberia_agent.library import contract
from tuberia_agent.library.snapshot import SnapshotLibrary
from tuberia_agent.ports import LibraryError


def key(name: str) -> str:
    """An invented key in the shape of a real one."""
    return f"tbr_test_{name:x<38}"


ANA, LUIS = key("ana"), key("luis")


def account(owner: str, *, by_meaning: bool = True) -> SnapshotLibrary:
    """The invented library, with the owner in every title and channel, so two accounts can be told apart."""
    renamed = [
        video.model_copy(update={"channel": f"{owner} {video.channel}", "title": f"{owner}: {video.title}"})
        for video in videos()
    ]
    return SnapshotLibrary(renamed, gold(), SNAPSHOT_DATE, TopicEmbedder() if by_meaning else None)


class Empty:
    """An account that was just opened."""

    def channels(self, limit: int, cursor: str | None) -> contract.ChannelList:
        return contract.ChannelList(channels=(), next_cursor=None)

    def latest(self, **_: object) -> contract.LatestSummaries:
        return contract.LatestSummaries(items=(), next_cursor=None)


@dataclass(frozen=True)
class Refuses:
    """An account whose tools answer an error, all of them or only the ones named."""

    code: str
    detail: str = "Refused."
    only: tuple[str, ...] = ()
    otherwise: Any = None

    def __getattr__(self, tool: str) -> Any:
        if self.only and tool not in self.only:
            return getattr(self.otherwise, tool)

        def refuse(*_: object, **__: object) -> None:
            raise LibraryError(self.code, self.detail)

        return refuse


@dataclass(frozen=True)
class Problem:
    """An answer that comes before MCP starts."""

    status: int
    body: dict[str, Any]
    headers: Mapping[str, str] = field(default_factory=dict)


class _ByKey:
    def __init__(self, accounts: Mapping[str, Any]) -> None:
        self._accounts = accounts

    def current(self) -> Any:
        token = get_access_token()
        assert token is not None
        return self._accounts[token.token]

    def __getattr__(self, tool: str) -> Any:
        return getattr(self.current(), tool)


@dataclass
class AccountServer:
    url: str = ""
    requests: list[dict[str, str]] = field(default_factory=list)
    """The headers of every request."""

    def requests_with(self, key: str) -> int:
        return sum(headers.get("authorization") == f"Bearer {key}" for headers in self.requests)


@contextmanager
def account_server(accounts: Mapping[str, Any], *, port: int = 0) -> Iterator[AccountServer]:
    """Serve one account for each key. A `Problem` in place of an account is answered before MCP starts.

    A `FakeTuberia` can also follow, summarize and ask.
    """
    by_key = _ByKey(accounts)
    server = serve(by_key, by_key.current)
    server.auth = StaticTokenVerifier(tokens={key: {"client_id": key, "scopes": []} for key in accounts})
    seen = AccountServer()
    inner: ASGIApp = server.http_app(stateless_http=True, json_response=True)

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = {name.decode().lower(): value.decode() for name, value in scope["headers"]}
            seen.requests.append(headers)
            answer = accounts.get(headers.get("authorization", "").removeprefix("Bearer "))
            if isinstance(answer, Problem):
                await JSONResponse(answer.body, answer.status, dict(answer.headers))(scope, receive, send)
                return
        await inner(scope, receive, send)

    with http_server(app, port) as url:
        seen.url = f"{url}/mcp"
        yield seen


def settled(condition: Callable[[], bool]) -> bool:
    end = monotonic() + 5
    while not condition() and monotonic() < end:
        gc.collect()
        sleep(0.05)
    return condition()


def holds(secret: str) -> bool:
    """A SecretStr with the key is still alive somewhere in the process."""
    return any(isinstance(each, SecretStr) and each.get_secret_value() == secret for each in gc.get_objects())
