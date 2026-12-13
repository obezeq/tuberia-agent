from pathlib import Path
from typing import Any

import pytest
from data_fakes import write_source

from tuberia_agent.data.bronze import export_bronze
from tuberia_agent.data.silver import PASSAGE_SCHEMA, VIDEO_SCHEMA, build_silver


def build(source: Path, tmp_path: Path) -> Any:
    export_bronze(source, tmp_path / "bronze")
    return build_silver(tmp_path / "bronze", tmp_path / "silver")


def test_tables_have_the_declared_schemas(source_dir: Path, tmp_path: Path) -> None:
    silver = build(source_dir, tmp_path)

    assert dict(silver.videos.schema) == VIDEO_SCHEMA
    assert dict(silver.passages.schema) == PASSAGE_SCHEMA


def test_each_cited_span_becomes_a_passage_with_its_moments(source_dir: Path, tmp_path: Path) -> None:
    passages = build(source_dir, tmp_path).passages

    rows = [r for r in passages.to_dicts() if r["video_id"] == "short000001" and r["kind"] == "section"]
    assert [(r["heading"], r["text"], r["start_sec"], r["moments"]) for r in rows] == [
        ("Arches work by compression: Load", "Stone resists pressure. An arch uses that.", 10, [10]),
        ("Arches work by compression: Load", "Steel also pulls.", 95, [95, 130]),
        ("Arches work by compression: Set the keystone", "It locks the arch.", 200, [200]),
    ]


def test_disagreements_keep_who_said_what_and_every_cited_moment(source_dir: Path, tmp_path: Path) -> None:
    passages = build(source_dir, tmp_path).passages

    row = next(r for r in passages.to_dicts() if r["kind"] == "disagreement")
    assert row["heading"] == "Stone or steel"
    assert row["text"] == "Ana: Stone lasts longer. Luis: Steel is cheaper."
    assert (row["start_sec"], row["moments"]) == (390, [390, 400])


def test_repeated_text_in_one_video_is_kept_once(nested: dict[str, Any], tmp_path: Path) -> None:
    nested["output"]["takeaways"] *= 2

    passages = build(write_source(tmp_path / "s", nested), tmp_path).passages

    assert passages["kind"].to_list().count("takeaway") == 1


def test_ids_do_not_change_when_another_passage_is_added(nested: dict[str, Any], tmp_path: Path) -> None:
    before = build(write_source(tmp_path / "s", nested), tmp_path).passages
    nested["output"]["takeaways"].insert(0, {"text": "New.", "startSec": 1})

    after = build(write_source(tmp_path / "s", nested), tmp_path).passages

    assert set(before["passage_id"]) < set(after["passage_id"])


def test_a_moment_after_the_end_of_the_video_fails(nested: dict[str, Any], tmp_path: Path) -> None:
    nested["output"]["takeaways"][0]["startSec"] = 600

    with pytest.raises(ValueError, match=r"short000001.*600"):
        build(write_source(tmp_path / "s", nested), tmp_path)


def test_two_runs_write_the_same_bytes(source_dir: Path, tmp_path: Path) -> None:
    build(source_dir, tmp_path)
    first = [(tmp_path / "silver" / n).read_bytes() for n in ("videos.parquet", "passages.parquet")]
    build_silver(tmp_path / "bronze", tmp_path / "silver")

    assert first == [(tmp_path / "silver" / n).read_bytes() for n in ("videos.parquet", "passages.parquet")]
