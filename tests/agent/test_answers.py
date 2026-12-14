"""Runs that end with an answer instead of a brief: lists, one summary, moments, quick answers and limits."""

from typing import Any

import pytest
from agent_fakes import FakeLibrary, FakeQuickAnswers, call
from langchain_core.messages import AIMessage
from test_agent_runs import DONE, SUMMARIES, Bench, draft, library, save_last_checked

from tuberia_agent.domain.answer import (
    ChannelList,
    LatestList,
    LimitTopic,
    MomentList,
    NotAvailable,
    QuickAnswer,
    SummaryView,
)
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Outcome, StepFinished
from tuberia_agent.ports import LibraryError

ASK = call("ask_tuberia")


def both(*messages: AIMessage) -> AIMessage:
    """Several tool calls in one turn."""
    return AIMessage(content="", tool_calls=[one for m in messages for one in m.tool_calls])


@pytest.mark.parametrize(
    ("step", "kind", "line"),
    [
        (call("show_channels"), ChannelList, "2 channels"),
        (call("show_latest", days=7), LatestList, "2 videos"),
        (call("show_summary", video="naps"), SummaryView, "About naps"),
        (call("show_moments", query="what helps a nap"), MomentList, "2 videos"),
    ],
)
def test_a_lookup_ends_the_run_without_another_model_call(step: AIMessage, kind: type, line: str) -> None:
    bench = Bench(step)

    steps, result = bench.run()

    assert len(bench.model.calls) == result.usage.model_calls == 1
    assert isinstance(result.answer, kind)
    assert result.outcome is Outcome.ANSWERED
    assert result.brief is None
    assert result.report is None
    assert [(s.detail, s.ok) for s in steps if isinstance(s, StepFinished)] == [(line, True)]


def test_lists_hold_what_the_library_returned() -> None:
    _, channels = Bench(call("show_channels")).run()
    _, latest = Bench(call("show_latest", days=10, channel="sleep LAB")).run()
    _, summary = Bench(call("show_summary", video="naps")).run()

    assert isinstance(channels.answer, ChannelList)
    assert [channel.title for channel in channels.answer.channels] == ["Sleep Lab", "Run Club"]
    assert channels.answer.as_of == "2026-12-12"
    assert isinstance(latest.answer, LatestList)
    assert latest.answer.items == tuple(SUMMARIES.values())
    assert (latest.answer.days, latest.answer.channel) == (10, "Sleep Lab")
    assert summary.answer == SummaryView(summary=SUMMARIES["naps"])


def test_moments_say_when_one_of_the_searches_failed() -> None:
    off = LibraryError("SERVICE_UNAVAILABLE", "off")

    _, result = Bench(call("show_moments", query="naps"), library=library(moments=off)).run()

    assert isinstance(result.answer, MomentList)
    assert result.answer.warning is not None


def test_a_failed_lookup_can_be_repaired() -> None:
    bench = Bench(call("show_summary", video="nap"), call("show_summary", video="naps"))

    steps, result = bench.run()

    assert [step.ok for step in steps if isinstance(step, StepFinished)] == [False, True]
    assert "VIDEO_NOT_FOUND" in bench.answers()[0].text
    assert result.outcome is Outcome.ANSWERED


def test_a_video_named_by_its_title_is_searched_first() -> None:
    bench = Bench(call("search_library", query="naps"), call("show_summary", video="naps"))

    _, result = bench.run()

    assert result.answer == SummaryView(summary=SUMMARIES["naps"])


def test_only_the_first_answer_of_a_turn_counts() -> None:
    steps, result = Bench(both(call("show_channels"), call("show_latest", days=7))).run()

    finished = [step for step in steps if isinstance(step, StepFinished)]
    assert sorted(step.ok for step in finished) == [False, True]
    assert any("One answer per request" in step.detail for step in finished)
    assert result.outcome is Outcome.ANSWERED


def test_a_saved_brief_wins_over_an_answer_in_the_same_turn() -> None:
    bench = Bench(
        call("search_library", query="naps"),
        draft(("Naps help.", ["E1"])),
        lambda messages: both(save_last_checked(messages), call("show_channels")),
    )

    _, result = bench.run()

    assert result.outcome is Outcome.SAVED
    assert result.brief is not None
    assert result.answer is None


def test_an_answer_that_arrives_after_the_time_limit_still_counts() -> None:
    now = [0.0]

    class Slow(FakeLibrary):
        def latest_summaries(self, **_: Any) -> Any:
            now[0] = 500.0
            return []

    _, result = Bench(call("show_latest", days=7), library=Slow(), clock=lambda: now[0]).run()

    assert result.outcome is Outcome.ANSWERED
    assert "time limit" not in result.message


