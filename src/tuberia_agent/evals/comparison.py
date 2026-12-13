"""Before and after a change: the same tasks, side by side."""

from collections.abc import Callable, Sequence

from tuberia_agent.evals.runner import Attempt, SuiteRun


def summarise(run: SuiteRun) -> str:
    """One run as Markdown: checks passed, and what it used."""
    return _table(["Measure", run.label], [[name, measure(run.attempts)] for name, measure in _measures(run)])


def compare(before: SuiteRun, after: SuiteRun) -> str:
    """Two runs as Markdown: setup and totals first, then every case whose passes changed."""
    if before.cases_sha256 != after.cases_sha256:
        raise ValueError("These runs used different cases, so their results can not be compared.")
    names = dict(_measures(before)) | dict(_measures(after))
    totals = [[name, measure(before.attempts), measure(after.attempts)] for name, measure in names.items()]
    cases = dict.fromkeys(a.case_id for a in (*before.attempts, *after.attempts))
    changed = [row for case in cases if (row := _case_row(case, before, after))[1] != row[2]]
    setup = [
        [key, before.setup.get(key, "unknown"), after.setup.get(key, "unknown")]
        for key in dict.fromkeys([*before.setup, *after.setup])
    ]
    parts = [_table(["Measure", before.label, after.label], [*setup, *totals])]
    if changed:
        parts.append(_table(["Case that changed", before.label, after.label], changed))
    else:
        parts.append("No case changed how often it passes.")
    return "\n\n".join(parts)


Measure = Callable[[Sequence[Attempt]], str]


def _measures(run: SuiteRun) -> list[tuple[str, Measure]]:
    checks = dict.fromkeys(name for attempt in run.attempts for name in attempt.checks)
    return [
        ("**Attempts that pass every check**", lambda attempts: _share([a.passed for a in attempts])),
        *((name, _check(name)) for name in checks),
        (
            "runs that broke",
            lambda attempts: _share([a.error is not None for a in attempts]),
        ),
        ("mean model calls", _mean(lambda a: a.usage.model_calls)),
        ("mean tool calls", _mean(lambda a: a.usage.tool_calls)),
        ("mean seconds", _mean(lambda a: a.usage.seconds)),
        ("mean cost in USD", _mean(lambda a: a.usage.cost_usd, digits=4)),
    ]


def _check(name: str) -> Measure:
    return lambda attempts: _share([attempt.checks.get(name, False) for attempt in attempts])


def _case_row(case_id: str, before: SuiteRun, after: SuiteRun) -> list[str]:
    runs = ([a.passed for a in run.attempts if a.case_id == case_id] for run in (before, after))
    return [case_id, *map(_share, runs)]


def _share(passed: Sequence[bool]) -> str:
    return f"{sum(passed)}/{len(passed)}"


def _mean(value: Callable[[Attempt], float | None], digits: int = 1) -> Measure:
    """Only over the attempts that report the value, and says how many when some do not."""

    def measure(attempts: Sequence[Attempt]) -> str:
        known = [number for a in attempts if a.error is None and (number := value(a)) is not None]
        if not known:
            return "unknown"
        note = "" if len(known) == len(attempts) else f" ({len(known)} of {len(attempts)})"
        return f"{sum(known) / len(known):.{digits}f}{note}"

    return measure


def _table(header: list[str], rows: list[list[str]]) -> str:
    return "\n".join(f"| {' | '.join(cells)} |" for cells in [header, ["---"] * len(header), *rows])
