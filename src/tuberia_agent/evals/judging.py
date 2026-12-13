"""How often the judge is right on pairs a person labelled, and which threshold to accept."""

from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import Field, TypeAdapter

from tuberia_agent.domain.brief import Claim, Support, Verdict
from tuberia_agent.domain.evidence import Evidence, Frozen, Passage, PassageKind, Video
from tuberia_agent.ports import ClaimJudge

THRESHOLDS = tuple(step / 100 for step in range(50, 100, 5))
TARGET_PRECISION = 0.95


class EvidenceText(Frozen):
    """A piece of a summary, copied from data/gold."""

    youtube_id: str
    title: str
    channel: str
    start_sec: int
    text: str


class LabelledPair(Frozen):
    id: str
    label: Literal[Support.SUPPORTED, Support.PARTIAL, Support.UNSUPPORTED]
    lang: Literal["en", "es"]
    why: str
    claim: str
    evidence: tuple[EvidenceText, ...] = Field(min_length=1, max_length=3)


class JudgedPair(Frozen):
    """Kept on disk, so another threshold can be tried without paying for the judge again."""

    id: str
    label: Support
    verdict: Verdict


class Point(Frozen):
    """What would happen with one threshold. A claim is accepted as `BriefChecker` does it."""

    threshold: float
    accepted: int
    wrongly_accepted: int
    precision: float | None
    """Of the claims accepted, how many are supported. None when nothing is accepted."""
    recall: float
    """Of the supported claims, how many are accepted."""


def load_pairs(path: Path) -> tuple[LabelledPair, ...]:
    return TypeAdapter(tuple[LabelledPair, ...]).validate_json(path.read_bytes())


def ask_judge(judge: ClaimJudge, pairs: Sequence[LabelledPair]) -> list[JudgedPair]:
    return [JudgedPair(id=pair.id, label=pair.label, verdict=judge.judge(*_question(pair))) for pair in pairs]


def sweep(judged: Sequence[JudgedPair], thresholds: Sequence[float] = THRESHOLDS) -> list[Point]:
    supported = sum(pair.label is Support.SUPPORTED for pair in judged)
    points = []
    for threshold in thresholds:
        labels = [pair.label for pair in judged if _accepts(pair.verdict, threshold)]
        right = labels.count(Support.SUPPORTED)
        points.append(
            Point(
                threshold=threshold,
                accepted=len(labels),
                wrongly_accepted=len(labels) - right,
                precision=right / len(labels) if labels else None,
                recall=right / supported,
            )
        )
    return points


def choose(points: Sequence[Point], target_precision: float = TARGET_PRECISION) -> Point | None:
    """The best recall that reaches the target precision. On a tie, the stricter threshold."""
    good = [p for p in points if p.precision is not None and p.precision >= target_precision]
    return max(good, key=lambda p: (p.recall, p.threshold), default=None)


def render_judging(judged: Sequence[JudgedPair], target_precision: float = TARGET_PRECISION) -> str:
    answers = Counter((pair.label, pair.verdict.support) for pair in judged)
    lines = ["| Label \\ judge | " + " | ".join(Support) + " |", "|---" * (len(Support) + 1) + "|"]
    for label in (Support.SUPPORTED, Support.PARTIAL, Support.UNSUPPORTED):
        lines.append(f"| {label} | " + " | ".join(str(answers[label, s]) for s in Support) + " |")

    points = sweep(judged)
    lines += ["", "| Threshold | Accepted | Wrongly accepted | Precision | Recall |", "|---|---|---|---|---|"]
    for p in points:
        precision = "none accepted" if p.precision is None else f"{p.precision:.2f}"
        lines.append(
            f"| {p.threshold:.2f} | {p.accepted} | {p.wrongly_accepted} | {precision} | {p.recall:.2f} |"
        )
    chosen = choose(points, target_precision)
    result = f"use {chosen.threshold:.2f}" if chosen else "no threshold reaches it"
    return "\n".join([*lines, "", f"Target precision {target_precision:.2f}: {result}."])


def _question(pair: LabelledPair) -> tuple[Claim, tuple[Evidence, ...]]:
    evidence = tuple(
        Evidence(
            evidence_id=f"E{number}",
            passage=Passage(
                video=Video(
                    video_id=item.youtube_id,
                    youtube_id=item.youtube_id,
                    title=item.title,
                    channel=item.channel,
                ),
                text=item.text,
                kind=PassageKind.SUMMARY,
                start_sec=item.start_sec,
            ),
        )
        for number, item in enumerate(pair.evidence, start=1)
    )
    return Claim(text=pair.claim, evidence_ids=tuple(e.evidence_id for e in evidence)), evidence


def _accepts(verdict: Verdict, threshold: float) -> bool:
    return (
        verdict.support is Support.SUPPORTED
        and verdict.confidence is not None
        and verdict.confidence >= threshold
    )
