"""The run as a person follows it: a list of steps that grows with each event."""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from html import escape as esc
from typing import Any

from tuberia_agent.domain.evidence import Evidence
from tuberia_agent.domain.run import JudgedClaims, ServerCall, StepFinished, StepStarted
from tuberia_agent.ui.labels import count
from tuberia_agent.ui.markup import without_keys
from tuberia_agent.ui.tool_line import legend_html, tool_line_html


@dataclass(frozen=True)
class Step:
    step_id: str
    tool: str
    detail: str
    ok: bool | None
    """None while it runs."""
    found: str = ""
    evidence: tuple[Evidence, ...] = ()
    arguments: dict[str, Any] = field(default_factory=dict)
    calls: tuple[ServerCall, ...] = ()
    judged: JudgedClaims | None = None
    seconds: float | None = None


def follow(steps: tuple[Step, ...], event: StepStarted | StepFinished) -> tuple[Step, ...]:
    """The list of steps after one more event."""
    if isinstance(event, StepStarted):
        detail = without_keys(event.detail)
        return (*steps, Step(event.step_id, event.tool, detail, None, arguments=event.arguments))
    # Some models use an id again in a later turn, so a step that has ended stays as it is.
    return tuple(
        _finish(step, event) if step.step_id == event.step_id and step.ok is None else step for step in steps
    )


def _finish(step: Step, event: StepFinished) -> Step:
    return replace(
        step,
        ok=event.ok,
        found=without_keys(event.detail),
        evidence=event.evidence,
        calls=event.calls,
        judged=event.judged,
        seconds=event.seconds,
    )


def seen(steps: Iterable[Step]) -> dict[str, Evidence]:
    """Every passage the agent was shown, by its number."""
    return {item.evidence_id: item for step in steps for item in step.evidence}


_WORDS = {
    "search_library": ("Searching the library", "Searched the library"),
    "get_summary": ("Reading a summary", "Read a summary"),
    "list_recent": ("Looking at the newest videos", "Looked at the newest videos"),
    "check_brief": ("Checking the draft against its evidence", "Checked the draft against its evidence"),
    "save_brief": ("Saving the draft", "Saved the draft"),
    "show_channels": ("Listing the channels", "Listed the channels"),
    "show_latest": ("Listing the new videos", "Listed the new videos"),
    "show_summary": ("Opening the summary", "Opened the summary"),
    "show_moments": ("Looking for the moments", "Looked for the moments"),
    "ask_tuberia": ("Asking TuberIA for a quick answer", "Asked TuberIA for a quick answer"),
    "propose_follow": ("Preparing what you have to confirm", "Prepared what you have to confirm"),
    "propose_summary": ("Preparing what you have to confirm", "Prepared what you have to confirm"),
    "explain_limit": ("Checking what is possible here", "Checked what is possible here"),
    "read_file": ("Reading the research method", "Read the research method"),
}


def _title(step: Step, *, finished: bool = False) -> str:
    """In a finished run, a step without an end was cut off, and nobody knows what it did."""
    doing, done = _WORDS.get(step.tool, ("Working", "Finished a step"))
    if finished and step.ok is None:
        return f"{doing}: stopped before it ended"
    return {None: doing, True: done, False: f"{done}: it did not go through"}[step.ok]


def _lines(step: Step) -> list[tuple[str, bool]]:
    """What to say under the title, and whether it is secondary."""
    if step.ok is False:
        return [(step.found, False)]
    match step.tool:
        case "search_library" | "show_moments":
            asked, *rest = step.detail.split(" | ")
            rest = [part.replace("words: ", "Also by word: ", 1) for part in rest]
            rest = [f"Only {part}" if part.startswith("in ") else part for part in rest]
            return [(asked, False), *((part, True) for part in rest), (step.found, True)]
        case "get_summary" if step.evidence:
            video = step.evidence[0].passage.video
            return [(video.title, False), (count(len(step.evidence), "passage"), True)]
        case "list_recent" | "show_latest":
            return [(step.detail, False), (step.found, True)]
        case "get_summary" | "check_brief" | "show_channels" | "show_summary":
            return [(step.found, True)]
    return []


def steps_html(steps: Iterable[Step], *, finished: bool = False) -> str:
    """The run as a list of things that happened, in order: plain words first, then the tools behind them.

    Only a finished run shows what the model sent. Until then nothing may ask for a click."""
    steps, items = tuple(steps), []
    for step in steps:
        state = {None: "failed" if finished else "now", True: "done", False: "failed"}[step.ok]
        lines = "".join(
            f'<span class="{"tr-quiet" if quiet else ""}">{esc(line)}</span>'
            for line, quiet in _lines(step)
            if line
        )
        tools = tool_line_html(
            step.tool,
            calls=step.calls,
            judged=step.judged,
            seconds=step.seconds,
            arguments=step.arguments if finished else None,
        )
        items.append(
            f'<li class="tr-{state}"><strong>{_title(step, finished=finished)}</strong>{lines}{tools}</li>'
        )
    opens = finished and any(step.arguments for step in steps)
    legend = legend_html(opens=opens) if items else ""
    return f'{legend}<ol class="tr-steps">{"".join(items)}</ol>'


def now_label(steps: tuple[Step, ...]) -> str:
    """The latest step in one line, for a phone and for a screen reader."""
    if not steps:
        return "Starting"
    step = next((step for step in reversed(steps) if step.ok is None), steps[-1])
    told = [line for line, _ in _lines(step) if line]
    return ". ".join([_title(step), *told[:1]]) if step.ok is None else ". ".join([_title(step), *told[-1:]])
