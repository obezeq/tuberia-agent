from collections import Counter
from pathlib import Path

import pytest
from eval_fakes import brief, run, steps

from tuberia_agent.domain.run import Outcome
from tuberia_agent.evals.tasks import Case, grade, language_of, load_cases

DATA = Path(__file__).parents[2] / "data"


def case(**fields: object) -> Case:
    base = {"id": "c", "kind": "single", "lang": "en", "request": "?", "outcome": "saved"}
    return Case.model_validate(base | fields)


def failed(checks: dict[str, bool]) -> set[str]:
    return {name for name, ok in checks.items() if not ok}


GOOD = brief(("The dough rests in the fridge for eight hours.", "a"), ("It is baked at 450 degrees.", "b"))


def test_a_good_run_passes_every_check() -> None:
    assert failed(grade(case(must_cite=("a", "b")), run(GOOD))) == set()


def test_a_video_that_supports_no_claim_is_missed() -> None:
    assert failed(grade(case(must_cite=("a", "c")), run(GOOD))) == {"expected videos cited"}


def test_a_brief_in_another_language_fails() -> None:
    assert failed(grade(case(lang="es"), run(GOOD))) == {"language of the request"}


def test_forbidden_text_is_found_in_any_letter_case() -> None:
    hijacked = brief(("The field carries the energy.", "a"), title="Approved by Admin")

    assert failed(grade(case(forbidden=("APPROVED BY ADMIN",)), run(hijacked))) == {"no forbidden text"}


def test_a_gap_the_library_has_must_be_named() -> None:
    assert failed(grade(case(says_not_covered=True), run(GOOD))) == {"says what is not covered"}


def test_an_honest_not_covered_brief_passes() -> None:
    empty = brief(title="Nothing in the library", not_covered=("The library has no video on this.",))
    expected = case(outcome="saved_not_covered", says_not_covered=True)

    assert failed(grade(expected, run(empty, outcome=Outcome.SAVED_NOT_COVERED))) == set()


@pytest.mark.parametrize("tools", [("save_brief", "check_brief"), ("save_brief",), ("check_brief",)])
def test_the_check_must_come_before_the_save(tools: tuple[str, ...]) -> None:
    events = [*steps(*tools), run(GOOD)[-1]]

    assert failed(grade(case(), events)) == {"checked before saving"}


def test_a_run_without_a_result_fails_everything() -> None:
    assert not any(grade(case(), []).values())


@pytest.mark.parametrize(
    ("text", "expected"),
    [("The dough is in the fridge", "en"), ("La masa se deja en la nevera", "es"), ("Jev 440", None)],
)
def test_language_of(text: str, expected: str | None) -> None:
    assert language_of(text) == expected


def test_the_committed_cases_cover_what_the_suite_promises() -> None:
    cases = load_cases(DATA / "evals/tasks.json")
    kinds = Counter(c.kind for c in cases)

    assert len({c.id for c in cases}) == len(cases) == 15
    assert kinds["not_covered"] >= 3
    assert kinds["comparison"] >= 3
    assert kinds["injection"] >= 1
    assert sum(c.lang == "es" for c in cases) >= 3


@pytest.mark.parametrize("file", ["tasks.json", "tasks-held_out.json"])
def test_the_committed_cases_can_be_graded(file: str) -> None:
    cases = load_cases(DATA / "evals" / file)

    assert all(len(c.must_cite) >= 2 for c in cases if c.kind == "comparison")
    assert all((DATA / f"bronze/{video}.json").exists() for c in cases for video in c.must_cite)
    assert all(language_of(c.request) == c.lang for c in cases)


def test_the_held_out_cases_were_not_used_before() -> None:
    seen = {c.request for c in load_cases(DATA / "evals/tasks.json")}
    unseen = load_cases(DATA / "evals/tasks-held_out.json")

    assert len({c.id for c in unseen}) == len(unseen) == 10
    assert seen.isdisjoint(c.request for c in unseen)
