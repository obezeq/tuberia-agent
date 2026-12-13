"""Domain objects to HTML and labels. Pure functions: every text that enters a tag goes through `esc`."""

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date
from html import escape as esc
from urllib.parse import urlsplit

from tuberia_agent.domain.brief import Brief, BriefStatus, CheckReport, Claim, Verdict
from tuberia_agent.domain.evidence import Evidence, LibraryInfo, Passage, PassageKind, Video
from tuberia_agent.domain.run import StepFinished, StepStarted, Usage

AI_NOTICE = (
    "An AI agent wrote this brief from summaries written by AI, not from the videos themselves. "
    "Open a time link and listen before you rely on a claim."
)
NOT_FOUND_HEADING = "What the agent did not find"
REVIEW_FIRST = 3
"""Claims shown again for the decision. More would repeat the document instead of pointing at it."""

_UNSAFE_IN_URL = re.compile(r"[\s<>\"'()\\\x00-\x1f]")


@dataclass(frozen=True)
class LibraryOverview:
    """What the page says about the library before anyone asks."""

    info: LibraryInfo
    videos: tuple[Video, ...] = ()


@dataclass(frozen=True)
class Step:
    step_id: str
    tool: str
    detail: str
    ok: bool | None
    """None while it runs."""
    found: str = ""


def follow(steps: tuple[Step, ...], event: StepStarted | StepFinished) -> tuple[Step, ...]:
    """The list of steps after one more event."""
    if isinstance(event, StepStarted):
        return (*steps, Step(event.step_id, event.tool, event.detail, None))
    return tuple(
        replace(step, ok=event.ok, found=event.detail) if step.step_id == event.step_id else step
        for step in steps
    )


# Labels


