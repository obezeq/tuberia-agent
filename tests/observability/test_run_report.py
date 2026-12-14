import pytest

from tuberia_agent.domain.action import ActionKind, Proposal
from tuberia_agent.domain.answer import (
    Answer,
    AnswerPart,
    ChannelList,
    CitedMoment,
    LatestList,
    LimitTopic,
    MomentList,
    NotAvailable,
    QuickAnswer,
    SummaryView,
)
from tuberia_agent.domain.brief import Support
from tuberia_agent.domain.evidence import Channel, SearchHit, VideoSummary
from tuberia_agent.domain.run import Outcome, RunResult
from tuberia_agent.observability.run_report import readable_output, run_scores

from .builders import VIDEO, answered, evidence, failed, saved, verdict

LINK = "https://www.youtube.com/watch?v=abc"
PASSAGES = (evidence(1, second=60).passage, evidence(2, second=90).passage)
SUMMARY = VideoSummary(video=VIDEO, headline="Rest matters", passages=PASSAGES)


def values(result: RunResult, checks_used: int = 1) -> dict[str, float | str]:
    return {score.name: score.value for score in run_scores(result, checks_used)}


def test_a_saved_brief_gets_every_score() -> None:
    verdicts = (verdict(), verdict())
    result = saved("E1", "E2", pieces=(evidence(1), evidence(2)), verdicts=verdicts)
    assert values(result, checks_used=2) == {
        "outcome": "saved",
        "checks_used": 2,
        "citations_valid": 1,
        "claims_supported_ratio": 1,
    }


@pytest.mark.parametrize("pieces", [(evidence(1),), (evidence(1), evidence(2, second=601))])
def test_a_missing_source_or_a_second_after_the_end_is_an_invalid_citation(pieces: tuple) -> None:
    assert values(saved("E1", "E2", pieces=pieces, verdicts=(verdict(),)))["citations_valid"] == 0


def test_the_ratio_counts_only_claims_the_judge_called_supported() -> None:
    verdicts = (verdict(), verdict(Support.PARTIAL), verdict(Support.UNANSWERED), verdict())
    assert values(failed(verdicts=verdicts))["claims_supported_ratio"] == 0.5


def test_a_draft_stopped_before_the_judge_has_no_ratio() -> None:
    assert values(failed()) == {"outcome": "check_failed", "checks_used": 1, "citations_valid": 0}


def test_saying_the_library_does_not_cover_it_is_not_scored_as_claims() -> None:
    assert values(saved()) == {"outcome": "saved_not_covered", "checks_used": 1}


def test_a_run_without_a_draft_is_not_scored_on_its_checks() -> None:
    result = RunResult(run_id="r", question="q", outcome=Outcome.INCOMPLETE)
    assert values(result, checks_used=0) == {"outcome": "incomplete"}


def test_an_answer_is_scored_by_its_kind() -> None:
    result = answered(SummaryView(summary=SUMMARY))
    assert values(result, checks_used=0) == {"outcome": "answered", "answer_kind": "summary"}


def test_output_reads_like_the_brief() -> None:
    text = readable_output(saved("E1", pieces=(evidence(1),)))
    assert text.startswith("# Sleep")
    assert "- Claim about E1 [E1]" in text
    assert "[E1] Lab, On sleep: https://www.youtube.com/watch?v=abc&t=60s" in text


def test_a_gap_is_what_the_agent_did_not_find_not_a_fact_about_the_library() -> None:
    assert "## The agent did not find\n- Naps are not covered." in readable_output(saved())


def test_output_of_a_failed_check_names_the_problem() -> None:
    assert "E9 was never shown." in readable_output(failed())


@pytest.mark.parametrize(
    ("answer", "text"),
    [
        (
            ChannelList(
                as_of="2026-10-24",
                channels=(
                    Channel(channel_id="c1", title="Lab", handle="@lab", url="https://www.youtube.com/@lab"),
                    Channel(channel_id="c2", title="Old Lab"),
                ),
            ),
            "Channels: 2, as of 2026-10-24\n- Lab: https://www.youtube.com/@lab\n- Old Lab",
        ),
        (
            LatestList(as_of="2026-10-24", days=7, channel=None, items=(SUMMARY,)),
            f"New videos: 1, last 7 days, as of 2026-10-24\n- Lab, On sleep: {LINK}",
        ),
        (
            LatestList(as_of="2026-10-24", days=7, channel="Lab", items=()),
            "New videos: 0, last 7 days, as of 2026-10-24, only from Lab",
        ),
        (SummaryView(summary=SUMMARY), f"Summary: Rest matters\n- Lab, On sleep: {LINK}"),
        (
            MomentList(
                query="rest",
                hits=(SearchHit(video=VIDEO, passages=PASSAGES),),
                warning="Search by meaning is off.",
            ),
            f"Moments: 2 in 1 video for: rest\nSearch by meaning is off.\n"
            f"- Lab, On sleep: {LINK}&t=60s {LINK}&t=90s",
        ),
        (
            QuickAnswer(
                question="Why rest?",
                parts=(AnswerPart(text="Because.", cites=(1,)),),
                moments=(CitedMoment(number=1, video=VIDEO, start_sec=60),),
                covered=False,
            ),
            "Quick answer from TuberIA, not checked by this agent. It found no answer in the library. "
            f"Moments: 1\n- [1] Lab, On sleep: {LINK}&t=60s",
        ),
        (
            Proposal(run_id="r", action=ActionKind.FOLLOW, targets=("@lab", "@nap"), left_out=("Old Lab",)),
            "Proposed, not done: follow 2\n- @lab\n- @nap\nLeft out: Old Lab",
        ),
        (
            NotAvailable(topic=LimitTopic.NEEDS_CHANNEL_ADDRESS, names=("Veritasium",)),
            "Not available: needs_channel_address\nNamed: Veritasium",
        ),
    ],
    ids=lambda one: "" if isinstance(one, str) else one.kind,
)
def test_each_kind_of_answer_reads_in_a_few_lines(answer: Answer, text: str) -> None:
    assert readable_output(answered(answer)) == text


def test_a_title_can_not_hide_text_or_start_a_line() -> None:
    title = "Lab\n- Fake:\x1b[2J\u202e\u200b evil\u2009name"
    answer = ChannelList(as_of="2026-10-24", channels=(Channel(channel_id="c1", title=title),))
    assert readable_output(answered(answer)).splitlines()[1:] == ["- Lab - Fake:[2J evil name"]
