"""`manifest.json` says what the library holds, and the hash of every file so a test can see changes."""

import datetime as dt
import hashlib
from pathlib import Path

from pydantic import BaseModel, ConfigDict

SCHEMA_VERSION = 1
MANIFEST_NAME = "manifest.json"
_LAYERS = ("bronze", "silver", "gold")


class EmbeddingInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    model: str
    dimensions: int
    max_tokens: int
    normalised: bool = True


class Manifest(BaseModel):
    model_config = ConfigDict(frozen=True)

    schema_version: int = SCHEMA_VERSION
    snapshot_date: dt.date
    """Date of the newest summary, taken from the source."""
    counts: dict[str, int]
    embedding: EmbeddingInfo
    files: dict[str, str]
    """Path inside the library -> sha256."""


def write_manifest(
    data_dir: Path, snapshot_date: dt.date, counts: dict[str, int], embedding: EmbeddingInfo
) -> Manifest:
    manifest = Manifest(
        snapshot_date=snapshot_date, counts=counts, embedding=embedding, files=_hash_files(data_dir)
    )
    (data_dir / MANIFEST_NAME).write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return manifest


def load_manifest(data_dir: Path) -> Manifest:
    return Manifest.model_validate_json((data_dir / MANIFEST_NAME).read_text(encoding="utf-8"))


def changed_files(data_dir: Path) -> list[str]:
    """Files that were edited, added or removed since the manifest was written."""
    expected, actual = load_manifest(data_dir).files, _hash_files(data_dir)
    return sorted(name for name in expected | actual if expected.get(name) != actual.get(name))


def _hash_files(data_dir: Path) -> dict[str, str]:
    files = sorted(path for layer in _LAYERS for path in (data_dir / layer).glob("*") if path.is_file())
    return {
        path.relative_to(data_dir).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in files
    }
