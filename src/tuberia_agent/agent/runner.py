"""Runs the agent on one question and reports it as events. The outcome is decided here, in code."""

import logging
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import UTC, datetime
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel

from tuberia_agent.agent.builder import build_agent
from tuberia_agent.agent.limits import AgentLimits
from tuberia_agent.agent.prompt import opening_message
from tuberia_agent.agent.steps import StepFeed
from tuberia_agent.agent.tools import ResearchTools
from tuberia_agent.agent.tracing import Tracer
from tuberia_agent.agent.usage import UsageCounter
from tuberia_agent.domain.brief import Brief, Review
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Outcome, RunEvent, RunResult, StepFinished, StepStarted, Usage
from tuberia_agent.ports import BriefStore, Library, LibraryError
from tuberia_agent.research.checking import BriefChecker
from tuberia_agent.research.saving import BriefSaver

log = logging.getLogger(__name__)

_REFUSED_KEY = ("API_KEY_INVALID", "INSUFFICIENT_SCOPE", "FEATURE_NOT_IN_PLAN", "RESOURCE_OVER_PLAN_LIMIT")

_MESSAGES = {
    Outcome.SAVED: "The brief is saved as a draft and waits for a person to review it.",
    Outcome.SAVED_NOT_COVERED: "The library does not answer this. The draft says what is missing.",
    Outcome.CHECK_FAILED: "Some claims did not pass the check, so nothing was saved.",
    Outcome.INCOMPLETE: "The run ended before a brief was ready, so nothing was saved.",
}


class AgentResearcher:
    """Implements ports.Researcher. Each run gets its own ledger, checker, tools and graph."""

    def __init__(
        self,
        *,
        model: BaseChatModel,
        library: Library,
        checker_factory: Callable[[], BriefChecker],
        saver: BriefSaver,
        store: BriefStore,
        tracer: Tracer,
        limits: AgentLimits | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._model = model
        self._library = library
        self._new_checker = checker_factory
        self._saver = saver
        self._store = store
        self._tracer = tracer
        self._limits = limits or AgentLimits()
        self._clock = clock

    def run(self, question: str, *, session_id: str, language: Language | None = None) -> Iterator[RunEvent]:
        run_id, started = uuid4().hex, self._clock()
        language = language or Language.of(question) or Language.ENGLISH
        try:
            info = self._library.info()
        except Exception as error:
            log.warning("Run %s: the library did not answer (%s).", run_id, type(error).__name__)
            yield RunResult(
                run_id=run_id,
                question=question,
                outcome=Outcome.INCOMPLETE,
                message=_no_library(error),
                usage=Usage(seconds=round(self._clock() - started, 1)),
            )
            return

        checker = self._new_checker()
        tools = ResearchTools(
            self._library,
            info,
            checker,
            lambda draft_id: self._saver.save(draft_id, checker, run_id=run_id, question=question),
            self._limits,
            language,
        )
        usage = UsageCounter()
        with self._tracer.start_run(run_id, question, session_id, info.mode) as trace:
            stopped = ""
            try:
                callbacks = [*trace.callbacks, usage]
                yield from self._steps(opening_message(question, info, language), tools, callbacks, started)
            except _TimeUp:
                stopped = f"The time limit of {self._limits.run_seconds:.0f} seconds was reached."
            except Exception as error:
                # Only the type: the text of a provider error can hold account details.
                log.warning("Run %s stopped by %s.", run_id, type(error).__name__)
                stopped = "The run was stopped by an error."
            total = usage.total(self._clock() - started)
            outcome = _outcome(tools)
            result = RunResult(
                run_id=run_id,
                question=question,
                outcome=outcome,
                brief=tools.brief,
                report=tools.brief.report if tools.brief else tools.report,
                message=_message(outcome, stopped or self._limit_reached(total)),
                usage=total,
                trace_id=trace.trace_id,
            )
            trace.finish(result)
        yield result.model_copy(update={"trace_url": trace.url()})

    def review(self, brief_id: str, *, approved: bool, note: str = "") -> Brief:
        brief = self._store.get(brief_id)
        if brief is None:
            raise LookupError(f"There is no saved brief with the id {brief_id!r}.")
        review = Review(
            approved=approved, draft_id=brief.draft.draft_id, reviewed_at=datetime.now(UTC), note=note
        )
        reviewed = self._store.review(brief_id, review)
        self._tracer.score_review(self._tracer.trace_id_for(brief.run_id), approved, note)
        return reviewed

    def _steps(
        self, opening: str, tools: ResearchTools, callbacks: list[BaseCallbackHandler], started: float
    ) -> Iterator[StepStarted | StepFinished]:
        agent = build_agent(self._model, tools.as_list(), self._limits)
        stream = agent.stream(
            {"messages": [("user", opening)]},
            {"callbacks": callbacks, "run_name": "research-agent"},
            stream_mode=["tools", "values"],
            version="v2",
        )
        feed = StepFeed()
        with closing(stream):
            for part in stream:
                if part["type"] == "tools":
                    step = feed.read(part["data"])
                    if step is not None:
                        yield step
                elif self._clock() - started > self._limits.run_seconds:
                    # `values` arrives between graph steps, so no tool is cut off halfway.
                    raise _TimeUp

    def _limit_reached(self, total: Usage) -> str:
        if total.model_calls >= self._limits.model_calls:
            return f"The limit of {self._limits.model_calls} model calls was reached."
        if total.tool_calls >= self._limits.tool_calls:
            return f"The limit of {self._limits.tool_calls} tool calls was reached."
        return ""


class _TimeUp(Exception):
    pass


def _no_library(error: Exception) -> str:
    if isinstance(error, LibraryError) and error.code in _REFUSED_KEY:
        return "The video library does not accept its key any more, so nothing was read."
    return "The video library can not be reached right now."


def _outcome(tools: ResearchTools) -> Outcome:
    if tools.brief is not None:
        return Outcome.SAVED if tools.brief.draft.claims else Outcome.SAVED_NOT_COVERED
    if tools.report is not None and not tools.report.passed:
        return Outcome.CHECK_FAILED
    return Outcome.INCOMPLETE


def _message(outcome: Outcome, stopped: str) -> str:
    """Why a run stopped matters only when nothing was saved."""
    if outcome in (Outcome.SAVED, Outcome.SAVED_NOT_COVERED):
        return _MESSAGES[outcome]
    return f"{_MESSAGES[outcome]} {stopped}".strip()
