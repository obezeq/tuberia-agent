"""What a run can give a person besides a brief. Code fills these from library data, never the model."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field

from tuberia_agent.domain.action import Proposal
from tuberia_agent.domain.evidence import Channel, Frozen, SearchHit, Video, VideoSummary


class ChannelList(Frozen):
    kind: Literal["channels"] = "channels"
    as_of: str
    channels: tuple[Channel, ...]


class LatestList(Frozen):
    kind: Literal["latest"] = "latest"
    as_of: str
    days: int
    channel: str | None
    items: tuple[VideoSummary, ...]


class SummaryView(Frozen):
    kind: Literal["summary"] = "summary"
    summary: VideoSummary


class MomentList(Frozen):
    kind: Literal["moments"] = "moments"
    query: str
    hits: tuple[SearchHit, ...]
    warning: str | None = None


class CitedMoment(Frozen):
    number: int
    video: Video
    start_sec: int


class AnswerPart(Frozen):
    text: str
    bullet: bool = False
    new_paragraph: bool = False
    cites: tuple[int, ...] = ()


class QuickAnswer(Frozen):
    """TuberIA's own answer. This agent did not check it, and a brief can not cite it."""

    kind: Literal["quick"] = "quick"
    question: str
    parts: tuple[AnswerPart, ...]
    moments: tuple[CitedMoment, ...]
    covered: bool
    left_today: int | None = None


class LimitTopic(StrEnum):
    NEEDS_ACCOUNT = "needs_account"
    CHANGES_OFF = "changes_off"
    """There is an account, but this app may only read it."""
    NEEDS_CHANNEL_ADDRESS = "needs_channel_address"
    NEEDS_VIDEO_LINK = "needs_video_link"
    CHANGE_IN_TUBERIA = "change_in_tuberia"


class NotAvailable(Frozen):
    """Why a request can not be served here. The page owns the sentence."""

    kind: Literal["not_available"] = "not_available"
    topic: LimitTopic
    names: tuple[str, ...] = ()
    """What the person named, word for word from their message."""


Answer = Annotated[
    ChannelList | LatestList | SummaryView | MomentList | QuickAnswer | Proposal | NotAvailable,
    Field(discriminator="kind"),
]
