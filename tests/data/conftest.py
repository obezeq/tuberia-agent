"""Fixtures for the data pipeline tests."""

from pathlib import Path
from typing import Any

import pytest
from data_fakes import FakeEmbedder, flat_summary, nested_summary, write_source


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def nested() -> dict[str, Any]:
    return nested_summary()


@pytest.fixture
def source_dir(tmp_path: Path) -> Path:
    return write_source(tmp_path / "source", nested_summary(), flat_summary())
