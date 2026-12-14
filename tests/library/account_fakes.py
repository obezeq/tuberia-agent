"""An invented TuberIA account that can follow, summarize and ask. Everything stays in memory.

One `FakeTuberia` is one account: for two people, make two. `fake.server` goes straight to `McpLibrary`, or
to `account_server({key: fake})` for HTTP with keys.
"""

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal

import anyio
import mcp_types
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult
from library_fakes import EXAMPLES, snapshot
from mcp import MCPError
from pydantic import BaseModel, Field

from tuberia_agent.library import account_contract, contract
from tuberia_agent.library.server import ChannelArg, Language, Optional, create_server
from tuberia_agent.library.snapshot import SnapshotLibrary
from tuberia_agent.ports import LibraryError

READ = frozenset({"channels:read", "summaries:read"})
WRITE = frozenset({"channels:write", "summaries:create"})
_SCOPES = {
    "list_followed_channels": "channels:read",
    "follow_channel": "channels:write",
    "summarize_video": "summaries:create",
}
_EXAMPLE_VIDEO = EXAMPLES["get_summary"]["video"]
_VIDEO_LINK = re.compile(r"https?://(?:www\.youtube\.com/watch\?v=|youtu\.be/)([\w-]{11})")


@dataclass
class _Job:
    ready_after_reads: int = 0
    ends: Literal["succeeded", "failed"] = "succeeded"
    code: str = "VIDEO_NOT_SUMMARIZABLE"
    """Why it failed, when it ends so."""
    wait: contract.Wait | None = None
    submitted: bool = False

    @property
    def status(self) -> str:
        return "running" if self.wait or self.ready_after_reads > 0 else self.ends


