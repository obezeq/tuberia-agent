"""A server that never goes silent, and never finishes."""

from collections.abc import Iterator

import httpx
import pytest

from tuberia_agent.deadline import TotalDeadline


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


class Drip(httpx.SyncByteStream):
    """One byte a second."""

    def __init__(self, clock: Clock, count: int) -> None:
        self.clock, self.count, self.closed = clock, count, False

    def __iter__(self) -> Iterator[bytes]:
        for _ in range(self.count):
            self.clock.now += 1
            yield b" "

    def close(self) -> None:
        self.closed = True


def get(count: int, seconds: float) -> tuple[httpx.Client, Drip]:
    clock = Clock()
    body = Drip(clock, count)
    inner = httpx.MockTransport(lambda _: httpx.Response(200, stream=body))
    return httpx.Client(transport=TotalDeadline(inner, seconds, clock)), body


def test_a_slow_drip_is_cut_at_the_limit_and_closed() -> None:
    client, body = get(count=1_000, seconds=5)

    with pytest.raises(httpx.ReadTimeout):
        client.get("https://slow.test")

    assert body.clock.now == 6
    assert body.closed


def test_an_answer_in_time_is_untouched() -> None:
    client, _ = get(count=4, seconds=5)

    assert client.get("https://ok.test").content == b"    "
