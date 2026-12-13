"""Search evaluation: is the right video found, and the right moment in it? Needs no key and no model call."""

from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from tuberia_agent.domain.evidence import Frozen, SearchHit
from tuberia_agent.evals.stats import bootstrap_interval

TOLERANCE_SEC = 60
"""A passage is the right moment when it starts at most this far from the second in the question file."""

Retriever = Callable[[str], Sequence[SearchHit]]
Split = Literal["tuning", "held_out"]


class Question(Frozen):
    id: str
    split: Split
    lang: Literal["en", "es"]
    source: Literal["reused", "new"]
    question: str
    youtube_id: str
    seconds: Annotated[tuple[int, ...], Field(min_length=1)]
    """Where the video answers it. Any of them counts."""


class Ranks(Frozen):
    """Position of the first correct video and of the first correct passage, from 1. None means not found."""

    video: int | None
    moment: int | None


class Estimate(Frozen):
    mean: float
    low: float
    high: float


class Row(Frozen):
    """One search method on one group of questions."""

    search: str
    group: str
    questions: int
    metrics: dict[str, Estimate]


def load_questions(path: Path) -> tuple[Question, ...]:
    return TypeAdapter(tuple[Question, ...]).validate_json(path.read_bytes())


def rank(question: Question, hits: Iterable[SearchHit], tolerance_sec: int = TOLERANCE_SEC) -> Ranks:
    """Passages are counted in the order the agent reads them: video by video, best video first."""
    hits = list(hits)
    right_video = [hit.video.youtube_id == question.youtube_id for hit in hits]
    right_moment = [
        right and _near(passage.start_sec, question.seconds, tolerance_sec)
        for right, hit in zip(right_video, hits, strict=True)
        for passage in hit.passages
    ]
    return Ranks(video=_first(right_video), moment=_first(right_moment))


def evaluate(
    questions: Sequence[Question], searches: Mapping[str, Retriever], tolerance_sec: int = TOLERANCE_SEC
) -> list[Row]:
    """Score every search on all the questions, on each language, and on reused and new questions apart."""
    groups = {"all": list(questions)}
    for question in questions:
        for group in (question.lang, question.source):
            groups.setdefault(group, []).append(question)
    rows: list[Row] = []
    for name, search in searches.items():
        ranks = {q.id: rank(q, search(q.question), tolerance_sec) for q in questions}
        rows.extend(
            Row(search=name, group=group, questions=len(members), metrics=_metrics(members, ranks))
            for group, members in groups.items()
        )
    return rows


def render(rows: Sequence[Row]) -> str:
    """A Markdown table: mean, then the 95% interval."""
    names = list(rows[0].metrics)
    lines = [
        "| Search | Questions | " + " | ".join(names) + " |",
        "|---" * (len(names) + 2) + "|",
    ]
    for row in rows:
        cells = (f"{m.mean:.2f} ({m.low:.2f}-{m.high:.2f})" for m in (row.metrics[name] for name in names))
        lines.append(f"| {row.search} | {row.group} ({row.questions}) | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _metrics(questions: Sequence[Question], ranks: Mapping[str, Ranks]) -> dict[str, Estimate]:
    moments = [(q.youtube_id, q.seconds[0]) for q in questions]
    found = {
        "Video": [ranks[q.id].video for q in questions],
        "Moment": [ranks[q.id].moment for q in questions],
    }
    return {
        f"{target} {metric}": _estimate([score(position) for position in positions], moments)
        for target, positions in found.items()
        for metric, score in _SCORES.items()
    }


_SCORES: dict[str, Callable[[int | None], float]] = {
    "hit@1": lambda position: float(position == 1),
    "hit@5": lambda position: float(position is not None and position <= 5),
    "MRR": lambda position: 0.0 if position is None else 1 / position,
}


def _estimate(values: Sequence[float], groups: Sequence[tuple[str, int]]) -> Estimate:
    low, high = bootstrap_interval(values, groups)
    return Estimate(mean=sum(values) / len(values), low=low, high=high)


def _first(correct: Sequence[bool]) -> int | None:
    return correct.index(True) + 1 if True in correct else None


def _near(second: int | None, targets: Sequence[int], tolerance_sec: int) -> bool:
    return second is not None and any(abs(second - target) <= tolerance_sec for target in targets)
