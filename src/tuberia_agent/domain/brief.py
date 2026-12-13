"""The brief: drafted by the agent, checked by code and a judge, approved by a person."""

import hashlib
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, StringConstraints, model_validator

from tuberia_agent.domain.evidence import Evidence, Frozen

MAX_CLAIMS = 12

EvidenceId = Annotated[str, StringConstraints(pattern=r"^E[1-9]\d*$")]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class Claim(Frozen):
    text: ShortText
    evidence_ids: Annotated[tuple[EvidenceId, ...], Field(min_length=1, max_length=3)]


class Section(Frozen):
    heading: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    claims: Annotated[tuple[Claim, ...], Field(min_length=1)]


class BriefDraft(Frozen):
    """What the agent wrote. Every claim has evidence, and only claims are judged against it.

    The title, the headings and `not_covered` are short free text that no judge reads. `not_covered` is what
    the agent did not find, not a fact about the library.
    """

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    sections: tuple[Section, ...] = ()
    quotes: Annotated[tuple[EvidenceId, ...], Field(max_length=3)] = ()
    not_covered: Annotated[tuple[ShortText, ...], Field(max_length=6)] = ()

    @property
    def claims(self) -> tuple[Claim, ...]:
        return tuple(claim for section in self.sections for claim in section.claims)

    @property
    def prose(self) -> str:
        """Everything the agent wrote, without the quotes: those keep the speaker's language."""
        headings = [section.heading for section in self.sections]
        return "\n".join([self.title, *headings, *(claim.text for claim in self.claims), *self.not_covered])

    @property
    def draft_id(self) -> str:
        """Content hash: change one word and it is a different draft that needs its own check."""
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:16]

    @model_validator(mode="after")
    def _has_content_within_limits(self) -> Self:
        if len(self.claims) > MAX_CLAIMS:
            raise ValueError(f"A brief has at most {MAX_CLAIMS} claims, this one has {len(self.claims)}.")
        if not self.claims and not self.not_covered:
            raise ValueError("A brief needs claims, or must say what the library does not cover.")
        return self


class Support(StrEnum):
    SUPPORTED = "supported"
    PARTIAL = "partial"
    UNSUPPORTED = "unsupported"
    UNANSWERED = "unanswered"
    """The judge refused, failed or gave no usable answer. Never treated as support."""


class Verdict(Frozen):
    support: Support
    confidence: float | None = Field(default=None, ge=0, le=1)
    judge: str


class ClaimProblem(Frozen):
    """Why one claim did not pass, in words the agent can act on."""

    claim: str
    evidence_ids: tuple[str, ...]
    reason: str


class CheckReport(Frozen):
    draft_id: str
    passed: bool
    problems: tuple[ClaimProblem, ...] = ()
    verdicts: tuple[Verdict, ...] = ()
    """One per claim, in order. Empty when the draft failed before the judge was asked."""
    checks_left: int = Field(ge=0)


class BriefStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"


class Review(Frozen):
    """A person's decision. The agent has no way to create one."""

    approved: bool
    draft_id: str
    reviewed_at: datetime
    note: str = ""


class Brief(Frozen):
    brief_id: str
    run_id: str
    question: str
    draft: BriefDraft
    evidence: tuple[Evidence, ...]
    """Exactly the evidence the draft cites, so a saved brief can be read on its own."""
    report: CheckReport
    created_at: datetime
    review: Review | None = None

    @property
    def status(self) -> BriefStatus:
        if self.review is None:
            return BriefStatus.DRAFT
        return BriefStatus.APPROVED if self.review.approved else BriefStatus.REJECTED

    def reviewed(self, review: Review) -> Self:
        """Attach a decision. It must be about this exact text, and it can only be taken once."""
        if review.draft_id != self.draft.draft_id:
            raise ValueError("The review is about a different version of this brief.")
        if self.report.draft_id != self.draft.draft_id:
            raise ValueError("This text is not the one that passed the check.")
        if self.review is not None:
            raise ValueError("This brief was already reviewed.")
        return self.model_copy(update={"review": review})
