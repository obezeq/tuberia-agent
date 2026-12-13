"""A limit on a whole HTTP request. httpx only limits each wait, so a slow drip of bytes can last forever."""

import time
from collections.abc import Callable, Iterator

import httpx


class TotalDeadline(httpx.BaseTransport):
    """Raises ReadTimeout when the answer is not complete `seconds` after the request was sent."""

    def __init__(
        self,
        inner: httpx.BaseTransport,
        seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._inner = inner
        self._seconds = seconds
        self._clock = clock

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        ends = self._clock() + self._seconds
        response = self._inner.handle_request(request)
        assert isinstance(response.stream, httpx.SyncByteStream)
        return httpx.Response(
            response.status_code,
            headers=response.headers,
            stream=_Limited(response.stream, ends, self._clock, request),
            extensions=response.extensions,
        )

    def close(self) -> None:
        self._inner.close()


class _Limited(httpx.SyncByteStream):
    def __init__(
        self, inner: httpx.SyncByteStream, ends: float, clock: Callable[[], float], request: httpx.Request
    ) -> None:
        self._inner = inner
        self._ends = ends
        self._clock = clock
        self._request = request

    def __iter__(self) -> Iterator[bytes]:
        for chunk in self._inner:
            if self._clock() > self._ends:
                raise httpx.ReadTimeout("The answer took too long.", request=self._request)
            yield chunk

    def close(self) -> None:
        self._inner.close()
