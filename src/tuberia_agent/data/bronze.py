"""Bronze layer: one reviewed JSON file per video, holding only allowed fields."""

import datetime as dt
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from tuberia_agent.data.source import SourceBlock, SourceQuote, SourceSummary

MAX_QUOTES = 3
MAX_QUOTE_CHARS = 200
# Left out for editorial reasons.
EXCLUDED_VIDEO_IDS = frozenset({"excluded-1", "excluded-2"})

Text = Annotated[str, Field(min_length=1)]
Second = Annotated[int, Field(ge=0)]


class _Bronze(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class BronzeChapter(_Bronze):
    title: Text
    gist: Text | None
    start_sec: Second


class BronzeBlock(_Bronze):
    heading: Text | None
    text: Text
    moments: list[Second]
    """Moments listed for the whole block. Empty when the text carries its own `[seconds]` marks."""


class BronzeSection(_Bronze):
    heading: Text
    start_sec: Second
    blocks: list[BronzeBlock]


class BronzeTakeaway(_Bronze):
    text: Text
    start_sec: Second


class BronzeQuestion(_Bronze):
    text: Text
    speaker: Text | None
    start_sec: Second


class BronzePosition(_Bronze):
    speaker: Text
    position: Text


class BronzeDisagreement(_Bronze):
    topic: Text
    positions: list[BronzePosition]
    resolved: Literal["yes", "no", "unclear"]
    start_sec: Second


class BronzeQuote(_Bronze):
    text: Annotated[str, Field(min_length=1, max_length=MAX_QUOTE_CHARS)]
    speaker: Text
    start_sec: Second
    verbatim: bool
    """False when the quote was translated into the summary language or lightly cleaned."""
    verified: bool
    """The original words were matched against the video when the summary was written."""


class BronzeVideo(_Bronze):
    video_id: Annotated[str, Field(pattern=r"^[\w-]{11}$")]
    title: Text
    channel: Text
    url: Text
    duration_sec: Annotated[int, Field(gt=0)]
    language: Text
    """Language of the summary, not of the video."""
    summary_date: dt.date
    headline: Text
    tldr: Text
    topics: list[Text]
    chapters: list[BronzeChapter]
    sections: list[BronzeSection]
    takeaways: list[BronzeTakeaway]
    open_questions: list[BronzeQuestion]
    disagreements: list[BronzeDisagreement]
    quotes: Annotated[list[BronzeQuote], Field(max_length=MAX_QUOTES)]


def export_bronze(source_dir: Path, out_dir: Path) -> list[BronzeVideo]:
    """Export every summary in `source_dir` (one JSON file per video), sorted by video id."""
    summaries = [
        SourceSummary.model_validate_json(path.read_text(encoding="utf-8"))
        for path in source_dir.glob("*.json")
    ]
    videos = sorted(
        (_to_bronze(s) for s in summaries if s.meta.video_id not in EXCLUDED_VIDEO_IDS),
        key=lambda video: video.video_id,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    expected = {f"{video.video_id}.json" for video in videos}
    if leftovers := sorted({path.name for path in out_dir.glob("*.json")} - expected):
        raise ValueError(f"{out_dir} has files that are not in the source, delete them first: {leftovers}")
    for video in videos:
        (out_dir / f"{video.video_id}.json").write_text(
            video.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
    return videos


def load_bronze(bronze_dir: Path) -> list[BronzeVideo]:
    """Load and validate every bronze file, sorted by video id."""
    return [
        BronzeVideo.model_validate_json(path.read_text(encoding="utf-8"))
        for path in sorted(bronze_dir.glob("*.json"))
    ]


def _to_bronze(summary: SourceSummary) -> BronzeVideo:
    meta, output = summary.meta, summary.output
    return BronzeVideo(
        video_id=meta.video_id,
        title=meta.title,
        channel=meta.channel,
        url=f"https://www.youtube.com/watch?v={meta.video_id}",
        duration_sec=meta.duration_sec,
        language=output.output_language,
        summary_date=meta.at.astimezone(dt.UTC).date(),
        headline=output.headline,
        tldr=output.tldr,
        topics=output.topics,
        chapters=[BronzeChapter(**chapter.model_dump()) for chapter in output.chapters],
        sections=[
            BronzeSection(
                heading=section.heading,
                start_sec=section.start_sec,
                blocks=[piece for block in section.blocks for piece in _blocks(block)],
            )
            for section in output.sections
        ],
        takeaways=[BronzeTakeaway(**takeaway.model_dump()) for takeaway in output.takeaways],
        open_questions=[BronzeQuestion(**question.model_dump()) for question in output.open_questions],
        disagreements=[BronzeDisagreement(**d.model_dump()) for d in output.disagreements],
        quotes=_quotes(output.quotes),
    )


def _blocks(block: SourceBlock) -> list[BronzeBlock]:
    """A list block becomes one block per item."""
    pieces = [(block.lead, block.text)] + [(item.lead or block.lead, item.text) for item in block.items]
    return [BronzeBlock(heading=lead, text=text, moments=block.secs) for lead, text in pieces if text]


def _quotes(quotes: list[SourceQuote]) -> list[BronzeQuote]:
    short = [quote for quote in quotes if len(quote.text) <= MAX_QUOTE_CHARS]
    return [
        BronzeQuote(
            text=quote.text,
            speaker=quote.speaker,
            start_sec=quote.start_sec,
            verbatim=_words(quote.text) == _words(quote.original_text),
            verified=quote.verified,
        )
        for quote in short[:MAX_QUOTES]
    ]


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())
