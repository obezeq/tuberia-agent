"""A brief as a Markdown file."""

import re
import unicodedata

from tuberia_agent.domain.brief import Brief
from tuberia_agent.domain.evidence import Passage
from tuberia_agent.ui.render import (
    SOURCES_NOTICE,
    check_label,
    moment_label,
    passage_kind,
    passage_text,
    safe_url,
    status_label,
)

_MARKUP = re.compile(r"([\\`*_\[\]>#|~&$@])")
_BLOCK_START = re.compile(r"^(\d+)([.)])|^([-+=])")


def plain(text: str) -> str:
    """Text that Markdown shows as written: no markup, no line breaks, no automatic links."""
    text = _MARKUP.sub(r"\\\1", " ".join(text.split()))
    text = text.replace("<", "&lt;").replace("://", r"\://").replace("www.", r"www\.")
    return _BLOCK_START.sub(lambda m: f"{m[1]}\\{m[2]}" if m[1] else f"\\{m[3]}", text)


def _link(passage: Passage) -> str:
    url, label = safe_url(passage.link), moment_label(passage)
    return f"[{label}]({url})" if url else label


def to_markdown(brief: Brief, *, trace_url: str | None = None, demo: bool = False) -> str:
    draft = brief.draft
    evidence = {item.evidence_id: item.passage for item in brief.evidence}
    lines = [f"# {plain(draft.title)}", "", f"Request: {plain(brief.question)}", ""]
    if demo:
        lines += ["**Scripted demo: no model and no judge ran.**", ""]
    lines += [f"Status: {status_label(brief)}", ""]
    if brief.review and brief.review.note:
        lines += [f"Review note: {plain(brief.review.note)}", ""]
    lines += [f"> {SOURCES_NOTICE}", ""]
    for section in draft.sections:
        lines += [f"## {plain(section.heading)}", ""]
        for claim in section.claims:
            cited = [evidence[key] for key in claim.evidence_ids if key in evidence]
            lines.append(f"- {plain(claim.text)}")
            lines += [
                f"  - {_link(item)} {plain(item.video.channel)}, {plain(item.video.title)}. "
                f"{plain(passage_kind(item))}: {plain(passage_text(item))}"
                for item in cited
            ]
        lines.append("")
    quotes = [evidence[key] for key in draft.quotes if key in evidence]
    if quotes:
        lines += ["## In their words", ""]
        lines += [f"- {plain(passage_text(q))} ({plain(passage_kind(q))}, {_link(q)})" for q in quotes]
        lines.append("")
    if draft.not_covered:
        lines += ["## What the library does not cover", ""]
        lines += [*(f"- {plain(gap)}" for gap in draft.not_covered), ""]
    lines += ["## How it was checked", "", plain(check_label(brief)), ""]
    if trace_url and (url := safe_url(trace_url)):
        lines += [f"[Full trace of this run]({url})", ""]
    return "\n".join(lines)


def file_name(brief: Brief) -> str:
    words = unicodedata.normalize("NFKD", brief.draft.title).encode("ascii", "ignore").decode().lower()
    return f"{re.sub(r'[^a-z0-9]+', '-', words)[:60].strip('-') or 'brief'}.md"
