"""What a run gives besides a brief, as HTML: one renderer for each kind of answer.

Pure functions. The words of TuberIA are shown as they came, and every text that enters a tag is escaped.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape as esc
from itertools import groupby

from tuberia_agent.domain.answer import (
    AnswerPart,
    ChannelList,
    CitedMoment,
    LatestList,
    LimitTopic,
    MomentList,
    NotAvailable,
    QuickAnswer,
    SummaryView,
)
from tuberia_agent.domain.evidence import Channel, Passage, PassageKind, Video, VideoSummary
from tuberia_agent.research.retrieval import NOT_NAMED
from tuberia_agent.ui.labels import channel_url, count, date_label, time_label
from tuberia_agent.ui.markup import link_html, note_html, points_html, visible
from tuberia_agent.ui.tapes import moments_band_html

Shown = ChannelList | LatestList | SummaryView | MomentList | QuickAnswer
"""The answers that are read. A proposal is decided, and what is not available only needs a sentence."""

Chapters = Mapping[str, Sequence[int]]

_AI_SUMMARY = "AI wrote this summary. Open a time link and listen before you rely on it."


@dataclass(frozen=True)
class _Sheet:
    title: str
    """Plain text."""
    facts: str
    """HTML of the line under the title."""
    body: str
    band: str = ""


def answer_html(
    answer: Shown,
    *,
    question: str,
    run_id: str,
    connected: bool,
    chapters: Chapters | None = None,
    note: str = "",
    made: tuple[str, str] = ("", ""),
) -> str:
    """The whole document. `note` is HTML for its top. `made` is how it was made: a label and its HTML."""
    sheet = _sheet(answer, connected, chapters or {})
    label, steps = made
    how = f'<details class="tr-made"><summary>{esc(label)}</summary>{steps}</details>' if steps else ""
    return visible(
        '<article class="tr-brief tr-answer" aria-labelledby="tr-title"><header class="tr-top">'
        f'<div class="tr-page"><h1 class="tr-head" id="tr-title" tabindex="-1" data-tr-focus="{esc(run_id)}">'
        f"{esc(sheet.title)}</h1>"
        f'<p class="tr-asked">You asked: {esc(question)}</p><p class="tr-status">{sheet.facts}</p>{note}'
        f'</div></header>{sheet.band}<div class="tr-page tr-sheet">{sheet.body}{how}</div></article>'
    )


def _sheet(answer: Shown, connected: bool, chapters: Chapters) -> _Sheet:
    match answer:
        case ChannelList():
            return _channels(answer, connected)
        case LatestList():
            return _latest(answer)
        case SummaryView():
            return _summary(answer.summary)
        case MomentList():
            return _moments(answer, chapters)
        case QuickAnswer():
            return _quick(answer)


def _fact(text: str) -> str:
    return f"<span>{esc(text)}</span>"


def _video_link(video: Video) -> str:
    return link_html(video.link(), video.title, css="tr-name")


def _about(video: Video) -> str:
    """The channel and the length."""
    length = f", {time_label(video.duration_sec)}" if video.duration_sec else ""
    return f"{video.channel}{length}"


# Channels


def _channels(answer: ChannelList, connected: bool) -> _Sheet:
    number, day = count(len(answer.channels), "channel"), date_label(answer.as_of)
    facts = _fact(f"As of {day}")
    if not answer.channels:
        told = "Follow one in TuberIA, or name it here with its @handle or link." if connected else ""
        title = "You do not follow any channel yet" if connected else "The library has no channels"
        return _Sheet(title, facts, f"<p>{told}</p>" if told else "")
    items = "".join(_channel(channel) for channel in answer.channels)
    title = f"You follow {number}" if connected else f"The demo library has {number}"
    return _Sheet(title, facts, f'<ul class="tr-channels">{items}</ul>')


def _channel(channel: Channel) -> str:
    title, url = channel.title, channel_url(channel)
    name = link_html(url, title, css="tr-name") if url else f'<span class="tr-name">{esc(title)}</span>'
    handle = f'<span class="tr-small tr-quiet">{esc(url.rsplit("/", 1)[1])}</span>' if url else ""
    return f"<li>{name}{handle}</li>"


# New videos


def _latest(answer: LatestList) -> _Sheet:
    facts = _fact(f"The last {count(answer.days, 'day')}, up to {date_label(answer.as_of)}")
    if answer.channel:
        facts += _fact(f"Only from {answer.channel}")
    if not answer.items:
        return _Sheet("No new videos", facts, "<p>Ask for more days to look further back.</p>")
    rows = "".join(_latest_row(item) for item in answer.items)
    note = '<p class="tr-small tr-quiet tr-notice">TuberIA wrote these summaries with AI.</p>'
    return _Sheet(count(len(answer.items), "new video"), facts, f"{note}<section>{rows}</section>")


def _latest_row(item: VideoSummary) -> str:
    """The overview, with the key points closed: twenty videos have to fit in one look."""
    overview = next((one.text for one in item.passages if one.kind is PassageKind.OVERVIEW), item.headline)
    points = [one for one in item.passages if one.kind is PassageKind.KEY_POINT]
    said = f'<p class="tr-said">{esc(overview)}</p>' if overview else ""
    if points:
        label = f"<summary>{count(len(points), 'key point')}</summary>"
        said += f'<details class="tr-open">{label}{points_html(points)}</details>'
    return f'<div class="tr-row">{_item_top(item.video)}<div>{said}</div></div>'


def _item_top(video: Video) -> str:
    return (
        f'<div><h2 class="tr-item">{_video_link(video)}</h2>'
        f'<p class="tr-small tr-quiet">{esc(_about(video))}</p></div>'
    )


# One summary


def _summary(summary: VideoSummary) -> _Sheet:
    """The headline, the overview and the key points. The rest is there, and closed."""
    video = summary.video
    overview = next((one for one in summary.passages if one.kind is PassageKind.OVERVIEW), None)
    points = [one for one in summary.passages if one.kind is PassageKind.KEY_POINT]
    rest = [one for one in summary.passages if one is not overview and one.kind is not PassageKind.KEY_POINT]
    facts = f"<strong>{_video_link(video)}</strong>{_fact(_about(video))}"
    body = f'<p class="tr-small tr-quiet tr-notice">{_AI_SUMMARY}</p>'
    if overview:
        body += f'<p class="tr-claim">{esc(overview.text)}</p>'
    if points:
        body += f"<section><h2>Key points</h2>{points_html(points)}</section>"
    if rest:
        more = f"<summary>The rest of the summary</summary>{_rest(rest)}"
        body += f'<details class="tr-made tr-more">{more}</details>'
    return _Sheet(summary.headline or video.title, facts, body)


_REST = {
    PassageKind.QUOTE: "In their words",
    PassageKind.DISAGREEMENT: "Where they disagree",
    PassageKind.OPEN_QUESTION: "Open questions",
}


def _rest(passages: Sequence[Passage]) -> str:
    """The passages in their order. Those that follow each other under one heading share it."""

    def title(passage: Passage) -> str:
        return _REST.get(passage.kind) or passage.heading or ""

    parts = []
    for heading, group in groupby(passages, key=title):
        items = list(group)
        text = points_html(items) if items[0].kind in _REST else _running_text(items)
        parts.append((f"<h3>{esc(heading)}</h3>" if heading else "") + text)
    return "".join(parts)


def _running_text(passages: Sequence[Passage]) -> str:
    """Sentences as the paragraph they were, with a time where it changes."""
    said, before = [], None
    for passage in passages:
        time = "" if passage.start_sec in (None, before) else f" {_time(passage.video, passage.start_sec)}"
        before = passage.start_sec
        said.append(f"{esc(passage.text)}{time}")
    return f'<p class="tr-said">{" ".join(said)}</p>'


def _time(video: Video, second: int | None, *, css: str = "tr-cite") -> str:
    label = "Video" if second is None else time_label(second)
    name = f"{label}, open {video.title} on YouTube in a new tab"
    return link_html(video.link(second), label, css=css, name=name)


# Moments


def _moments(answer: MomentList, chapters: Chapters) -> _Sheet:
    about, found = f"about “{answer.query}”", sum(len(hit.passages) for hit in answer.hits)
    warning = note_html("plain", "", answer.warning) if answer.warning else ""
    if not answer.hits:
        told = "<p>The library may still hold it in other words. Ask again in a different way.</p>"
        return _Sheet(f"Nothing found {about}", "", told + warning)
    rows = "".join(
        f'<div class="tr-row">{_item_top(hit.video)}{points_html(hit.passages)}</div>' for hit in answer.hits
    )
    note = (
        '<p class="tr-small tr-quiet tr-notice">These are search matches from AI-written summaries. '
        "Nobody has checked them.</p>"
    )
    title = f"{count(found, 'moment')} {about}"
    if answer.warning == NOT_NAMED:
        title = f"No summary names “{answer.query}”"
    return _Sheet(
        title,
        _fact(f"In {count(len(answer.hits), 'video')}"),
        f"{warning}{note}<section>{rows}</section>",
        moments_band_html(answer.hits, chapters),
    )


# The answer of TuberIA


def _quick(answer: QuickAnswer) -> _Sheet:
    told = "Ask for a brief when you need each claim checked against its evidence."
    note = note_html("plain", "TuberIA wrote this answer. This agent did not check it.", told)
    left = answer.left_today
    facts = "" if left is None else _fact(f"{count(left, 'question')} left today in your TuberIA")
    moments = {moment.number: moment for moment in answer.moments}
    said = f'<div class="tr-prose">{_parts(answer.parts, moments)}</div>'
    sources = "".join(
        f"<li>{_time(one.video, one.start_sec, css='tr-jump')}"
        f'<p class="tr-src"><strong>{esc(one.video.title)}</strong>'
        f"<span>{esc(one.video.channel)}</span></p></li>"
        for one in answer.moments
    )
    listed = f'<div><h2 class="tr-item">Moments it cites</h2><ul class="tr-proofs">{sources}</ul></div>'
    body = f'{note}<section><div class="tr-row">{said}{listed if sources else ""}</div></section>'
    title = "An answer from TuberIA" if answer.covered else "TuberIA found no answer in your summaries"
    return _Sheet(title, facts, body)


def _parts(parts: Sequence[AnswerPart], moments: Mapping[int, CitedMoment]) -> str:
    """Sentences become paragraphs and lists again."""
    html, sentences, bullets = "", list[str](), list[str]()

    def flush() -> str:
        text = f'<p class="tr-claim">{" ".join(sentences)}</p>' if sentences else ""
        items = "".join(f"<li>{bullet}</li>" for bullet in bullets)
        sentences.clear()
        bullets.clear()
        return text + (f'<ul class="tr-gaps">{items}</ul>' if items else "")

    for part in parts:
        cited = [moments[number] for number in part.cites if number in moments]
        times = "".join(f" {_time(one.video, one.start_sec)}" for one in cited)
        if part.new_paragraph or (sentences if part.bullet else bullets):
            html += flush()
        (bullets if part.bullet else sentences).append(f"{esc(part.text)}{times}")
    return html + flush()


# Not available


_NOT_AVAILABLE = {
    LimitTopic.NEEDS_ACCOUNT: (
        "That needs your own TuberIA",
        "The demo is a fixed copy of a small library. Following channels, summarizing new videos and quick "
        "answers need an account. Here you can look things up and ask for a brief.",
    ),
    LimitTopic.CHANGES_OFF: (
        "This app only reads your TuberIA",
        "Follow channels and summarize new videos in TuberIA itself. Here you can look things up, ask a "
        "quick question and ask for a brief.",
    ),
    LimitTopic.NEEDS_CHANNEL_ADDRESS: (
        "Which channel do you mean?",
        "Two channels can share a name, so this agent does not guess. Write the @handle of the channel, or "
        "paste its YouTube link.",
    ),
    LimitTopic.NEEDS_VIDEO_LINK: (
        "Which video do you mean?",
        "Paste the YouTube link of the video that you want summarized. One video at a time.",
    ),
    LimitTopic.CHANGE_IN_TUBERIA: (
        "You can do that in TuberIA itself",
        "To unfollow, mute, delete or pay, open TuberIA. This agent has no way to do it.",
    ),
}


def not_available_html(answer: NotAvailable, *, question: str, run_id: str) -> str:
    """Why the request stops here, and what to do. Nothing went wrong, so it is not an alert."""
    title, told = _NOT_AVAILABLE[answer.topic]
    names = ", ".join(esc(name) for name in answer.names)
    named = f'<p class="tr-asked">You named: {names}</p>' if names else ""
    return visible(
        f'<h1 class="tr-head" tabindex="-1" data-tr-focus="{esc(run_id)}">{title}</h1>'
        f'<p class="tr-why">{told}</p>{named}'
        f'<p class="tr-asked">You asked: {esc(question)}</p>'
    )
