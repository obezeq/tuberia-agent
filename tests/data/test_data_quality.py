import json
from pathlib import Path

import polars as pl
import pytest
from data_fakes import FakeEmbedder

from tuberia_agent.data.bronze import export_bronze
from tuberia_agent.data.manifest import changed_files, load_manifest
from tuberia_agent.data.pipeline import build_library
from tuberia_agent.data.quality import QualityError, check_quality


@pytest.fixture
def library(source_dir: Path, tmp_path: Path, embedder: FakeEmbedder) -> Path:
    export_bronze(source_dir, tmp_path / "library/bronze")
    build_library(tmp_path / "library", embedder)
    return tmp_path / "library"


def edit(path: Path, *columns: pl.Expr) -> None:
    pl.read_parquet(path).with_columns(*columns).write_parquet(path)


def test_a_clean_library_passes_every_check(library: Path) -> None:
    report = check_quality(library)

    assert report.failures == {}
    assert report.counts["videos"] == 2
    report.raise_for_failures()


@pytest.mark.parametrize(
    ("table", "column", "check"),
    [
        ("silver/passages", pl.lit(None, pl.Int32).alias("start_sec"), "passages_missing_moment"),
        ("silver/passages", pl.lit([], pl.List(pl.Int32)).alias("moments"), "passages_missing_moment"),
        ("silver/passages", pl.lit(99_999, pl.Int32).alias("start_sec"), "passages_out_of_range"),
        ("silver/passages", pl.lit("  ").alias("text"), "passages_empty_text"),
        ("silver/passages", pl.lit("same").alias("text"), "passages_duplicate_text"),
        ("silver/passages", pl.lit("same").alias("passage_id"), "passages_duplicate_id"),
        ("silver/passages", pl.lit("Left [12] over").alias("text"), "passages_leftover_marks"),
        ("silver/videos", pl.lit("same").alias("video_id"), "videos_duplicate_id"),
        ("gold/chunks", pl.lit("").alias("text"), "chunks_empty_text"),
        ("gold/chunks", pl.lit("same").alias("chunk_id"), "chunks_duplicate_id"),
        ("gold/chunks", pl.lit("other").alias("passage_id"), "chunks_without_passage"),
        ("gold/chunks", pl.lit("https://example.com").alias("deep_link"), "chunks_wrong_link"),
        ("gold/chunks", pl.lit("x").alias("anchor"), "forbidden_fields"),
    ],
)
def test_each_defect_is_caught(library: Path, table: str, column: pl.Expr, check: str) -> None:
    edit(library / f"{table}.parquet", column)

    report = check_quality(library)

    assert check in report.failures
    with pytest.raises(QualityError, match=check):
        report.raise_for_failures()


def test_vectors_that_are_not_unit_length_are_caught(library: Path) -> None:
    edit(library / "gold/embeddings.parquet", pl.lit([2.0] * 8, pl.Array(pl.Float32, 8)).alias("vector"))

    assert "embeddings_not_normalised" in check_quality(library).failures


def test_forbidden_fields_are_found_at_any_depth_in_bronze(library: Path) -> None:
    path = library / "bronze/short000001.json"
    video = json.loads(path.read_text())
    video["takeaways"][0]["anchor"] = "speech"
    path.write_text(json.dumps(video))

    assert "forbidden_fields" in check_quality(library).failures


def test_manifest_describes_the_library(library: Path) -> None:
    manifest = load_manifest(library)

    assert manifest.snapshot_date.isoformat() == "2026-01-05"
    assert manifest.embedding.model == "fake-embedder"
    assert set(manifest.files) == {
        "bronze/long0000001.json", "bronze/short000001.json", "silver/videos.parquet",
        "silver/passages.parquet", "gold/chunks.parquet", "gold/embeddings.parquet",
    }  # fmt: skip
    assert changed_files(library) == []


def test_changed_missing_and_new_files_are_reported(library: Path) -> None:
    (library / "silver/videos.parquet").write_bytes(b"x")
    (library / "gold/chunks.parquet").unlink()
    (library / "bronze/new.json").write_text("{}")

    assert changed_files(library) == ["bronze/new.json", "gold/chunks.parquet", "silver/videos.parquet"]


def test_building_twice_gives_the_same_manifest(library: Path, embedder: FakeEmbedder) -> None:
    before = (library / "manifest.json").read_bytes()
    build_library(library, embedder)

    assert (library / "manifest.json").read_bytes() == before
