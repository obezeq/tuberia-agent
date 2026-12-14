"""Turns the tool events of the graph into the steps a person watches."""

from collections.abc import Mapping
from typing import Any

from pydantic import Field

from tuberia_agent.agent.recorder import StepRecorder
from tuberia_agent.domain.evidence import Evidence, Frozen
from tuberia_agent.domain.run import StepFinished, StepStarted


class StepNote(Frozen):
    """What a tool tells the person watching. It travels beside the text for the model."""

    line: str
    evidence: tuple[Evidence, ...] = Field(default=(), exclude=True)
    """Left out when the note is written down: the trace already has these passages in the tool's text."""


class StepFeed:
    """One per run. Finished events carry only a call id, so it remembers which tool each call was."""

    def __init__(self, recorder: StepRecorder) -> None:
        self._tools: dict[str, str] = {}
        self._recorder = recorder

    def read(self, event: Mapping[str, Any]) -> StepStarted | StepFinished | None:
        step_id = event["tool_call_id"]
        match event["event"]:
            case "tool-started":
                tool = self._tools[step_id] = event["tool_name"]
                given = event.get("input") or {}
                return StepStarted(
                    step_id=step_id, tool=tool, detail=_describe(tool, given), arguments=dict(given)
                )
            case "tool-finished":
                output = event["output"]
                ok = output.status != "error"
                note = output.artifact if isinstance(output.artifact, StepNote) else StepNote(line="")
                return self._finished(
                    step_id, note.line or ("Done" if ok else output.text), ok=ok, evidence=note.evidence
                )
            case "tool-error":
                return self._finished(step_id, "The step failed.", ok=False)
        return None

    def _finished(
        self, step_id: str, detail: str, *, ok: bool, evidence: tuple[Evidence, ...] = ()
    ) -> StepFinished:
        record = self._recorder.of(step_id)
        return StepFinished(
            step_id=step_id,
            tool=self._tools[step_id],
            detail=detail,
            ok=ok,
            evidence=evidence,
            calls=tuple(record.calls) if record else (),
            judged=record.judged if record else None,
            seconds=record.seconds if record else None,
        )


def _describe(tool: str, args: Mapping[str, Any]) -> str:
    """Reads the arguments as the model sent them, so nothing here may trust their shape."""
    match tool:
        case "search_library" | "show_moments":
            parts = [str(args.get("query", ""))]
            if keywords := args.get("keywords"):
                parts.append(f"words: {', '.join(map(str, keywords))}" if isinstance(keywords, list) else "")
            if channel := args.get("channel"):
                parts.append(f"in {channel}")
            return " | ".join(part for part in parts if part)
        case "get_summary":
            return "Opening the main points" if args.get("detail") == "compact" else "Opening a full summary"
        case "list_recent" | "show_latest":
            return f"Last {args.get('days', '?')} days"
        case "check_brief":
            return "Checking every claim against its evidence"
        case "save_brief":
            return "Saving the checked draft"
        case "read_file":
            return "Reading the research method"
        case "show_channels":
            return "Listing the channels"
        case "show_summary":
            return "Opening the summary"
        case "ask_tuberia":
            return "Asking TuberIA for a quick answer"
        case "propose_follow":
            return "Preparing the channels to confirm"
        case "propose_summary":
            return "Looking for a summary of this video"
        case "explain_limit":
            return "Explaining what is not possible here"
    return tool
