"""A brief, and a run that left none, as HTML. Pure functions: every text that enters a tag is escaped."""

from collections.abc import Iterable, Mapping
from html import escape as esc

from tuberia_agent.domain.brief import Brief, CheckReport, Claim, Verdict
from tuberia_agent.domain.evidence import Evidence, Passage
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Usage
from tuberia_agent.research.checking import advice_only
from tuberia_agent.ui.labels import (
    AI_NOTICE,
    NOT_FOUND_HEADING,
    check_label,
    claims_with_verdicts,
    count,
    language_label,
    least_certain,
    moment_label,
    passage_text,
    safe_url,
    status_label,
    usage_label,
    verdict_label,
)
from tuberia_agent.ui.markup import link_html, moment_html, note_html, proofs_html, source_html

# Other modules take the overview from here.
from tuberia_agent.ui.overview import LibraryOverview as LibraryOverview

REVIEW_FIRST = 3
"""Claims shown again for the decision. More would repeat the document instead of pointing at it."""


def _lang(language: Language | None) -> str:
    """So a screen reader says the text in its own language."""
    return f' lang="{language}"' if language else ""


# The document


def brief_html(
    brief: Brief,
    *,
    language: Language | None = None,
    band: str = "",
    steps: str = "",
    trace_url: str | None = None,
    usage: Usage | None = None,
) -> str:
    """The whole document. `band` and `steps` are HTML that this package made."""
    return (
        '<article class="tr-brief" aria-labelledby="tr-title">'
        f"{_top_html(brief, language)}{band}"
        f'<div class="tr-page tr-sheet"><p class="tr-small tr-quiet tr-notice">{AI_NOTICE}</p>'
        f"{_sections_html(brief, language)}{_quotes_html(brief)}"
        f'<div class="tr-row tr-last">{_not_found_html(brief, language)}'
        f"{_made_html(brief, usage, trace_url, steps)}</div></div></article>"
    )


def _top_html(brief: Brief, language: Language | None) -> str:
    claims, review = len(brief.draft.claims), brief.review
    told = (
        f"{count(claims, 'claim')}, each checked against its evidence"
        if claims
        else "The agent did not find an answer in the library"
    )
    mark = "" if review is None else f' class="tr-{"approved" if review.approved else "rejected"}"'
    written = f"<span>Written in {esc(language_label(language))}</span>" if language else ""
    go = '<a href="#your-decision">Go to your decision</a>' if review is None else ""
    note = f'<p class="tr-small">Your note: {esc(review.note)}</p>' if review and review.note else ""
    # Once there is a decision, the focus goes to the decision and not to the title.
    focus = f' data-tr-focus="{esc(brief.brief_id)}"' if review is None else ""
    return (
        '<header class="tr-top"><div class="tr-page">'
        f'<h1 class="tr-head" id="tr-title" tabindex="-1"{focus}{_lang(language)}>'
        f"{esc(brief.draft.title)}</h1>"
        f'<p class="tr-asked">You asked: {esc(brief.question)}</p>'
        f'<p class="tr-status"><strong{mark}>{esc(status_label(brief))}</strong>'
        f"<span>{told}</span>{written}{go}</p>{note}</div></header>"
    )


def _sections_html(brief: Brief, language: Language | None) -> str:
    evidence = {item.evidence_id: item for item in brief.evidence}
    verdicts = claims_with_verdicts(brief)
    parts, position = [], 0
    for section in brief.draft.sections:
        rows = []
        for claim in section.claims:
            cited = [evidence[key] for key in claim.evidence_ids if key in evidence]
            rows.append(_claim_html(position + 1, claim, cited, verdicts.get(position), language))
            position += 1
        parts.append(f"<section><h2{_lang(language)}>{esc(section.heading)}</h2>{''.join(rows)}</section>")
    return "".join(parts)


def _claim_html(
    number: int, claim: Claim, cited: list[Evidence], verdict: Verdict | None, language: Language | None
) -> str:
    moments: dict[tuple[str, int | None], Passage] = {}
    for item in cited:
        passage = item.passage
        moments.setdefault((passage.video.youtube_id, passage.start_sec), passage)
    times = "".join(moment_html(passage, css="tr-cite") for passage in moments.values())
    judged = f'<p class="tr-judged">{esc(verdict_label(verdict))}</p>' if verdict else ""
    titles = list(dict.fromkeys(item.passage.video.title for item in cited))
    source = f"“{titles[0]}”" if len(titles) == 1 else count(len(titles), "video")
    return (
        f'<div class="tr-row" id="claim-{number}" tabindex="-1"><div>'
        f'<p class="tr-claim"><span{_lang(language)}>{esc(claim.text)}</span> {times}</p>{judged}</div>'
        f'<details class="tr-proof"><summary>Evidence from {esc(source)}</summary>'
        f"{proofs_html(cited)}</details></div>"
    )


def _quotes_html(brief: Brief) -> str:
    evidence = {item.evidence_id: item.passage for item in brief.evidence}
    rows = "".join(
        f'<figure class="tr-row" id="quote-{number}" tabindex="-1">'
        f'<blockquote class="tr-quote">{esc(passage_text(evidence[key]))}</blockquote>'
        f'<figcaption class="tr-from">{moment_html(evidence[key], css="tr-jump")}'
        f"{source_html(evidence[key])}</figcaption></figure>"
        for number, key in enumerate(brief.draft.quotes, 1)
        if key in evidence
    )
    return f"<section><h2>In their words</h2>{rows}</section>" if rows else ""


