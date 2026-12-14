"""The run as a person follows it: a list of steps that grows with each event."""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from html import escape as esc

from tuberia_agent.domain.evidence import Evidence
from tuberia_agent.domain.run import StepFinished, StepStarted
from tuberia_agent.ui.labels import count


@dataclass(frozen=True)
class Step:
    step_id: str
    tool: str
    detail: str
    ok: bool | None
    """None while it runs."""
    found: str = ""
    evidence: tuple[Evidence, ...] = ()


def follow(steps: tuple[Step, ...], event: StepStarted | StepFinished) -> tuple[Step, ...]:
    """The list of steps after one more event."""
    if isinstance(event, StepStarted):
        return (*steps, Step(event.step_id, event.tool, event.detail, None))
    return tuple(
        replace(step, ok=event.ok, found=event.detail, evidence=event.evidence)
        if step.step_id == event.step_id
        else step
        for step in steps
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


def _title(step: Step) -> str:
    doing, done = _WORDS.get(step.tool, ("Working", "Finished a step"))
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


def steps_html(steps: Iterable[Step]) -> str:
    """The run as a list of things that happened, in order."""
    items = []
    for step in steps:
        state = {None: "now", True: "done", False: "failed"}[step.ok]
        lines = "".join(
            f'<span class="{"tr-quiet" if quiet else ""}">{esc(line)}</span>'
            for line, quiet in _lines(step)
            if line
        )
        items.append(f'<li class="tr-{state}"><strong>{_title(step)}</strong>{lines}</li>')
    return f'<ol class="tr-steps">{"".join(items)}</ol>'


def now_label(steps: tuple[Step, ...]) -> str:
    """The latest step in one line, for a phone and for a screen reader."""
    if not steps:
        return "Starting"
    step = next((step for step in reversed(steps) if step.ok is None), steps[-1])
    told = [line for line, _ in _lines(step) if line]
    return ". ".join([_title(step), *told[:1]]) if step.ok is None else ". ".join([_title(step), *told[-1:]])
