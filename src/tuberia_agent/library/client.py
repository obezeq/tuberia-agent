"""The library as the application sees it: one MCP client for the bundled snapshot and for a live server."""

import datetime as dt
import json
import logging
import re
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from functools import partial
from threading import Lock
from types import TracebackType
from typing import Any, Literal, Self

import httpx2
import mcp_types
from anyio.from_thread import BlockingPortal, start_blocking_portal
from fastmcp import Client, FastMCP
from fastmcp.client.transports import ClientTransport, StreamableHttpTransport
from fastmcp.telemetry import suppress_fastmcp_telemetry
from mcp import MCPError
from pydantic import BaseModel, ValidationError

from tuberia_agent.domain.evidence import Channel, LibraryInfo, SearchHit, Video, VideoSummary
from tuberia_agent.domain.run import ServerCall
from tuberia_agent.library import contract, parsing
from tuberia_agent.ports import LibraryError

# For reads only, where a retry is always safe. A switched-off search is asked once more, not twice.
_RETRIES = {"RATE_LIMITED": 2, "INTERNAL_ERROR": 2, "CONNECTION_FAILED": 2, "SERVICE_UNAVAILABLE": 1}
_FIRST_WAIT_SEC = 0.5
_RATE_LIMIT_WAIT_SEC = 5.0
_LONGEST_WAIT_SEC = 30.0
_PAGE = 25

_CODE_AND_DETAIL = re.compile(r"([A-Z][A-Z0-9_]+): (.*)", re.DOTALL)
_RETRY_IN = re.compile(r"Retry in (\d+) s")

logger = logging.getLogger(__name__)


def live_target(url: str, api_key: str, preview_key: str | None = None) -> StreamableHttpTransport:
    """A live TuberIA server, for `McpLibrary`. `preview_key` opens a server that is not public yet."""
    headers = {"X-Preview-Key": preview_key} if preview_key else None
    return StreamableHttpTransport(url, headers=headers, auth=api_key, httpx_client_factory=_http_client)


