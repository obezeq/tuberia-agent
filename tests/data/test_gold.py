from pathlib import Path

import numpy as np
import polars as pl
import pytest
from data_fakes import FakeEmbedder

from tuberia_agent.data.bronze import export_bronze
from tuberia_agent.data.gold import CHUNK_SCHEMA, MAX_CHUNK_CHARS, build_gold, load_gold
from tuberia_agent.data.silver import build_silver


@pytest.fixture
def silver_dir(source_dir: Path, tmp_path: Path) -> Path:
    export_bronze(source_dir, tmp_path / "bronze")
    build_silver(tmp_path / "bronze", tmp_path / "silver")
    return tmp_path / "silver"


def test_chunks_have_the_declared_schema(silver_dir: Path, tmp_path: Path, embedder: FakeEmbedder) -> None:
    build_gold(silver_dir, tmp_path / "gold", embedder)

    assert dict(pl.read_parquet(tmp_path / "gold/chunks.parquet").schema) == CHUNK_SCHEMA


def test_a_chunk_links_to_its_first_moment(silver_dir: Path, tmp_path: Path, embedder: FakeEmbedder) -> None:
    library = build_gold(silver_dir, tmp_path / "gold", embedder)

    chunk = next(c for c in library.chunks if c.text == "Steel also pulls.")
    assert chunk.deep_link == "https://www.youtube.com/watch?v=short000001&t=95s"
    assert (chunk.channel, chunk.moments) == ("Bridge Channel", (95, 130))


def test_long_passages_are_split_under_the_limit(
    silver_dir: Path, tmp_path: Path, embedder: FakeEmbedder
) -> None:
    library = build_gold(silver_dir, tmp_path / "gold", embedder)

    parts = [c for c in library.chunks if c.video_id == "long0000001" and c.kind == "section"]
    assert len(parts) > 1
    assert all(len(c.text) <= MAX_CHUNK_CHARS for c in library.chunks)
    assert len({c.passage_id for c in parts}) == 1


def test_chapters_that_only_have_a_title_are_not_chunks(
    silver_dir: Path, tmp_path: Path, embedder: FakeEmbedder
) -> None:
    library = build_gold(silver_dir, tmp_path / "gold", embedder)

    assert [c.text for c in library.chunks if c.kind == "chapter"] == ["Why arches hold."]


def test_load_gives_back_chunks_and_vectors_in_the_same_order(
    silver_dir: Path, tmp_path: Path, embedder: FakeEmbedder
) -> None:
    built = build_gold(silver_dir, tmp_path / "gold", embedder)
    loaded = load_gold(tmp_path / "gold")

    assert loaded.chunks == built.chunks
    assert loaded.embedding_model == "fake-embedder"
    assert loaded.vectors.shape == (len(loaded.chunks), 8)
    np.testing.assert_array_equal(loaded.vectors, built.vectors)
    np.testing.assert_allclose(np.linalg.norm(loaded.vectors, axis=1), 1, atol=1e-6)


def test_load_rejects_vectors_that_belong_to_other_chunks(
    silver_dir: Path, tmp_path: Path, embedder: FakeEmbedder
) -> None:
    build_gold(silver_dir, tmp_path / "gold", embedder)
    path = tmp_path / "gold/embeddings.parquet"
    pl.read_parquet(path).reverse().write_parquet(path)

    with pytest.raises(ValueError, match="do not match"):
        load_gold(tmp_path / "gold")


def test_a_chunk_the_model_would_cut_fails_the_build(silver_dir: Path, tmp_path: Path) -> None:
    short_model = FakeEmbedder()
    short_model.max_tokens = 5

    with pytest.raises(ValueError, match="5 tokens"):
        build_gold(silver_dir, tmp_path / "gold", short_model)
