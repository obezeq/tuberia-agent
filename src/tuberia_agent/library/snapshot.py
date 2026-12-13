"""Answers questions about the bundled library, in the shapes of the TuberIA contract."""

import base64
import binascii
import datetime as dt
import hashlib
import json
import logging
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from tuberia_agent.data.bronze import BronzeVideo, load_bronze
from tuberia_agent.data.gold import GoldLibrary, load_gold
from tuberia_agent.data.manifest import load_manifest
from tuberia_agent.library import contract
from tuberia_agent.library.meaning import MeaningIndex, QueryEmbedder
from tuberia_agent.library.summaries import (
    added_at,
    channel_ref,
    clock,
    compact_summary,
    search_fields,
    snippet,
    stable_id,
    summary,
    video_card,
)
from tuberia_agent.library.words import WordIndex, parse_query
from tuberia_agent.ports import LibraryError

# Closer hits in one video are the same moment.
_SAME_MOMENT_SEC = 30
# Rank fusion constant of the contract's `score`: the best hit is 1.0, the second 61/62.
_RANK_K = 60
_VIDEO_ID = re.compile(r"(?:^|[?&]v=|youtu\.be/|/shorts/|/live/|/embed/)([\w-]{11})(?:$|[?&#/])")
# The units a live server answers moment searches from.
_MOMENT_KINDS = {"section", "takeaway", "chapter"}

logger = logging.getLogger(__name__)


