"""Runs the agent on a set of cases and keeps every result. Real runs cost money, so none is thrown away."""

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Protocol

from pydantic import Field, computed_field

from tuberia_agent.domain.answer import Answer
from tuberia_agent.domain.brief import BriefDraft
from tuberia_agent.domain.evidence import Frozen
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Outcome, RunEvent, RunResult, StepStarted, Usage
from tuberia_agent.ports import Researcher


class Case(Protocol):
    """What the runner needs to know about a case. Only its grader knows the rest."""

    @property
    def id(self) -> str: ...

    @property
    def request(self) -> str: ...

    def model_dump(self, *, mode: str) -> dict[str, object]: ...


def no_language(_: object) -> None:
    """The agent finds the language of the request by itself."""


class Attempt(Frozen):
    case_id: str
    number: int
    checks: dict[str, bool]
    outcome: Outcome | None = None
    usage: Usage = Usage()
    trace_url: str | None = None
    draft: BriefDraft | None = None
    answer: Answer | None = None
    tools: tuple[str, ...] = ()
    """Every tool the agent called, in order, also the calls that failed."""
    error: str | None = None
    """Set when the run raised, also after its result, or ended without one. The attempt counts as failed."""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def passed(self) -> bool:
        return self.error is None and all(self.checks.values())


class SuiteRun(Frozen):
    label: str
    started_at: datetime
    cases_sha256: str
    """Two runs are only comparable when they used the same cases."""
    setup: dict[str, str] = Field(default_factory=dict)
    """What was running, such as the models and the prompt version."""
    attempts: tuple[Attempt, ...] = ()


def run_suite[C: Case](
    researcher: Researcher,
    cases: Sequence[C],
    out: Path,
    *,
    grade: Callable[[C, Sequence[RunEvent]], dict[str, bool]],
    label: str,
    repeat: int = 1,
    language: Callable[[C], Language | None] = no_language,
    setup: Mapping[str, str] = MappingProxyType({}),
    on_attempt: Callable[[Attempt], None] = lambda _: None,
) -> SuiteRun:
    """Run every case `repeat` times. The file is written after each attempt, and never replaces another."""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.touch(exist_ok=False)
    run = SuiteRun(
        label=label, started_at=datetime.now(UTC), cases_sha256=fingerprint(cases), setup=dict(setup)
    )
    for number in range(1, repeat + 1):
        for case in cases:
            events, error = _run(researcher, case.request, f"eval-{label}", language(case))
            attempt = _attempt(case.id, number, grade(case, events), events, error)
            run = run.model_copy(update={"attempts": (*run.attempts, attempt)})
            out.write_text(run.model_dump_json(indent=2) + "\n", encoding="utf-8")
            on_attempt(attempt)
    return run


def load_run(path: Path) -> SuiteRun:
    return SuiteRun.model_validate_json(path.read_bytes())


def fingerprint(cases: Sequence[Case]) -> str:
    content = json.dumps([case.model_dump(mode="json") for case in cases], sort_keys=True)
    return hashlib.sha256(content.encode()).hexdigest()


def _run(
    researcher: Researcher, request: str, session_id: str, language: Language | None
) -> tuple[list[RunEvent], str | None]:
    """Everything that happened, and the error when the run broke. One broken run must not lose the others."""
    events: list[RunEvent] = []
    try:
        events.extend(researcher.run(request, session_id=session_id, language=language))
    except Exception as raised:
        return events, f"{type(raised).__name__}: {raised}"
    if not any(isinstance(event, RunResult) for event in events):
        return events, "The run ended without a result."
    return events, None


def _attempt(
    case_id: str, number: int, checks: dict[str, bool], events: Sequence[RunEvent], error: str | None
) -> Attempt:
    tools = tuple(event.tool for event in events if isinstance(event, StepStarted))
    attempt = Attempt(case_id=case_id, number=number, checks=checks, tools=tools, error=error)
    result = next((event for event in events if isinstance(event, RunResult)), None)
    if result is None:
        return attempt
    return attempt.model_copy(
        update={
            "outcome": result.outcome,
            "usage": result.usage,
            "trace_url": result.trace_url,
            "draft": result.brief.draft if result.brief else None,
            "answer": result.answer,
        }
    )
