"""How a finished run reads on its trace: what it gave as text, and scores computed from facts."""

from dataclasses import dataclass
from typing import Literal

from tuberia_agent.domain.action import Proposal
from tuberia_agent.domain.answer import (
    Answer,
    ChannelList,
    LatestList,
    MomentList,
    NotAvailable,
    QuickAnswer,
    SummaryView,
)
from tuberia_agent.domain.brief import Brief, BriefDraft, CheckReport, Support
from tuberia_agent.domain.evidence import Video
from tuberia_agent.domain.run import RunResult


@dataclass(frozen=True)
class Score:
    name: str
    value: float | str
    data_type: Literal["NUMERIC", "BOOLEAN", "CATEGORICAL"]
    comment: str | None = None


def run_scores(result: RunResult, checks_used: int) -> list[Score]:
    scores = [Score("outcome", result.outcome.value, "CATEGORICAL")]
    if result.answer:
        scores.append(Score("answer_kind", result.answer.kind, "CATEGORICAL"))
    if result.report or checks_used:
        scores.append(Score("checks_used", checks_used, "NUMERIC"))
    citations = _citations_valid(result.brief, result.report)
    if citations is not None:
        scores.append(Score("citations_valid", int(citations), "BOOLEAN"))
    verdicts = result.report.verdicts if result.report else ()
    if verdicts:
        supported = sum(verdict.support is Support.SUPPORTED for verdict in verdicts)
        comment = f"{supported} of {len(verdicts)} claims, judged by {verdicts[0].judge}"
        scores.append(Score("claims_supported_ratio", supported / len(verdicts), "NUMERIC", comment))
    return scores


def _citations_valid(brief: Brief | None, report: CheckReport | None) -> bool | None:
    """None when there was nothing to cite. Without a brief, reaching the judge means the citations passed."""
    if brief is None:
        return bool(report.verdicts) if report else None
    cited = _cited(brief.draft)
    if not cited:
        return None
    sources = {piece.evidence_id: piece.passage for piece in brief.evidence}
    return all(
        one in sources and (sources[one].start_sec or 0) <= (sources[one].video.duration_sec or float("inf"))
        for one in cited
    )


def _cited(draft: BriefDraft) -> set[str]:
    return {one for claim in draft.claims for one in claim.evidence_ids} | set(draft.quotes)


def readable_output(result: RunResult) -> str:
    if result.brief:
        return _brief_text(result.brief)
    if result.answer:
        return "\n".join(one_line(line) for line in _answer_lines(result.answer))
    problems = result.report.problems if result.report else ()
    lines = [f"No brief was saved ({result.outcome.value}). {result.message}".strip()]
    return "\n".join([*lines, *(f"- {problem.claim}: {problem.reason}" for problem in problems)])


def one_line(text: str) -> str:
    """Text from the library as one printable line: no line breaks, control or invisible characters."""
    return "".join(letter for letter in " ".join(text.split()) if letter.isprintable())


def _answer_lines(answer: Answer) -> list[str]:
    """The kind, the counts, the titles and the links. Not the texts: the steps of the run have them."""
    match answer:
        case ChannelList():
            return [
                f"Channels: {len(answer.channels)}, as of {answer.as_of}",
                *(f"- {one.title}: {one.url}" if one.url else f"- {one.title}" for one in answer.channels),
            ]
        case LatestList():
            only = f", only from {answer.channel}" if answer.channel else ""
            return [
                f"New videos: {len(answer.items)}, last {answer.days} days, as of {answer.as_of}{only}",
                *(f"- {_named(item.video)}: {item.video.link()}" for item in answer.items),
            ]
        case SummaryView():
            video = answer.summary.video
            return [f"Summary: {answer.summary.headline or ''}", f"- {_named(video)}: {video.link()}"]
        case MomentList():
            found, videos = sum(len(hit.passages) for hit in answer.hits), len(answer.hits)
            return [
                f"Moments: {found} in {videos} video{'' if videos == 1 else 's'} for: {answer.query}",
                *([answer.warning] if answer.warning else []),
                *(f"- {_named(hit.video)}: {' '.join(p.link for p in hit.passages)}" for hit in answer.hits),
            ]
        case QuickAnswer():
            gap = "" if answer.covered else " It found no answer in the library."
            return [
                f"Quick answer from TuberIA, not checked by this agent.{gap} Moments: {len(answer.moments)}",
                *(f"- [{m.number}] {_named(m.video)}: {m.video.link(m.start_sec)}" for m in answer.moments),
            ]
        case Proposal():
            return [
                f"Proposed, not done: {answer.action.value} {len(answer.targets)}",
                *(f"- {target}" for target in answer.targets),
                *([f"Left out: {', '.join(answer.left_out)}"] if answer.left_out else []),
            ]
        case NotAvailable():
            named = [f"Named: {', '.join(answer.names)}"] if answer.names else []
            return [f"Not available: {answer.topic.value}", *named]


def _named(video: Video) -> str:
    return f"{video.channel}, {video.title}"


def _brief_text(brief: Brief) -> str:
    lines = [f"# {brief.draft.title}"]
    for section in brief.draft.sections:
        lines += ["", f"## {section.heading}"]
        lines += [f"- {claim.text} [{', '.join(claim.evidence_ids)}]" for claim in section.claims]
    if brief.draft.not_covered:
        lines += ["", "## The agent did not find", *(f"- {gap}" for gap in brief.draft.not_covered)]
    if brief.evidence:
        lines += ["", "## Sources"]
    for piece in brief.evidence:
        video = piece.passage.video
        lines.append(f"[{piece.evidence_id}] {video.channel}, {video.title}: {piece.passage.link}")
    return "\n".join(lines)
