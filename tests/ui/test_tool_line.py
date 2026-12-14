"""The technical line of a step: only what happened, in words, and nothing from outside becomes code."""

import re
from html import unescape
from typing import Any

import pytest
from ui_samples import ATTACK

from tuberia_agent.domain.run import JudgedClaims, ServerCall, StepFinished, StepStarted
from tuberia_agent.ui.progress import Step, follow, steps_html
from tuberia_agent.ui.tool_line import LONGEST_ARGUMENT, tool_line_html


def words(html: str) -> str:
    """The text as it looks, without the legend and what only a screen reader gets."""
    html = re.sub(r'<p class="[^"]*tr-legend">.*?</p>', "", html)
    seen = re.sub(r'<span class="tr-sr">.*?</span>', "", html)
    return " ".join(unescape(re.sub(r"<[^>]+>", "", seen)).split())


def line(tool: str = "search_library", **what: Any) -> str:
    return words(tool_line_html(tool, **what))


def calls(*made: str) -> tuple[ServerCall, ...]:
    """Each as `tool` or `tool:ERROR`."""
    return tuple(ServerCall(tool=one.partition(":")[0], error=one.partition(":")[2]) for one in made)


def test_a_line_names_the_tool_what_it_called_and_the_time() -> None:
    said = line(calls=calls("search_moments", "search_summaries"), seconds=1.23)
    assert said == "search_library → search_moments, search_summaries, 1.2 s"


def test_a_step_that_calls_nothing_has_no_arrow() -> None:
    assert line("read_file", seconds=0.004) == "read_file, under 0.1 s"
    assert line("save_brief") == "save_brief"


@pytest.mark.parametrize(
    ("made", "told"),
    [
        (
            ("search_moments:INSUFFICIENT_SCOPE", "search_summaries"),
            "search_moments failed, search_summaries",
        ),
        (("search_moments:RATE_LIMITED", "search_moments"), "search_moments after 1 failed call"),
        (("ask:INTERNAL_ERROR",) * 3, "ask failed 3 times"),
        (("get_latest_summaries",) * 2, "get_latest_summaries 2 times"),
        (("get_latest_summaries", "get_latest_summaries:RATE_LIMITED"), "get_latest_summaries failed"),
        (
            (
                "get_latest_summaries",
                "get_latest_summaries:RATE_LIMITED",
                "get_latest_summaries:RATE_LIMITED",
            ),
            "get_latest_summaries failed 2 times",
        ),
        (("get_summary:VIDEO_NOT_FOUND",), "get_summary found nothing"),
        (
            ("get_summary:RATE_LIMITED", "get_summary:VIDEO_NOT_FOUND"),
            "get_summary found nothing after 1 failed call",
        ),
    ],
)
def test_failed_and_repeated_calls_are_told(made: tuple[str, ...], told: str) -> None:
    assert line("a_tool", calls=calls(*made)) == f"a_tool → {told}"


def test_a_check_names_the_judge_and_the_claims_it_got() -> None:
    judged = JudgedClaims(judge="typesafe/jev-1.14", claims=4)
    assert line("check_brief", judged=judged) == "check_brief → 4 claims to typesafe/jev-1.14"
    silent = JudgedClaims(judge="typesafe/jev-1.14", claims=1, unanswered=1)
    assert line("check_brief", judged=silent).endswith("1 claim to typesafe/jev-1.14 (1 unanswered)")


def test_a_screen_reader_hears_a_word_and_not_an_arrow() -> None:
    html = tool_line_html("get_summary", calls=calls("get_summary"))
    assert '<span class="tr-sr">called</span>' in html
    assert '<span aria-hidden="true">→</span>' in html


def test_arguments_are_closed_short_and_data() -> None:
    long = "word " * 200
    html = tool_line_html(
        "check_brief", arguments={"query": ATTACK, "keywords": ["a", "b"], "draft": {"title": long}}
    )
    assert "<details" in html
    assert "<details open" not in html
    assert "<script" not in html
    assert unescape(html).count('"<script>alert(1)</script>"') == 1
    assert '["a", "b"]' in unescape(html)
    assert long not in html
    assert len(html) < LONGEST_ARGUMENT * 4
    assert "characters in all" in html


def test_a_hostile_name_stays_text_and_a_key_is_never_shown() -> None:
    key = "tbr_live_0123456789-abcdefghij_ABCDEFGHIJ01234567"
    html = tool_line_html(
        ATTACK,
        calls=calls(ATTACK),
        arguments={ATTACK: f"use {key}", "long": "x" * (LONGEST_ARGUMENT - 20) + key},
    )
    assert "<script" not in html
    assert "0123456789" not in html
    assert "[KEY]" in html


def test_a_key_can_not_hide_behind_invisible_characters() -> None:
    html = tool_line_html("a_tool", arguments={"tbr_live_abcdefgh12345": "tbr_\u200blive_abcdefgh12345"})
    assert "abcdefgh" not in html
    assert html.count("[KEY]") == 2


def test_a_name_made_up_by_the_model_is_shortened_too() -> None:
    assert "x" * (LONGEST_ARGUMENT + 1) not in tool_line_html("a_tool", arguments={"x" * 5000: 1})


def test_half_a_character_does_not_break_the_page() -> None:
    """A model that stops in the middle of an emoji sends one half, and no page can be written with it."""
    html = tool_line_html("check_brief", arguments={"draft": {"title": "Bridges \ud83d"}})
    assert b"Bridges" in html.encode()


def test_the_legend_offers_to_open_a_line_only_when_one_opens() -> None:
    closed = Step("1", "show_channels", "", True, "2 channels")
    opens = Step("2", "search_library", "agents", True, "4 videos", arguments={"query": "agents"})
    assert "Open a line" not in steps_html((closed,), finished=True)
    assert "Open a line" in steps_html((closed, opens), finished=True)
    assert "Open a line" not in steps_html((closed, opens))


def test_the_list_shows_arguments_only_when_the_run_is_over() -> None:
    sent = {"query": "agents"}
    steps = follow((), StepStarted(step_id="1", tool="search_library", detail="agents", arguments=sent))
    assert words(steps_html(steps)) == "Searching the libraryagentssearch_library"

    done = StepFinished(
        step_id="1",
        tool="search_library",
        detail="4 videos",
        calls=calls("search_summaries"),
        judged=JudgedClaims(judge="j", claims=1),
        seconds=0.5,
    )
    steps = follow(steps, done)
    assert steps == (
        Step("1", "search_library", "agents", True, "4 videos", (), sent, done.calls, done.judged, 0.5),
    )
    live, over = steps_html(steps), steps_html(steps, finished=True)
    assert "search_library → search_summaries" in words(live)
    assert not re.search(r"<(details|summary|button|a)\b", live)
    assert "MCP" in over
    assert "<details" in over
    assert over.index("Searched the library") < over.index("search_summaries")
