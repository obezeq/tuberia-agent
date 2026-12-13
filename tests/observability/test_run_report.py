import pytest

from tuberia_agent.domain.brief import Support
from tuberia_agent.domain.run import Outcome, RunResult
from tuberia_agent.observability.run_report import readable_output, run_scores

from .builders import evidence, failed, saved, verdict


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


def test_a_run_that_never_checked_only_reports_what_happened() -> None:
    result = RunResult(run_id="r", question="q", outcome=Outcome.INCOMPLETE)
    assert values(result, checks_used=0) == {"outcome": "incomplete", "checks_used": 0}


def test_output_reads_like_the_brief() -> None:
    text = readable_output(saved("E1", pieces=(evidence(1),)))
    assert text.startswith("# Sleep")
    assert "- Claim about E1 [E1]" in text
    assert "[E1] Lab, On sleep: https://www.youtube.com/watch?v=abc&t=60s" in text


def test_a_gap_is_what_the_agent_did_not_find_not_a_fact_about_the_library() -> None:
    assert "## The agent did not find\n- Naps are not covered." in readable_output(saved())


def test_output_of_a_failed_check_names_the_problem() -> None:
    assert "E9 was never shown." in readable_output(failed())
