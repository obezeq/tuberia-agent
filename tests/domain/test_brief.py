from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from tuberia_agent.domain.brief import (
    MAX_CLAIMS,
    Brief,
    BriefDraft,
    BriefStatus,
    CheckReport,
    Claim,
    Review,
    Section,
)


def draft(claims: int = 1, **changes: object) -> BriefDraft:
    made = tuple(Claim(text=f"Claim {i}", evidence_ids=("E1",)) for i in range(claims))
    sections = (Section(heading="Cost", claims=made),) if made else ()
    return BriefDraft.model_validate({"title": "Jev", "sections": sections, **changes})


def brief(content: BriefDraft) -> Brief:
    return Brief(
        brief_id="b1",
        run_id="r1",
        question="What does it cost?",
        draft=content,
        evidence=(),
        report=CheckReport(draft_id=content.draft_id, passed=True, checks_left=2),
        created_at=datetime(2026, 12, 13, tzinfo=UTC),
    )


def review(draft_id: str, *, approved: bool = True) -> Review:
    return Review(approved=approved, draft_id=draft_id, reviewed_at=datetime(2026, 12, 14, tzinfo=UTC))


def test_a_changed_word_is_a_different_draft() -> None:
    assert draft().draft_id == draft().draft_id
    assert draft().draft_id != draft(title="Jev 2").draft_id


def test_a_claim_needs_evidence() -> None:
    with pytest.raises(ValidationError):
        Claim(text="Unsourced", evidence_ids=())


def test_the_number_of_claims_is_limited() -> None:
    assert len(draft(MAX_CLAIMS).claims) == MAX_CLAIMS
    with pytest.raises(ValidationError, match="at most"):
        draft(MAX_CLAIMS + 1)


def test_an_empty_brief_must_say_what_is_missing() -> None:
    with pytest.raises(ValidationError, match="does not cover"):
        draft(0)
    assert draft(0, not_covered=("Lithium batteries",)).claims == ()


def test_a_brief_stays_a_draft_until_a_person_decides() -> None:
    saved = brief(draft())
    assert saved.status is BriefStatus.DRAFT
    assert saved.reviewed(review(saved.draft.draft_id)).status is BriefStatus.APPROVED
    assert saved.reviewed(review(saved.draft.draft_id, approved=False)).status is BriefStatus.REJECTED


def test_a_review_is_bound_to_the_text_and_final() -> None:
    saved = brief(draft())
    with pytest.raises(ValueError, match="different version"):
        saved.reviewed(review("other"))
    with pytest.raises(ValueError, match="already reviewed"):
        saved.reviewed(review(saved.draft.draft_id)).reviewed(review(saved.draft.draft_id))


def test_a_text_changed_after_its_check_can_not_be_approved() -> None:
    changed = brief(draft()).model_copy(update={"draft": draft(title="Jev, edited later")})

    with pytest.raises(ValueError, match="passed the check"):
        changed.reviewed(review(changed.draft.draft_id))
