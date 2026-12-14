"""Domain values as short texts. Nothing here returns HTML, so the Markdown export uses it too."""

import re
from datetime import UTC, date, datetime
from urllib.parse import urlsplit

from tuberia_agent.domain.brief import Brief, BriefStatus, Claim, Verdict
from tuberia_agent.domain.evidence import Channel, Passage, PassageKind
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Usage

AI_NOTICE = (
    "An AI agent wrote this brief from summaries written by AI, not from the videos themselves. "
    "Open a time link and listen before you rely on a claim."
)
NOT_FOUND_HEADING = "What the agent did not find"

_YOUTUBE = "https://www.youtube.com/"
_HANDLE = re.compile(r"@?([A-Za-z0-9._-]{3,30})")
_CHANNEL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")

_UNSAFE_IN_URL = re.compile(r"[\s<>\"'()\\\x00-\x1f]")


def time_label(second: int) -> str:
    minutes, seconds = divmod(second, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def date_label(value: str | date) -> str:
    try:
        day = date.fromisoformat(value[:10]) if isinstance(value, str) else value
    except ValueError:
        return str(value)
    return f"{day.day} {day:%B %Y}"


def time_of_day_label(value: str) -> str:
    """An ISO moment in words. The time zone is said, because the server does not know the visitor's."""
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return value
    moment = moment.astimezone(UTC) if moment.tzinfo else moment.replace(tzinfo=UTC)
    return f"{date_label(moment.date())} at {moment:%H:%M} UTC"


def count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def language_label(language: Language) -> str:
    """The name is always there: some systems draw a flag as two letters."""
    return f"{language.flag} {language.native_name}"


def usage_label(usage: Usage) -> str:
    parts = [
        count(usage.model_calls, "model call"),
        count(usage.tool_calls, "tool call"),
        count(round(usage.seconds), "second"),
    ]
    if usage.cost_usd is not None:
        parts.append(f"${usage.cost_usd:.4f} (agent model only)")
    return ", ".join(parts)


def safe_url(url: str) -> str | None:
    """The address if it is a plain http(s) link, otherwise None."""
    if _UNSAFE_IN_URL.search(url):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    return url if parts.scheme in ("http", "https") and parts.netloc else None


def address_url(address: str) -> str | None:
    """The page of an address in its standard form: a @handle, a channel id, or a link to YouTube."""
    if address.startswith("@") and _HANDLE.fullmatch(address):
        return f"{_YOUTUBE}{address}"
    if _CHANNEL_ID.fullmatch(address):
        return f"{_YOUTUBE}channel/{address}"
    return safe_url(address) if address.startswith(_YOUTUBE) else None


def channel_url(channel: Channel) -> str | None:
    """Made here from the handle or the id. The address that came with the channel is not used."""
    handle = _HANDLE.fullmatch(channel.handle or "")
    return address_url(f"@{handle[1]}") if handle else address_url(channel.youtube_id or "")


def moment_label(passage: Passage) -> str:
    return "Video" if passage.start_sec is None else time_label(passage.start_sec)


def exact_words(passage: Passage) -> bool:
    return passage.kind is PassageKind.QUOTE and passage.verified and not passage.translated


def passage_text(passage: Passage) -> str:
    """Quotation marks are a promise that the words are exact, so only verified quotes get them."""
    return f"“{passage.text}”" if exact_words(passage) else passage.text


def passage_kind(passage: Passage) -> str:
    if passage.kind is not PassageKind.QUOTE:
        return "AI-written summary"
    speaker = f" from {passage.speaker}" if passage.speaker else ""
    if passage.translated:
        return f"Quote{speaker}, translated"
    return f"Quote{speaker}" if passage.verified else f"Quote{speaker}, wording not verified"


def verdict_label(verdict: Verdict) -> str:
    sure = "" if verdict.confidence is None else f", confidence {verdict.confidence:.2f}"
    return f"Judge model: {verdict.support.value}{sure}"


def check_label(brief: Brief) -> str:
    claims, verdicts = brief.draft.claims, brief.report.verdicts
    if not claims:
        return "This brief has no claims to check."
    judges = ", ".join(sorted({verdict.judge for verdict in verdicts})) or "code rules only, no judge"
    result = "passed" if brief.report.passed else "did not pass"
    return (
        f"{count(len(claims), 'claim')} {result} the check against the evidence. Checked by {judges}. "
        "The title, the headings and any list of what was not found were not checked."
    )


def status_label(brief: Brief) -> str:
    if brief.review is None:
        return "Draft, not reviewed"
    verb = "Approved" if brief.status is BriefStatus.APPROVED else "Rejected"
    return f"{verb} on {date_label(brief.review.reviewed_at.date())}"


def claims_with_verdicts(brief: Brief) -> dict[int, Verdict]:
    """Verdicts by claim position. Empty when they do not line up one to one."""
    verdicts = brief.report.verdicts
    return dict(enumerate(verdicts)) if len(verdicts) == len(brief.draft.claims) else {}


def least_certain(brief: Brief) -> list[tuple[Claim, Verdict]]:
    """Claims from the lowest confidence up. One without a figure is the least certain of all."""
    claims = brief.draft.claims
    judged = [(claims[position], verdict) for position, verdict in claims_with_verdicts(brief).items()]
    return sorted(judged, key=lambda pair: -1 if pair[1].confidence is None else pair[1].confidence)


# The permissions of a key, with the names that the settings page of TuberIA shows.
READ_CHANNELS = "Read followed channels"
READ_SUMMARIES = "Read summaries and ask about them"
FOLLOW_CHANNELS = "Follow and unfollow channels"
SUMMARIZE_VIDEOS = "Summarize videos (uses allowance)"
