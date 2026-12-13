"""Saving a brief: only a draft that passed its check, and only once."""

from collections.abc import Callable
from datetime import UTC, datetime
from threading import Lock
from uuid import uuid4

from tuberia_agent.domain.brief import Brief
from tuberia_agent.ports import BriefStore
from tuberia_agent.research.checking import BriefChecker


class DraftNotPassed(Exception):
    def __init__(self) -> None:
        super().__init__("This draft did not pass a check, so call check_brief and save the id it accepts.")


class BriefSaver:
    def __init__(
        self,
        store: BriefStore,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        ids: Callable[[], str] = lambda: uuid4().hex,
    ) -> None:
        self._store = store
        self._clock = clock
        self._ids = ids
        self._lock = Lock()

    def save(self, draft_id: str, checker: BriefChecker, *, run_id: str, question: str) -> Brief:
        """Save the text the checker kept, not one the model sends again. Saving twice changes nothing."""
        checked = checker.checked(draft_id)
        if checked is None:
            raise DraftNotPassed
        with self._lock:
            for brief in self._store.list():
                if (brief.run_id, brief.draft.draft_id) == (run_id, draft_id):
                    return brief
            brief = Brief(
                brief_id=self._ids(),
                run_id=run_id,
                question=question,
                draft=checked.draft,
                evidence=checked.evidence,
                report=checked.report,
                created_at=self._clock(),
            )
            self._store.save(brief)
            return brief
