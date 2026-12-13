from pathlib import Path

import pytest
from eval_fakes import hit

from tuberia_agent.evals.retrieval import Question, Ranks, evaluate, load_questions, rank, render
from tuberia_agent.evals.stats import bootstrap_interval

QUESTIONS = Path(__file__).parents[2] / "data/evals/retrieval.json"


def question(youtube_id: str = "a", *seconds: int, **fields: str) -> Question:
    return Question.model_validate(
        {
            "id": "q1",
            "split": "tuning",
            "lang": "en",
            "source": "new",
            "question": "?",
            "youtube_id": youtube_id,
            "seconds": seconds or (100,),
        }
        | fields
    )


def test_a_moment_is_ranked_among_all_the_passages_in_reading_order() -> None:
    hits = [hit("b", 100, 100), hit("a", 500, 160)]

    assert rank(question("a", 100), hits, tolerance_sec=60) == Ranks(video=2, moment=4)


def test_the_right_second_in_another_video_does_not_count() -> None:
    assert rank(question("a", 100), [hit("b", 100)]) == Ranks(video=None, moment=None)


def test_the_tolerance_is_inclusive_and_passages_without_a_second_never_match() -> None:
    assert rank(question("a", 100), [hit("a", None, 161)], tolerance_sec=60).moment is None
    assert rank(question("a", 100), [hit("a", None, 160)], tolerance_sec=60).moment == 2


def test_any_of_the_listed_seconds_counts() -> None:
    assert rank(question("a", 100, 900), [hit("a", 910)]).moment == 1


def test_evaluate_reports_every_search_for_all_questions_and_per_group() -> None:
    questions = [question("a", 100), question("b", 100, id="q2", lang="es", source="reused", question="¿?")]

    rows = evaluate(questions, {"always a": lambda _: [hit("a", 100)]})

    assert [(r.group, r.questions, r.metrics["Video hit@1"].mean) for r in rows] == [
        ("all", 2, 0.5),
        ("en", 1, 1.0),
        ("new", 1, 1.0),
        ("es", 1, 0.0),
        ("reused", 1, 0.0),
    ]
    assert "| always a | es (1) | 0.00 (0.00-0.00)" in render(rows)


def test_reciprocal_rank_is_zero_when_nothing_is_found() -> None:
    rows = evaluate([question("a", 100)], {"second": lambda _: [hit("b", 1), hit("a", 1)]})

    assert rows[0].metrics["Video MRR"].mean == 0.5
    assert rows[0].metrics["Moment MRR"].mean == 0.0


def test_the_interval_contains_the_mean_and_is_wider_when_questions_share_a_moment() -> None:
    values = [1.0, 1.0, 0.0, 0.0] * 5
    low, high = bootstrap_interval(values, range(20))
    grouped_low, grouped_high = bootstrap_interval(values, [i // 2 for i in range(20)])

    assert low < 0.5 < high
    assert grouped_high - grouped_low > high - low


def test_the_committed_questions_are_unique_and_no_moment_is_in_both_splits() -> None:
    questions = load_questions(QUESTIONS)
    splits: dict[tuple[str, int], set[str]] = {}
    for q in questions:
        splits.setdefault((q.youtube_id, q.seconds[0]), set()).add(q.split)

    assert len({q.id for q in questions}) == len({q.question for q in questions}) == len(questions)
    assert all(len(found) == 1 for found in splits.values())


@pytest.mark.parametrize("split", ["tuning", "held_out"])
def test_both_splits_have_both_languages(split: str) -> None:
    assert {q.lang for q in load_questions(QUESTIONS) if q.split == split} == {"en", "es"}
