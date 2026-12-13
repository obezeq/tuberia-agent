"""One stored video summary, in the shapes of the TuberIA contract.

What the library does not know (publish dates, YouTube channel ids, handles, categories) is null or
`other`, never invented.
"""

import datetime as dt
import textwrap
from collections.abc import Iterable
from uuid import NAMESPACE_URL, uuid5

from tuberia_agent.data.bronze import BronzeVideo
from tuberia_agent.data.gold import deep_link
from tuberia_agent.data.text import cited_spans, split_sentences, strip_moments
from tuberia_agent.library import contract
from tuberia_agent.library.words import Field, tokenize

_SNIPPET_CHARS = 200


def stable_id(kind: str, name: str) -> str:
    """Ids are opaque in the contract. Ours are stable, so a saved brief keeps pointing at its video."""
    return str(uuid5(NAMESPACE_URL, f"tuberia-research/{kind}/{name}"))


def channel_ref(title: str) -> contract.ChannelRef:
    return contract.ChannelRef(id=stable_id("channel", title), title=title)


def added_at(video: BronzeVideo) -> dt.datetime:
    return dt.datetime.combine(video.summary_date, dt.time(), dt.UTC)


def video_card(video: BronzeVideo) -> contract.VideoCard:
    return contract.VideoCard(
        id=stable_id("video", video.video_id),
        youtube_video_id=video.video_id,
        title=video.title,
        url=video.url,
        channel=channel_ref(video.channel),
        thumbnail_url=f"https://i.ytimg.com/vi/{video.video_id}/hqdefault.jpg",
        duration_sec=video.duration_sec,
    )


def compact_summary(video: BronzeVideo) -> contract.CompactSummary:
    return contract.CompactSummary(
        video_id=stable_id("video", video.video_id),
        youtube_video_id=video.video_id,
        title=video.title,
        url=video.url,
        channel_title=video.channel,
        duration_sec=video.duration_sec,
        headline=video.headline,
        tldr=video.tldr,
        key_points=tuple(
            contract.LinkedPoint(
                text=strip_moments(point.text), url=deep_link(video.video_id, point.start_sec)
            )
            for point in video.takeaways
        ),
        topics=tuple(video.topics),
    )


def summary(video: BronzeVideo, *, full: bool) -> contract.Summary:
    points = tuple(
        contract.KeyPoint(text=strip_moments(point.text), start_sec=point.start_sec)
        for point in video.takeaways
    )
    body = _body(video)
    compact_words = _count_words([video.headline, video.tldr, *(point.text for point in points)])
    return contract.Summary(
        id=stable_id("summary", video.video_id),
        video_id=stable_id("video", video.video_id),
        language=video.language,
        headline=video.headline,
        tldr=video.tldr,
        key_points=points,
        quotes=tuple(
            contract.Quote(
                text=quote.text,
                start_sec=quote.start_sec,
                speaker=quote.speaker,
                # A translated or tidied quote is not what was said word for word.
                verified=quote.verified and quote.verbatim,
            )
            for quote in video.quotes
        ),
        details=_details(body) if full else None,
        topics=tuple(video.topics),
        reading_time_sec=_reading_time(compact_words + body.word_count),
        compact_reading_time_sec=_reading_time(compact_words),
        created_at=added_at(video).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        body=body if full else None,
    )


def _body(video: BronzeVideo) -> contract.SummaryBody:
    sections = tuple(
        contract.Section(
            heading=section.heading,
            start_sec=section.start_sec,
            blocks=tuple(
                contract.Block(
                    lead=block.heading and block.heading.rstrip(".:"),
                    sentences=tuple(
                        contract.Sentence(text=text, refs=tuple(moments[:2]))
                        for text, moments in cited_spans(block.text, block.moments or [section.start_sec])
                    ),
                )
                for block in section.blocks
            ),
        )
        for section in video.sections
    )
    starts = [section.start_sec for section in sections]
    body = contract.SummaryBody(
        organization="video_order" if starts == sorted(starts) else "thematic",
        sections=sections,
        disagreements=tuple(
            contract.Disagreement(
                topic=item.topic,
                positions=tuple(
                    contract.Position(speaker=p.speaker, position=strip_moments(p.position))
                    for p in item.positions
                ),
                resolved=item.resolved,
                start_sec=item.start_sec,
            )
            for item in video.disagreements
        ),
        open_questions=tuple(
            contract.Remark(text=strip_moments(item.text), speaker=item.speaker, start_sec=item.start_sec)
            for item in video.open_questions
        ),
        timeline=tuple(contract.TimelineEntry(start_sec=c.start_sec, title=c.title) for c in video.chapters),
    )
    return body.model_copy(update={"word_count": _count_words(_texts(body))})


def _texts(body: contract.SummaryBody) -> list[str]:
    """Every sentence of the detailed summary."""
    return [
        *(s.text for section in body.sections for block in section.blocks for s in block.sentences),
        *(position.position for item in body.disagreements for position in item.positions),
        *(item.text for item in body.open_questions),
    ]


def _details(body: contract.SummaryBody) -> str:
    """The sections as Markdown."""
    parts: list[str] = []
    for section in body.sections:
        parts.append(f"## {section.heading}")
        for block in section.blocks:
            lead = f"**{block.lead}.** " if block.lead else ""
            parts.append(lead + " ".join(sentence.text for sentence in block.sentences))
    return "\n\n".join(parts)


def search_fields(video: BronzeVideo) -> list[Field]:
    """What word search reads. The weights follow the contract: the shorter the text, the more it counts."""
    body = _body(video)
    headings = [section.heading or "" for section in body.sections]
    leads = [block.lead or "" for section in body.sections for block in section.blocks]
    chapters = [text for chapter in video.chapters for text in (chapter.title, chapter.gist or "")]
    weighted = {
        1.0: [video.headline, video.tldr, *video.topics],
        0.5: [video.title],
        0.4: [strip_moments(point.text) for point in video.takeaways],
        0.2: [quote.text for quote in video.quotes],
        0.1: [*headings, *leads, *_texts(body), *chapters],
    }
    return [Field(text, weight) for weight, texts in weighted.items() for text in texts if text]


def snippet(video: BronzeVideo, terms: set[str]) -> str:
    """The sentence that holds most of the words searched. Never a quote: a snippet is not marked as one."""
    sentences = [
        *split_sentences(video.tldr),
        *(strip_moments(point.text) for point in video.takeaways),
        *(sentence for text in _texts(_body(video)) for sentence in split_sentences(text)),
    ]
    best = max(sentences, key=lambda sentence: len(terms.intersection(tokenize(sentence))))
    return textwrap.shorten(best, _SNIPPET_CHARS, placeholder=" …")


def _count_words(texts: Iterable[str]) -> int:
    return sum(len(text.split()) for text in texts)


def _reading_time(words: int) -> int:
    return round(words / 4)  # 240 words a minute


def clock(second: int) -> str:
    minutes, seconds = divmod(second, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"