class FakeTuberia:
    def __init__(
        self,
        library: SnapshotLibrary | None = None,
        *,
        scopes: frozenset[str] = READ | WRITE,
        follow_limit: int = 100,
        credits: int = 100,
        links: int = 100,
        asks: int = 50,
    ) -> None:
        self.library = library or snapshot()
        self.scopes = scopes
        self.follow_limit, self.credits, self.links, self.asks = follow_limit, credits, links, asks
        self.calls: list[tuple[str, dict[str, Any]]] = []
        """Every call as it arrived, reads and refused calls included."""
        self.writes: list[tuple[str, str]] = []
        """The changes that were really made: the tool, and a channel or a video id."""
        self.followed = [_known(item) for item in self.library.channels(100, None).channels]
        self.missing: set[str] = set()
        """Handles and ids that YouTube does not have. Any other one exists."""
        self.answer: dict[str, Any] = EXAMPLES["ask"]["answer"]
        """What every question gets, with the question itself put in."""
        self._jobs: dict[str, _Job] = {}
        self._failures: dict[str, str] = {}
        self._delays: dict[str, float] = {}
        self._revoked = False
        self.server = serve(self, lambda: self)

    # What a test can make happen

    def fail(self, tool: str, error: str) -> None:
        """The next call of this tool changes nothing and answers `error`, such as "CODE: detail"."""
        self._failures[tool] = error

    def lose_answer(self, tool: str, *, for_sec: float = 2) -> None:
        """The next call of this tool does its work and answers too late. Give the client less time."""
        self._delays[tool] = for_sec

    def job(
        self,
        youtube_id: str,
        *,
        ready_after_reads: int = 0,
        ends: Literal["succeeded", "failed"] = "succeeded",
        code: str = "VIDEO_NOT_SUMMARIZABLE",
        wait: contract.Wait | None = None,
    ) -> None:
        """How the summary of this video will go. With `wait`, it does not finish."""
        self._jobs[youtube_id] = _Job(ready_after_reads, ends, code, wait)

    def revoke(self) -> None:
        """The person deleted the key."""
        self._revoked = True

    # Reads, called by the server of the snapshot

    def channels(self, limit: int, cursor: str | None) -> contract.ChannelList:
        """One page: paging is tested elsewhere."""
        self._enter("list_followed_channels")
        return contract.ChannelList(channels=tuple(self.followed[:limit]), next_cursor=None)

    def latest(self, **filters: Any) -> contract.LatestSummaries:
        self._enter("get_latest_summaries")
        return self.library.latest(**filters)

    def search_summaries(self, query: str, **filters: Any) -> contract.SummarySearchResult:
        self._enter("search_summaries")
        return self.library.search_summaries(query, **filters)

    def search_moments(self, query: str, **filters: Any) -> contract.MomentSearchResult:
        self._enter("search_moments")
        return self.library.search_moments(query, **filters)

    def summary(self, video: str, **options: Any) -> contract.SummaryAnswer:
        self._enter("get_summary")
        link = _VIDEO_LINK.match(video)
        youtube_id = link[1] if link else video
        job = self._jobs.get(youtube_id)
        if job is None or not job.submitted:
            return self.library.summary(video, **options)
        job.ready_after_reads -= 1
        if job.status == "succeeded":
            return _invented(youtube_id)
        state = {"running": "processing", "failed": "failed"}[job.status]
        return contract.SummaryAnswer(
            video=_invented(youtube_id).video, summary_state=state, summary=None, wait=job.wait
        )

    # Changes and questions

    def follow(self, channel: str, notify: str | None) -> account_contract.FollowAnswer:
        self._enter("follow_channel")
        name = channel.rstrip("/").rpartition("/")[2]
        if not (name.startswith(("@", "UC")) or re.search(r"/(?:c|user)/", channel)):
            raise LibraryError("INVALID_CHANNEL_INPUT", "Send a handle, a channel link or a UC id.")
        if name in self.missing:
            raise LibraryError("CHANNEL_NOT_FOUND", "YouTube has no such channel.")
        before = next((c for c in self.followed if name.casefold() == (c.handle or "").casefold()), None)
        before = before or next((c for c in self.followed if name in (c.youtube_channel_id, c.id)), None)
        if before is None and len(self.followed) >= self.follow_limit:
            raise LibraryError("PLAN_LIMIT_REACHED", "Your plan has no room for another channel.")
        found = before or _new_channel(name)
        if before is None:
            self.followed.insert(0, found)
        if before is None or notify:
            self.writes.append(("follow_channel", name))
        return account_contract.FollowAnswer(
            channel=account_contract.NewChannel(
                id=found.id,
                title=found.title,
                youtube_channel_id=found.youtube_channel_id,
                handle=found.handle,
                url=found.url,
            ),
            already_following=before is not None,
        )

    def summarize(self, url: str) -> account_contract.JobAnswer:
        """Answers at once, as if `waitSeconds` had passed. A new summary costs one credit and one link."""
        self._enter("summarize_video")
        link = _VIDEO_LINK.match(url)
        if not link:
            raise LibraryError("INVALID_VIDEO_URL", "Send the link of one YouTube video.")
        youtube_id = link[1]
        try:
            known = self.library.summary(youtube_id)
        except LibraryError:
            known = None
        if known:
            return _finished(known, charged=0)
        job = self._jobs.setdefault(youtube_id, _Job())
        if not job.submitted:
            if self.links < 1:
                raise LibraryError("PLAN_LIMIT_REACHED", "You used every link of this month.")
            if self.credits < 1:
                raise LibraryError("INSUFFICIENT_CREDITS", "There are not enough credits.")
            job.submitted = True
            self.links -= 1
            self.credits -= job.ends == "succeeded"  # a failed summary is refunded
            self.writes.append(("summarize_video", youtube_id))
        if job.status == "succeeded":
            return _finished(_invented(youtube_id), charged=1)
        failed = account_contract.JobError(code=job.code, message="This video could not be summarized.")
        return account_contract.JobAnswer(
            status=job.status, error=failed if job.status == "failed" else None, wait=job.wait
        )

    def ask(self, question: str, *, scopes: int) -> account_contract.AskAnswer:
        self._enter("ask")
        if scopes > 1:
            raise LibraryError("VALIDATION_FAILED", "Send a video or a channel, not both.")
        if self.asks < 1:
            raise LibraryError("ASK_LIMIT_REACHED", "You used every question of today.")
        self.asks -= 1
        return account_contract.AskAnswer(
            answer=account_contract.AskedAnswer.model_validate(self.answer | {"question": question}),
            quota=account_contract.Quota(remaining=self.asks),
        )

    # Called by the server for every call

    def received(self, tool: str, arguments: dict[str, Any]) -> None:
        self.calls.append((tool, arguments))
        if self._revoked:
            # A real server refuses before MCP starts. The client reports both the same way.
            raise MCPError(
                code=mcp_types.INTERNAL_ERROR, message="API_KEY_INVALID: This key is not valid any more."
            )

    def delay(self, tool: str) -> float:
        return self._delays.pop(tool, 0)

    def _enter(self, tool: str) -> None:
        """In the order of a real server: the permission of the key first, then anything else."""
        scope = _SCOPES.get(tool, "summaries:read")
        if scope not in self.scopes:
            raise LibraryError("INSUFFICIENT_SCOPE", f"{tool} needs an API key with the scope {scope}.")
        if error := self._failures.pop(tool, None):
            code, _, detail = error.partition(": ")
            raise LibraryError(code, detail)


