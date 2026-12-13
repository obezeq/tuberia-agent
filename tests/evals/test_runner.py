from pathlib import Path

import pytest
from eval_fakes import FakeResearcher, brief, run

from tuberia_agent.domain.run import Usage
from tuberia_agent.evals.comparison import compare, summarise
from tuberia_agent.evals.runner import SuiteRun, load_run, run_suite
from tuberia_agent.evals.tasks import Case

CASES = [
    Case.model_validate({"id": name, "kind": "single", "lang": "en", "request": name, "outcome": "saved"})
    for name in ("first", "second")
]
GOOD = run(brief(("The field carries the energy.", "a")), usage=Usage(model_calls=8, cost_usd=0.02))


def suite(tmp_path: Path, label: str, answers: dict[str, object], repeat: int = 1) -> SuiteRun:
    return run_suite(FakeResearcher(answers), CASES, tmp_path / f"{label}.json", label=label, repeat=repeat)  # type: ignore[arg-type]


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