def time_label(second: int) -> str:
    minutes, seconds = divmod(second, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def date_label(value: str | date) -> str:
    try:
        day = date.fromisoformat(value[:10]) if isinstance(value, str) else value
    except ValueError:
        return str(value)
    return f"{day.day} {day:%B %Y}"


def count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def usage_label(usage: Usage) -> str:
    parts = [
        count(usage.model_calls, "model call"),
        count(usage.tool_calls, "tool call"),
        count(round(usage.seconds), "second"),
    ]
    if usage.cost_usd is not None:
        parts.append(f"${usage.cost_usd:.4f} (agent model only)")
    return ", ".join(parts)


def safe_url(url: str) -> str | None:
    """The address if it is a plain http(s) link, otherwise None."""
    if _UNSAFE_IN_URL.search(url):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    return url if parts.scheme in ("http", "https") and parts.netloc else None


def moment_label(passage: Passage) -> str:
    return "Video" if passage.start_sec is None else time_label(passage.start_sec)


def passage_text(passage: Passage) -> str:
    """Quotation marks are a promise that the words are exact, so only verified quotes get them."""
    exact = passage.kind is PassageKind.QUOTE and passage.verified and not passage.translated
    return f"“{passage.text}”" if exact else passage.text


def passage_kind(passage: Passage) -> str:
    if passage.kind is not PassageKind.QUOTE:
        return "AI-written summary"
    speaker = f" from {passage.speaker}" if passage.speaker else ""
    if passage.translated:
        return f"Quote{speaker}, translated"
    return f"Quote{speaker}" if passage.verified else f"Quote{speaker}, wording not verified"


def verdict_label(verdict: Verdict) -> str:
    sure = "" if verdict.confidence is None else f", confidence {verdict.confidence:.2f}"
    return f"Checked by {verdict.judge}: {verdict.support.value}{sure}"


def check_label(brief: Brief) -> str:
    claims, verdicts = brief.draft.claims, brief.report.verdicts
    if not claims:
        return "This brief has no claims to check."
    judges = ", ".join(sorted({verdict.judge for verdict in verdicts})) or "code rules only, no judge"
    result = "passed" if brief.report.passed else "did not pass"
    return (
        f"{count(len(claims), 'claim')} {result} the check against the evidence. Checked by {judges}. "
        "The title, the headings and any list of what was not found were not checked."
    )


def status_label(brief: Brief) -> str:
    if brief.review is None:
        return "Draft, not reviewed"
    verb = "Approved" if brief.status is BriefStatus.APPROVED else "Rejected"
    return f"{verb} on {date_label(brief.review.reviewed_at.date())}"


def claims_with_verdicts(brief: Brief) -> dict[int, Verdict]:
    """Verdicts by claim position. Empty when they do not line up one to one."""
    verdicts = brief.report.verdicts
    return dict(enumerate(verdicts)) if len(verdicts) == len(brief.draft.claims) else {}


def least_certain(brief: Brief) -> list[tuple[Claim, Verdict]]:
    """Claims from the lowest confidence up. One without a figure is the least certain of all."""
    claims = brief.draft.claims
    judged = [(claims[position], verdict) for position, verdict in claims_with_verdicts(brief).items()]
    return sorted(judged, key=lambda pair: -1 if pair[1].confidence is None else pair[1].confidence)


# HTML


def link_html(url: str, label: str, *, css: str = "", name: str = "") -> str:
    """A link that opens in a new tab, or just the label when the address is not safe."""
    safe = safe_url(url)
    if safe is None:
        return f"<span>{esc(label)}</span>"
    aria = f' aria-label="{esc(name)}"' if name else ""
    return (
        f'<a class="{css}" href="{esc(safe)}" target="_blank" rel="noopener noreferrer"{aria}>'
        f"{esc(label)}</a>"
    )


def _moment_html(passage: Passage) -> str:
    label = moment_label(passage)
    name = f"Open {passage.video.channel} on YouTube at {label}"
    return (
        f'<span class="tr-moment">{link_html(passage.link, label, css="tr-time", name=name)}'
        f'<span class="tr-channel">{esc(passage.video.channel)}</span></span>'
    )


def _source_html(item: Evidence, *, with_time: bool = False) -> str:
    passage = item.passage
    moment = _moment_html(passage) if with_time else ""
    channel = "" if with_time else f"{esc(passage.video.channel)}, "
    heading = f", in “{esc(passage.heading)}”" if passage.heading else ""
    return (
        f'<li>{moment}<p class="tr-passage">{esc(passage_text(passage))}</p>'
        f'<p class="tr-small">{esc(passage_kind(passage))}. {channel}'
        f"{link_html(passage.link, passage.video.title)}{heading}</p></li>"
    )


def _claim_html(claim: Claim, evidence: dict[str, Evidence], verdict: Verdict | None) -> str:
    cited = [evidence[key] for key in claim.evidence_ids if key in evidence]
    judged = f'<p class="tr-small">{esc(verdict_label(verdict))}</p>' if verdict else ""
    return (
        f'<li class="tr-claim"><p class="tr-text">{esc(claim.text)}</p>'
        f'<div class="tr-rail">{"".join(_moment_html(item.passage) for item in cited)}</div>'
        f'<details class="tr-evidence"><summary>Evidence</summary>'
        f"<ul>{''.join(map(_source_html, cited))}</ul>{judged}</details></li>"
    )


def _not_found_html(gaps: Iterable[str]) -> str:
    items = "".join(f"<li>{esc(gap)}</li>" for gap in gaps)
    return (
        f'<section class="tr-gaps"><h2>{NOT_FOUND_HEADING}</h2><ul>{items}</ul>'
        '<p class="tr-small">The library may still hold it in other words. Ask again in a different way, '
        "or add a video about it.</p></section>"
        if items
        else ""
    )


def brief_html(brief: Brief, *, trace_url: str | None = None, usage: Usage | None = None) -> str:
    """The whole document."""
    draft = brief.draft
    evidence = {item.evidence_id: item for item in brief.evidence}
    verdicts = claims_with_verdicts(brief)
    parts = [
        '<article class="tr-brief"><header>',
        f"<h1>{esc(draft.title)}</h1>",
        f'<p class="tr-request">Request: {esc(brief.question)}</p>',
        f'<p class="tr-status">{esc(status_label(brief))}</p>',
    ]
    if brief.review and brief.review.note:
        parts.append(f'<p class="tr-small">Note: {esc(brief.review.note)}</p>')
    parts.append(f'<p class="tr-notice">{AI_NOTICE}</p></header>')
    position = 0
    for section in draft.sections:
        claims = []
        for claim in section.claims:
            claims.append(_claim_html(claim, evidence, verdicts.get(position)))
            position += 1
        parts.append(f"<section><h2>{esc(section.heading)}</h2><ul>{''.join(claims)}</ul></section>")
    quotes = [evidence[key].passage for key in draft.quotes if key in evidence]
    if quotes:
        parts.append('<section><h2>In their words</h2><ul class="tr-quotes">')
        parts += [
            f'<li class="tr-claim"><p class="tr-text">{esc(passage_text(quote))}</p>'
            f'<div class="tr-rail">{_moment_html(quote)}</div>'
            f'<p class="tr-small">{esc(passage_kind(quote))}</p></li>'
            for quote in quotes
        ]
        parts.append("</ul></section>")
    parts.append(_not_found_html(draft.not_covered))
    parts.append(f'<footer><h2>How it was checked</h2><p class="tr-small">{esc(check_label(brief))}</p>')
    parts.append(_run_html(usage, trace_url))
    parts.append("</footer></article>")
    return "".join(parts)


def review_html(brief: Brief) -> str:
    """Where to look before deciding. The document keeps its reading order, this does not."""
    judged = least_certain(brief)
    if not judged:
        return ""
    evidence = {item.evidence_id: item for item in brief.evidence}
    shown = judged[:REVIEW_FIRST]
    intro = "Compare each claim with its evidence."
    if len(shown) < len(judged):
        intro = f"The judge was least sure of these {len(shown)} of {len(judged)} claims. {intro}"
    items = []
    for claim, verdict in shown:
        sources = (evidence[key] for key in claim.evidence_ids if key in evidence)
        cited = "".join(_source_html(item, with_time=True) for item in sources)
        items.append(
            f'<li><p class="tr-text">{esc(claim.text)}</p>'
            f'<p class="tr-small">{esc(verdict_label(verdict))}</p>'
            f'<div class="tr-evidence"><ul>{cited}</ul></div></li>'
        )
    return (
        '<section class="tr-page tr-review"><h2 class="tr-heading">Least certain claims first</h2>'
        f'<p class="tr-small">{intro}</p><ul>{"".join(items)}</ul></section>'
    )


def _run_html(usage: Usage | None, trace_url: str | None) -> str:
    spent = esc(usage_label(usage)) + ". " if usage else ""
    trace = (
        link_html(trace_url, "Open the full trace of this run") if trace_url and safe_url(trace_url) else ""
    )
    return f'<p class="tr-small">{spent}{trace}</p>' if spent or trace else ""


def run_html(usage: Usage, trace_url: str | None) -> str:
    """Cost and trace of a run that left no brief."""
    return f'<div class="tr-page">{_run_html(usage, trace_url)}</div>'


def problems_html(report: CheckReport) -> str:
    items = "".join(
        f'<li class="tr-problem"><p class="tr-text">{esc(problem.claim)}</p>'
        f'<p class="tr-small">{esc(problem.reason)}</p></li>'
        for problem in report.problems
    )
    return f'<ul class="tr-problems">{items}</ul>' if items else ""


_STEP_WORDS = {
    "search_library": ("Searching the library", "Searched the library"),
    "get_summary": ("Reading a summary", "Read a summary"),
    "list_recent": ("Looking at the newest videos", "Looked at the newest videos"),
    "check_brief": ("Checking the claims against the evidence", "Checked the claims against the evidence"),
    "save_brief": ("Saving the draft", "Saved the draft"),
    "read_file": ("Reading its instructions", "Read its instructions"),
}


def steps_html(steps: Iterable[Step]) -> str:
    """The run as a list of things that happened, in order."""
    items = []
    for step in steps:
        doing, done = _STEP_WORDS.get(step.tool, ("Working", "Finished a step"))
        state = {None: "now", True: "done", False: "failed"}[step.ok]
        words = {None: doing, True: done, False: f"{done}: it did not go through"}[step.ok]
        lines = "".join(f"<span>{esc(line)}</span>" for line in (step.detail, step.found) if line)
        items.append(f'<li class="tr-{state}"><strong>{words}</strong>{lines}</li>')
    return f'<ol class="tr-steps">{"".join(items)}</ol>'


def library_label(overview: LibraryOverview) -> str:
    info = overview.info
    day = date_label(info.as_of)
    channels = count(len(info.channels), "channel")
    holds = f"{count(len(overview.videos), 'video')} from {channels}" if overview.videos else channels
    if info.mode == "live":
        return f"Live account, read on {day}: {holds} in the last 90 days"
    return f"Snapshot of {day}: {holds}"


def library_html(overview: LibraryOverview) -> str:
    mode, rest = re.split(r"(?= of |, read )", library_label(overview), maxsplit=1)
    rows = "".join(
        f"<li>{link_html(video.link(), video.title)}<span>{esc(video.channel)}</span></li>"
        for video in overview.videos
    ) or "".join(f"<li>{esc(channel.title)}</li>" for channel in overview.info.channels)
    return (
        f'<details class="tr-library"><summary><strong>{esc(mode)}</strong>{esc(rest)}</summary>'
        f"<ul>{rows}</ul></details>"
    )
