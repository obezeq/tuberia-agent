"""The result shapes of the five read tools of the TuberIA MCP contract.

The snapshot server writes them and the client reads them, from the snapshot or from a live server, so
the two cannot drift apart. What a reader can do without has a default, unknown fields are ignored and
enums are plain strings: the contract only grows, and a new value must not break a run.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class _Shape(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="ignore",
        alias_generator=to_camel,
        validate_by_name=True,
        validate_by_alias=True,
        # A field with a default is still always present in what the server sends.
        json_schema_serialization_defaults_required=True,
    )


class FollowedChannel(_Shape):
    id: str
    title: str
    youtube_channel_id: str | None = None
    """Never null on a live server. The snapshot does not know it, and does not invent one."""
    handle: str | None = None
    url: str | None = None
    muted: bool = False
    unread_count: int = 0
    last_video_published_at: str | None = None


class ChannelList(_Shape):
    channels: tuple[FollowedChannel, ...]
    next_cursor: str | None = None


class ChannelRef(_Shape):
    id: str
    title: str
    youtube_channel_id: str | None = None
    handle: str | None = None
    thumbnail_url: str | None = None


class VideoCard(_Shape):
    id: str
    youtube_video_id: str
    title: str
    url: str
    channel: ChannelRef
    thumbnail_url: str | None = None
    published_at: str | None = None
    duration_sec: int | None = None
    kind: str = "video"


class LinkedPoint(_Shape):
    text: str
    url: str
    """Opens the video at the second of the point."""


class CompactSummary(_Shape):
    video_id: str
    youtube_video_id: str
    title: str
    url: str
    channel_title: str
    tldr: str
    published_at: str | None = None
    duration_sec: int | None = None
    headline: str | None = None
    key_points: tuple[LinkedPoint, ...] = ()
    topics: tuple[str, ...] = ()
    category: str = "other"
    relevance: float | None = None
    read: bool = False
    ai_generated: bool = True


class LatestSummaries(_Shape):
    items: tuple[CompactSummary, ...]
    next_cursor: str | None = None


class FoundSummary(CompactSummary):
    snippet: str


class SummarySearchResult(_Shape):
    items: tuple[FoundSummary, ...]


class Moment(_Shape):
    video_id: str
    youtube_video_id: str
    start_sec: int
    label: str
    url: str


class MomentHit(_Shape):
    moment: Moment
    video: VideoCard
    snippet: str
    heading: str | None = None
    score: float = 0
    """Relative to the best hit of the same search. Not a confidence."""


class MomentSearchResult(_Shape):
    query: str
    hits: tuple[MomentHit, ...]
    channel: ChannelRef | None = None


class KeyPoint(_Shape):
    text: str
    start_sec: float | None = None


class Quote(_Shape):
    text: str
    start_sec: float | None = None
    speaker: str | None = None
    verified: bool | None = None
    """Matched against what was said. Null means nobody checked."""


class TranslatedQuote(Quote):
    """`text` is a translation, and `verified` is about the original words."""

    original_text: str


class Sentence(_Shape):
    text: str
    refs: tuple[int, ...] = ()


class ListItem(Sentence):
    lead: str | None = None


class Block(_Shape):
    kind: str = "paragraph"
    lead: str | None = None
    sentences: tuple[Sentence, ...] = ()
    items: tuple[ListItem, ...] = ()


class Section(_Shape):
    start_sec: int
    heading: str | None = None
    also_at_sec: tuple[int, ...] = ()
    blocks: tuple[Block, ...] = ()


class Remark(_Shape):
    """A piece of advice, a prediction or an open question."""

    text: str
    speaker: str | None = None
    start_sec: int | None = None


class Story(Remark):
    title: str


class Position(_Shape):
    speaker: str
    position: str


class Disagreement(_Shape):
    topic: str
    positions: tuple[Position, ...]
    resolved: str = "unclear"
    start_sec: int | None = None


class OtherTopic(_Shape):
    text: str
    start_sec: int | None = None


class TimelineEntry(_Shape):
    start_sec: int
    title: str


class Mention(_Shape):
    name: str
    kind: str = "other"


class SummaryBody(_Shape):
    organization: str = "video_order"
    intro: str | None = None
    sections: tuple[Section, ...] = ()
    advice: tuple[Remark, ...] = ()
    stories: tuple[Story, ...] = ()
    disagreements: tuple[Disagreement, ...] = ()
    predictions: tuple[Remark, ...] = ()
    open_questions: tuple[Remark, ...] = ()
    other_topics: tuple[OtherTopic, ...] = ()
    timeline: tuple[TimelineEntry, ...] = ()
    mentions: tuple[Mention, ...] = ()
    word_count: int = 0


class Summary(_Shape):
    id: str
    video_id: str
    tldr: str
    language: str = "en"
    headline: str | None = None
    key_points: tuple[KeyPoint, ...] = ()
    quotes: tuple[TranslatedQuote | Quote, ...] = ()
    worth_watching_if: str | None = None
    details: str | None = None
    topics: tuple[str, ...] = ()
    category: str = "other"
    reading_time_sec: int = 0
    compact_reading_time_sec: int = 0
    created_at: str = ""
    format: str = "replacement"
    body: SummaryBody | None = None
    only_in_video: str | None = None
    ai_generated: bool = True


class Wait(_Shape):
    reason: str
    note: str
    estimated_ready_at: str | None = None


class SummaryAnswer(_Shape):
    video: VideoCard
    summary_state: str
    summary: Summary | None = None
    wait: Wait | None = None


Category = Literal[
    "ai_ml", "tech_software", "science", "business_finance", "news_politics", "education_howto",
    "health_fitness", "gaming", "entertainment_commentary", "music", "lifestyle_vlog", "sports", "other",
]  # fmt: skip
"""Only for arguments. In results it is a plain string."""
