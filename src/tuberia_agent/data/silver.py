"""Silver layer: typed `videos` and `passages` tables. Every passage cites at least one moment."""

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from tuberia_agent.data.bronze import BronzeVideo, Second, Text, load_bronze
from tuberia_agent.data.text import cited_spans, strip_moments

PassageKind = Literal["section", "chapter", "takeaway", "open_question", "disagreement", "quote"]

VIDEO_SCHEMA = {
    "video_id": pl.String(),
    "title": pl.String(),
    "channel": pl.String(),
    "url": pl.String(),
    "duration_sec": pl.Int32(),
    "language": pl.String(),
    "summary_date": pl.Date(),
    "headline": pl.String(),
    "tldr": pl.String(),
    "topics": pl.List(pl.String()),
}
PASSAGE_SCHEMA = {
    "passage_id": pl.String(),
    "video_id": pl.String(),
    "position": pl.Int32(),
    "kind": pl.String(),
    "heading": pl.String(),
    "speaker": pl.String(),
    "text": pl.String(),
    "start_sec": pl.Int32(),
    "moments": pl.List(pl.Int32()),
}


@dataclass(frozen=True)
class SilverTables:
    videos: pl.DataFrame
    passages: pl.DataFrame


class _Passage(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: PassageKind
    heading: Text | None = None
    speaker: Text | None = None
    text: Text
    moments: Annotated[list[Second], Field(min_length=1)]


def build_silver(bronze_dir: Path, silver_dir: Path) -> SilverTables:
    """Build `videos.parquet` and `passages.parquet` from the bronze files."""
    videos = load_bronze(bronze_dir)
    tables = SilverTables(
        videos=pl.DataFrame([video.model_dump(include=set(VIDEO_SCHEMA)) for video in videos], VIDEO_SCHEMA),
        passages=pl.DataFrame([row for video in videos for row in _rows(video)], PASSAGE_SCHEMA),
    )
    silver_dir.mkdir(parents=True, exist_ok=True)
    tables.videos.write_parquet(silver_dir / "videos.parquet")
    tables.passages.write_parquet(silver_dir / "passages.parquet")
    return tables


def load_silver(silver_dir: Path) -> SilverTables:
    return SilverTables(
        videos=pl.read_parquet(silver_dir / "videos.parquet"),
        passages=pl.read_parquet(silver_dir / "passages.parquet"),
    )


def _rows(video: BronzeVideo) -> Iterator[dict[str, object]]:
    unique: dict[str, _Passage] = {}
    for passage in _passages(video):
        if late := [second for second in passage.moments if second >= video.duration_sec]:
            raise ValueError(f"{video.video_id} cites {late} but lasts {video.duration_sec} seconds")
        unique.setdefault(passage.text.casefold(), passage)
    for position, passage in enumerate(unique.values()):
        start_sec = passage.moments[0]
        # The id comes from the content, so adding or moving other passages does not change it.
        content = f"{passage.kind}|{start_sec}|{passage.text}"
        digest = hashlib.sha256(content.encode()).hexdigest()[:12]
        yield {
            "passage_id": f"{video.video_id}:{digest}",
            "video_id": video.video_id,
            "position": position,
            "start_sec": start_sec,
            **passage.model_dump(),
        }


def _passages(video: BronzeVideo) -> Iterator[_Passage]:
    for section in video.sections:
        for block in section.blocks:
            heading = f"{section.heading}: {block.heading.rstrip('.:')}" if block.heading else section.heading
            for text, moments in cited_spans(block.text, fallback=block.moments or [section.start_sec]):
                yield _Passage(kind="section", heading=heading, text=text, moments=moments)
    for takeaway in video.takeaways:
        yield _Passage(kind="takeaway", text=strip_moments(takeaway.text), moments=[takeaway.start_sec])
    for question in video.open_questions:
        yield _Passage(
            kind="open_question",
            speaker=question.speaker,
            text=strip_moments(question.text),
            moments=[question.start_sec],
        )
    for disagreement in video.disagreements:
        cited = [s for p in disagreement.positions for _, spans in cited_spans(p.position, []) for s in spans]
        yield _Passage(
            kind="disagreement",
            heading=disagreement.topic,
            text=" ".join(f"{p.speaker}: {strip_moments(p.position)}" for p in disagreement.positions),
            moments=list(dict.fromkeys([disagreement.start_sec, *cited])),
        )
    for quote in video.quotes:
        yield _Passage(kind="quote", speaker=quote.speaker, text=quote.text, moments=[quote.start_sec])
    for chapter in video.chapters:
        yield _Passage(
            kind="chapter",
            heading=chapter.title if chapter.gist else None,
            text=chapter.gist or chapter.title,
            moments=[chapter.start_sec],
        )
