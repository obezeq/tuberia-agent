"""How many runs the web app pays for in a day. Kept in memory, so a restart starts the count again."""

import datetime as dt
from collections import Counter
from collections.abc import Callable
from enum import Enum, auto
from threading import Lock


class Limit(Enum):
    APP = auto()
    ACCOUNT = auto()


def utc_today() -> dt.date:
    return dt.datetime.now(dt.UTC).date()


class RunBudget:
    """One for the whole process, because every session spends the same credit."""

    def __init__(self, *, per_account: int, per_day: int, today: Callable[[], dt.date] = utc_today) -> None:
        self._per_account = per_account
        self._per_day = per_day
        self._today = today
        self._lock = Lock()
        self._day = today()
        self._total = 0
        self._accounts: Counter[str] = Counter()

    def take(self, account: str | None) -> Limit | None:
        """Count a run that is about to start, or say which limit stops it. `account` is None in the demo."""
        with self._lock:
            limit = self._reached(account)
            if limit is None:
                self._total += 1
                if account is not None:
                    self._accounts[account] += 1
            return limit

    def reached(self, account: str | None) -> Limit | None:
        """The limit that would stop the next run. Counts nothing."""
        with self._lock:
            return self._reached(account)

    def left(self, account: str | None) -> int:
        """How many more runs can start today."""
        with self._lock:
            if self._reached(account):
                return 0
            left = self._per_day - self._total
            return left if account is None else min(left, self._per_account - self._accounts[account])

    def _reached(self, account: str | None) -> Limit | None:
        if (today := self._today()) != self._day:
            self._day, self._total = today, 0
            self._accounts.clear()
        if self._total >= self._per_day:
            return Limit.APP
        if account is not None and self._accounts[account] >= self._per_account:
            return Limit.ACCOUNT
        return None
