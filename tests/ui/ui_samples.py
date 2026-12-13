"""Small domain objects for the interface tests."""

from datetime import UTC, datetime

from tuberia_agent.domain.brief import Brief, BriefDraft, CheckReport, Claim, Section, Support, Verdict
from tuberia_agent.domain.evidence import Evidence, Passage, PassageKind, Video

ATTACK = "<script>alert(1)</script>"


def evidence(
    number: int = 1,
    *,
    text: str = "The summary sentence.",
    kind: PassageKind = PassageKind.SUMMARY,
    start_sec: int | None = 754,
    youtube_id: str = "LCEmiRjPEtQ",
    verified: bool = False,
    translated: bool = False,
    title: str = "Software is changing",
) -> Evidence:
    video = Video(video_id="v1", youtube_id=youtube_id, title=title, channel="Y Combinator")
    passage = Passage(
        video=video, text=text, kind=kind, start_sec=start_sec, verified=verified, translated=translated
    )
    return Evidence(evidence_id=f"E{number}", passage=passage)


def brief(
    *,
    claim: str = "People must verify the work.",
    cited: tuple[Evidence, ...] | None = None,
    quotes: tuple[str, ...] = (),
    not_covered: tuple[str, ...] = (),
    question: str = "What does Karpathy say?",
    sections: bool = True,
    title: str = "Working with agents",
) -> Brief:
    cited = (evidence(),) if cited is None else cited
    ids = tuple(item.evidence_id for item in cited)
    draft = BriefDraft(
        title=title,
        sections=(Section(heading="Oversight", claims=(Claim(text=claim, evidence_ids=ids),)),)
        if sections
        else (),
        quotes=quotes,
        not_covered=not_covered,
    )
    verdicts = (Verdict(support=Support.SUPPORTED, confidence=0.93, judge="test-judge"),) if sections else ()
    return Brief(
        brief_id="b1",
        run_id="r1",
        question=question,
        draft=draft,
        evidence=cited,
        report=CheckReport(draft_id=draft.draft_id, passed=True, verdicts=verdicts, checks_left=2),
        created_at=datetime(2026, 12, 13, 19, 40, tzinfo=UTC),
    )


def brief_with_confidence(*confidences: float | None) -> Brief:
    """One claim for each confidence, named by its position: Claim 1, Claim 2 and so on."""
    claims = tuple(Claim(text=f"Claim {n}.", evidence_ids=("E1",)) for n in range(1, len(confidences) + 1))
    draft = BriefDraft(title="Many claims", sections=(Section(heading="All", claims=claims),))
    verdicts = tuple(
        Verdict(support=Support.SUPPORTED, confidence=value, judge="test-judge") for value in confidences
    )
    report = CheckReport(draft_id=draft.draft_id, passed=True, verdicts=verdicts, checks_left=2)
    return brief().model_copy(update={"draft": draft, "report": report})
