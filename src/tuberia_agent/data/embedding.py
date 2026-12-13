"""Turn text into vectors. The pipeline only knows the `Embedder` protocol."""

from collections.abc import Sequence
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class Embedder(Protocol):
    @property
    def model_name(self) -> str: ...

    @property
    def dimensions(self) -> int: ...

    @property
    def max_tokens(self) -> int:
        """Longest input the model reads, in tokens. It ignores anything after that."""
        ...

    def count_tokens(self, texts: Sequence[str]) -> list[int]: ...

    def embed(self, texts: Sequence[str]) -> NDArray[np.float32]:
        """Return one L2-normalised row per text."""
        ...


class FastEmbedEmbedder:
    """Runs the model on the local CPU. The first use downloads it (about 220 MB)."""

    model_name = DEFAULT_MODEL
    dimensions = 384
    max_tokens = 128

    def __init__(self, cache_dir: str | None = None, threads: int = 2) -> None:
        from fastembed import TextEmbedding  # slow to import, and only needed here
        from tokenizers import Tokenizer

        # Without the arena the process stays under 1 GB, which the free hosting plan needs.
        self._model = TextEmbedding(
            self.model_name, cache_dir=cache_dir, threads=threads, enable_cpu_mem_arena=False
        )
        # fastembed counts tokens after cutting at the limit, which would hide texts that are too long.
        model: Any = self._model.model  # the tokenizer is missing from fastembed's type hints
        self._full_tokenizer = Tokenizer.from_str(model.tokenizer.to_str())
        self._full_tokenizer.no_truncation()

    def count_tokens(self, texts: Sequence[str]) -> list[int]:
        return [len(self._full_tokenizer.encode(text).ids) for text in texts]

    def embed(self, texts: Sequence[str]) -> NDArray[np.float32]:
        if not texts:
            return np.empty((0, self.dimensions), dtype=np.float32)
        rows = np.stack(list(self._model.embed(list(texts), batch_size=64))).astype(np.float32)
        unit: NDArray[np.float32] = rows / np.linalg.norm(rows, axis=1, keepdims=True)
        return unit