def _not_found_html(brief: Brief, language: Language | None) -> str:
    gaps = "".join(f"<li>{esc(gap)}</li>" for gap in brief.draft.not_covered)
    if not gaps:
        return ""
    return (
        f'<section><h2>{NOT_FOUND_HEADING}</h2><ul class="tr-gaps"{_lang(language)}>{gaps}</ul>'
        '<p class="tr-quiet tr-why">The library may still hold it in other words. Ask again in a different '
        "way, or add a video about it.</p></section>"
    )


def _made_html(brief: Brief, usage: Usage | None, trace_url: str | None, steps: str) -> str:
    opened = "" if brief.draft.claims else " open"
    return (
        f'<details class="tr-made"{opened}><summary>How this brief was made</summary>'
        f'<p class="tr-quiet">{esc(check_label(brief))}</p>{run_html(usage, trace_url)}{steps}</details>'
    )


def run_html(usage: Usage | None, trace_url: str | None) -> str:
    """What the run used, and its trace."""
    spent = f"{esc(usage_label(usage))}. " if usage else ""
    trace = (
        link_html(trace_url, "Open the full trace of this run") if trace_url and safe_url(trace_url) else ""
    )
    return f'<p class="tr-quiet">{spent}{trace}</p>' if spent or trace else ""


# The decision


def decision_html(brief: Brief, language: Language | None = None) -> str:
    """What to know before deciding. After the decision, only that it is final."""
    if brief.review is not None:
        why = "A decision covers this exact text and cannot be changed."
        focus = f' data-tr-focus="{esc(brief.brief_id)}-reviewed" data-tr-stay="1"'
    elif brief.draft.claims:
        why = "Compare each claim with its evidence first. You decide once, and it covers this exact text."
        focus = ""
    else:
        why, focus = "Approve it if this is a fair answer to your request. You decide once.", ""
    weakest = review_html(brief, language) if brief.review is None else ""
    return (
        f'<h2 class="tr-h2" id="your-decision" tabindex="-1"{focus}>Your decision</h2>'
        f'<p class="tr-why">{why}</p>{weakest}'
    )


def review_html(brief: Brief, language: Language | None = None) -> str:
    """Where to look before deciding. The document keeps its reading order, this does not."""
    judged = least_certain(brief)
    if not judged:
        return ""
    evidence = {item.evidence_id: item for item in brief.evidence}
    shown = judged[:REVIEW_FIRST]
    items = []
    for place, (claim, verdict) in enumerate(shown):
        cited = [evidence[key] for key in claim.evidence_ids if key in evidence]
        items.append(
            f"<details{'' if place else ' open'}><summary><span{_lang(language)}>{esc(claim.text)}</span>"
            f"<small>{esc(verdict_label(verdict))}</small></summary>{proofs_html(cited)}</details>"
        )
    of_all = f": {len(shown)} of {len(judged)} claims" if len(shown) < len(judged) else ""
    return (
        f'<div class="tr-weak"><h3>Where the judge was least sure{of_all}</h3>'
        f'<p class="tr-small tr-quiet">Least certain claims first.</p>{"".join(items)}</div>'
    )


def decided_html(brief: Brief) -> str:
    """The decision that was taken. Empty before it."""
    review = brief.review
    if review is None:
        return ""
    note = f"<p>Your note: {esc(review.note)}</p>" if review.note else ""
    if review.approved:
        told = "It is final. Download it to use it elsewhere."
        return note_html("good", "You approved this brief.", told, role="status", extra=note)
    told = "The saved draft stays marked as rejected."
    return note_html("plain", "You rejected this brief.", told, role="status", extra=note)


# A run without a brief


def problems_html(report: CheckReport, evidence: Mapping[str, Evidence] | None = None) -> str:
    """What failed, what the agent was told about it, and the passages it cited, when the page saw them."""
    known = evidence or {}
    items = []
    for problem in report.problems:
        cited = [known[key] for key in problem.evidence_ids if key in known]
        # The rest of the reason quotes the same passages.
        told = f"The agent was told: {advice_only(problem.reason) if cited else problem.reason}"
        items.append(
            f'<li><p class="tr-claim">{esc(problem.claim)}</p>{note_html("bad", "", told)}'
            f"{proofs_html(cited) if cited else ''}</li>"
        )
    if not items:
        return ""
    title = (
        f"{len(items)} of {count(len(report.verdicts), 'claim')} did not hold"
        if report.verdicts
        else f"The check found {count(len(items), 'problem')}"
    )
    return f'<h2 class="tr-sub">{title}</h2><ul class="tr-fails">{"".join(items)}</ul>'


def leads_html(evidence: Iterable[Evidence]) -> str:
    """The videos with most matches of a run that stopped early. They are search results, not findings."""
    videos: dict[str, dict[str, Passage]] = {}
    for item in evidence:
        passage = item.passage
        videos.setdefault(passage.video.youtube_id, {}).setdefault(moment_label(passage), passage)
    best = sorted(videos.values(), key=len, reverse=True)[:3]
    if not best:
        return ""
    rows = "".join(
        f"<li>{esc(next(iter(moments.values())).video.title)}<div>"
        + "".join(
            moment_html(passage, css="tr-jump")
            for passage in sorted(moments.values(), key=lambda passage: passage.start_sec or 0)[:5]
        )
        + "</div></li>"
        for moments in best
    )
    return (
        '<h2 class="tr-sub">What it had found</h2>'
        '<p class="tr-quiet">These are search matches. Nobody has checked them.</p>'
        f'<ul class="tr-leads">{rows}</ul>'
    )