class _Register(Middleware):
    """Tells an account what it received, before the arguments are checked."""

    def __init__(self, current: Callable[[], object]) -> None:
        self._current = current

    async def on_call_tool(self, context: MiddlewareContext[Any], call_next: Any) -> ToolResult:
        account = self._current()
        if isinstance(account, FakeTuberia):
            account.received(context.message.name, dict(context.message.arguments or {}))
        result: ToolResult = await call_next(context)
        return result


def serve(account: Any, current: Callable[[], object]) -> FastMCP:
    """The eight tools over an account. `current` says whose call this is when `account` stands for many."""
    server = create_server(account)
    server.add_middleware(_Register(current))

    async def answer(tool: str, work: Callable[[], BaseModel]) -> ToolResult:
        try:
            result = work()
        except LibraryError as error:
            raise ToolError(str(error)) from None
        await anyio.sleep(account.delay(tool))
        return ToolResult(structured_content=result.model_dump(mode="json", by_alias=True))

    @server.tool
    async def follow_channel(
        channel: ChannelArg, notify: Optional[Literal["always", "default", "digest_only"]]
    ) -> ToolResult:
        return await answer("follow_channel", lambda: account.follow(channel, notify))

    @server.tool
    async def summarize_video(
        url: Annotated[str, Field(min_length=1, max_length=2048)],
        language: Optional[Language],
        waitSeconds: Annotated[int, Field(ge=0, le=25)] = 20,
    ) -> ToolResult:
        return await answer("summarize_video", lambda: account.summarize(url))

    @server.tool
    async def ask(
        question: Annotated[str, Field(min_length=2, max_length=500)],
        video: Optional[str],
        channel: Optional[ChannelArg],
        language: Optional[Language],
    ) -> ToolResult:
        return await answer(
            "ask", lambda: account.ask(question, scopes=sum(scope is not None for scope in (video, channel)))
        )

    return server


def still_running(ready_at: str | None = None) -> contract.Wait:
    """For `FakeTuberia.job`: the video takes long, and TuberIA may know until when."""
    return contract.Wait(reason="processing", note="Still processing.", estimated_ready_at=ready_at)


def _youtube_id(name: str) -> str:
    return "UC" + hashlib.sha256(name.casefold().encode()).hexdigest()[:22]


def _known(item: contract.FollowedChannel) -> contract.FollowedChannel:
    """The snapshot knows no handles or ids of channels, so they are invented from the title."""
    youtube_id = _youtube_id(item.title)
    return item.model_copy(
        update={
            "youtube_channel_id": youtube_id,
            "handle": "@" + re.sub(r"[^a-z0-9]", "", item.title.lower()),
            "url": f"https://www.youtube.com/channel/{youtube_id}",
        }
    )


def _new_channel(name: str) -> contract.FollowedChannel:
    youtube_id = name if name.startswith("UC") else _youtube_id(name)
    digest = hashlib.sha256(youtube_id.encode()).hexdigest()
    return contract.FollowedChannel(
        id=f"0192f1c4-0000-7000-8000-{digest[:12]}",
        title=name.removeprefix("@"),
        youtube_channel_id=youtube_id,
        handle=name if name.startswith("@") else None,
        url=f"https://www.youtube.com/channel/{youtube_id}",
    )


def _invented(youtube_id: str) -> contract.SummaryAnswer:
    """The summary of the published example, as if it were about this video."""
    text = json.dumps(EXAMPLES["get_summary"]).replace(_EXAMPLE_VIDEO["youtubeVideoId"], youtube_id)
    return contract.SummaryAnswer.model_validate_json(text)


def _finished(answer: contract.SummaryAnswer, *, charged: int) -> account_contract.JobAnswer:
    return account_contract.JobAnswer(
        status="succeeded", credits_charged=charged, summary=answer.summary, video=answer.video
    )
