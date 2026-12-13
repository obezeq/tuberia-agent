"""Checks on the stored files. Any failure must stop the build."""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

FORBIDDEN_FIELDS = frozenset(
    {
        "anchor", "originaltext", "transcript", "captions", "prompt", "prompts", "calls", "cost", "costs",
        "costusd", "totals", "model", "provider", "reasoning", "strategy", "path", "file", "outline", "plan",
        "coverageplan",
    }
)  # fmt: skip
_TABLES = {
    "videos": "silver/videos.parquet",
    "passages": "silver/passages.parquet",
    "chunks": "gold/chunks.parquet",
    "embeddings": "gold/embeddings.parquet",
}
# Each query returns one row per defect.
_CHECKS = {
    "videos_duplicate_id": "SELECT video_id FROM videos GROUP BY 1 HAVING count(*) > 1",
    "videos_without_section": """
        SELECT video_id FROM videos ANTI JOIN (FROM passages WHERE kind = 'section') USING (video_id)""",
    "passages_without_video": "SELECT passage_id FROM passages ANTI JOIN videos USING (video_id)",
    "passages_duplicate_id": "SELECT passage_id FROM passages GROUP BY 1 HAVING count(*) > 1",
    "passages_duplicate_text": """
        SELECT video_id, lower(text) FROM passages GROUP BY ALL HAVING count(*) > 1""",
    "passages_empty_text": "SELECT passage_id FROM passages WHERE coalesce(trim(text), '') = ''",
    "passages_missing_moment": """
        SELECT passage_id FROM passages WHERE start_sec IS NULL OR coalesce(len(moments), 0) = 0""",
    "passages_out_of_range": """
        SELECT passage_id FROM passages JOIN videos USING (video_id)
        WHERE least(start_sec, list_min(moments)) < 0
           OR greatest(start_sec, list_max(moments)) >= duration_sec""",
    "passages_leftover_marks": r"SELECT passage_id FROM passages WHERE regexp_matches(text, '\[\d+\]')",
    "quotes_too_long": "SELECT passage_id FROM passages WHERE kind = 'quote' AND length(text) > 200",
    "quotes_too_many": """
        SELECT video_id FROM passages WHERE kind = 'quote' GROUP BY 1 HAVING count(*) > 3""",
    "chunks_duplicate_id": "SELECT chunk_id FROM chunks GROUP BY 1 HAVING count(*) > 1",
    "chunks_without_passage": "SELECT chunk_id FROM chunks ANTI JOIN passages USING (passage_id)",
    "chunks_empty_text": "SELECT chunk_id FROM chunks WHERE coalesce(trim(text), '') = ''",
    "chunks_wrong_link": """
        SELECT chunk_id FROM chunks WHERE deep_link IS DISTINCT FROM
            'https://www.youtube.com/watch?v=' || video_id || '&t=' || start_sec || 's'""",
    "chunks_without_vector": "SELECT chunk_id FROM chunks ANTI JOIN embeddings USING (chunk_id)",
    "embeddings_not_normalised": """
        SELECT chunk_id FROM embeddings WHERE abs(list_dot_product(vector, vector) - 1) > 1e-4""",
}  # fmt: skip


class QualityError(ValueError):
    """The library has defects and must not be used."""


@dataclass(frozen=True)
class QualityReport:
    counts: dict[str, int]
    failures: dict[str, int]
    """Failed check -> number of defects."""

    def raise_for_failures(self) -> None:
        if self.failures:
            raise QualityError(f"Quality checks failed (check: defects): {self.failures}")


def check_quality(data_dir: Path) -> QualityReport:
    """Run every check on the files in `data_dir` and count what the library holds."""
    with duckdb.connect(config={"threads": 2}) as db:
        for name, file in _TABLES.items():
            db.read_parquet(str(data_dir / file)).create_view(name)
        found = {check: len(db.execute(query).fetchall()) for check, query in _CHECKS.items()}
        columns = {
            row[0]
            for name in _TABLES
            if name != "embeddings"
            for row in db.execute(f"DESCRIBE {name}").fetchall()
        }
        counts = {name: _count(db, f"FROM {name}") for name in ("videos", "passages", "chunks")}
        kinds = db.execute("SELECT kind, count(*) FROM chunks GROUP BY 1 ORDER BY 1").fetchall()
    for path in sorted((data_dir / "bronze").glob("*.json")):
        columns.update(_keys(json.loads(path.read_text(encoding="utf-8"))))
    found["forbidden_fields"] = len({c for c in columns if c.replace("_", "").lower() in FORBIDDEN_FIELDS})
    return QualityReport(
        counts=counts | {f"chunks_{kind}": count for kind, count in kinds},
        failures={check: defects for check, defects in found.items() if defects},
    )


def _count(db: duckdb.DuckDBPyConnection, source: str) -> int:
    return len(db.execute(source).fetchall())


def _keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        yield from value
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            yield from _keys(item)
