"""A small library and a scripted chat model, so whole runs work without a network or a key."""

import re
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any, Literal

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from tuberia_agent.domain.answer import AnswerPart, CitedMoment, QuickAnswer
from tuberia_agent.domain.brief import Claim, Support, Verdict
from tuberia_agent.domain.evidence import (
    Channel,
    Evidence,
    LibraryInfo,
    Passage,
    PassageKind,
    SearchHit,
    Video,
    VideoSummary,
)
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import RunResult
from tuberia_agent.ports import LibraryError


def video(name: str, channel: str = "Sleep Lab") -> Video:
    return Video(
        video_id=name, youtube_id=f"yt-{name}", title=f"About {name}", channel=channel, duration_sec=3600
    )


def passage(
    of: Video,
    text: str,
    second: int | None = 60,
    kind: PassageKind = PassageKind.SUMMARY,
    **extra: Any,
) -> Passage:
    return Passage(video=of, text=text, start_sec=second, kind=kind, **extra)


class FakeLibrary:
    """Every search returns the scripted hits, or raises the scripted error."""

    def __init__(
        self,
        moments: Sequence[SearchHit] | LibraryError = (),
        words: Sequence[SearchHit] | LibraryError = (),
        summaries: dict[str, VideoSummary] | None = None,
    ) -> None:
        self.moments = moments
        self.words = words
        self.summaries = summaries or {}
        self.queries: list[tuple[str, str, str | None]] = []

    def info(self) -> LibraryInfo:
        channels = (Channel(channel_id="c1", title="Sleep Lab"), Channel(channel_id="c2", title="Run Club"))
        return LibraryInfo(mode="snapshot", as_of="2026-12-12", channels=channels)

    def search_moments(self, query: str, *, channel: str | None = None, limit: int = 20) -> list[SearchHit]:
        self.queries.append(("moments", query, channel))
        return self._hits(self.moments)

    def search_summaries(self, query: str, *, channel: str | None = None, limit: int = 25) -> list[SearchHit]:
        self.queries.append(("words", query, channel))
        return self._hits(self.words)

    def get_summary(self, video: str, *, detail: Literal["full", "compact"] = "full") -> VideoSummary:
        if video not in self.summaries:
            raise LibraryError("VIDEO_NOT_FOUND", "No such video.")
        return self.summaries[video]

    def latest(self, *, days: int, channel: str | None = None, limit: int = 50) -> list[Video]:
        return [summary.video for summary in self.summaries.values()]

    def latest_summaries(
        self, *, days: int, channel: str | None = None, limit: int = 20
    ) -> list[VideoSummary]:
        return list(self.summaries.values())[:limit]

    @staticmethod
    def _hits(hits: Sequence[SearchHit] | LibraryError) -> list[SearchHit]:
        if isinstance(hits, LibraryError):
            raise hits
        return list(hits)


Step = AIMessage | Callable[[list[BaseMessage]], AIMessage] | Exception


class ScriptedChatModel(BaseChatModel):
    """Plays a fixed list of steps and records what it was sent."""

    script: list[Any]
    calls: list[list[BaseMessage]] = Field(default_factory=list)
    offered: list[list[str]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def _get_ls_params(self, stop: Any = None, **kwargs: Any) -> Any:
        return {"ls_provider": "openrouter", "ls_model_name": "scripted-1", "ls_model_type": "chat"}

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        self.offered.append([tool["name"] if isinstance(tool, dict) else tool.name for tool in tools])
        return self

    def _generate(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        step: Step = self.script[len(self.calls)]
        self.calls.append(list(messages))
        if isinstance(step, Exception):
            raise step
        message = step(messages) if callable(step) else step
        return ChatResult(generations=[ChatGeneration(message=message.model_copy(deep=True))])


_calls = iter(range(1, 1_000_000))


def call(tool: str, **args: Any) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": tool, "args": args, "id": f"call-{next(_calls)}"}],
        usage_metadata={"input_tokens": 100, "output_tokens": 10, "total_tokens": 110},
        response_metadata={"cost": 0.001},
    )


def last_result(messages: list[BaseMessage]) -> ToolMessage:
    return next(message for message in reversed(messages) if isinstance(message, ToolMessage))


def save_last_checked(messages: list[BaseMessage]) -> AIMessage:
    """What a model does after a check: copy the draft id out of the result."""
    found = re.search(r"draft_id: (\w+)", last_result(messages).text)
    assert found is not None, last_result(messages).text
    return call("save_brief", draft_id=found[1])


class FakeJudge:
    """Supports every claim, except those that contain the word it was told to reject."""

    name = "fake-judge"

    def __init__(self, reject: str | None = None) -> None:
        self.reject = reject
        self.judged: list[str] = []

    def judge(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Verdict:
        self.judged.append(claim.text)
        bad = self.reject is not None and self.reject in claim.text
        support = Support.UNSUPPORTED if bad else Support.SUPPORTED
        return Verdict(support=support, confidence=0.95, judge=self.name)


class FakeTracer:
    """Records what the runner reports, and is its own trace."""

    callbacks: Sequence[BaseCallbackHandler] = ()

    def __init__(self) -> None:
        self.started: list[tuple[str, str, str, str]] = []
        self.finished: list[RunResult] = []
        self.reviews: list[tuple[str | None, bool, str]] = []
        self.is_open = False

    @contextmanager
    def start_run(self, run_id: str, question: str, session_id: str, mode: str) -> Iterator["FakeTracer"]:
        self.started.append((run_id, question, session_id, mode))
        self.is_open = True
        try:
            yield self
        finally:
            self.is_open = False

    @property
    def trace_id(self) -> str | None:
        return self.trace_id_for(self.started[-1][0])

    def trace_id_for(self, run_id: str) -> str | None:
        return f"trace-{run_id}"

    def finish(self, result: RunResult) -> None:
        assert self.is_open
        self.finished.append(result)

    def url(self) -> str | None:
        assert not self.is_open
        return "https://trace.example/1"

    def score_review(self, trace_id: str | None, approved: bool, note: str) -> None:
        self.reviews.append((trace_id, approved, note))


_video = video  # `ask` has an argument with that name


class FakeQuickAnswers:
    """Records every question, and gives one fixed answer or raises the scripted error."""

    def __init__(self, error: LibraryError | None = None) -> None:
        self.error = error
        self.asked: list[tuple[str, Language]] = []

    def ask(
        self, question: str, *, language: Language, video: str | None = None, channel: str | None = None
    ) -> QuickAnswer:
        self.asked.append((question, language))
        if self.error:
            raise self.error
        part = AnswerPart(text="Yes, for 20 minutes.", cites=(1,))
        moment = CitedMoment(number=1, video=_video("naps"), start_sec=120)
        return QuickAnswer(question=question, parts=(part,), moments=(moment,), covered=True, left_today=4)
