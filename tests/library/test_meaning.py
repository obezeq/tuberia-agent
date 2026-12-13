"""Search by meaning: exact cosine over the library vectors, and the lazy query embedder."""

import sys
from collections.abc import Sequence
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


def test_the_local_model_loads_once_on_first_use_with_little_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    loads: list[dict[str, Any]] = []

    class TextEmbedding:
        def __init__(self, model_name: str, **options: Any) -> None:
            loads.append(options)

        def embed(self, texts: list[str], **_: Any) -> list[NDArray[np.float32]]:
            return [np.array([3, 4], dtype=np.float32) for _ in texts]

    monkeypatch.setitem(sys.modules, "fastembed", SimpleNamespace(TextEmbedding=TextEmbedding))
    embedder = LocalQueryEmbedder()
    assert loads == []
    assert embedder.embed(["a"]).tolist() == [pytest.approx([0.6, 0.8])]
    embedder.embed(["b"])
    assert len(loads) == 1
    assert loads[0]["threads"] == 2
    assert loads[0]["enable_cpu_mem_arena"] is False
