from datetime import timedelta
from pathlib import Path

import pytest
from checking_fakes import NOW, brief

from tuberia_agent.domain.brief import BriefStatus, Review
from tuberia_agent.ports import BriefStore
from tuberia_agent.storage import BriefNotFound, FileBriefStore, InMemoryBriefStore


@pytest.fixture(params=["file", "memory"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> BriefStore:
    return FileBriefStore(tmp_path / "briefs") if request.param == "file" else InMemoryBriefStore()


def approval(*, approved: bool = True) -> Review:
    return Review(approved=approved, draft_id=brief().draft.draft_id, reviewed_at=NOW)


def test_a_saved_brief_reads_back_the_same(store: BriefStore) -> None:
    store.save(brief())
    assert store.get("b1") == brief()
    assert store.get("missing") is None


def test_the_newest_brief_is_listed_first(store: BriefStore) -> None:
    assert store.list() == []
    for day, brief_id in enumerate(["b1", "b3", "b2"]):
        store.save(brief(brief_id, NOW + timedelta(days=day)))
    assert [item.brief_id for item in store.list()] == ["b2", "b3", "b1"]


def test_a_review_is_stored_and_final(store: BriefStore) -> None:
    store.save(brief())
    assert store.review("b1", approval()).status is BriefStatus.APPROVED
    with pytest.raises(ValueError, match="already reviewed"):
        store.review("b1", approval(approved=False))
    with pytest.raises(ValueError, match="already saved"):
        store.save(brief())
    saved = store.get("b1")
    assert saved is not None
    assert saved.status is BriefStatus.APPROVED


def test_an_unknown_brief_can_not_be_reviewed(store: BriefStore) -> None:
    with pytest.raises(BriefNotFound):
        store.review("missing", approval())


@pytest.mark.parametrize(
    "brief_id", ["../escape", "a/b", "/etc/passwd", "..", "", "a\0b", "a\\b", "b1\n", "x" * 65]
)
def test_an_id_can_not_leave_the_folder(tmp_path: Path, brief_id: str) -> None:
    (tmp_path / "escape.json").write_text(brief().model_dump_json())
    store = FileBriefStore(tmp_path / "briefs")
    with pytest.raises(ValueError, match="not a valid brief id"):
        store.save(brief(brief_id))
    assert store.get(brief_id) is None
    assert [path.name for path in tmp_path.rglob("*.json")] == ["escape.json"]


def test_a_failed_write_keeps_the_old_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = FileBriefStore(tmp_path)
    store.save(brief())

    def fail(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("os.replace", fail)
    with pytest.raises(OSError, match="disk full"):
        store.review("b1", approval())
    assert store.get("b1") == brief()
    assert [path.name for path in tmp_path.iterdir()] == ["b1.json"]


def test_a_damaged_file_does_not_hide_the_others(tmp_path: Path) -> None:
    store = FileBriefStore(tmp_path)
    store.save(brief())
    (tmp_path / "bad.json").write_text("{")
    assert [item.brief_id for item in store.list()] == ["b1"]
