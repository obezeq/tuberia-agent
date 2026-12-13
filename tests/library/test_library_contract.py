"""`McpLibrary` must behave the same on the in-process snapshot and on a server behind HTTP and a key."""

import datetime as dt
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from library_fakes import BREAD, BRIDGES, ROME, SNAPSHOT_DATE, TopicEmbedder, http_server, snapshot

from tuberia_agent.domain.evidence import PassageKind
from tuberia_agent.library.client import McpLibrary, live_target
from tuberia_agent.library.server import create_server
from tuberia_agent.ports import Library, LibraryError


@pytest.fixture(scope="module", params=["in_process", "http_with_key"])
def library(request: pytest.FixtureRequest) -> Iterator[Library]:
    server = create_server(snapshot(TopicEmbedder()))
    if request.param == "in_process":
        with McpLibrary(server, mode="snapshot", as_of=SNAPSHOT_DATE) as library:
            yield library
        return
    server.auth = StaticTokenVerifier(tokens={"test-key": {"client_id": "test", "scopes": []}})
    app = server.http_app(stateless_http=True, json_response=True)  # how the live server answers
    with (
        http_server(app) as url,
        McpLibrary(live_target(f"{url}/mcp", "test-key"), mode="live", as_of=SNAPSHOT_DATE) as library,
    ):
        yield library


def test_info_names_the_library_and_its_channels(library: Library) -> None:
    info = library.info()
    assert info.mode in {"snapshot", "live"}
    assert info.as_of == "2026-10-24"
    assert [channel.title for channel in info.channels] == ["Talk Channel", "Bridge Channel"]


def test_moments_come_grouped_by_video_best_first(library: Library) -> None:
    best = library.search_moments("bridge")[0]
    assert best.video.youtube_id == BRIDGES
    assert [passage.start_sec for passage in best.passages] == [10, 200]
    assert best.passages[0].heading == "Arches work by compression"
    assert best.passages[0].link == f"https://www.youtube.com/watch?v={BRIDGES}&t=10s"


def test_words_come_with_the_passage_that_matched_first(library: Library) -> None:
    [hit] = library.search_summaries("weight compression")
    assert (hit.passages[0].kind, hit.passages[0].start_sec) == (PassageKind.KEY_POINT, 12)
    assert [passage.kind for passage in hit.passages[1:]] == [PassageKind.OVERVIEW]


def test_a_channel_id_from_info_filters_a_search(library: Library) -> None:
    talk = library.info().channels[0]
    assert library.search_summaries("bridge", channel=talk.channel_id) == []
    assert {hit.video.channel for hit in library.search_moments("bridge", channel=talk.channel_id)} == {
        talk.title
    }


def test_summary_passages_are_citable(library: Library) -> None:
    summary = library.get_summary(BRIDGES)
    kinds = {passage.kind for passage in summary.passages}
    assert kinds == set(PassageKind) - {PassageKind.CHAPTER}
    sentence = next(passage for passage in summary.passages if passage.text == "Steel pulls.")
    assert (sentence.start_sec, sentence.heading) == (95, "Arches work by compression: Load")
    assert [p.verified for p in summary.passages if p.kind is PassageKind.QUOTE] == [True, False, False]


def test_compact_summary_keeps_the_key_points_and_quotes(library: Library) -> None:
    kinds = {passage.kind for passage in library.get_summary(BRIDGES, detail="compact").passages}
    assert kinds == {PassageKind.OVERVIEW, PassageKind.KEY_POINT, PassageKind.QUOTE}


def test_latest_counts_days_back_from_the_library_date(library: Library) -> None:
    assert [video.youtube_id for video in library.latest(days=3)] == [ROME, BRIDGES]
    assert [video.youtube_id for video in library.latest(days=90)] == [ROME, BRIDGES, BREAD]
    assert [video.youtube_id for video in library.latest(days=90, limit=1)] == [ROME]


@pytest.mark.parametrize(
    ("video", "code"), [("missing0000", "VIDEO_NOT_FOUND"), ("x" * 2049, "VALIDATION_FAILED")]
)
def test_errors_keep_their_code(library: Library, video: str, code: str) -> None:
    with pytest.raises(LibraryError) as caught:
        library.get_summary(video)
    assert caught.value.code == code


def test_one_session_serves_parallel_calls(library: Library) -> None:
    with ThreadPoolExecutor(4) as pool:
        found = list(pool.map(library.get_summary, [BRIDGES, ROME, BREAD] * 4))
    assert [summary.video.youtube_id for summary in found] == [BRIDGES, ROME, BREAD] * 4


def test_a_library_must_be_opened() -> None:
    with pytest.raises(ValueError, match="Open the library first"):
        McpLibrary(create_server(snapshot()), mode="snapshot", as_of=dt.date(2026, 1, 1)).info()
