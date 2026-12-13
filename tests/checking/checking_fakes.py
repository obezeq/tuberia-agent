"""Small builders and fakes shared by the checking tests."""

from datetime import UTC, datetime
from threading import Lock

from tuberia_agent.domain.brief import Brief, BriefDraft, CheckReport, Claim, Section, Support, Verdict
from tuberia_agent.domain.evidence import Evidence, Passage, PassageKind, Video

VIDEO = Video(
    video_id="v1", youtube_id="abcdefghijk", title="Heat pumps", channel="Solar Lab", duration_sec=600
)
NOW = datetime(2026, 12, 13, 20, 0, tzinfo=UTC)


def evidence(evidence_id: str = "E1", text: str = "It costs 10 euros.", **changes: object) -> Evidence:
    fields = {"video": VIDEO, "text": text, "kind": PassageKind.KEY_POINT, "start_sec": 60, **changes}
    return Evidence(evidence_id=evidence_id, passage=Passage.model_validate(fields))


def quote(evidence_id: str, *, verified: bool = True) -> Evidence:
    return evidence(evidence_id, "Buy it now.", kind=PassageKind.QUOTE, verified=verified)


def draft(*claims: tuple[str, tuple[str, ...]], **changes: object) -> BriefDraft:
    made = tuple(Claim(text=text, evidence_ids=ids) for text, ids in claims)
    sections = (Section(heading="Cost", claims=made),) if made else ()
    return BriefDraft.model_validate({"title": "Heat pumps", "sections": sections, **changes})


def brief(brief_id: str = "b1", created_at: datetime = NOW) -> Brief:
    content = draft(("It costs 10 euros.", ("E1",)))
    return Brief(
        brief_id=brief_id,
        run_id="r1",
        question="What does it cost?",
        draft=content,
        evidence=(evidence(),),
        report=CheckReport(draft_id=content.draft_id, passed=True, checks_left=2),
        created_at=created_at,
    )


class Ledger:
    def __init__(self, *items: Evidence) -> None:
        self.items = {item.evidence_id: item for item in items}

    def get(self, evidence_id: str) -> Evidence | None:
        return self.items.get(evidence_id)


class FakeJudge:
    """Answers by claim text, `supported` with confidence 0.9 unless told otherwise."""

    name = "fake"

    def __init__(self, **answers: tuple[Support, float | None]) -> None:
        self.answers = answers
        self.calls: list[str] = []
        self._lock = Lock()

    def judge(self, claim: Claim, evidence: tuple[Evidence, ...]) -> Verdict:
        with self._lock:
            self.calls.append(claim.text)
        support, confidence = self.answers.get(claim.text, (Support.SUPPORTED, 0.9))
        return Verdict(support=support, confidence=confidence, judge=self.name)
