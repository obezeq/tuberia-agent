"""What a person reads about a step has to be what happened: its MCP calls, its judged claims and its time."""

import datetime as dt
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier
from typing import Any

import pytest
from account_fakes import FakeTuberia
from agent_fakes import FakeJudge, FakeTracer, ScriptedChatModel, call, save_last_checked
from langchain_core.messages import AIMessage
from library_fakes import BRIDGES, TopicEmbedder, snapshot

from tuberia_agent.agent.recorder import NotedJudge, note_call
from tuberia_agent.agent.runner import AgentResearcher
from tuberia_agent.domain.brief import Claim, Support, Verdict
from tuberia_agent.domain.evidence import Evidence
from tuberia_agent.domain.run import JudgedClaims, RunResult, ServerCall, StepFinished, StepStarted
from tuberia_agent.library.account import McpAccount
from tuberia_agent.library.client import McpLibrary
from tuberia_agent.ports import ClaimJudge
from tuberia_agent.research.checking import BriefChecker
from tuberia_agent.research.saving import BriefSaver
from tuberia_agent.storage.briefs import InMemoryBriefStore

SEARCH = call("search_library", query="how a bridge stands", keywords=["bridge"])
BOTH = (ServerCall(tool="search_moments"), ServerCall(tool="search_summaries"))
DONE = AIMessage("Done.")


@pytest.fixture
def tuberia() -> FakeTuberia:
    return FakeTuberia(snapshot(TopicEmbedder()))


class Together(McpLibrary):
    """Waits until two calls are being made at the same time."""

    meeting: Barrier

    def _call(self, tool: str, arguments: Any, timeout_sec: float) -> Any:
        if tool != "list_followed_channels":
            self.meeting.wait(timeout=10)
        return super()._call(tool, arguments, timeout_sec)


@contextmanager
def opened(tuberia: FakeTuberia, kind: type[McpLibrary] = McpLibrary, **options: Any) -> Iterator[McpLibrary]:
    with kind(
        tuberia.server,
        mode="live",
        as_of=dt.date(2026, 10, 24),
        sleep=lambda _: None,
        observer=note_call,
        **options,
    ) as library:
        yield library


def run(
    library: McpLibrary,
    *script: Any,
    request: str = "How does a bridge stand?",
    judge: ClaimJudge | None = None,
    **options: Any,
) -> list[StepStarted | StepFinished]:
    store = InMemoryBriefStore()
    noted = NotedJudge(judge or FakeJudge())
    researcher = AgentResearcher(
        model=ScriptedChatModel(script=list(script)),
        library=library,
        checker_factory=lambda: BriefChecker(noted, threshold=0.8),
        saver=BriefSaver(store),
        store=store,
        tracer=FakeTracer(),
        **options,
    )
    return [event for event in researcher.run(request, session_id="s1") if not isinstance(event, RunResult)]


def finished(events: list[StepStarted | StepFinished]) -> list[StepFinished]:
    return [event for event in events if isinstance(event, StepFinished)]


def together(*steps: AIMessage) -> AIMessage:
    """The model asks for several tools in one turn."""
    return AIMessage(content="", tool_calls=[one for step in steps for one in step.tool_calls])


def check(*claims: str, evidence: str = "E1") -> AIMessage:
    cited = [{"text": text, "evidence_ids": [evidence]} for text in claims]
    return call("check_brief", draft={"title": "Bridges", "sections": [{"heading": "Why", "claims": cited}]})


def test_a_step_names_the_calls_it_made_and_a_step_without_calls_names_none(tuberia: FakeTuberia) -> None:
    with opened(tuberia) as library:
        steps = finished(
            run(
                library,
                call("read_file", file_path="/skills/research-brief/SKILL.md"),
                SEARCH,
                call("list_recent", days=30),
                call("show_channels"),
            )
        )

    assert [step.calls for step in steps] == [(), BOTH, (ServerCall(tool="get_latest_summaries"),), ()]


def test_a_search_that_is_switched_off_is_not_named(tuberia: FakeTuberia) -> None:
    with opened(tuberia, search_by_meaning=False) as library:
        (step,) = finished(run(library, SEARCH, DONE, DONE))

    assert step.calls == (ServerCall(tool="search_summaries"),)


