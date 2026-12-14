"""Changes to a TuberIA account: proposed by the agent, confirmed by a person, reported by code."""

import hashlib
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from tuberia_agent.domain.evidence import Channel, Frozen, Video, VideoSummary

MAX_TARGETS = 10


class ActionKind(StrEnum):
    FOLLOW = "follow"
    SUMMARIZE = "summarize"


class Proposal(Frozen):
    """What the agent suggests. Nothing happens until a person confirms this exact proposal."""

    kind: Literal["proposal"] = "proposal"
    run_id: str
    action: ActionKind
    targets: Annotated[tuple[str, ...], Field(min_length=1, max_length=MAX_TARGETS)]
    """Addresses that code found in the person's own message, in their standard form."""
    left_out: tuple[str, ...] = ()
    """What the person also named that is not included: it has no address, or it is over the limit."""

    @property
    def proposal_id(self) -> str:
        """Content hash, run included: asking again later makes a new proposal."""
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:16]

    @model_validator(mode="after")
    def _one_video_at_a_time(self) -> Self:
        if self.action is ActionKind.SUMMARIZE and len(self.targets) != 1:
            raise ValueError("Only one video can be summarized at a time.")
        return self


class ActionStatus(StrEnum):
    FOLLOWED = "followed"
    ALREADY_FOLLOWED = "already_followed"
    READY = "ready"
    PROCESSING = "processing"
    NOT_FOUND = "not_found"
    REFUSED = "refused"
    UNKNOWN = "unknown"
    """It was sent and no clear answer came back. Never sent again: the person looks in TuberIA."""
    NOT_TRIED = "not_tried"


class ActionResult(Frozen):
    target: str
    status: ActionStatus
    title: str | None = None
    code: str = ""
    """The TuberIA error code. The page turns it into words."""
    credits: int | None = None
    ready_at: str | None = None
    summary: VideoSummary | None = None


class FollowReceipt(Frozen):
    channel: Channel
    already_following: bool


class JobState(StrEnum):
    READY = "ready"
    PROCESSING = "processing"
    FAILED = "failed"
    NOT_STARTED = "not_started"


class VideoJob(Frozen):
    """Where the summary of one video stands."""

    state: JobState
    video: Video | None = None
    summary: VideoSummary | None = None
    credits: int | None = None
    ready_at: str | None = None
    code: str = ""
