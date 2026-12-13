import json
from pathlib import Path
from typing import Any

import pytest
from data_fakes import write_source
from pydantic import ValidationError

from tuberia_agent.data.bronze import EXCLUDED_VIDEO_IDS, export_bronze, load_bronze


def test_export_keeps_the_allowlist_and_drops_everything_else(source_dir: Path, tmp_path: Path) -> None:
    export_bronze(source_dir, tmp_path / "bronze")

    written = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "bronze").glob("*.json"))
    assert "secret" not in written
    assert "La piedra dura" not in written
    assert set(json.loads((tmp_path / "bronze/short000001.json").read_text())) == {
        "video_id", "title", "channel", "url", "duration_sec", "language", "summary_date", "headline",
        "tldr", "topics", "chapters", "sections", "takeaways", "open_questions", "disagreements", "quotes",
    }  # fmt: skip


def test_export_reads_both_source_shapes(source_dir: Path, tmp_path: Path) -> None:
    long, short = export_bronze(source_dir, tmp_path / "bronze")

    assert short.url == "https://www.youtube.com/watch?v=short000001"
    assert short.summary_date.isoformat() == "2026-01-02"
    assert [b.heading for b in short.sections[0].blocks] == ["Load", "Set the keystone."]
    assert short.chapters[0].gist == "Why arches hold."
    assert long.sections[0].blocks[0].moments == [65, 900]
    assert long.chapters[0].title == "Taxes"
    assert long.chapters[0].gist is None


def test_quotes_are_few_short_and_say_if_the_words_are_exact(source_dir: Path, tmp_path: Path) -> None:
    _, short = export_bronze(source_dir, tmp_path / "bronze")

    assert [(q.text, q.verbatim) for q in short.quotes] == [
        ("So it holds.", True),
        ("Stone lasts.", False),
        ("Third.", True),
    ]


def test_a_quote_is_unverified_unless_the_source_says_otherwise(
    nested: dict[str, Any], tmp_path: Path
) -> None:
    first = next(quote for quote in nested["output"]["quotes"] if quote["text"] == "So it holds.")
    first["verified"] = True

    [video] = export_bronze(write_source(tmp_path / "s", nested), tmp_path / "bronze")

    assert [quote.verified for quote in video.quotes] == [True, False, False]


def test_excluded_videos_are_never_exported(nested: dict[str, Any], tmp_path: Path) -> None:
    nested["meta"]["videoId"] = next(iter(EXCLUDED_VIDEO_IDS))

    assert export_bronze(write_source(tmp_path / "s", nested), tmp_path / "bronze") == []


def test_a_source_without_channel_fails(nested: dict[str, Any], tmp_path: Path) -> None:
    del nested["meta"]["channel"]

    with pytest.raises(ValidationError, match="channel"):
        export_bronze(write_source(tmp_path / "s", nested), tmp_path / "bronze")


def test_leftover_files_fail_instead_of_staying_in_the_library(source_dir: Path, tmp_path: Path) -> None:
    (tmp_path / "bronze").mkdir()
    (tmp_path / "bronze/old.json").write_text("{}")

    with pytest.raises(ValueError, match=r"old\.json"):
        export_bronze(source_dir, tmp_path / "bronze")


def test_load_returns_what_was_exported(source_dir: Path, tmp_path: Path) -> None:
    assert export_bronze(source_dir, tmp_path / "bronze") == load_bronze(tmp_path / "bronze")


def test_load_rejects_a_field_outside_the_allowlist(source_dir: Path, tmp_path: Path) -> None:
    export_bronze(source_dir, tmp_path / "bronze")
    path = tmp_path / "bronze/short000001.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"anchor": "speech"}))

    with pytest.raises(ValidationError, match="anchor"):
        load_bronze(tmp_path / "bronze")