def test_a_retry_and_a_failure_are_calls_too(tuberia: FakeTuberia) -> None:
    tuberia.fail("search_moments", "RATE_LIMITED: Too many requests. Retry in 1 s.")
    tuberia.fail("search_summaries", "INSUFFICIENT_SCOPE: No.")
    with opened(tuberia) as library:
        (step,) = finished(run(library, SEARCH, DONE, DONE))

    assert step.ok
    assert step.calls == (
        ServerCall(tool="search_moments", error="RATE_LIMITED"),
        ServerCall(tool="search_moments"),
        ServerCall(tool="search_summaries", error="INSUFFICIENT_SCOPE"),
    )


def test_a_step_that_failed_keeps_its_calls(tuberia: FakeTuberia) -> None:
    with opened(tuberia) as library:
        (step,) = finished(run(library, call("get_summary", video="nothing"), DONE, DONE))

    assert not step.ok
    assert step.calls == (ServerCall(tool="get_summary", error="VIDEO_NOT_FOUND"),)


def test_tools_of_one_turn_keep_their_own_calls(tuberia: FakeTuberia) -> None:
    with opened(tuberia, Together) as library:
        assert isinstance(library, Together)
        library.meeting = Barrier(2)
        turn = together(call("get_summary", video=BRIDGES), call("list_recent", days=30))
        steps = finished(run(library, turn, DONE, DONE))

    assert {step.tool: [one.tool for one in step.calls] for step in steps} == {
        "get_summary": ["get_summary"],
        "list_recent": ["get_latest_summaries"],
    }


def test_two_runs_on_one_library_keep_their_own_calls(tuberia: FakeTuberia) -> None:
    """Every session of the demo uses the same library."""
    with opened(tuberia, Together) as library, ThreadPoolExecutor() as pool:
        assert isinstance(library, Together)
        library.meeting = Barrier(2)
        one = pool.submit(run, library, call("get_summary", video=BRIDGES), DONE, DONE)
        other = pool.submit(run, library, call("list_recent", days=30), DONE, DONE)
        (first,), (second,) = finished(one.result()), finished(other.result())

    assert [one.tool for one in first.calls] == ["get_summary"]
    assert [one.tool for one in second.calls] == ["get_latest_summaries"]


def test_only_claims_that_reached_the_judge_are_counted(tuberia: FakeTuberia) -> None:
    good = "An arch holds a bridge up."
    with opened(tuberia) as library:
        steps = run(
            library,
            SEARCH,
            check(good, evidence="E99"),  # refused by code: that evidence was never shown
            check(good, "A bridge never falls."),
            check(good, "A bridge uses an arch."),  # the first claim is remembered
            save_last_checked,
            DONE,
            judge=FakeJudge(reject="never"),
        )

    checks = [step.judged for step in finished(steps) if step.tool == "check_brief"]
    assert checks == [
        None,
        JudgedClaims(judge="fake-judge", claims=2),
        JudgedClaims(judge="fake-judge", claims=1),
    ]
    assert all(step.calls == () for step in finished(steps) if step.tool != "search_library")


def test_a_judge_without_an_answer_is_told(tuberia: FakeTuberia) -> None:
    class Silent(FakeJudge):
        def judge(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Verdict:
            return Verdict(support=Support.UNANSWERED, judge=self.name)

    with opened(tuberia) as library:
        steps = finished(run(library, SEARCH, check("An arch holds."), DONE, DONE, judge=Silent()))

    assert steps[1].judged == JudgedClaims(judge="fake-judge", claims=1, unanswered=1)


def test_a_quick_answer_is_a_call_of_its_step(tuberia: FakeTuberia) -> None:
    with opened(tuberia) as library:
        (step,) = finished(
            run(library, call("ask_tuberia"), request="Quick answer: bread?", quick=McpAccount(library))
        )

    assert step.calls == (ServerCall(tool="ask"),)


def test_a_step_keeps_the_arguments_of_the_model_and_its_time(tuberia: FakeTuberia) -> None:
    with opened(tuberia) as library:
        started, done = run(library, SEARCH, DONE, DONE)

    assert isinstance(started, StepStarted)
    assert isinstance(done, StepFinished)
    assert started.arguments == {"query": "how a bridge stands", "keywords": ["bridge"]}
    assert done.seconds is not None
    assert 0 < done.seconds < 10