class McpLibrary:
    """Implements `ports.Library`. Open it with `with`: one MCP session serves every call, from any thread.

    Without `search_by_meaning`, that search finds nothing and does not call the server. It is off on purpose,
    so it is not an error.
    """

    def __init__(
        self,
        client_target: FastMCP | ClientTransport,
        *,
        mode: str,
        as_of: dt.date | Callable[[], dt.date],
        search_by_meaning: bool = True,
        private: bool = False,
        timeout_sec: float = 15,
        sleep: Callable[[float], None] = time.sleep,
        observer: Callable[[ServerCall], None] | None = None,
    ) -> None:
        """`observer` hears about every request, in the thread and context of the caller."""
        self._target = client_target
        self._mode = mode
        self._as_of = as_of
        """A fixed date for a library that never changes, or a function for one that does."""
        self._search_by_meaning = search_by_meaning
        self._private = private
        """Leave no trace of the calls. FastMCP would report them to whatever the process traces to."""
        self._timeout_sec = timeout_sec
        self._sleep = sleep
        self._observer = observer
        self._retry = True
        self._lock = Lock()
        self._portal_manager: AbstractContextManager[BlockingPortal] | None = None
        self._portal: BlockingPortal | None = None
        self._session: AbstractContextManager[Any] | None = None
        self._client: Client[Any] | None = None
        self._channels: tuple[Channel, ...] | None = None

    def __enter__(self) -> Self:
        self._portal_manager = start_blocking_portal()
        self._portal = self._portal_manager.__enter__()
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self.close()

    def close(self) -> None:
        """End the session. Safe from any thread, also while a call is running: that call fails."""
        with self._lock:
            # First, so that a call that retries can not open a new session.
            portal_manager, self._portal_manager, self._portal = self._portal_manager, None, None
            self._close_session()
        if portal_manager:
            portal_manager.__exit__(None, None, None)

    @contextmanager
    def impatient(self) -> Iterator[None]:
        """Try every call once, for when a person is looking at a form and wants to know why it failed."""
        self._retry = False
        try:
            yield
        finally:
            self._retry = True

    def info(self) -> LibraryInfo:
        if self._channels is None or callable(self._as_of):
            self._channels = self.channels()
        return LibraryInfo(mode=self._mode, as_of=self._today().isoformat(), channels=self._channels)

    def channels(self) -> tuple[Channel, ...]:
        """The followed channels at this moment, newest follow first. `info` may remember an older list."""
        channels: list[Channel] = []
        cursor: str | None = None
        while True:
            page = self.read("list_followed_channels", contract.ChannelList, limit=100, cursor=cursor)
            channels += map(parsing.channel, page.channels)
            cursor = page.next_cursor
            if cursor is None:
                return tuple(channels)

    def search_moments(self, query: str, *, channel: str | None = None, limit: int = 20) -> list[SearchHit]:
        if not self._search_by_meaning:
            return []
        result = self.read(
            "search_moments", contract.MomentSearchResult, query=query, channel=channel, limit=limit
        )
        return parsing.moment_hits(result)

    def search_summaries(self, query: str, *, channel: str | None = None, limit: int = 25) -> list[SearchHit]:
        result = self.read(
            "search_summaries", contract.SummarySearchResult, query=query, channel=channel, limit=limit
        )
        return [parsing.summary_hit(item) for item in result.items]

    def get_summary(self, video: str, *, detail: Literal["full", "compact"] = "full") -> VideoSummary:
        return parsing.video_summary(
            self.read("get_summary", contract.SummaryAnswer, video=video, detail=detail)
        )

    def latest(self, *, days: int, channel: str | None = None, limit: int = 50) -> list[Video]:
        """Newest first, from the start of the day `days` before the library's date."""
        return [item.video for item in self.latest_summaries(days=days, channel=channel, limit=limit)]

    def latest_summaries(
        self, *, days: int, channel: str | None = None, limit: int = 20
    ) -> list[VideoSummary]:
        start = dt.datetime.combine(self._today() - dt.timedelta(days=days), dt.time(), dt.UTC)
        # The same `since` on every page: the cursor only works with the filters it was made for.
        since = start.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        found: list[VideoSummary] = []
        cursor: str | None = None
        while len(found) < limit:
            page = self.read(
                "get_latest_summaries",
                contract.LatestSummaries,
                since=since,
                channel=channel,
                limit=min(_PAGE, limit - len(found)),
                cursor=cursor,
            )
            found += [parsing.listed_summary(item) for item in page.items]
            cursor = page.next_cursor
            if cursor is None:
                break
        return found

    def read[T: BaseModel](self, tool: str, shape: type[T], **arguments: object) -> T:
        """Call a tool that changes nothing, waiting and trying again when that can help."""
        attempt = 0
        while True:
            try:
                return self._ask(tool, shape, arguments, self._timeout_sec)
            except LibraryError as error:
                wait = _wait_before_retry(error, attempt) if self._retry else None
                if wait is None:
                    raise
                logger.info("%s failed (%s). Trying again in %.1f s.", tool, error.code, wait)
            self._sleep(wait)
            attempt += 1

    def call_once[T: BaseModel](
        self, tool: str, shape: type[T], *, timeout_sec: float, **arguments: object
    ) -> T:
        """Call a tool that changes or spends something. Never sent again, whatever the error is.

        After CONNECTION_FAILED or INVALID_RESPONSE the change may have been made: read it back.
        """
        return self._ask(tool, shape, arguments, timeout_sec)

    def _ask[T: BaseModel](
        self, tool: str, shape: type[T], arguments: dict[str, object], timeout_sec: float
    ) -> T:
        """One request, and the word of it to whoever watches."""
        error = "CONNECTION_FAILED"  # for what is no LibraryError, such as closing while this waits
        try:
            answer = _parse(tool, shape, self._call(tool, arguments, timeout_sec))
            error = ""
            return answer
        except LibraryError as problem:
            error = problem.code
            raise
        finally:
            if self._observer:
                self._observer(ServerCall(tool=tool, error=error))

    def _today(self) -> dt.date:
        return self._as_of() if callable(self._as_of) else self._as_of

    def _call(self, tool: str, arguments: dict[str, object], timeout_sec: float) -> dict[str, Any] | None:
        # The contract refuses null: an argument without a value is left out.
        given = {name: value for name, value in arguments.items() if value is not None}
        client = None
        try:
            with suppress_fastmcp_telemetry() if self._private else nullcontext():
                portal, client = self._connected()
                result: mcp_types.CallToolResult = portal.call(
                    partial(client.call_tool_mcp, tool, given, timeout=timeout_sec)
                )
        except MCPError as error:
            raise _protocol_error(error) from error
        except (RuntimeError, OSError, httpx2.HTTPError) as error:
            if isinstance(error, RuntimeError) and client is not None and client.is_connected():
                raise LibraryError("INVALID_RESPONSE", f"{tool} answered in an unknown shape.") from error
            raise LibraryError("CONNECTION_FAILED", "The library server could not be reached.") from error
        if result.is_error:
            raise _tool_error(" ".join(getattr(block, "text", "") for block in result.content))
        data: dict[str, Any] | None = result.structured_content
        return data

    def _connected(self) -> tuple[BlockingPortal, Client[Any]]:
        """The open session, or a new one when there is none or the connection was lost."""
        with self._lock:
            if self._portal is None:
                raise ValueError("Open the library first: `with McpLibrary(...) as library:`")
            if self._client is None or not self._client.is_connected():
                self._close_session()
                # TuberIA speaks the 2025-11-25 revision. `legacy` asks for it without probing first.
                client: Client[Any] = Client(self._target, mode="legacy", init_timeout=self._timeout_sec)
                session = self._portal.wrap_async_context_manager(client)
                self._client = session.__enter__()
                self._session = session
            return self._portal, self._client

    def _close_session(self) -> None:
        if self._session is not None:
            with suppress(Exception):  # a lost connection may fail to say goodbye
                self._session.__exit__(None, None, None)
        self._session = self._client = None


