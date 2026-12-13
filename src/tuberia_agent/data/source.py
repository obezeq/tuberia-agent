"""Read one TuberIA summary file in either of its two shapes.

These models are the allowlist: a source field that is not declared here is never read, so it cannot
reach the library. Shorter videos keep sections under `body` and cite moments inside the text. Longer
videos keep sections at the top level, list moments per block and call their chapters `timeline`.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel


class _Source(BaseModel):
    model_config = ConfigDict(extra="ignore", alias_generator=to_camel)


class SourceMeta(_Source):
    video_id: str
    title: str
    channel: str
    duration_sec: int
    at: datetime


class SourceChapter(_Source):
    title: str
    start_sec: int
    gist: str | None = None


class SourceItem(_Source):
    lead: str | None = None
    text: str


class SourceBlock(_Source):
    lead: str | None = None
    text: str | None = None
    items: list[SourceItem] = Field(default_factory=list)
    secs: list[int] = Field(default_factory=list)


class SourceSection(_Source):
    heading: str
    start_sec: int
    blocks: list[SourceBlock]


class SourceTakeaway(_Source):
    text: str
    start_sec: int


class SourceQuestion(_Source):
    text: str
    speaker: str | None = None
    start_sec: int


class SourcePosition(_Source):
    speaker: str
    position: str


class SourceDisagreement(_Source):
    topic: str
    positions: list[SourcePosition]
    resolved: str
    start_sec: int


class SourceQuote(_Source):
    text: str
    original_text: str
    speaker: str
    start_sec: int
    verified: bool = False


class SourceOutput(_Source):
    output_language: str
    headline: str
    tldr: str
    topics: list[str]
    chapters: list[SourceChapter]
    sections: list[SourceSection]
    takeaways: list[SourceTakeaway]
    open_questions: list[SourceQuestion]
    disagreements: list[SourceDisagreement]
    quotes: list[SourceQuote]

    @model_validator(mode="before")
    @classmethod
    def _use_one_shape(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        one_shape = dict(data)
        if "body" in data:
            one_shape["sections"] = data["body"]["sections"]
        if "timeline" in data:
            one_shape["chapters"] = data["timeline"]
        return one_shape


class SourceSummary(_Source):
    meta: SourceMeta
    output: SourceOutput
