"""The published example responses, read into domain types."""

import copy
from typing import Any

import pytest
from library_fakes import EXAMPLES

from tuberia_agent.domain.action import JobState
from tuberia_agent.domain.evidence import Channel, PassageKind
from tuberia_agent.library import account_contract, contract, parsing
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


def job_example(**changes: Any) -> account_contract.JobAnswer:
    return account_contract.JobAnswer.model_validate(EXAMPLES["summarize_video"] | changes)


def test_a_published_answer_keeps_its_moments() -> None:
    answer = parsing.quick_answer(account_contract.AskAnswer.model_validate(EXAMPLES["ask"]))
    [part], [moment] = answer.parts, answer.moments
    assert answer.question == "How long do battery projects wait for a grid connection?"
    assert (part.text, part.bullet, part.new_paragraph, part.cites) == (
        "Two to four years for a typical project, according to Dana Reyes.",
        False,
        True,
        (1,),
    )
    assert (moment.number, moment.video.link(moment.start_sec)) == (
        1,
        "https://www.youtube.com/watch?v=Ab3dEf6hIj9&t=754s",
    )
    assert (answer.covered, answer.left_today) == (True, 46)


def test_an_answer_never_cites_a_moment_it_does_not_bring() -> None:
    example = copy.deepcopy(EXAMPLES["ask"])
    example["answer"]["segments"] = [{"text": "One.", "refs": [1, 2], "style": "bullet"}]
    example["quota"]["remaining"] = None
    answer = parsing.quick_answer(account_contract.AskAnswer.model_validate(example))
    assert [(part.bullet, part.cites) for part in answer.parts] == [(True, (1,))]
    assert answer.left_today is None


def test_a_running_job_says_when_to_come_back_and_not_that_it_was_free() -> None:
    job = parsing.submitted_job(job_example())
    assert (job.state, job.ready_at, job.credits) == (JobState.PROCESSING, "2026-12-13T21:30:00.000Z", None)


def test_a_finished_job_brings_its_summary_and_cost() -> None:
    ready = EXAMPLES["get_summary"]
    job = parsing.submitted_job(
        job_example(
            status="succeeded", creditsCharged=2, summary=ready["summary"], video=ready["video"], wait=None
        )
    )
    assert job.state is JobState.READY
    assert job.credits == 2
    assert job.summary == parsing.video_summary(summary_example())


@pytest.mark.parametrize(
    ("changes", "state", "code"),
    [
        (
            {"status": "failed", "error": {"code": "VIDEO_TOO_LONG", "message": "x"}},
            "failed",
            "VIDEO_TOO_LONG",
        ),
        ({"status": "canceled", "wait": None}, "failed", ""),
        ({"status": "queued", "wait": None}, "processing", ""),
        ({"status": "a new one"}, "processing", ""),
        ({"status": "succeeded"}, "processing", ""),  # nothing to show yet, so it is read later
    ],
)
def test_the_status_of_a_job_decides_its_state(changes: dict[str, Any], state: str, code: str) -> None:
    job = parsing.submitted_job(job_example(**changes))
    assert (job.state, job.code) == (state, code)


@pytest.mark.parametrize(
    ("summary_state", "state", "code"),
    [
        ("pending", "processing", ""),
        ("processing", "processing", ""),
        ("failed", "failed", ""),
        ("unavailable", "failed", ""),
        ("not_summarizable", "failed", "VIDEO_NOT_SUMMARIZABLE"),
        ("insufficient_credits", "failed", "INSUFFICIENT_CREDITS"),
        ("not_requested", "not_started", ""),
        ("deferred", "not_started", ""),
        ("translation_available", "not_started", ""),
        ("a new one", "not_started", ""),
    ],
)
def test_an_unreadable_video_says_where_it_stands(summary_state: str, state: str, code: str) -> None:
    answer = EXAMPLES["get_summary"] | {"summary": None, "summaryState": summary_state}
    job = parsing.read_job(contract.SummaryAnswer.model_validate(answer))
    assert (job.state, job.code) == (state, code)
    assert job.video is not None


def test_a_video_with_a_wait_is_in_progress() -> None:
    wait = {"reason": "live", "estimatedReadyAt": "2026-12-14T09:00:00.000Z", "note": "Live now."}
    answer = EXAMPLES["get_summary"] | {"summary": None, "summaryState": "a new one", "wait": wait}
    job = parsing.read_job(contract.SummaryAnswer.model_validate(answer))
    assert (job.state, job.ready_at) == (JobState.PROCESSING, "2026-12-14T09:00:00.000Z")
