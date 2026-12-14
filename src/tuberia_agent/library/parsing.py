"""Contract results -> domain types. Every passage the agent may cite is made here."""

import re
from collections.abc import Iterator

from tuberia_agent.domain.evidence import Channel, Passage, PassageKind, SearchHit, Video, VideoSummary
from tuberia_agent.library import contract
from tuberia_agent.ports import LibraryError

_LINK_SECOND = re.compile(r"[?&]t=(\d+)")


def channel(item: contract.FollowedChannel) -> Channel:
    return Channel(
        channel_id=item.id,
        title=item.title,
        youtube_id=item.youtube_channel_id,
        handle=item.handle,
        url=item.url,
    )


def moment_hits(result: contract.MomentSearchResult) -> list[SearchHit]:
    """One hit per video, in the order its best moment was found."""
    videos: dict[str, Video] = {}
    passages: dict[str, list[Passage]] = {}
    for hit in result.hits:
        video = videos.setdefault(hit.video.id, _video(hit.video))
        passages.setdefault(hit.video.id, []).append(
            Passage(
                video=video,
                text=hit.snippet,
                kind=PassageKind.SUMMARY,
                start_sec=hit.moment.start_sec,
                heading=hit.heading,
            )
        )
    return [SearchHit(video=video, passages=tuple(passages[key])) for key, video in videos.items()]


def summary_hit(item: contract.FoundSummary) -> SearchHit:
    """The passage that matched comes first, then the rest of the short summary."""
    video, passages = listed_video(item), _short_passages(item)
    # The snippet has no second of its own. When it is cut from a passage that has one, show that passage.
    words = item.snippet.removesuffix("…").strip()
    source = next((passage for passage in passages if words in passage.text), None)
    matched = source or Passage(video=video, text=item.snippet, kind=PassageKind.SUMMARY)
    return SearchHit(video=video, passages=(matched, *(p for p in passages if p is not source)))


def listed_summary(item: contract.CompactSummary) -> VideoSummary:
    return VideoSummary(
        video=listed_video(item), headline=item.headline, passages=tuple(_short_passages(item))
    )


def _short_passages(item: contract.CompactSummary) -> list[Passage]:
    video = listed_video(item)
    points = (
        Passage(video=video, text=point.text, kind=PassageKind.KEY_POINT, start_sec=_second(point.url))
        for point in item.key_points
    )
    return [Passage(video=video, text=item.tldr, kind=PassageKind.OVERVIEW), *points]


def listed_video(item: contract.CompactSummary) -> Video:
    return Video(
        video_id=item.video_id,
        youtube_id=item.youtube_video_id,
        title=item.title,
        channel=item.channel_title,
        duration_sec=item.duration_sec,
    )


def video_summary(answer: contract.SummaryAnswer) -> VideoSummary:
    if answer.summary is None:
        note = answer.wait.note if answer.wait else f"Its state is {answer.summary_state}."
        raise LibraryError("SUMMARY_NOT_READY", f"This video has no readable summary. {note}")
    video = _video(answer.video)
    return VideoSummary(
        video=video,
        headline=answer.summary.headline,
        passages=tuple(_summary_passages(video, answer.summary)),
    )


def _video(card: contract.VideoCard) -> Video:
    return Video(
        video_id=card.id,
        youtube_id=card.youtube_video_id,
        title=card.title,
        channel=card.channel.title,
        duration_sec=card.duration_sec,
    )


def _second(url: str) -> int | None:
    match = _LINK_SECOND.search(url)
    return int(match[1]) if match else None


def _whole(second: float | None) -> int | None:
    return None if second is None else int(second)


def _summary_passages(video: Video, summary: contract.Summary) -> Iterator[Passage]:
    yield Passage(video=video, text=summary.tldr, kind=PassageKind.OVERVIEW)
    for point in summary.key_points:
        yield Passage(
            video=video, text=point.text, kind=PassageKind.KEY_POINT, start_sec=_whole(point.start_sec)
        )
    if summary.body:
        yield from _body_passages(video, summary.body)
    for quote in summary.quotes:
        yield Passage(
            video=video,
            text=quote.text,
            kind=PassageKind.QUOTE,
            start_sec=_whole(quote.start_sec),
            speaker=quote.speaker,
            verified=quote.verified is True,
            translated=isinstance(quote, contract.TranslatedQuote),
        )


def _body_passages(video: Video, body: contract.SummaryBody) -> Iterator[Passage]:
    """The detailed summary. The timeline is left out: a chapter title alone supports no claim."""
    if body.intro:
        yield Passage(video=video, text=body.intro, kind=PassageKind.OVERVIEW)
    for section in body.sections:
        for block in section.blocks:
            heading = ": ".join(part for part in (section.heading, block.lead) if part) or None
            for part in (*block.sentences, *block.items):
                lead = part.lead if isinstance(part, contract.ListItem) else None
                yield Passage(
                    video=video,
                    text=f"{lead}: {part.text}" if lead else part.text,
                    kind=PassageKind.SUMMARY,
                    start_sec=part.refs[0] if part.refs else section.start_sec,
                    heading=heading,
                )
    for heading, remarks in (("Advice", body.advice), ("Prediction", body.predictions)):
        for remark in remarks:
            yield _remark(video, remark, PassageKind.SUMMARY, heading)
    for story in body.stories:
        yield _remark(video, story, PassageKind.SUMMARY, story.title)
    for topic in body.other_topics:
        yield Passage(video=video, text=topic.text, kind=PassageKind.SUMMARY, start_sec=topic.start_sec)
    for item in body.disagreements:
        yield Passage(
            video=video,
            text=" ".join(f"{position.speaker}: {position.position}" for position in item.positions),
            kind=PassageKind.DISAGREEMENT,
            start_sec=item.start_sec,
            heading=item.topic,
        )
    for question in body.open_questions:
        yield _remark(video, question, PassageKind.OPEN_QUESTION, None)


def _remark(video: Video, remark: contract.Remark, kind: PassageKind, heading: str | None) -> Passage:
    return Passage(
        video=video,
        text=remark.text,
        kind=kind,
        start_sec=remark.start_sec,
        heading=heading,
        speaker=remark.speaker,
    )
