"""Search by meaning: exact cosine over every vector. Hundreds of rows need no vector database."""

from collections.abc import Sequence
from threading import Lock
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

from tuberia_agent.data.embedding import DEFAULT_MODEL


class QueryEmbedder(Protocol):
    """The part of `data.embedding.Embedder` that a search needs."""

    @property
    def model_name(self) -> str: ...

    def embed(self, texts: Sequence[str]) -> NDArray[np.float32]:
        """Return one L2-normalised row per text."""
        ...


class MeaningIndex:
    def __init__(self, vectors: NDArray[np.float32], model_name: str, embedder: QueryEmbedder) -> None:
        if embedder.model_name != model_name:
            raise ValueError(
                f"The library was embedded with {model_name}, but queries use {embedder.model_name}."
            )
        self._vectors = vectors
        self._embedder = embedder

    def rank(self, query: str) -> list[int]:
        """Every row, nearest first. Vectors are normalised, so the dot product is the cosine."""
        similarity = self._vectors @ self._embedder.embed([query])[0]
        order: list[int] = np.argsort(-similarity, kind="stable").tolist()
        return order


class LocalQueryEmbedder:
    """The library's model on the local CPU, for queries only.

    It loads on first use, so an app that never searches by meaning never pays for it. The options keep
    memory low on a small host: without the arena the model gives memory back after each query.
    """

    model_name = DEFAULT_MODEL

    def __init__(self, cache_dir: str | None = None) -> None:
        self._cache_dir = cache_dir
        self._lock = Lock()
        self._model: Any = None

    def load(self) -> None:
        """Load the model now, downloading it the first time. Safe to call from several threads."""
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding  # slow to import, and only needed here

                self._model = TextEmbedding(
                    self.model_name, cache_dir=self._cache_dir, threads=2, enable_cpu_mem_arena=False
                )

    def embed(self, texts: Sequence[str]) -> NDArray[np.float32]:
        self.load()
        rows = np.stack(list(self._model.embed(list(texts), batch_size=16))).astype(np.float32)
        unit: NDArray[np.float32] = rows / np.linalg.norm(rows, axis=1, keepdims=True)
        return unit
