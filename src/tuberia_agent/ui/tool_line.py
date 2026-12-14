"""The technical line under a step: the tool of the agent, what it called, and how long it took.

Made only from what the run recorded, so a call that did not happen is never here. Everything from the model
or a server is escaped.
"""

import json
from collections.abc import Iterable, Mapping
from html import escape as esc
from typing import Any

from tuberia_agent.domain.run import JudgedClaims, ServerCall
from tuberia_agent.keys import redact
from tuberia_agent.ui.labels import count
from tuberia_agent.ui.markup import visible

LONGEST_ARGUMENT = 220
_NOTHING_THERE = ("VIDEO_NOT_FOUND", "CHANNEL_NOT_FOUND", "SUMMARY_NOT_READY")
"""Codes with which the server did answer: what was asked for is not there."""


def legend_html(*, opens: bool) -> str:
    more = " Open a line to read what the model sent." if opens else ""
    return (
        '<p class="tr-small tr-quiet tr-legend">Under each step: the agent&#x27;s tool, the MCP tools or the '
        f"judge it called, and the time.{more}</p>"
    )


def tool_line_html(
    tool: str,
    *,
    calls: tuple[ServerCall, ...] = (),
    judged: JudgedClaims | None = None,
    seconds: float | None = None,
    arguments: Mapping[str, Any] | None = None,
) -> str:
    """One line. With `arguments`, it opens to show them."""
    called = _calls_html(calls) + ([_judged_html(judged)] if judged else [])
    time = [_time(seconds)] if seconds is not None else []
    first = _text(tool)
    if called:
        first += '&nbsp;<span class="tr-sr">called</span><span aria-hidden="true">→</span>'
        *others, last = called + time
        parts = [first, *(f"{one}," for one in others), last]
    else:
        parts = [f"{first},", *time] if time else [first]
    # Each part stays on one line as long as it fits, with its comma.
    line = " ".join(f'<span class="tr-part">{part}</span>' for part in parts)
    if not arguments:
        return f'<p class="tr-tool">{line}</p>'
    return (
        f'<details class="tr-tool"><summary>{line}</summary><dl>'
        + "".join(
            f"<dt>{_short_html(name)}</dt><dd>{_short_html(_as_data(value))}</dd>"
            for name, value in arguments.items()
        )
        + "</dl></details>"
    )


def _calls_html(calls: Iterable[ServerCall]) -> list[str]:
    """Each MCP tool once, in the order of its first call, with what happened to it."""
    tries: dict[str, list[ServerCall]] = {}
    for call in calls:
        tries.setdefault(call.tool, []).append(call)
    return [_text(tool) + _told(made) for tool, made in tries.items()]


def _told(made: list[ServerCall]) -> str:
    """Nothing to say about one call that worked."""
    errors = [call.error for call in made if call.error and call.error not in _NOTHING_THERE]
    last = made[-1].error
    if last and last not in _NOTHING_THERE:
        return f" <b>failed{f' {len(errors)} times' if len(errors) > 1 else ''}</b>"
    told = " found nothing" if last else ""
    if errors:
        return f"{told} after <b>{count(len(errors), 'failed call')}</b>"
    return told or (f" {len(made)} times" if len(made) > 1 else "")


def _judged_html(judged: JudgedClaims) -> str:
    silent = f" (<b>{judged.unanswered} unanswered</b>)" if judged.unanswered else ""
    return f"{count(judged.claims, 'claim')} to {_text(judged.judge)}{silent}"


def _time(seconds: float) -> str:
    """A space that does not break, so the unit stays with its number."""
    return "under&nbsp;0.1&nbsp;s" if seconds < 0.1 else f"{seconds:.1f}&nbsp;s"


def _as_data(value: object) -> str:
    """As JSON, so a text shows where it begins and ends."""
    return json.dumps(value, ensure_ascii=False, default=str)


def _short_html(text: str) -> str:
    text = _safe(text)
    if len(text) <= LONGEST_ARGUMENT:
        return esc(text)
    return f"{esc(text[:LONGEST_ARGUMENT].rstrip())}... <span>({len(text):,} characters in all)</span>"


def _text(text: str) -> str:
    return esc(_safe(text))


def _safe(text: str) -> str:
    """Invisible characters go first, because a key with one inside does not look like a key."""
    return redact(visible(text))
