"""Search by meaning: exact cosine over every vector. Hundreds of rows need no vector database."""

from collections.abc import Sequence
from concurrent.futures import Future
from threading import Lock, Thread
from time import monotonic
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

    It loads in the background on first use, so an app that never searches by meaning never pays for it,
    and a slow download delays a search by `patience_sec` at most. The options keep memory low on a small
    host: without the arena the model gives memory back after each query.
    """

    model_name = DEFAULT_MODEL

    def __init__(self, cache_dir: str | None = None, patience_sec: float = 10) -> None:
        self._cache_dir = cache_dir
        self._patience_sec = patience_sec
        self._lock = Lock()
        self._model: Future[Any] | None = None
        self._deadline = 0.0

    def load(self) -> None:
        """Start loading the model and return at once. Calling it early makes the first search fast."""
        self._loading()

    def embed(self, texts: Sequence[str]) -> NDArray[np.float32]:
        """Raise TimeoutError when the model is still loading, or the error that stopped it."""
        model = self._loading().result(timeout=max(0.0, self._deadline - monotonic()))
        rows = np.stack(list(model.embed(list(texts), batch_size=16))).astype(np.float32)
        unit: NDArray[np.float32] = rows / np.linalg.norm(rows, axis=1, keepdims=True)
        return unit

    def _loading(self) -> Future[Any]:
        with self._lock:
            if self._model is None or (self._model.done() and self._model.exception()):
                self._model = Future()
                self._deadline = monotonic() + self._patience_sec
                # A daemon thread, so a download that hangs can not keep the program from closing.
                Thread(target=self._load_into, args=(self._model,), daemon=True).start()
            return self._model

    def _load_into(self, future: Future[Any]) -> None:
        try:
            from fastembed import TextEmbedding  # slow to import, and only needed here

            future.set_result(
                TextEmbedding(
                    self.model_name, cache_dir=self._cache_dir, threads=2, enable_cpu_mem_arena=False
                )
            )
        except Exception as error:
            future.set_exception(error)
