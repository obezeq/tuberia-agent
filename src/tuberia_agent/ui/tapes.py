"""The library as bars: one for each video, as long as the video, with a mark at every second that matters."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from html import escape as esc
from itertools import pairwise

from tuberia_agent.connection import NEWEST
from tuberia_agent.domain.brief import Brief
from tuberia_agent.domain.evidence import Evidence, SearchHit, Video
from tuberia_agent.ui.labels import count, date_label, safe_url, time_label
from tuberia_agent.ui.markup import link_html
from tuberia_agent.ui.overview import LibraryOverview
from tuberia_agent.ui.placement import Mark, Slot, place
from tuberia_agent.ui.progress import Step

MOST_BARS = 12
"""A live account can hold hundreds of videos. The bars are there to see the search, not to list them all."""
YOUR_LIBRARY = "Your TuberIA"
_CHAPTER_GAP = 0.35
_PHONE_BAR_PX = 326
_HALF_BAR_PX = 385
_WHOLE_BAR_PX = 820


@dataclass(frozen=True)
class Tape:
    """What a run did with one video."""

    video: Video
    passages: int = 0
    pins: frozenset[int] = frozenset()
    fresh: frozenset[int] = frozenset()
    """The pins of the newest step. Only these move when they appear."""
    read: bool = False
    just_read: bool = False


def tapes(steps: Iterable[Step], *, newest: str | None = None) -> dict[str, Tape]:
    """The videos a run touched, by YouTube id. A summary that was read fills its bar, without pins."""
    found: dict[str, dict[str, Evidence]] = {}
    fresh: dict[str, set[int]] = {}
    read: dict[str, bool] = {}
    videos: dict[str, Video] = {}
    for step in steps:
        for item in step.evidence:
            video = item.passage.video
            key, second = video.youtube_id, item.passage.start_sec
            videos.setdefault(key, video)
            if step.tool == "get_summary":
                read[key] = read.get(key, False) or step.step_id == newest
                continue
            if step.step_id == newest and second is not None and item.evidence_id not in found.get(key, {}):
                fresh.setdefault(key, set()).add(second)
            found.setdefault(key, {})[item.evidence_id] = item
    return {
        key: Tape(
            video=video,
            passages=len(found.get(key, {})),
            pins=_seconds(found.get(key, {}).values()),
            fresh=frozenset(fresh.get(key, ())),
            read=key in read,
            just_read=read.get(key, False),
        )
        for key, video in videos.items()
    }


def _seconds(items: Iterable[Evidence]) -> frozenset[int]:
    return frozenset(item.passage.start_sec for item in items if item.passage.start_sec is not None)


def shown_videos(videos: Sequence[Video], touched: Mapping[str, Tape]) -> list[Video]:
    """The videos that get a bar, in library order. When there are too many, those the run touched stay."""
    known = {video.youtube_id for video in videos}
    every = [*videos, *(tape.video for key, tape in touched.items() if key not in known)]
    room = max(MOST_BARS - sum(video.youtube_id in touched for video in every), 0)
    shown = []
    for video in every:
        if video.youtube_id in touched:
            shown.append(video)
        elif room:
            shown.append(video)
            room -= 1
    return shown


# HTML


def _percent(second: int, duration: int) -> float:
    return min(max(second / duration * 100, 0), 100)


def pipe_html(video: Video, chapters: Sequence[int] = (), pins: str = "") -> str:
    """The bar itself, cut where the chapters change."""
    duration = video.duration_sec
    cuts = [_percent(second, duration) for second in sorted(set(chapters)) if second > 5] if duration else []
    edges = [0.0, *(cut for cut in cuts if cut < 99.5), 100.0]
    parts = [
        f'<i class="tr-seg" style="left:{start:.2f}%;'
        f'width:{max(end - start - (_CHAPTER_GAP if end < 100 else 0), 0.1):.2f}%"></i>'
        for start, end in pairwise(edges)
    ]
    return f'<div class="tr-pipe" aria-hidden="true">{"".join(parts)}{pins}</div>'


def _pins_html(tape: Tape, duration: int | None) -> str:
    if not duration:
        return ""
    rising = {second: turn for turn, second in enumerate(sorted(tape.fresh))}
    return "".join(
        f'<i class="tr-pin{" tr-new" if second in rising else ""}" '
        f'style="left:{_percent(second, duration):.2f}%;--n:{rising.get(second, 0)}"></i>'
        for second in sorted(tape.pins)
    )


def _tape_html(video: Video, tape: Tape | None, chapters: Sequence[int], *, links: bool) -> str:
    title = (
        link_html(video.link(), video.title, css="tr-title", name=f"{video.title}, open on YouTube")
        if links
        else f'<span class="tr-title">{esc(video.title)}</span>'
    )
    length = "" if video.duration_sec is None else time_label(video.duration_sec)
    state, css = f'<span class="tr-sr">Length </span>{length}' if length else "", "idle"
    if tape is not None:
        state, css = count(tape.passages, "passage"), "found"
        if tape.read:
            state, css = "Summary read", "read tr-filling" if tape.just_read else "read"
    pins = _pins_html(tape, video.duration_sec) if tape else ""
    return (
        f'<li class="tr-tape tr-{css}"><div class="tr-tape-head">{title}'
        f'<span class="tr-channel">{esc(video.channel)}</span><span class="tr-state">{state}</span></div>'
        f"{pipe_html(video, chapters, pins)}</li>"
    )


def _tapes_html(overview: LibraryOverview, touched: Mapping[str, Tape], *, links: bool) -> str:
    return "".join(
        _tape_html(
            video,
            touched.get(video.youtube_id),
            overview.chapters.get(video.youtube_id, ()),
            links=links,
        )
        for video in shown_videos(overview.videos, touched)
    )


def library_title(overview: LibraryOverview | None) -> str:
    if overview is None:
        return "The library"
    return YOUR_LIBRARY if overview.info.mode == "live" else "The demo library"


def library_label(overview: LibraryOverview) -> str:
    info, videos = overview.info, len(overview.videos)
    day, channels = date_label(info.as_of), count(len(info.channels), "channel")
    if info.mode != "live":
        return f"Snapshot of {day}: {count(videos, 'video')} from {channels}"
    if videos >= NEWEST:
        return f"Read on {day}: the {videos} newest videos, and {channels}"
    return f"Read on {day}: {count(videos, 'video')} and {channels}"


def library_top_html(overview: LibraryOverview | None) -> str:
    label = esc(library_label(overview)) if overview else ""
    return (
        f'<div class="tr-library-top tr-dark"><h2 id="tr-library-h">{library_title(overview)}</h2>'
        f'<p class="tr-small tr-quiet">{label}</p></div>'
    )


def library_html(
    overview: LibraryOverview,
    touched: Mapping[str, Tape] | None = None,
    *,
    links: bool = True,
    top: bool = True,
) -> str:
    """The dark panel with a bar for each video.

    Leave `links` out while a run is drawn again at every step: the focus of a keyboard would be lost. Leave
    `top` out when the page draws `library_top_html` itself, to put a control beside the title.
    """
    touched = touched or {}
    shown = shown_videos(overview.videos, touched)
    if touched:
        below = (
            '<ul class="tr-key"><li><i class="tr-key-pin"></i>Passage found</li>'
            '<li><i class="tr-key-read"></i>Summary read</li></ul>'
        )
    elif shown:
        cut = ", cut where its chapters change" if overview.chapters else ""
        below = f'<p class="tr-small tr-quiet tr-key">Each bar is one video{cut}.</p>'
    else:
        below = '<p class="tr-quiet">There are no summaries here yet.</p>'
    if len(overview.videos) > len(shown):
        below += f'<p class="tr-small tr-quiet">{_not_drawn(overview, len(shown))}</p>'
    return (
        '<section class="tr-library" aria-labelledby="tr-library-h"><div class="tr-dark">'
        f"{library_top_html(overview) if top else ''}"
        f'<ul class="tr-tapes">{_tapes_html(overview, touched, links=links)}</ul>{below}</div></section>'
    )


def _not_drawn(overview: LibraryOverview, bars: int) -> str:
    if overview.info.mode == "live":
        return f"{bars} videos are drawn. The agent searches your whole library."
    return f"{bars} of {len(overview.videos)} videos are drawn."


def opening_library_html(told: str = "Opening the library") -> str:
    return (
        '<section class="tr-library" aria-label="The library"><div class="tr-dark">'
        f'<p class="tr-quiet">{esc(told)}</p></div></section>'
    )


def your_library_html() -> str:
    """The place of a library that is not connected yet."""
    return (
        f'<section class="tr-library" aria-labelledby="tr-library-h"><div class="tr-dark">'
        f'<div class="tr-library-top"><h2 id="tr-library-h">{YOUR_LIBRARY}</h2></div>'
        '<p class="tr-quiet">Your newest videos appear here when you connect.</p></div></section>'
    )


def no_library_html() -> str:
    return (
        '<section class="tr-library" aria-label="The library"><div class="tr-dark">'
        '<p role="alert"><strong>The library did not answer, so its videos are not shown.</strong> '
        "A run may fail too.</p></div></section>"
    )


# The band of a brief


def searched_html(overview: LibraryOverview, touched: Mapping[str, Tape]) -> str:
    """For a brief without claims: what the agent saw, and nothing in red."""
    passages = sum(tape.passages for tape in touched.values())
    told = (
        f"{count(passages, 'passage')} came closest, marked in white. The agent cited none of them."
        if passages
        else "No passage came close."
    )
    return _band_html(
        "What was searched",
        told,
        f'<ul class="tr-tapes tr-grid">{_tapes_html(overview, touched, links=True)}</ul>',
    )


def moments_band_html(hits: Iterable[SearchHit], chapters: Mapping[str, Sequence[int]]) -> str:
    """A bar for each video of a search, marked where a passage was found. Empty when no second is known."""
    bars = []
    for hit in hits:
        pins = frozenset(passage.start_sec for passage in hit.passages if passage.start_sec is not None)
        if pins and hit.video.duration_sec:
            tape = Tape(hit.video, passages=len(hit.passages), pins=pins)
            bars.append(_tape_html(hit.video, tape, chapters.get(hit.video.youtube_id, ()), links=True))
    if not bars:
        return ""
    return _band_html(
        "Where it comes up",
        "Each bar is one video. White marks a passage that matched.",
        f'<ul class="tr-tapes tr-grid">{"".join(bars)}</ul>',
    )


def cited_html(brief: Brief, chapters: Mapping[str, Sequence[int]], steps: Iterable[Step]) -> str:
    """A bar for each cited video, red at the seconds the brief cites. Empty when no second is known."""
    cited = _cited(brief)
    if not cited:
        return ""
    also: dict[str, set[int]] = {}
    for step in steps:
        for item in step.evidence:
            if item.passage.start_sec is not None:
                also.setdefault(item.passage.video.youtube_id, set()).add(item.passage.start_sec)
    wide = _WHOLE_BAR_PX if len(cited) == 1 else _HALF_BAR_PX
    others = {key: sorted(also.get(key, set()) - rows.keys()) for key, (_, rows) in cited.items()}
    bars = "".join(
        _score_html(video, rows, others[key], chapters.get(key, ()), wide)
        for key, (video, rows) in cited.items()
    )
    grey = "Grey marks the other passages the agent was shown. " if any(others.values()) else ""
    return _band_html(
        "Where it is said",
        f"Red marks the seconds the brief cites. {grey}Choose a time to go to its claim.",
        f'<div class="tr-scores{" tr-two" if len(cited) > 1 else ""}">{bars}</div>',
    )


def _band_html(title: str, told: str, body: str) -> str:
    return (
        '<section class="tr-band" aria-labelledby="tr-band-h"><div class="tr-page tr-dark">'
        f'<h2 id="tr-band-h">{title}</h2><p class="tr-small tr-quiet">{told}</p>{body}</div></section>'
    )


_Rows = dict[int, tuple[str, str]]
"""Second -> the id of the first row that cites it, and the text of that row."""


def _cited(brief: Brief) -> dict[str, tuple[Video, _Rows]]:
    evidence = {item.evidence_id: item.passage for item in brief.evidence}
    uses = [
        (key, f"claim-{number}", claim.text)
        for number, claim in enumerate(brief.draft.claims, 1)
        for key in claim.evidence_ids
    ]
    uses += [
        (key, f"quote-{number}", evidence[key].text)
        for number, key in enumerate(brief.draft.quotes, 1)
        if key in evidence
    ]
    cited: dict[str, tuple[Video, _Rows]] = {}
    for key, row, text in uses:
        passage = evidence.get(key)
        if passage is None or passage.start_sec is None or not passage.video.duration_sec:
            continue
        _, rows = cited.setdefault(passage.video.youtube_id, (passage.video, {}))
        rows.setdefault(passage.start_sec, (row, text))
    return cited


def _score_html(video: Video, rows: _Rows, others: Iterable[int], chapters: Sequence[int], wide: int) -> str:
    duration = video.duration_sec or 1
    seconds = sorted(rows)
    marks = [Mark(_percent(second, duration) / 100, time_label(second)) for second in seconds]
    narrow_slots, wide_slots = place(marks, _PHONE_BAR_PX), place(marks, wide)
    ticks = "".join(f'<i class="tr-tick" style="left:{_percent(s, duration):.2f}%"></i>' for s in others)
    pins = []
    for turn, second in enumerate(seconds):
        row, text = rows[second]
        label, slots = time_label(second), (narrow_slots[turn], wide_slots[turn])
        at = f"left:{_percent(second, duration):.2f}%;--n:{turn};{_slot_css(*slots)}"
        hidden = "".join(
            f" tr-no-{size}" for size, slot in zip(("narrow", "wide"), slots, strict=True) if slot is None
        )
        pins.append(
            f'<i class="tr-rest" style="{at}"></i><a class="tr-at{hidden}" href="#{row}" style="{at}" '
            f'aria-label="{esc(f"{label}, go to: {text}")}">{label}</a>'
        )
    link = safe_url(video.link())
    title = link_html(video.link(), video.title, css="tr-title") if link else esc(video.title)
    tops = ";".join(
        f"--{name}:{max((slot.level for slot in slots if slot), default=0)}"
        for name, slots in (("top", narrow_slots), ("wide-top", wide_slots))
    )
    return (
        f'<div class="tr-score"><div class="tr-stage" style="{tops}">{ticks}{"".join(pins)}</div>'
        f'{pipe_html(video, chapters)}<p class="tr-src"><strong>{title}</strong>'
        f"<span>{esc(video.channel)}, {time_label(duration)}</span></p></div>"
    )


def _slot_css(narrow: Slot | None, wide: Slot | None) -> str:
    narrow, wide = narrow or Slot(0, 0), wide or Slot(0, 0)
    return (
        f"--level:{narrow.level};--shift:{narrow.shift}px;"
        f"--wide-level:{wide.level};--wide-shift:{wide.shift}px"
    )
