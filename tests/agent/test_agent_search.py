import pytest
from agent_fakes import FakeLibrary, passage, video

from tuberia_agent.domain.evidence import SearchHit
from tuberia_agent.ports import LibraryError
from tuberia_agent.research.retrieval import NOT_NAMED, find_moments, search_library, word_query


def hit(name: str, *texts: str) -> SearchHit:
    return SearchHit(video=video(name), passages=tuple(passage(video(name), text) for text in texts))


def test_videos_are_merged_by_rank_so_agreement_wins() -> None:
    library = FakeLibrary(moments=[hit("a", "1"), hit("b", "2")], words=[hit("c", "3"), hit("b", "4")])

    result = search_library(library, "why do we nap")

    assert [h.video.video_id for h in result.hits] == ["b", "a", "c"]
    assert [p.text for p in result.hits[0].passages] == ["2", "4"]
    assert result.warning is None


def test_both_searches_run_with_the_channel_and_words_go_out_as_alternatives() -> None:
    library = FakeLibrary()

    search_library(library, "why do we nap", ["power nap", "caffeine"], "Sleep Lab")

    assert library.queries == [
        ("moments", "why do we nap", "Sleep Lab"),
        ("words", '"power nap" or caffeine', "Sleep Lab"),
    ]


@pytest.mark.parametrize(
    ("keywords", "sent"),
    [
        ((), "the question"),
        (("  ", '"'), "the question"),
        (('say "hi"',), '"say hi"'),
        (("-nap",), '"-nap"'),
    ],
)
def test_keywords_can_not_break_the_search_syntax(keywords: tuple[str, ...], sent: str) -> None:
    assert word_query("the question", keywords) == sent


def test_without_meaning_search_it_continues_with_words_and_says_so() -> None:
    library = FakeLibrary(moments=LibraryError("SERVICE_UNAVAILABLE", "off"), words=[hit("a", "1")])

    result = search_library(library, "naps")

    assert [h.video.video_id for h in result.hits] == ["a"]
    assert result.warning is not None
    assert "word" in result.warning


def test_when_both_searches_fail_the_error_reaches_the_caller() -> None:
    error = LibraryError("CHANNEL_NOT_FOUND", "No such channel.")

    with pytest.raises(LibraryError, match="CHANNEL_NOT_FOUND"):
        search_library(FakeLibrary(moments=error, words=error), "naps")


def test_results_are_capped_per_call_and_per_video() -> None:
    many = [hit(f"v{n}", *(f"{n}-{m}" for m in range(9))) for n in range(12)]

    result = search_library(FakeLibrary(moments=many), "naps", max_videos=8, max_passages=4)

    assert len(result.hits) == 8
    assert {len(h.passages) for h in result.hits} == {4}


def test_passages_found_by_meaning_come_first_and_word_matches_fill_the_rest() -> None:
    library = FakeLibrary(moments=[hit("a", "m1", "m2")], words=[hit("a", "w1", "m1", "w2", "w3")])

    [merged] = search_library(library, "naps", max_passages=4).hits

    assert [p.text for p in merged.passages] == ["m1", "m2", "w1", "w2"]


def test_a_list_of_moments_leaves_out_videos_that_are_only_near_in_meaning() -> None:
    library = FakeLibrary(moments=[hit("stocks", "1"), hit("physics", "2")], words=[hit("physics", "3")])

    result = find_moments(library, "dark energy", ["dark energy"])

    assert [h.video.video_id for h in result.hits] == ["physics"]
    assert [p.text for p in result.hits[0].passages] == ["2", "3"]
    assert result.warning is None


def test_when_no_summary_uses_the_words_the_list_says_so() -> None:
    library = FakeLibrary(moments=[hit("stocks", "1")], words=[])

    result = find_moments(library, "lithium", ["lithium"])

    assert [h.video.video_id for h in result.hits] == ["stocks"]
    assert result.warning == NOT_NAMED


def test_an_empty_list_needs_no_warning() -> None:
    assert find_moments(FakeLibrary(), "lithium").warning is None


def test_videos_that_are_only_near_are_few() -> None:
    near = [hit(name, "1") for name in ("a", "b", "c", "d")]

    assert len(find_moments(FakeLibrary(moments=near), "Elon Musk", ["Elon Musk"]).hits) == 2
