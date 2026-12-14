"""The published example responses, read into domain types."""

import copy
from typing import Any

import pytest
from library_fakes import EXAMPLES

from tuberia_agent.domain.evidence import Channel, PassageKind
from tuberia_agent.library import contract, parsing
from tuberia_agent.ports import LibraryError


def summary_example(**changes: Any) -> contract.SummaryAnswer:
    example = copy.deepcopy(EXAMPLES["get_summary"])
    example["summary"].update(changes)
    return contract.SummaryAnswer.model_validate(example)


def test_a_moment_becomes_a_cited_passage() -> None:
    [hit] = parsing.moment_hits(contract.MomentSearchResult.model_validate(EXAMPLES["search_moments"]))
    [passage] = hit.passages
    assert hit.video.channel == "Solar Lab"
    assert passage.link == "https://www.youtube.com/watch?v=Ab3dEf6hIj9&t=754s"
    assert passage.heading == "Queues, not cells, set the pace"
    assert not passage.verified


def test_a_found_summary_shows_its_match_once() -> None:
    result = contract.SummarySearchResult.model_validate(EXAMPLES["search_summaries"])
    hit = parsing.summary_hit(result.items[0])
    assert [(p.kind, p.start_sec) for p in hit.passages] == [
        (PassageKind.KEY_POINT, 754),
        (PassageKind.OVERVIEW, None),
    ]


def test_a_match_from_the_detailed_summary_has_no_second() -> None:
    item = EXAMPLES["search_summaries"]["items"][0] | {"snippet": "Permits take longest in the north …"}
    first = parsing.summary_hit(contract.FoundSummary.model_validate(item)).passages[0]
    assert (first.kind, first.start_sec) == (PassageKind.SUMMARY, None)


def test_a_full_summary_keeps_every_kind_of_passage() -> None:
    summary = parsing.video_summary(summary_example())
    assert summary.headline == "Grid battery costs fell, but connection queues now set the pace"
    assert [(p.kind, p.start_sec, p.speaker) for p in summary.passages] == [
        (PassageKind.OVERVIEW, None, None),
        (PassageKind.KEY_POINT, 754, None),
        (PassageKind.KEY_POINT, 312, None),
        (PassageKind.KEY_POINT, 1610, None),
        (PassageKind.OVERVIEW, None, None),
        (PassageKind.SUMMARY, 754, None),
        (PassageKind.SUMMARY, 1610, "Dana Reyes"),
        (PassageKind.QUOTE, 318, "Dana Reyes"),
    ]


def test_list_items_advice_stories_and_topics_are_citable() -> None:
    step = {"lead": "Plan", "text": "Ask early.", "refs": []}
    body = {
        "sections": [
            {
                "heading": "Steps",
                "startSec": 5,
                "blocks": [{"kind": "numbered", "items": [step]}],
            }
        ],
        "advice": [{"text": "File permits first.", "speaker": None, "startSec": 9}],
        "stories": [{"title": "The long wait", "text": "It took years.", "speaker": None, "startSec": 20}],
        "otherTopics": [{"text": "Recycling.", "startSec": 30}],
    }
    passages = parsing.video_summary(summary_example(body=body)).passages
    assert [(p.heading, p.text, p.start_sec) for p in passages if p.kind is PassageKind.SUMMARY] == [
        ("Steps", "Plan: Ask early.", 5),
        ("Advice", "File permits first.", 9),
        ("The long wait", "It took years.", 20),
        (None, "Recycling.", 30),
    ]


def test_a_translated_quote_is_marked_and_an_unchecked_one_is_not_verified() -> None:
    quotes = [
        {
            "text": "It is cheap.",
            "startSec": 1,
            "speaker": None,
            "verified": True,
            "originalText": "Es barato.",
        },
        {"text": "It is big.", "startSec": 2, "speaker": None, "verified": None},
    ]
    passages = parsing.video_summary(summary_example(quotes=quotes)).passages[-2:]
    assert [(p.translated, p.verified) for p in passages] == [(True, True), (False, False)]


def test_new_fields_and_new_enum_values_do_not_break_a_reader() -> None:
    summary = summary_example(category="gardening", format="next", brandNew={"a": 1})
    assert len(parsing.video_summary(summary).passages) == 8


def test_a_summary_that_is_not_ready_is_an_error_with_the_reason() -> None:
    wait = {"reason": "processing", "estimatedReadyAt": None, "note": "Still processing."}
    answer = EXAMPLES["get_summary"] | {"summary": None, "summaryState": "processing", "wait": wait}
    with pytest.raises(LibraryError, match="Still processing") as caught:
        parsing.video_summary(contract.SummaryAnswer.model_validate(answer))
    assert caught.value.code == "SUMMARY_NOT_READY"


def test_listed_channels_and_videos_parse() -> None:
    channels = contract.ChannelList.model_validate(EXAMPLES["list_followed_channels"])
    assert [parsing.channel(channel) for channel in channels.channels] == [
        Channel(
            channel_id="0192f1c4-0000-7000-8000-000000000101",
            title="Solar Lab",
            youtube_id="UCsolarLabExample0000001",
            handle="@solarlabexample",
            url="https://www.youtube.com/channel/UCsolarLabExample0000001",
        )
    ]
    latest = contract.LatestSummaries.model_validate(EXAMPLES["get_latest_summaries"])
    assert parsing.listed_video(latest.items[0]).duration_sec == 2460
