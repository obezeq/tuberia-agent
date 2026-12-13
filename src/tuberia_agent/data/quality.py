"""Checks on the stored files. Any failure must stop the build."""

from dataclasses import dataclass
from pathlib import Path

import duckdb
from pydantic import ValidationError

from tuberia_agent.data.bronze import BronzeVideo
from tuberia_agent.data.gold import CHUNK_SCHEMA
from tuberia_agent.data.silver import PASSAGE_SCHEMA, VIDEO_SCHEMA

_TABLES = {
    "videos": "silver/videos.parquet",
    "passages": "silver/passages.parquet",
    "chunks": "gold/chunks.parquet",
    "embeddings": "gold/embeddings.parquet",
}
_COLUMNS = {"videos": VIDEO_SCHEMA, "passages": PASSAGE_SCHEMA, "chunks": CHUNK_SCHEMA}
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
        unknown = sum(
            row[0] not in columns
            for name, columns in _COLUMNS.items()
            for row in db.execute(f"DESCRIBE {name}").fetchall()
        )
        counts = {name: _count(db, f"FROM {name}") for name in ("videos", "passages", "chunks")}
        kinds = db.execute("SELECT kind, count(*) FROM chunks GROUP BY 1 ORDER BY 1").fetchall()
    found["unknown_fields"] = unknown + sum(map(_is_not_bronze, (data_dir / "bronze").glob("*.json")))
    return QualityReport(
        counts=counts | {f"chunks_{kind}": count for kind, count in kinds},
        failures={check: defects for check, defects in found.items() if defects},
    )


def _count(db: duckdb.DuckDBPyConnection, source: str) -> int:
    return len(db.execute(source).fetchall())


def _is_not_bronze(path: Path) -> bool:
    """Bronze models accept only the fields they declare, so nothing else can slip into the library."""
    try:
        BronzeVideo.model_validate_json(path.read_bytes())
    except ValidationError:
        return True
    return False
