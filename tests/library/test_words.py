"""Word search: folding, web-search syntax and ranking."""

import pytest

from tuberia_agent.library.words import Field, WordIndex, parse_query, tokenize


def index(*documents: dict[str, str]) -> WordIndex:
    weights = {"tldr": 1.0, "details": 0.1}
    return WordIndex([[Field(text, weights[name]) for name, text in doc.items()] for doc in documents])


@pytest.mark.parametrize(
    ("text", "tokens"),
    [
        ("Café CANCIÓN", ["cafe", "cancion"]),
        ("agents agent", ["agent", "agent"]),
        ("batteries battery", ["batteri", "batteri"]),
        ("movies movie", ["movi", "movi"]),
        ("class is AI's 10^15", ["class", "is", "ai", "10", "15"]),
        ("Straße Москва 東京", ["strasse", "москва", "東京"]),
    ],
)
def test_tokens_ignore_case_accents_and_plurals(text: str, tokens: list[str]) -> None:
    assert tokenize(text) == tokens


def test_plain_words_must_all_be_present() -> None:
    words = index({"tldr": "Cell prices fell"}, {"tldr": "Cell biology"}, {"tldr": "Prices rose"})
    assert words.search("cell prices") == [0]


def test_or_joins_alternatives_and_a_minus_excludes() -> None:
    words = index({"tldr": "solar power"}, {"tldr": "wind power"}, {"tldr": "coal power"})
    assert sorted(words.search("solar or wind")) == [0, 1]
    assert sorted(words.search("power -coal")) == [0, 1]


def test_quotes_and_hyphens_ask_for_neighbouring_words() -> None:
    words = index({"tldr": "a dark matter halo"}, {"tldr": "matter in the dark"}, {"tldr": "hard tech"})
    assert words.search('"dark matter"') == [0]
    assert sorted(words.search("dark matter")) == [0, 1]
    assert words.search("hard-tech") == [2]


def test_a_phrase_does_not_run_across_two_fields() -> None:
    assert index({"tldr": "it is dark", "details": "matter falls"}).search('"dark matter"') == []


def test_common_words_do_not_decide_the_result() -> None:
    assert index({"tldr": "Arches carry load"}).search("what is the load of arches") == [0]


@pytest.mark.parametrize("query", ["the of", "-power", "!!", '""', "or"])
def test_a_query_without_a_word_to_look_for_finds_nothing(query: str) -> None:
    assert index({"tldr": "the power of wind"}).search(query) == []


def test_a_short_summary_outranks_a_mention_in_the_details() -> None:
    words = index(
        {"tldr": "Bread and time", "details": "Taxes are mentioned once"},
        {"tldr": "Taxes paid for the state", "details": "Bread and time"},
    )
    assert words.search("taxes") == [1, 0]


def test_a_rare_word_counts_more_than_a_common_one() -> None:
    words = index({"tldr": "model model model"}, {"tldr": "model jev"}, {"tldr": "model model"})
    assert words.search("model or jev")[0] == 1


def test_query_terms_are_the_wanted_words_only() -> None:
    assert parse_query('"dark matter" -halo or energy').terms == {"dark", "matter", "energi"}
