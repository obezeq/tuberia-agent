"""Brief stores. A brief is written once, then changes only when a person reviews it."""

import builtins
import logging
import os
import re
import tempfile
from pathlib import Path
from threading import Lock

from pydantic import ValidationError

from tuberia_agent.domain.brief import Brief, Review

log = logging.getLogger(__name__)

_SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class BriefNotFound(LookupError):
    def __init__(self, brief_id: str) -> None:
        super().__init__(f"There is no saved brief with the id {brief_id!r}.")


class InMemoryBriefStore:
    def __init__(self) -> None:
        self._briefs: dict[str, Brief] = {}
        self._lock = Lock()

    def save(self, brief: Brief) -> None:
        with self._lock:
            if brief.brief_id in self._briefs:
                raise ValueError("This brief was already saved.")
            self._briefs[brief.brief_id] = brief

    def get(self, brief_id: str) -> Brief | None:
        return self._briefs.get(brief_id)

    def list(self) -> list[Brief]:
        return _newest_first(builtins.list(self._briefs.values()))

    def review(self, brief_id: str, review: Review) -> Brief:
        with self._lock:
            brief = self._briefs.get(brief_id)
            if brief is None:
                raise BriefNotFound(brief_id)
            self._briefs[brief_id] = brief.reviewed(review)
            return self._briefs[brief_id]


class FileBriefStore:
    """One JSON file per brief. Safe for several threads of one process, not for several processes."""

    _lock = Lock()  # Shared, because two stores may point at the same folder.

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def save(self, brief: Brief) -> None:
        path = self._path(brief.brief_id)
        if path is None:
            raise ValueError(f"{brief.brief_id!r} is not a valid brief id.")
        with self._lock:
            if path.exists():
                raise ValueError("This brief was already saved.")
            _write(path, brief)

    def get(self, brief_id: str) -> Brief | None:
        path = self._path(brief_id)
        if path is None or not path.exists():
            return None
        return Brief.model_validate_json(path.read_bytes())

    def list(self) -> list[Brief]:
        briefs = []
        for path in self._folder.glob("*.json"):
            try:
                briefs.append(Brief.model_validate_json(path.read_bytes()))
            except ValidationError:
                log.warning("Skipped %s: it is not a readable brief.", path.name)
        return _newest_first(briefs)

    def review(self, brief_id: str, review: Review) -> Brief:
        with self._lock:
            path, brief = self._path(brief_id), self.get(brief_id)
            if path is None or brief is None:
                raise BriefNotFound(brief_id)
            reviewed = brief.reviewed(review)
            _write(path, reviewed)
            return reviewed

    def _path(self, brief_id: str) -> Path | None:
        return self._folder / f"{brief_id}.json" if _SAFE_ID.fullmatch(brief_id) else None


def _newest_first(briefs: list[Brief]) -> list[Brief]:
    return sorted(briefs, key=lambda brief: brief.created_at, reverse=True)


def _write(path: Path, brief: Brief) -> None:
    """Write beside the target, then swap, so a reader never sees half a brief."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(brief.model_dump_json(indent=2))
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
