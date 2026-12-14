"""How many runs a day the owner of the app pays for."""

import datetime as dt
from concurrent.futures import ThreadPoolExecutor

from tuberia_agent.budget import Limit, RunBudget


class Calendar:
    def __init__(self) -> None:
        self.day = dt.date(2026, 12, 14)

    def __call__(self) -> dt.date:
        return self.day


def test_an_account_has_its_own_runs_and_the_demo_has_no_account() -> None:
    budget = RunBudget(per_account=2, per_day=100, today=Calendar())
    assert [budget.take("ana") for _ in range(3)] == [None, None, Limit.ACCOUNT]
    assert budget.take("luis") is None
    assert [budget.take(None) for _ in range(5)] == [None] * 5


def test_the_whole_app_stops_for_everyone_and_says_so_first() -> None:
    budget = RunBudget(per_account=2, per_day=3, today=Calendar())
    assert [budget.take(who) for who in ("ana", "ana", None)] == [None, None, None]
    assert [budget.take(who) for who in ("ana", "luis", None)] == [Limit.APP] * 3


def test_a_refused_run_is_not_counted() -> None:
    budget = RunBudget(per_account=1, per_day=2, today=Calendar())
    assert [budget.take("ana") for _ in range(5)] == [None, *[Limit.ACCOUNT] * 4]
    assert budget.take(None) is None


def test_looking_does_not_count() -> None:
    budget = RunBudget(per_account=1, per_day=1, today=Calendar())
    assert [budget.reached("ana") for _ in range(3)] == [None] * 3
    assert budget.take("ana") is None
    assert budget.reached("ana") is Limit.APP


def test_everything_starts_again_the_next_day() -> None:
    today = Calendar()
    budget = RunBudget(per_account=1, per_day=2, today=today)
    assert [budget.take("ana"), budget.take("ana"), budget.take(None)] == [None, Limit.ACCOUNT, None]
    today.day += dt.timedelta(days=1)
    assert budget.reached("ana") is None
    assert budget.take("ana") is None


def test_sessions_that_start_at_once_do_not_pass_a_limit() -> None:
    budget = RunBudget(per_account=7, per_day=25, today=Calendar())
    with ThreadPoolExecutor(16) as sessions:
        answers = list(sessions.map(lambda n: budget.take(f"account-{n % 5}"), range(400)))
    assert answers.count(None) == 25
    one = RunBudget(per_account=7, per_day=1000, today=Calendar())
    with ThreadPoolExecutor(16) as sessions:
        assert list(sessions.map(lambda _: one.take("ana"), range(200))).count(None) == 7


def test_zero_closes_the_app() -> None:
    assert RunBudget(per_account=10, per_day=0, today=Calendar()).take(None) is Limit.APP


def test_it_tells_how_many_runs_are_left() -> None:
    today = Calendar()
    budget = RunBudget(per_account=2, per_day=4, today=today)
    assert (budget.left("ana"), budget.left(None)) == (2, 4)
    budget.take("ana")
    assert (budget.left("ana"), budget.left("luis"), budget.left(None)) == (1, 2, 3)
    for _ in range(3):
        budget.take(None)
    assert (budget.left("ana"), budget.left(None)) == (0, 0)
    today.day += dt.timedelta(days=1)
    assert budget.left("ana") == 2