def test_a_quick_answer_sends_the_request_word_for_word_and_once() -> None:
    quick = FakeQuickAnswers()
    bench = Bench(both(ASK, call("ask_tuberia")), quick=quick)

    _, result = bench.run("quick one: is a nap good for me?")

    assert quick.asked == [("quick one: is a nap good for me?", Language.ENGLISH)]
    assert isinstance(result.answer, QuickAnswer)
    assert result.answer.left_today == 4


@pytest.mark.parametrize(
    ("quick", "request_text", "told"),
    [
        (None, "quick: do naps help?", "need a connected account"),
        (FakeQuickAnswers(), "Do naps help? " * 40, "too long"),
        (FakeQuickAnswers(LibraryError("CONNECTION_FAILED", "secret")), "quick: naps?", "CONNECTION_FAILED"),
    ],
)
def test_without_a_quick_answer_the_agent_writes_a_brief(
    quick: FakeQuickAnswers | None, request_text: str, told: str
) -> None:
    search, check = call("search_library", query="naps"), draft(("Naps help.", ["E1"]))
    bench = Bench(ASK, search, check, save_last_checked, DONE, quick=quick)

    _, result = bench.run(request_text)

    first = bench.answers()[0].text
    assert told in first
    assert "Write a brief instead." in first
    assert "secret" not in first
    assert result.outcome is Outcome.SAVED


def test_text_planted_in_the_library_can_not_spend_a_question_of_the_day() -> None:
    quick = FakeQuickAnswers()
    bench = Bench(call("search_library", query="naps"), ASK, DONE, DONE, quick=quick)

    _, result = bench.run("Do naps help?")

    assert quick.asked == []
    assert "already read" in bench.answers()[1].text
    assert result.answer is None


@pytest.mark.parametrize("order", [1, -1])
def test_two_answers_in_one_turn_show_one_and_name_the_request_as_not_done(order: int) -> None:
    """They run at the same time, so either can be first. Nothing the person asked for gets lost."""
    request = "follow @solarlabexample and list my channels"
    steps = [call("propose_follow", channels=["@solarlabexample"]), call("show_channels")]

    _, result = Bench(both(*steps[::order]), can_propose=True).run(request)

    assert result.answer is not None
    assert result.message.endswith(f"Not done yet: {request}")


def test_the_same_answer_twice_leaves_nothing_to_do() -> None:
    _, result = Bench(both(call("show_channels"), call("show_channels"))).run()

    assert isinstance(result.answer, ChannelList)
    assert "Not done yet" not in result.message


def test_a_failed_quick_answer_is_never_asked_again() -> None:
    quick = FakeQuickAnswers(LibraryError("CONNECTION_FAILED", "lost"))

    Bench(ASK, call("ask_tuberia"), DONE, quick=quick).run()

    assert len(quick.asked) == 1


def test_a_quick_answer_is_never_evidence() -> None:
    bench = Bench(both(ASK, draft(("A nap helps.", ["E1"]))), quick=FakeQuickAnswers())

    _, result = bench.run()

    assert result.brief is None
    assert bench.judge.judged == []


def test_a_limit_names_only_what_the_person_wrote() -> None:
    step = call("explain_limit", topic="change_in_tuberia", names=["run  club", "Free Credits"])

    _, result = Bench(step, can_propose=True).run("unfollow Run Club please")

    assert result.answer == NotAvailable(topic=LimitTopic.CHANGE_IN_TUBERIA, names=("Run Club",))
    assert result.outcome is Outcome.NOT_AVAILABLE


@pytest.mark.parametrize(
    ("topic", "has_account", "expected"),
    [
        ("needs_channel_address", True, LimitTopic.NEEDS_CHANNEL_ADDRESS),
        ("needs_channel_address", False, LimitTopic.NEEDS_ACCOUNT),
        ("needs_video_link", False, LimitTopic.NEEDS_ACCOUNT),
        ("change_in_tuberia", False, LimitTopic.CHANGE_IN_TUBERIA),
    ],
)
def test_the_limit_fits_the_library(topic: str, has_account: bool, expected: LimitTopic) -> None:
    _, result = Bench(call("explain_limit", topic=topic), can_propose=has_account).run()

    assert result.answer == NotAvailable(topic=expected)


def test_a_library_error_during_a_lookup_reaches_the_model_with_the_channels() -> None:
    class NoSuchChannel(FakeLibrary):
        def latest_summaries(self, **_: Any) -> Any:
            raise LibraryError("CHANNEL_NOT_FOUND", "No such channel.")

    bench = Bench(call("show_latest", days=7, channel="Nap Lab"), DONE, library=NoSuchChannel())

    _, result = bench.run()

    assert bench.answers()[0].text == "CHANNEL_NOT_FOUND: No such channel. Channels: Sleep Lab; Run Club"
    assert result.outcome is Outcome.INCOMPLETE
