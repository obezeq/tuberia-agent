"""Run what a person confirmed, at most once, and say exactly what is known about each part.

A change is never sent twice. When no clear answer comes back, the account is read instead.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Lock

from tuberia_agent.domain.action import (
    ActionKind,
    ActionResult,
    ActionStatus,
    FollowReceipt,
    JobState,
    Proposal,
    VideoJob,
)
from tuberia_agent.ports import AccountActions, LibraryError

_STOPS_THE_REST = {
    "INSUFFICIENT_SCOPE": ActionStatus.REFUSED,
    "PLAN_LIMIT_REACHED": ActionStatus.REFUSED,
    "INSUFFICIENT_CREDITS": ActionStatus.REFUSED,
    "FEATURE_NOT_IN_PLAN": ActionStatus.REFUSED,
    "RESOURCE_OVER_PLAN_LIMIT": ActionStatus.REFUSED,
    "COST_GUARD_PAUSED": ActionStatus.REFUSED,
    "CONCURRENT_JOB_LIMIT": ActionStatus.REFUSED,
    "API_KEY_INVALID": ActionStatus.REFUSED,
    "RATE_LIMITED": ActionStatus.NOT_TRIED,
}
"""The next change would meet the same answer."""

_CLEAR_ANSWERS = _STOPS_THE_REST | {
    "CHANNEL_NOT_FOUND": ActionStatus.NOT_FOUND,
    "INVALID_CHANNEL_INPUT": ActionStatus.NOT_FOUND,
    "UNSUPPORTED_HOST": ActionStatus.NOT_FOUND,
    "NOT_A_VIDEO_URL": ActionStatus.NOT_FOUND,
    "INVALID_VIDEO_URL": ActionStatus.NOT_FOUND,
    "VIDEO_TOO_LONG": ActionStatus.REFUSED,
    "VIDEO_NOT_SUMMARIZABLE": ActionStatus.REFUSED,
}
"""Codes that prove nothing changed. After any other code the change may have happened."""

_JOB_STATUS = {
    JobState.READY: ActionStatus.READY,
    JobState.PROCESSING: ActionStatus.PROCESSING,
    JobState.FAILED: ActionStatus.REFUSED,
    JobState.NOT_STARTED: ActionStatus.UNKNOWN,
}

_WAITS_SEC = (15, 30, 60, 120)
"""From one read of a summary in progress to the next. The last one repeats for as long as someone asks."""

logger = logging.getLogger(__name__)


@dataclass
class _Entry:
    """What happened to one proposal. The lock is held by whoever changes it."""

    lock: Lock = field(default_factory=Lock)
    results: list[ActionResult] = field(default_factory=list)
    """One per target, in order, each added as soon as it is known."""
    sent: bool = False
    in_flight: str | None = None
    """The target whose change was sent and has no result yet."""
    cancelled: bool = False
    stopped_by: str | None = None
    """The code after which nothing more is sent."""
    reads: int = 0
    next_read: float = 0.0


class Confirmations:
    """Implements `ports.ActionDesk` for one connected account. Everything is kept in memory."""

    def __init__(self, account: AccountActions, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._account = account
        self._clock = clock
        self._lock = Lock()
        self._entries: dict[str, _Entry] = {}
        self._closed = False

    def confirm(self, proposal: Proposal) -> tuple[ActionResult, ...]:
        """Send what was not sent yet. A second call waits for the first one and gives the same results."""
        entry = self._entry(proposal.proposal_id)
        with entry.lock:
            interrupted, entry.sent = entry.sent, True
            for target in proposal.targets[len(entry.results) :]:
                if target == entry.in_flight:
                    result = self._read_back(entry, proposal.action, target, code="")
                elif interrupted or entry.cancelled or self._closed or entry.stopped_by:
                    code = entry.stopped_by or ""
                    result = ActionResult(target=target, status=ActionStatus.NOT_TRIED, code=code)
                else:
                    entry.in_flight = target
                    result = self._send(entry, proposal.action, target)
                entry.results.append(result)
                entry.in_flight = None
                self._plan_next_read(entry)
                _log(proposal.action, result)
            return tuple(entry.results)

    def refresh(self, proposal_id: str) -> tuple[ActionResult, ...]:
        entry = self._entries.get(proposal_id)
        if entry is None:
            return ()
        if entry.lock.acquire(blocking=False):  # while a confirmation runs, show what it has so far
            try:
                self._read_if_due(entry)
            finally:
                entry.lock.release()
        return tuple(entry.results)

    def cancel(self, proposal_id: str) -> None:
        self._entry(proposal_id).cancelled = True

    def close(self) -> None:
        self._closed = True

    def _entry(self, proposal_id: str) -> _Entry:
        with self._lock:
            return self._entries.setdefault(proposal_id, _Entry())

    def _send(self, entry: _Entry, action: ActionKind, target: str) -> ActionResult:
        try:
            if action is ActionKind.FOLLOW:
                return _followed(target, self._account.follow(target))
            return _summarized(target, self._account.summarize(target))
        except LibraryError as error:
            code = error.code
        if code in _STOPS_THE_REST:
            entry.stopped_by = code
        if status := _CLEAR_ANSWERS.get(code):
            return ActionResult(target=target, status=status, code=code)
        return self._read_back(entry, action, target, code)

    def _read_back(self, entry: _Entry, action: ActionKind, target: str, code: str) -> ActionResult:
        """What the account says about a change that was sent and not clearly answered. Reads once."""
        unknown = ActionResult(target=target, status=ActionStatus.UNKNOWN, code=code)
        if self._closed:
            return unknown
        try:
            if action is ActionKind.SUMMARIZE:
                job = self._account.video_job(target)
                return unknown if job.state is JobState.NOT_STARTED else _summarized(target, job)
            channel = self._account.following(target) if _can_be_looked_up(target) else None
        except LibraryError:
            entry.stopped_by = code  # TuberIA does not answer, so the rest could not be checked either
            return unknown
        if channel is None:
            return unknown
        return ActionResult(target=target, status=ActionStatus.FOLLOWED, title=channel.title)

    def _read_if_due(self, entry: _Entry) -> None:
        """Ask once about a summary in progress. An answer that says nothing new keeps the last one."""
        if self._closed or not entry.results or self._clock() < entry.next_read:
            return
        last = entry.results[-1]
        if last.status is not ActionStatus.PROCESSING:
            return
        entry.reads += 1
        try:
            now = _summarized(last.target, self._account.video_job(last.target, patient=False))
        except LibraryError:
            now = last
        if now.status is ActionStatus.UNKNOWN and entry.reads < len(_WAITS_SEC):
            now = last  # it can take a moment to appear
        credits = last.credits if now.credits is None else now.credits
        entry.results[-1] = now.model_copy(update={"credits": credits, "title": now.title or last.title})
        self._plan_next_read(entry)

    def _plan_next_read(self, entry: _Entry) -> None:
        position = -1 if entry.results[-1].ready_at else min(entry.reads, len(_WAITS_SEC) - 1)
        entry.next_read = self._clock() + _WAITS_SEC[position]


def _followed(target: str, receipt: FollowReceipt) -> ActionResult:
    status = ActionStatus.ALREADY_FOLLOWED if receipt.already_following else ActionStatus.FOLLOWED
    return ActionResult(target=target, status=status, title=receipt.channel.title)


def _summarized(target: str, job: VideoJob) -> ActionResult:
    video = job.video or (job.summary.video if job.summary else None)
    return ActionResult(
        target=target,
        status=_JOB_STATUS[job.state],
        title=video.title if video else None,
        code=job.code,
        credits=job.credits,
        ready_at=job.ready_at,
        summary=job.summary,
    )


def _can_be_looked_up(target: str) -> bool:
    """The list of followed channels has handles and ids. An old /c/ or /user/ link is neither."""
    return not target.startswith("https://")


def _log(action: ActionKind, result: ActionResult) -> None:
    """Without the address or the title: what a person follows is theirs."""
    logger.info("%s: %s%s", action.value, result.status.value, f" ({result.code})" if result.code else "")
