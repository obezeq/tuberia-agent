"""Runs the agent on one question and reports it as events. The outcome is decided here, in code."""

import logging
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing
from datetime import UTC, datetime
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool

from tuberia_agent.agent.answer_tools import AnswerTools
from tuberia_agent.agent.builder import build_agent
from tuberia_agent.agent.ending import Ending
from tuberia_agent.agent.limits import AgentLimits
from tuberia_agent.agent.model import is_refused
from tuberia_agent.agent.prompt import opening_message
from tuberia_agent.agent.proposal_tools import ProposalTools
from tuberia_agent.agent.recorder import StepRecorder
from tuberia_agent.agent.steps import StepFeed
from tuberia_agent.agent.tools import ResearchTools
from tuberia_agent.agent.tracing import Tracer
from tuberia_agent.agent.usage import UsageCounter
from tuberia_agent.domain.action import Proposal
from tuberia_agent.domain.answer import Answer, NotAvailable
from tuberia_agent.domain.brief import Brief, Review
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Outcome, RunEvent, RunResult, StepFinished, StepStarted, Usage
from tuberia_agent.ports import BriefStore, Library, LibraryError, QuickAnswers
from tuberia_agent.research.checking import BriefChecker
from tuberia_agent.research.saving import BriefSaver

log = logging.getLogger(__name__)

_REFUSED_KEY = ("API_KEY_INVALID", "INSUFFICIENT_SCOPE", "FEATURE_NOT_IN_PLAN", "RESOURCE_OVER_PLAN_LIMIT")

_MESSAGES = {
    Outcome.SAVED: "The brief is saved as a draft and waits for a person to review it.",
    Outcome.SAVED_NOT_COVERED: "The library does not answer this. The draft says what is missing.",
    Outcome.CHECK_FAILED: "Some claims did not pass the check, so nothing was saved.",
    Outcome.INCOMPLETE: "The run ended before a brief was ready, so nothing was saved.",
    Outcome.ANSWERED: "This comes straight from the library.",
    Outcome.NEEDS_CONFIRMATION: "Nothing has changed yet. A person has to confirm it.",
    Outcome.NOT_AVAILABLE: "This can not be done here.",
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
        quick: QuickAnswers | None = None,
        can_propose: bool = False,
    ) -> None:
        """`can_propose`: there is an account and a person who can confirm. The agent never changes it."""
        self._model = model
        self._library = library
        self._new_checker = checker_factory
        self._saver = saver
        self._store = store
        self._tracer = tracer
        self._limits = limits or AgentLimits()
        self._clock = clock
        self._quick = quick
        self._can_propose = can_propose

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

        checker, ending = self._new_checker(), Ending()
        research = ResearchTools(
            self._library,
            info,
            checker,
            lambda draft_id: self._saver.save(draft_id, checker, run_id=run_id, question=question),
            self._limits,
            language,
            ending,
        )
        tools = [
            *research.as_list(),
            *AnswerTools(
                self._library,
                info,
                question,
                language,
                ending,
                quick=self._quick,
                has_account=self._can_propose,
            ).as_list(),
            *ProposalTools(
                self._library, info, question, run_id, ending, can_propose=self._can_propose
            ).as_list(),
        ]
        usage = UsageCounter()
        with self._tracer.start_run(run_id, question, session_id, info.mode) as trace:
            stopped = ""
            try:
                callbacks = [*trace.callbacks, usage]
                opening = opening_message(question, info, language)
                yield from self._steps(
                    opening, tools, ending, callbacks, started, lambda: _has_result(research, ending)
                )
            except _TimeUp:
                stopped = f"The time limit of {self._limits.run_seconds:.0f} seconds was reached."
            except Exception as error:
                # Only the type: the text of a provider error can hold account details.
                log.warning("Run %s stopped by %s.", run_id, type(error).__name__)
                stopped = "The run was stopped by an error."
                if is_refused(error):
                    stopped = "The model key of this app was refused or has no credit."
            total = usage.total(self._clock() - started)
            # A saved brief is never hidden by an answer given in the same turn.
            answer = None if research.brief else ending.answer
            outcome = _answered(answer) if answer else _outcome(research)
            message = _message(outcome, stopped or self._limit_reached(total))
            left_over = ending.left_over or (question if ending.another_was_refused else "")
            if answer and left_over:
                message += f" Not done yet: {left_over}"
            result = RunResult(
                run_id=run_id,
                question=question,
                outcome=outcome,
                brief=research.brief,
                report=research.brief.report if research.brief else None if answer else research.report,
                answer=answer,
                message=message,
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
        self,
        opening: str,
        tools: Sequence[BaseTool],
        ending: Ending,
        callbacks: list[BaseCallbackHandler],
        started: float,
        has_result: Callable[[], bool],
    ) -> Iterator[StepStarted | StepFinished]:
        recorder = StepRecorder()
        agent = build_agent(self._model, tools, self._limits, has_result, recorder)
        stream = agent.stream(
            {"messages": [("user", opening)]},
            {"callbacks": callbacks, "run_name": "research-agent"},
            stream_mode=["tools", "values"],
            version="v2",
        )
        feed = StepFeed(recorder)
        with closing(stream):
            for part in stream:
                if part["type"] == "tools":
                    step = feed.read(part["data"])
                    if step is not None:
                        yield step
                # `values` arrives between graph steps: no tool is cut off, and no model call has started.
                elif ending.answer is not None:
                    return
                elif self._clock() - started > self._limits.run_seconds:
                    raise _TimeUp

    def _limit_reached(self, total: Usage) -> str:
        if total.model_calls >= self._limits.model_calls:
            return f"The limit of {self._limits.model_calls} model calls was reached."
        if total.tool_calls >= self._limits.tool_calls:
            return f"The limit of {self._limits.tool_calls} tool calls was reached."
        return ""


class _TimeUp(Exception):
    pass


def _has_result(research: ResearchTools, ending: Ending) -> bool:
    """Something for the person: a brief, an answer, or the claims that failed their last check."""
    report = research.report
    out_of_checks = report is not None and not report.passed and report.checks_left == 0
    return research.brief is not None or ending.answer is not None or out_of_checks


def _no_library(error: Exception) -> str:
    if isinstance(error, LibraryError) and error.code in _REFUSED_KEY:
        return "The video library does not accept its key any more, so nothing was read."
    return "The video library can not be reached right now."


def _answered(answer: Answer) -> Outcome:
    match answer:
        case Proposal():
            return Outcome.NEEDS_CONFIRMATION
        case NotAvailable():
            return Outcome.NOT_AVAILABLE
    return Outcome.ANSWERED


def _outcome(tools: ResearchTools) -> Outcome:
    if tools.brief is not None:
        return Outcome.SAVED if tools.brief.draft.claims else Outcome.SAVED_NOT_COVERED
    if tools.report is not None and not tools.report.passed:
        return Outcome.CHECK_FAILED
    return Outcome.INCOMPLETE


def _message(outcome: Outcome, stopped: str) -> str:
    """Why a run stopped matters only when the person got nothing."""
    if outcome in (Outcome.CHECK_FAILED, Outcome.INCOMPLETE):
        return f"{_MESSAGES[outcome]} {stopped}".strip()
    return _MESSAGES[outcome]
