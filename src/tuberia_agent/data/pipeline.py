"""Rebuild the library from its bronze files."""

from pathlib import Path

from tuberia_agent.data.embedding import Embedder
from tuberia_agent.data.gold import build_gold
from tuberia_agent.data.manifest import EmbeddingInfo, Manifest, write_manifest
from tuberia_agent.data.quality import check_quality
from tuberia_agent.data.silver import build_silver


def build_library(data_dir: Path, embedder: Embedder) -> Manifest:
    """Build silver and gold from `data_dir/bronze`, check them, and only then write the manifest."""
    silver = build_silver(data_dir / "bronze", data_dir / "silver")
    build_gold(data_dir / "silver", data_dir / "gold", embedder)
    report = check_quality(data_dir)
    report.raise_for_failures()
    return write_manifest(
        data_dir,
        snapshot_date=max(silver.videos["summary_date"].to_list()),
        counts=report.counts,
        embedding=EmbeddingInfo(
            model=embedder.model_name, dimensions=embedder.dimensions, max_tokens=embedder.max_tokens
        ),
    )