def _parse[T: BaseModel](tool: str, shape: type[T], data: dict[str, Any] | None) -> T:
    try:
        return shape.model_validate(data)
    except ValidationError as error:
        raise LibraryError("INVALID_RESPONSE", f"{tool} answered in an unknown shape.") from error


def _wait_before_retry(error: LibraryError, attempt: int) -> float | None:
    """Seconds to wait before the next try. None when another try would not help."""
    if attempt >= _RETRIES.get(error.code, 0):
        return None
    if error.code != "RATE_LIMITED":
        return _FIRST_WAIT_SEC * (attempt + 1)
    asked = _RETRY_IN.search(error.detail)
    wait = float(asked[1]) if asked else _RATE_LIMIT_WAIT_SEC
    return wait if wait <= _LONGEST_WAIT_SEC else None


def _tool_error(text: str) -> LibraryError:
    match = _CODE_AND_DETAIL.fullmatch(text.strip())
    return LibraryError(match[1], match[2]) if match else LibraryError("INTERNAL_ERROR", text or "No detail.")


def _protocol_error(error: MCPError) -> LibraryError:
    message = error.error.message
    if match := _CODE_AND_DETAIL.fullmatch(message):
        return LibraryError(match[1], match[2])
    if error.error.code == mcp_types.INVALID_PARAMS:
        return LibraryError("VALIDATION_FAILED", message)
    if error.error.code in (mcp_types.CONNECTION_CLOSED, mcp_types.REQUEST_TIMEOUT):
        return LibraryError("CONNECTION_FAILED", "The library server did not answer.")
    return LibraryError("INTERNAL_ERROR", message)


class _ReadableProblems(httpx2.AsyncHTTPTransport):
    """Keeps the reason when a server refuses a request before MCP starts (bad key, plan, rate limit).

    The MCP client drops the status and body of such a response. Sent on as a JSON-RPC error with the same
    `CODE: detail` text as a tool error, it survives.
    """

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        response = await super().handle_async_request(request)
        if response.status_code not in (401, 403, 429) and response.status_code < 500:
            return response
        body = await response.aread()
        await response.aclose()
        error = {"code": mcp_types.INTERNAL_ERROR, "message": _problem_text(response, body)}
        return httpx2.Response(response.status_code, json={"jsonrpc": "2.0", "id": None, "error": error})


def _problem_text(response: httpx2.Response, body: bytes) -> str:
    try:
        problem = json.loads(body)
    except ValueError:
        problem = None
    if not isinstance(problem, dict):
        problem = {}
    usual = {401: "API_KEY_INVALID", 403: "ACCESS_DENIED", 429: "RATE_LIMITED"}
    if not problem:
        usual[401] = "ACCESS_DENIED"  # A page in front of the server, so the key was not even read.
    code = problem.get("code") or usual.get(response.status_code, "SERVICE_UNAVAILABLE")
    detail = problem.get("detail") or f"The server answered HTTP {response.status_code}."
    retry_after = response.headers.get("retry-after", "")
    return f"{code}: {detail}" + (f" Retry in {retry_after} s." if retry_after.isdigit() else "")


def _http_client(
    headers: dict[str, str] | None = None,
    timeout: httpx2.Timeout | None = None,
    auth: httpx2.Auth | None = None,
    **options: Any,
) -> httpx2.AsyncClient:
    # The MCP session sets the shorter limit of each call.
    return httpx2.AsyncClient(
        transport=_ReadableProblems(),
        headers=headers,
        timeout=timeout or httpx2.Timeout(60.0),
        auth=auth,
        **options,
    )
