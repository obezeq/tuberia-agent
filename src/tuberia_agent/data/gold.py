"""Gold layer: chunks ready for retrieval, and one vector per chunk in a separate file."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict

from tuberia_agent.data.embedding import Embedder
from tuberia_agent.data.silver import PassageKind, SilverTables, load_silver
from tuberia_agent.data.text import split_to_size

# Chosen from the real text lengths and the model's 128-token limit. See docs/data.md, "Chunk size".
MAX_CHUNK_CHARS = 400

CHUNK_SCHEMA = {
    "chunk_id": pl.String(),
    "passage_id": pl.String(),
    "video_id": pl.String(),
    "title": pl.String(),
    "channel": pl.String(),
    "kind": pl.String(),
    "heading": pl.String(),
    "speaker": pl.String(),
    "text": pl.String(),
    "start_sec": pl.Int32(),
    "moments": pl.List(pl.Int32()),
    "deep_link": pl.String(),
}


class Chunk(BaseModel):
    model_config = ConfigDict(frozen=True)

    chunk_id: str
    passage_id: str
    video_id: str
    title: str
    channel: str
    kind: PassageKind
    heading: str | None
    speaker: str | None
    text: str
    start_sec: int
    moments: tuple[int, ...]
    deep_link: str


@dataclass(frozen=True)
class GoldLibrary:
    """`vectors[i]` is the L2-normalised embedding of `chunks[i]`."""

    chunks: tuple[Chunk, ...]
    vectors: NDArray[np.float32]
    embedding_model: str


def deep_link(video_id: str, start_sec: int) -> str:
    return f"https://www.youtube.com/watch?v={video_id}&t={start_sec}s"


def embedding_text(chunk: Chunk) -> str:
    """What the model reads: the chunk with its heading, or the video title when it has none."""
    return f"{chunk.heading or chunk.title}. {chunk.text}"


def build_gold(silver_dir: Path, gold_dir: Path, embedder: Embedder) -> GoldLibrary:
    """Build `chunks.parquet` and `embeddings.parquet` from the silver tables."""
    chunks = _chunks(load_silver(silver_dir))
    texts = [embedding_text(chunk) for chunk in chunks]
    tokens = embedder.count_tokens(texts)
    if cut := [c.chunk_id for c, n in zip(chunks, tokens, strict=True) if n > embedder.max_tokens]:
        raise ValueError(f"{embedder.model_name} reads {embedder.max_tokens} tokens and would cut: {cut}")
    library = GoldLibrary(tuple(chunks), embedder.embed(texts), embedder.model_name)

    gold_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame([c.model_dump() for c in chunks], CHUNK_SCHEMA).write_parquet(gold_dir / "chunks.parquet")
    pl.DataFrame(
        {
            "chunk_id": [chunk.chunk_id for chunk in chunks],
            "model": [embedder.model_name] * len(chunks),
            "vector": library.vectors,
        },
        {
            "chunk_id": pl.String(),
            "model": pl.String(),
            "vector": pl.Array(pl.Float32(), embedder.dimensions),
        },
    ).write_parquet(gold_dir / "embeddings.parquet")
    return library


def load_gold(path: Path) -> GoldLibrary:
    """Load the gold folder. Fails if the vectors do not belong to the chunks, row by row."""
    chunks = pl.read_parquet(path / "chunks.parquet")
    embeddings = pl.read_parquet(path / "embeddings.parquet")
    if not chunks["chunk_id"].equals(embeddings["chunk_id"]):
        raise ValueError(f"The vectors in {path} do not match its chunks. Run build_gold again.")
    return GoldLibrary(
        chunks=tuple(Chunk.model_validate(row) for row in chunks.iter_rows(named=True)),
        vectors=embeddings["vector"].to_numpy(),
        embedding_model=embeddings["model"].unique().item(),
    )


def _chunks(silver: SilverTables) -> list[Chunk]:
    videos = silver.videos.select("video_id", "title", "channel")
    # A chapter with no heading is only a title: it says nothing that could support a claim.
    useful = silver.passages.filter((pl.col("kind") != "chapter") | pl.col("heading").is_not_null())
    rows = useful.join(videos, on="video_id", how="left", maintain_order="left")
    return [
        Chunk.model_validate(
            row
            | {
                "chunk_id": f"{row['passage_id']}:{part}",
                "text": text,
                "deep_link": deep_link(row["video_id"], row["start_sec"]),
            }
        )
        for row in rows.iter_rows(named=True)
        for part, text in enumerate(split_to_size(row["text"], MAX_CHUNK_CHARS))
    ]
