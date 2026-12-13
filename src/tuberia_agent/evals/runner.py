"""Runs the agent tasks and keeps every result. A real run costs money, so nothing is ever thrown away."""

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType

from pydantic import Field, computed_field

from tuberia_agent.domain.brief import BriefDraft
from tuberia_agent.domain.evidence import Frozen
from tuberia_agent.domain.run import Outcome, RunEvent, RunResult, Usage
from tuberia_agent.evals.tasks import Case, grade
from tuberia_agent.ports import Researcher


class Attempt(Frozen):
    case_id: str
    number: int
    checks: dict[str, bool]
    outcome: Outcome | None = None
    usage: Usage = Usage()
    trace_url: str | None = None
    draft: BriefDraft | None = None
    error: str | None = None
    """Set when the run raised or ended without a result. Its checks count as failed."""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def passed(self) -> bool:
        return all(self.checks.values())


class SuiteRun(Frozen):
    label: str
    started_at: datetime
    cases_sha256: str
    """Two runs are only comparable when they used the same cases."""
    setup: dict[str, str] = Field(default_factory=dict)
    """What was running, such as the models and the prompt version."""
    attempts: tuple[Attempt, ...] = ()


def run_suite(
    researcher: Researcher,
    cases: Sequence[Case],
    out: Path,
    *,
    label: str,
    repeat: int = 1,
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
            attempt = _attempt(researcher, case, number, session_id=f"eval-{label}")
            run = run.model_copy(update={"attempts": (*run.attempts, attempt)})
            out.write_text(run.model_dump_json(indent=2) + "\n", encoding="utf-8")
            on_attempt(attempt)
    return run


def load_run(path: Path) -> SuiteRun:
    return SuiteRun.model_validate_json(path.read_bytes())


def fingerprint(cases: Sequence[Case]) -> str:
    content = json.dumps([case.model_dump(mode="json") for case in cases], sort_keys=True)
    return hashlib.sha256(content.encode()).hexdigest()


def _attempt(researcher: Researcher, case: Case, number: int, session_id: str) -> Attempt:
    events: list[RunEvent] = []
    error: str | None = None
    try:
        events.extend(researcher.run(case.request, session_id=session_id))
    except Exception as raised:  # one broken run must not lose the others
        error = f"{type(raised).__name__}: {raised}"
    result = next((event for event in events if isinstance(event, RunResult)), None)
    attempt = Attempt(case_id=case.id, number=number, checks=grade(case, events), error=error)
    if result is None:
        return attempt.model_copy(update={"error": error or "The run ended without a result."})
    return attempt.model_copy(
        update={
            "outcome": result.outcome,
            "usage": result.usage,
            "trace_url": result.trace_url,
            "draft": result.brief.draft if result.brief else None,
        }
    )
