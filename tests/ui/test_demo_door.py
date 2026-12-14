"""Who may open the demo. The form itself is tested through the page."""

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from tuberia_agent.config import Settings
from tuberia_agent.ui.demo_door import DemoDoor, build_door


class Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def door(code: str | None = None, **changes: Any) -> DemoDoor | None:
    return build_door(Settings(_env_file=None, app_access_code=code, demo_without_code=False, **changes))


@pytest.mark.parametrize("code", [None, "", "  ", " , ,"])
def test_without_a_code_there_is_no_demo(code: str | None) -> None:
    assert door(code) is None


def test_every_code_of_the_list_opens_it_and_nothing_else_does() -> None:
    several = door("class-2026, señal ,,third")
    assert several is not None
    assert several.needs_code
    assert [several.unlock(typed).opened for typed in ("class-2026", " señal ", "third")] == [True] * 3
    for typed in ("", ",", "class", "class-2026, señal", "CLASS-2026"):
        assert not DemoDoor(("class-2026", "señal", "third")).unlock(typed).opened


def test_a_code_taken_off_the_list_stops_working_alone() -> None:
    one = door("third")
    assert one is not None
    assert not one.unlock("class-2026").opened
    assert one.unlock("third").opened


def test_only_an_explicit_setting_opens_it_without_a_code_and_a_code_wins() -> None:
    opened = build_door(Settings(_env_file=None, app_access_code=None, demo_without_code=True))
    assert opened is not None
    assert not opened.needs_code
    closed = build_door(Settings(_env_file=None, app_access_code="x", demo_without_code=True))
    assert closed is not None
    assert closed.needs_code


def test_wrong_codes_slow_everyone_down_more_each_time() -> None:
    clock = Clock()
    door = DemoDoor(("right",), clock=clock)
    waits = []
    for _ in range(9):
        wait = door.unlock("wrong").wait_sec
        waits.append(wait)
        clock.now += wait
    assert waits == [0, 0, 1, 2, 4, 8, 16, 30, 30]


def test_while_it_waits_not_even_the_right_code_is_read() -> None:
    """Otherwise the wait would only slow down the people who do not guess."""
    clock = Clock()
    door = DemoDoor(("right",), clock=clock)
    for _ in range(3):
        door.unlock("wrong")
    assert (door.unlock("right").opened, door.unlock("right").wait_sec) == (False, 1)
    clock.now += 1
    assert door.unlock("right").opened


def test_attempts_during_the_wait_do_not_make_it_longer() -> None:
    clock = Clock()
    door = DemoDoor(("right",), clock=clock)
    for _ in range(50):
        door.unlock("wrong")
    clock.now += 1
    assert door.unlock("right").opened


def test_a_quiet_time_forgives_old_mistakes() -> None:
    clock = Clock()
    door = DemoDoor(("right",), clock=clock)
    for _ in range(8):
        clock.now += door.unlock("wrong").wait_sec
    clock.now += 601
    assert door.unlock("wrong").wait_sec == 0


def test_many_sessions_at_once_get_only_the_free_tries() -> None:
    clock = Clock()
    door = DemoDoor(("right",), clock=clock)
    with ThreadPoolExecutor(16) as sessions:
        answers = list(sessions.map(lambda _: door.unlock("wrong"), range(100)))
    assert sum(answer.wait_sec == 0 for answer in answers) == 2


def test_no_code_is_in_a_text_or_a_log(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    door = DemoDoor(("right-code",))
    for typed in ("wrong-code", "right-code"):
        door.unlock(typed)
    assert "-code" not in repr(door) + repr(vars(door)) + caplog.text
