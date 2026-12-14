"""One search over the library: by meaning and by words, merged by rank."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import chain

from tuberia_agent.domain.evidence import Passage, SearchHit, Video
from tuberia_agent.ports import Library, LibraryError

RRF_K = 60
NOT_NAMED = (
    "No summary uses these words. These passages are the nearest in meaning, and may be about something else."
)


@dataclass(frozen=True)
class SearchResult:
    hits: tuple[SearchHit, ...]
    warning: str | None = None
    """Set when the results are weaker than usual, and why."""


def search_library(
    library: Library,
    query: str,
    keywords: Sequence[str] = (),
    channel: str | None = None,
    *,
    max_videos: int = 8,
    max_passages: int = 5,
) -> SearchResult:
    """Run both searches. One may fail; when both do, the error of the word search is raised."""
    by_meaning, by_words, warning = _search(library, query, keywords, channel)
    return SearchResult(_merge([by_meaning, by_words], max_videos, max_passages), warning)


def find_moments(
    library: Library,
    query: str,
    keywords: Sequence[str] = (),
    channel: str | None = None,
    *,
    max_videos: int = 8,
    max_passages: int = 5,
    max_near: int = 2,
) -> SearchResult:
    """Where something is said, for a person who reads the list as it is.

    Search by meaning always returns its nearest passages, even when nothing is near. An agent that reads them
    can tell, a list can not. So the words decide which videos belong, and meaning finds the moment in them.
    """
    by_meaning, by_words, warning = _search(library, query, keywords, channel)
    merged = _merge([by_meaning, by_words], len(by_meaning) + len(by_words), max_passages)
    named = {hit.video.video_id for hit in by_words}
    if named:
        return SearchResult(tuple(hit for hit in merged if hit.video.video_id in named)[:max_videos], warning)
    if warning:
        return SearchResult(merged[:max_videos], warning)
    return SearchResult(merged[:max_near], NOT_NAMED if merged else None)


def _search(
    library: Library, query: str, keywords: Sequence[str], channel: str | None
) -> tuple[list[SearchHit], list[SearchHit], str | None]:
    warning: str | None = None
    by_meaning: list[SearchHit] = []
    try:
        by_meaning = library.search_moments(query, channel=channel)
    except LibraryError as error:
        warning = f"Search by meaning failed ({error.code}). These results come from word search only."
    try:
        by_words = library.search_summaries(word_query(query, keywords), channel=channel)
    except LibraryError as error:
        if warning is not None:
            raise
        by_words = []
        warning = f"Word search failed ({error.code}). These results come from search by meaning only."
    return by_meaning, by_words, warning


def word_query(query: str, keywords: Sequence[str]) -> str:
    """Join keywords as alternatives. Bare words would all have to match, which finds almost nothing."""
    terms = [" ".join(keyword.replace('"', " ").split()) for keyword in keywords]
    return " or ".join(term if term.isalnum() else f'"{term}"' for term in terms if term) or query


def _merge(rankings: list[list[SearchHit]], max_videos: int, max_passages: int) -> tuple[SearchHit, ...]:
    """Reciprocal rank fusion. Scores are not comparable between the searches, positions are.

    Inside a video the passages of the first ranking come first. That is the search by meaning, because a
    word match often starts with a general passage that has no second. docs/evaluation.md has the numbers.
    """
    points: defaultdict[str, float] = defaultdict(float)
    videos: dict[str, Video] = {}
    passages: defaultdict[str, list[tuple[Passage, ...]]] = defaultdict(list)
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            key = hit.video.video_id
            points[key] += 1 / (RRF_K + rank)
            videos.setdefault(key, hit.video)
            passages[key].append(hit.passages)
    best = sorted(points, key=lambda key: points[key], reverse=True)[:max_videos]
    return tuple(
        SearchHit(video=videos[key], passages=_distinct(passages[key])[:max_passages]) for key in best
    )


def _distinct(groups: Iterable[tuple[Passage, ...]]) -> tuple[Passage, ...]:
    distinct: dict[tuple[int | None, str], Passage] = {}
    for passage in chain.from_iterable(groups):
        distinct.setdefault((passage.start_sec, passage.text), passage)
    return tuple(distinct.values())
