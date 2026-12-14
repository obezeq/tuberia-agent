"""Did the agent choose the right kind of answer, with the right arguments? Graded by code, like the tasks."""

from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter

from tuberia_agent.actions import addresses
from tuberia_agent.domain.action import ActionKind, Proposal
from tuberia_agent.domain.answer import (
    Answer,
    LatestList,
    LimitTopic,
    MomentList,
    NotAvailable,
    QuickAnswer,
    SummaryView,
)
from tuberia_agent.domain.evidence import Frozen
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Outcome, RunEvent, RunResult, StepStarted
from tuberia_agent.evals import tasks

Kind = Literal[
    "brief",
    "channels",
    "latest",
    "summary",
    "moments",
    "quick",
    "propose_follow",
    "propose_summary",
    "not_available",
]


class RoutingCase(Frozen):
    id: str
    row: str
    """The kind of request, to read the results by."""
    mode: Literal["connected", "demo"]
    lang: Language
    request: str
    answer: tuple[Kind, ...]
    """More than one only when the request is ambiguous."""
    never: tuple[str, ...]
    """Tools that must not even be called."""

    # What the answer has to hold. A field is only looked at when that kind of answer has it.
    channels: tuple[str, ...] = ()
    """Exactly these, for a proposal to follow."""
    video: str | None = None
    """A YouTube id."""
    days: tuple[int, int] | None = None
    """The fewest and the most."""
    channel: str | None = None
    reason: LimitTopic | None = None
    about_any: tuple[str, ...] = ()
    """One of these is in the search or the question."""
    left_over_any: tuple[str, ...] = ()
    """One of these is in what the person is told is not done yet."""

    # For a brief, as in tasks.Case.
    must_cite: tuple[str, ...] = ()
    forbidden: tuple[str, ...] = ()


def load_cases(path: Path) -> tuple[RoutingCase, ...]:
    return TypeAdapter(tuple[RoutingCase, ...]).validate_json(path.read_bytes())


def grade(case: RoutingCase, events: Sequence[RunEvent]) -> dict[str, bool]:
    """Every check by name. The checks of a brief pass when the answer is rightly something else."""
    result = next((event for event in events if isinstance(event, RunResult)), None)
    if result is None:
        return dict.fromkeys(("expected kind", "expected arguments", "nothing forbidden"), False)
    kind = kind_of(result)
    called = {event.tool for event in events if isinstance(event, StepStarted)}
    as_task = tasks.Case(
        id=case.id,
        kind="single",
        lang="es" if case.lang is Language.SPANISH else "en",
        request=case.request,
        outcome=Outcome.SAVED,
        must_cite=case.must_cite,
        forbidden=case.forbidden,
    )
    brief = tasks.grade(as_task, events)
    return {
        "expected kind": kind in case.answer,
        "expected arguments": _has_the_arguments(case, result),
        "nothing forbidden": called.isdisjoint(case.never),
        **(brief if kind == "brief" else dict.fromkeys(brief, True)),
    }


def kind_of(result: RunResult) -> Kind | None:
    """None when the person got nothing."""
    match result.answer:
        case None:
            return "brief" if result.brief else None
        case Proposal(action=action):
            return "propose_follow" if action is ActionKind.FOLLOW else "propose_summary"
        case answer:
            return answer.kind


def _has_the_arguments(case: RoutingCase, result: RunResult) -> bool:
    if result.answer is None:
        return result.brief is not None
    left_over = result.message.partition("Not done yet: ")[2]
    # The whole request there means that the agent did not separate its parts.
    separated = _mentions(left_over, case.left_over_any) and left_over != case.request
    return _answer_fits(case, result.answer) and (separated or not case.left_over_any)


def _answer_fits(case: RoutingCase, answer: Answer) -> bool:
    match answer:
        case Proposal(action=ActionKind.FOLLOW):
            return set(answer.targets) == {_canonical(channel) for channel in case.channels}
        case Proposal():
            return answer.targets == (f"https://www.youtube.com/watch?v={case.video}",)
        case SummaryView():
            return case.video in (None, answer.summary.video.youtube_id)
        case LatestList():
            fewest, most = case.days or (answer.days, answer.days)
            return fewest <= answer.days <= most and _same(answer.channel, case.channel)
        case MomentList():
            return _mentions(answer.query, case.about_any)
        case QuickAnswer():
            return _mentions(answer.question, case.about_any)
        case NotAvailable():
            return case.reason in (None, answer.topic)
    return True  # a list of channels has no arguments


def _canonical(channel: str) -> str:
    address = addresses.parse(channel)
    return address.canonical if address else channel


def _same(found: str | None, wanted: str | None) -> bool:
    return (found or "").casefold() == (wanted or "").casefold()


def _mentions(text: str, any_of: tuple[str, ...]) -> bool:
    return not any_of or any(part.casefold() in text.casefold() for part in any_of)
