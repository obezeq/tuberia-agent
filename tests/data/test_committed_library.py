"""The library in the repository must match its manifest and be rebuildable from bronze."""

import os
from pathlib import Path

import numpy as np
import pytest
from data_fakes import FakeEmbedder

from tuberia_agent.data.bronze import EXCLUDED_VIDEO_IDS
from tuberia_agent.data.gold import build_gold, load_gold
from tuberia_agent.data.manifest import changed_files, load_manifest
from tuberia_agent.data.quality import check_quality
from tuberia_agent.data.silver import build_silver, load_silver

LIBRARY = Path(__file__).parents[2] / "data"


def test_no_file_changed_without_updating_the_manifest() -> None:
    assert changed_files(LIBRARY) == []


def test_it_passes_every_quality_check_and_the_counts_are_current() -> None:
    report = check_quality(LIBRARY)

    assert report.failures == {}
    assert report.counts == load_manifest(LIBRARY).counts


def test_the_excluded_videos_are_absent() -> None:
    assert EXCLUDED_VIDEO_IDS.isdisjoint(load_silver(LIBRARY / "silver").videos["video_id"])


def test_silver_and_chunks_rebuild_from_the_committed_bronze(tmp_path: Path, embedder: FakeEmbedder) -> None:
    rebuilt = build_silver(LIBRARY / "bronze", tmp_path / "silver")
    committed = load_silver(LIBRARY / "silver")

    assert rebuilt.videos.equals(committed.videos)
    assert rebuilt.passages.equals(committed.passages)
    gold = build_gold(tmp_path / "silver", tmp_path / "gold", embedder)
    assert gold.chunks == load_gold(LIBRARY / "gold").chunks


@pytest.mark.network
@pytest.mark.skipif("FASTEMBED_CACHE_PATH" not in os.environ, reason="needs the downloaded model")
def test_the_real_model_gives_the_committed_vectors() -> None:
    from tuberia_agent.data.embedding import FastEmbedEmbedder
    from tuberia_agent.data.gold import embedding_text

    committed = load_gold(LIBRARY / "gold")
    vectors = FastEmbedEmbedder().embed([embedding_text(c) for c in committed.chunks[:20]])

    assert np.min(np.sum(vectors * committed.vectors[:20], axis=1)) > 0.999
