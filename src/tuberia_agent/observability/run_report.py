"""How a finished run reads on its trace: the brief as text, and scores computed from facts."""

from dataclasses import dataclass
from typing import Literal

from tuberia_agent.domain.brief import Brief, BriefDraft, CheckReport, Support
from tuberia_agent.domain.run import RunResult


@dataclass(frozen=True)
class Score:
    name: str
    value: float | str
    data_type: Literal["NUMERIC", "BOOLEAN", "CATEGORICAL"]
    comment: str | None = None


def run_scores(result: RunResult, checks_used: int) -> list[Score]:
    scores = [
        Score("outcome", result.outcome.value, "CATEGORICAL"),
        Score("checks_used", checks_used, "NUMERIC"),
    ]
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
    problems = result.report.problems if result.report else ()
    lines = [f"No brief was saved ({result.outcome.value}). {result.message}".strip()]
    return "\n".join([*lines, *(f"- {problem.claim}: {problem.reason}" for problem in problems)])


def _brief_text(brief: Brief) -> str:
    lines = [f"# {brief.draft.title}"]
    for section in brief.draft.sections:
        lines += ["", f"## {section.heading}"]
        lines += [f"- {claim.text} [{', '.join(claim.evidence_ids)}]" for claim in section.claims]
    if brief.draft.not_covered:
        lines += ["", "## Not covered by the library", *(f"- {gap}" for gap in brief.draft.not_covered)]
    if brief.evidence:
        lines += ["", "## Sources"]
    for piece in brief.evidence:
        video = piece.passage.video
        lines.append(f"[{piece.evidence_id}] {video.channel}, {video.title}: {piece.passage.link}")
    return "\n".join(lines)