class SnapshotLibrary:
    def __init__(
        self,
        videos: Sequence[BronzeVideo],
        gold: GoldLibrary,
        snapshot_date: dt.date,
        embedder: QueryEmbedder | None,
    ) -> None:
        self._videos = sorted(videos, key=lambda v: (-v.summary_date.toordinal(), v.title))
        self._by_id = {key: v for v in videos for key in (v.video_id, stable_id("video", v.video_id))}
        self._channels = {v.channel: channel_ref(v.channel) for v in self._videos}
        self._now = dt.datetime.combine(snapshot_date, dt.time(23, 59, 59, 999000), dt.UTC)
        self._words = WordIndex([search_fields(video) for video in self._videos])
        rows = [i for i, chunk in enumerate(gold.chunks) if chunk.kind in _MOMENT_KINDS]
        self._chunks = [gold.chunks[i] for i in rows]
        self._meaning = MeaningIndex(gold.vectors[rows], gold.embedding_model, embedder) if embedder else None

    @classmethod
    def load(cls, data_dir: Path, embedder: QueryEmbedder | None) -> "SnapshotLibrary":
        return cls(
            load_bronze(data_dir / "bronze"),
            load_gold(data_dir / "gold"),
            load_manifest(data_dir).snapshot_date,
            embedder,
        )

    def channels(self, limit: int, cursor: str | None) -> contract.ChannelList:
        channels = [
            contract.FollowedChannel(
                id=ref.id, title=title, unread_count=sum(v.channel == title for v in self._videos)
            )
            for title, ref in self._channels.items()
        ]
        page, next_cursor = _page(channels, limit, cursor, scope="channels")
        return contract.ChannelList(channels=page, next_cursor=next_cursor)

    def latest(
        self,
        *,
        channel: str | None = None,
        topic: str | None = None,
        category: str | None = None,
        since: dt.datetime | None = None,
        min_relevance: float | None = None,
        language: str | None = None,
        limit: int = 10,
        cursor: str | None = None,
    ) -> contract.LatestSummaries:
        title = self._channel_title(channel)
        since = since or self._now - dt.timedelta(days=7)
        found = [
            video
            for video in self._videos
            if added_at(video) >= since
            and title in (None, video.channel)
            and (topic is None or topic.casefold() in video.topics)
            and category in (None, "other")
            and language in (None, video.language)
            and min_relevance is None  # nothing here has a score, and a live server drops those too
        ]
        scope = f"{title}|{topic}|{category}|{since}|{min_relevance}|{language}"
        page, next_cursor = _page(found, limit, cursor, scope=scope)
        return contract.LatestSummaries(items=tuple(map(compact_summary, page)), next_cursor=next_cursor)

    def search_summaries(
        self, query: str, *, channel: str | None = None, since: dt.datetime | None = None, limit: int = 10
    ) -> contract.SummarySearchResult:
        title = self._channel_title(channel)
        # `since` is about the publish date here. The snapshot has none, so nothing can satisfy it.
        matches = [] if since else [self._videos[i] for i in self._words.search(query)]
        found = [video for video in matches if title in (None, video.channel)][:limit]
        terms = parse_query(query).terms
        return contract.SummarySearchResult(
            items=tuple(
                contract.FoundSummary(
                    **(compact := compact_summary(video)).model_dump(exclude={"key_points"}),
                    key_points=compact.key_points[:3],
                    snippet=snippet(video, terms),
                )
                for video in found
            )
        )

    def search_moments(
        self, query: str, *, channel: str | None = None, limit: int = 10
    ) -> contract.MomentSearchResult:
        title = self._channel_title(channel)
        hits: list[contract.MomentHit] = []
        for row in self._rank(query):
            chunk = self._chunks[row]
            video = self._by_id[chunk.video_id]
            video_id = stable_id("video", chunk.video_id)
            if title not in (None, video.channel) or any(
                hit.video.id == video_id and abs(hit.moment.start_sec - chunk.start_sec) < _SAME_MOMENT_SEC
                for hit in hits
            ):
                continue
            hits.append(
                contract.MomentHit(
                    moment=contract.Moment(
                        video_id=video_id,
                        youtube_video_id=chunk.video_id,
                        start_sec=chunk.start_sec,
                        label=clock(chunk.start_sec),
                        url=chunk.deep_link,
                    ),
                    video=video_card(video),
                    heading=chunk.heading,
                    snippet=chunk.text,
                    score=round((_RANK_K + 1) / (_RANK_K + 1 + len(hits)), 4),
                )
            )
            if len(hits) == limit:
                break
        return contract.MomentSearchResult(
            query=query, channel=self._channels[title] if title else None, hits=tuple(hits)
        )

    def summary(
        self, video: str, *, language: str | None = None, detail: Literal["full", "compact"] = "full"
    ) -> contract.SummaryAnswer:
        match = _VIDEO_ID.search(video)
        found = self._by_id.get(video) or (self._by_id.get(match[1]) if match else None)
        if found is None:
            raise LibraryError("VIDEO_NOT_FOUND", f'The library has no video "{video[:100]}".')
        readable = language in (None, found.language)
        return contract.SummaryAnswer(
            video=video_card(found),
            summary_state="ready" if readable else "unavailable",
            summary=summary(found, full=detail == "full") if readable else None,
        )

    def _rank(self, query: str) -> list[int]:
        if self._meaning is None:
            raise LibraryError("SERVICE_UNAVAILABLE", "Search by meaning is off. Use search_summaries.")
        try:
            return self._meaning.rank(query)
        except Exception as error:  # the model runs native code and may need a download
            logger.warning("The embedding model failed: %s", error)
            raise LibraryError(
                "SERVICE_UNAVAILABLE", "Search by meaning does not work right now. Use search_summaries."
            ) from error

    def _channel_title(self, channel: str | None) -> str | None:
        if channel is None:
            return None
        for title, ref in self._channels.items():
            if channel == ref.id or channel.casefold() == title.casefold():
                return title
        raise LibraryError(
            "CHANNEL_NOT_FOUND",
            f'No followed channel matches "{channel[:100]}". Use list_followed_channels to see the ids.',
        )


def _page[T](
    items: Sequence[T], limit: int, cursor: str | None, *, scope: str
) -> tuple[tuple[T, ...], str | None]:
    """One page, and the cursor of the next. A cursor only works with the filters it was made for."""
    digest = hashlib.sha256(scope.encode()).hexdigest()[:12]
    start = 0
    if cursor is not None:
        try:
            start, made_for = json.loads(base64.urlsafe_b64decode(cursor))
        except (ValueError, TypeError, binascii.Error):
            made_for = None
        if made_for != digest or not isinstance(start, int) or start < 0:
            raise LibraryError("INVALID_CURSOR", "The cursor belongs to another list. Start without one.")
    end = start + limit
    following = base64.urlsafe_b64encode(json.dumps([end, digest]).encode()).decode()
    return tuple(items[start:end]), following if end < len(items) else None
