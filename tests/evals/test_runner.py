from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from eval_fakes import FakeResearcher, brief, run

from tuberia_agent.domain.answer import LimitTopic, NotAvailable
from tuberia_agent.domain.run import Outcome, RunEvent, RunResult, StepFinished, StepStarted, Usage
from tuberia_agent.evals.comparison import compare, summarise
from tuberia_agent.evals.runner import SuiteRun, load_run, run_suite
from tuberia_agent.evals.tasks import Case, grade

CASES = [
    Case.model_validate({"id": name, "kind": "single", "lang": "en", "request": name, "outcome": "saved"})
    for name in ("first", "second")
]
GOOD = run(brief(("The field carries the energy.", "a")), usage=Usage(model_calls=8, cost_usd=0.02))


def suite(tmp_path: Path, label: str, answers: dict[str, object], repeat: int = 1) -> SuiteRun:
    researcher = FakeResearcher(answers)  # type: ignore[arg-type]
    return run_suite(researcher, CASES, tmp_path / f"{label}.json", grade=grade, label=label, repeat=repeat)


def test_results_are_kept_in_a_file_that_reads_back_the_same(tmp_path: Path) -> None:
    done = suite(tmp_path, "base", {"first": GOOD, "second": GOOD}, repeat=2)

    assert load_run(tmp_path / "base.json") == done
    assert [(a.case_id, a.number, a.passed) for a in done.attempts] == [
        ("first", 1, True),
        ("second", 1, True),
        ("first", 2, True),
        ("second", 2, True),
    ]


def test_a_run_that_raises_is_recorded_and_the_rest_still_run(tmp_path: Path) -> None:
    broken, good = suite(tmp_path, "base", {"second": GOOD}).attempts

    assert broken.error == "KeyError: 'first'"
    assert not broken.passed
    assert good.passed


def test_a_run_that_raises_after_its_result_counts_as_failed(tmp_path: Path) -> None:
    class BreaksLate(FakeResearcher):
        def run(self, question: str, **options: Any) -> Iterator[RunEvent]:
            yield from super().run(question, **options)
            raise RuntimeError("the account was changed")

    out = tmp_path / "late.json"
    done = run_suite(BreaksLate({"first": GOOD}), CASES[:1], out, grade=grade, label="late")

    [attempt] = done.attempts
    assert all(attempt.checks.values())
    assert attempt.error == "RuntimeError: the account was changed"
    assert not attempt.passed
    assert "| **Attempts that pass every check** | 0/1 |" in summarise(done)


def test_the_tools_of_each_attempt_and_its_answer_are_kept(tmp_path: Path) -> None:
    answer = NotAvailable(topic=LimitTopic.NEEDS_ACCOUNT)
    events = [
        StepStarted(step_id="1", tool="show_latest", detail=""),
        StepFinished(step_id="1", tool="show_latest", detail="", ok=False),
        StepStarted(step_id="2", tool="propose_follow", detail=""),
        RunResult(run_id="r", question="first", outcome=Outcome.NOT_AVAILABLE, answer=answer),
    ]

    suite(tmp_path, "tools", {"first": events, "second": GOOD})

    attempt = load_run(tmp_path / "tools.json").attempts[0]
    assert attempt.tools == ("show_latest", "propose_follow")
    assert attempt.answer == answer


def test_paid_results_are_never_overwritten(tmp_path: Path) -> None:
    suite(tmp_path, "base", {"first": GOOD, "second": GOOD})

    with pytest.raises(FileExistsError):
        suite(tmp_path, "base", {})


def test_the_comparison_shows_totals_and_only_the_cases_that_changed(tmp_path: Path) -> None:
    before = suite(tmp_path, "before", {"second": GOOD})
    after = suite(tmp_path, "after", {"first": GOOD, "second": GOOD})

    report = compare(before, after)

    assert "| **Attempts that pass every check** | 1/2 | 2/2 |" in report
    assert "| first | 0/1 | 1/1 |" in report
    assert "| second |" not in report
    assert "| mean cost in USD | 0.0200 (1 of 2) | 0.0200 |" in report


def test_runs_with_different_cases_are_not_compared(tmp_path: Path) -> None:
    before = suite(tmp_path, "before", {"first": GOOD, "second": GOOD})

    with pytest.raises(ValueError, match="different cases"):
        compare(before, before.model_copy(update={"cases_sha256": "other"}))


def test_the_summary_says_unknown_instead_of_zero_when_nothing_was_measured(tmp_path: Path) -> None:
    assert "| mean cost in USD | unknown |" in summarise(suite(tmp_path, "base", {}))
