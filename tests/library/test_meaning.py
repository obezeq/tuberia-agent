"""Search by meaning: exact cosine over the library vectors, and the lazy query embedder."""

import sys
from collections.abc import Callable, Sequence
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from tuberia_agent.library.meaning import LocalQueryEmbedder, MeaningIndex

VECTORS = np.array([[1, 0], [0.6, 0.8], [0, 1], [-1, 0]], dtype=np.float32)


class OneVector:
    model_name = "m"

    def __init__(self, *vector: float) -> None:
        self.vector = vector

    def embed(self, texts: Sequence[str]) -> NDArray[np.float32]:
        return np.array([self.vector] * len(texts), dtype=np.float32)


def test_rows_come_back_from_nearest_to_farthest() -> None:
    assert MeaningIndex(VECTORS, "m", OneVector(0.8, 0.6)).rank("q") == [1, 0, 2, 3]


def test_equal_rows_keep_the_library_order() -> None:
    assert MeaningIndex(np.ones((4, 2), np.float32), "m", OneVector(1, 0)).rank("q") == [0, 1, 2, 3]


def test_an_embedder_of_another_model_is_refused() -> None:
    with pytest.raises(ValueError, match="other-model"):
        MeaningIndex(VECTORS, "other-model", OneVector(1, 0))


class StubModel:
    def embed(self, texts: list[str], **_: Any) -> list[NDArray[np.float32]]:
        return [np.array([3, 4], dtype=np.float32) for _ in texts]


def install(monkeypatch: pytest.MonkeyPatch, load: Callable[..., Any]) -> None:
    monkeypatch.setitem(sys.modules, "fastembed", SimpleNamespace(TextEmbedding=load))


def test_the_local_model_loads_once_on_first_use_with_little_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    loads: list[dict[str, Any]] = []

    def load(_: str, **options: Any) -> StubModel:
        loads.append(options)
        return StubModel()

    install(monkeypatch, load)
    embedder = LocalQueryEmbedder()
    assert loads == []
    assert embedder.embed(["a"]).tolist() == [pytest.approx([0.6, 0.8])]
    embedder.embed(["b"])
    assert len(loads) == 1
    assert loads[0]["threads"] == 2
    assert loads[0]["enable_cpu_mem_arena"] is False


def test_a_slow_download_does_not_hold_a_search(monkeypatch: pytest.MonkeyPatch) -> None:
    downloaded = Event()

    def load(_: str, **options: Any) -> StubModel:
        downloaded.wait(5)
        return StubModel()

    install(monkeypatch, load)
    embedder = LocalQueryEmbedder(patience_sec=0.05)
    with pytest.raises(TimeoutError):
        embedder.embed(["a"])
    downloaded.set()
    assert wait_until(lambda: embedder._loading().done())
    assert embedder.embed(["a"]).shape == (1, 2)


def test_a_failed_load_is_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    results = iter([OSError("no network"), StubModel()])

    def load(_: str, **options: Any) -> StubModel:
        result = next(results)
        if isinstance(result, OSError):
            raise result
        return result

    install(monkeypatch, load)
    embedder = LocalQueryEmbedder()
    with pytest.raises(OSError, match="no network"):
        embedder.embed(["a"])
    assert embedder.embed(["a"]).shape == (1, 2)


def wait_until(ready: Callable[[], bool]) -> bool:
    end = monotonic() + 5
    while not ready() and monotonic() < end:
        sleep(0.01)
    return ready()
