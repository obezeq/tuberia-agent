"""The bundled snapshot, read from its files. Only to draw: the agent goes through MCP."""

from pathlib import Path

import polars as pl

from tuberia_agent.data.manifest import load_manifest
from tuberia_agent.domain.evidence import Channel, LibraryInfo, Passage, PassageKind, Video
from tuberia_agent.ui.overview import LibraryOverview

_KINDS = {"section": PassageKind.SUMMARY, "takeaway": PassageKind.KEY_POINT}


def chapter_starts(data_dir: Path) -> dict[str, tuple[int, ...]]:
    """Where the chapters of each video start, by YouTube id."""
    chapters = pl.read_parquet(data_dir / "silver" / "passages.parquet").filter(
        (pl.col("kind") == "chapter") & pl.col("start_sec").is_not_null()
    )
    starts: dict[str, list[int]] = {}
    for row in chapters.sort("start_sec").iter_rows(named=True):
        starts.setdefault(row["video_id"], []).append(row["start_sec"])
    return {video: tuple(seconds) for video, seconds in starts.items()}


def snapshot_overview(data_dir: Path) -> LibraryOverview:
    """What the real app says about the snapshot, without starting the library."""
    rows = pl.read_parquet(data_dir / "silver" / "videos.parquet").sort(
        "summary_date", descending=True, maintain_order=True
    )
    videos = tuple(
        Video(
            video_id=row["video_id"],
            youtube_id=row["video_id"],
            title=row["title"],
            channel=row["channel"],
            duration_sec=row["duration_sec"],
        )
        for row in rows.iter_rows(named=True)
    )
    channels = tuple(
        Channel(channel_id=title, title=title) for title in dict.fromkeys(v.channel for v in videos)
    )
    as_of = load_manifest(data_dir).snapshot_date.isoformat()
    info = LibraryInfo(mode="snapshot", as_of=as_of, channels=channels)
    return LibraryOverview(info, videos, chapter_starts(data_dir))


def passages_of(data_dir: Path, overview: LibraryOverview) -> dict[str, list[Passage]]:
    """The sentences of each summary in order, by YouTube id."""
    videos = {video.youtube_id: video for video in overview.videos}
    rows = pl.read_parquet(data_dir / "silver" / "passages.parquet").filter(
        pl.col("kind").is_in(list(_KINDS))
    )
    passages: dict[str, list[Passage]] = {}
    for row in rows.sort("video_id", "position").iter_rows(named=True):
        passages.setdefault(row["video_id"], []).append(
            Passage(
                video=videos[row["video_id"]],
                text=row["text"],
                kind=_KINDS[row["kind"]],
                start_sec=row["start_sec"],
                heading=row["heading"],
            )
        )
    return passages
