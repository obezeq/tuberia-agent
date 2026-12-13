from concurrent.futures import ThreadPoolExecutor
from itertools import count
from pathlib import Path

import pytest
from checking_fakes import NOW, FakeJudge, Ledger, draft, evidence, quote

from tuberia_agent.domain.brief import Brief, BriefStatus, Review, Support
from tuberia_agent.research.checking import BriefChecker
from tuberia_agent.research.saving import BriefSaver, DraftNotPassed
from tuberia_agent.storage import FileBriefStore, InMemoryBriefStore

LEDGER = Ledger(evidence("E1"), evidence("E2", "Not cited."), quote("E3"))
GOOD = draft(("It costs 10 euros.", ("E1",)), quotes=("E3",))
BAD = draft(("bad", ("E1",)))


@pytest.fixture
def checker() -> BriefChecker:
    made = BriefChecker(FakeJudge(bad=(Support.PARTIAL, 0.9)), threshold=0.8)
    made.check(GOOD, LEDGER)
    made.check(BAD, LEDGER)
    return made


def saver(store: FileBriefStore | InMemoryBriefStore) -> BriefSaver:
    ids = count(1)
    return BriefSaver(store, clock=lambda: NOW, ids=lambda: f"b{next(ids)}")


def save(to: BriefSaver, checker: BriefChecker, draft_id: str = GOOD.draft_id, run_id: str = "r1") -> Brief:
    return to.save(draft_id, checker, run_id=run_id, question="What does it cost?")


def test_the_checked_draft_is_saved_with_only_the_evidence_it_cites(
    checker: BriefChecker, tmp_path: Path
) -> None:
    store = FileBriefStore(tmp_path)
    brief = save(saver(store), checker)
    assert (brief.brief_id, brief.run_id, brief.created_at) == ("b1", "r1", NOW)
    assert (brief.draft, brief.status) == (GOOD, BriefStatus.DRAFT)
    assert [item.evidence_id for item in brief.evidence] == ["E1", "E3"]
    assert brief.report.passed
    assert store.get("b1") == brief


@pytest.mark.parametrize("draft_id", [BAD.draft_id, "never-checked", ""])
def test_a_draft_that_did_not_pass_is_refused(checker: BriefChecker, draft_id: str) -> None:
    store = InMemoryBriefStore()
    with pytest.raises(DraftNotPassed, match="check_brief"):
        save(saver(store), checker, draft_id)
    assert store.list() == []


def test_saving_again_returns_the_same_brief(checker: BriefChecker) -> None:
    store = InMemoryBriefStore()
    first = save(saver(store), checker)
    reviewed = store.review(first.brief_id, Review(approved=True, draft_id=GOOD.draft_id, reviewed_at=NOW))
    assert save(saver(store), checker) == reviewed
    assert len(store.list()) == 1


def test_saving_twice_at_once_stores_one_brief(checker: BriefChecker, tmp_path: Path) -> None:
    store = FileBriefStore(tmp_path)
    to = saver(store)
    with ThreadPoolExecutor(8) as pool:
        briefs = list(pool.map(lambda _: save(to, checker), range(8)))
    assert {brief.brief_id for brief in briefs} == {"b1"}
    assert len(store.list()) == 1


def test_the_same_text_from_another_run_is_another_brief(checker: BriefChecker) -> None:
    to = saver(InMemoryBriefStore())
    assert save(to, checker).brief_id != save(to, checker, run_id="r2").brief_id
