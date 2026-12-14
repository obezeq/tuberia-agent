"""What the library says, and where. Nothing here knows about MCP, models or the interface."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Video(Frozen):
    video_id: str
    youtube_id: str
    title: str
    channel: str
    duration_sec: int | None = None
    added_on: str | None = Field(default=None, description="ISO date the library received the video")

    def link(self, second: int | None = None) -> str:
        base = f"https://www.youtube.com/watch?v={self.youtube_id}"
        return base if second is None else f"{base}&t={second}s"


class PassageKind(StrEnum):
    OVERVIEW = "overview"
    SUMMARY = "summary"
    KEY_POINT = "key_point"
    CHAPTER = "chapter"
    QUOTE = "quote"
    DISAGREEMENT = "disagreement"
    OPEN_QUESTION = "open_question"


class Passage(Frozen):
    """One citable piece of a summary."""

    video: Video
    text: str
    kind: PassageKind
    start_sec: int | None = None
    heading: str | None = None
    speaker: str | None = None
    verified: bool = False
    """Only meaningful for quotes: the words were matched against what was said."""
    translated: bool = False

    @property
    def link(self) -> str:
        return self.video.link(self.start_sec)


class Evidence(Frozen):
    """A passage the agent was shown during a run. Only evidence can be cited."""

    evidence_id: str = Field(pattern=r"^E[1-9]\d*$")
    passage: Passage


class SearchHit(Frozen):
    """One video found by a search, best first, with the passages that matched."""

    video: Video
    passages: tuple[Passage, ...]


class VideoSummary(Frozen):
    video: Video
    headline: str | None
    passages: tuple[Passage, ...]


class Channel(Frozen):
    channel_id: str
    title: str
    youtube_id: str | None = None
    handle: str | None = None
    url: str | None = None


class LibraryInfo(Frozen):
    """What the agent may claim about the library it searched."""

    mode: str
    """`snapshot` or `live`."""
    as_of: str
    """ISO date. Fixed for a snapshot, today for a live account."""
    channels: tuple[Channel, ...]
