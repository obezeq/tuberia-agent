from tuberia_agent.data.text import cited_spans, split_to_size, strip_moments


def test_a_span_ends_where_its_citation_ends() -> None:
    text = "Stone resists pressure. An arch uses that [10]. Steel also pulls [95] [130]."

    assert cited_spans(text, fallback=[0]) == [
        ("Stone resists pressure. An arch uses that.", [10]),
        ("Steel also pulls.", [95, 130]),
    ]


def test_citations_after_the_full_stop_belong_to_the_sentence_before() -> None:
    assert cited_spans("Mix it. Let it rest. [0] [31] Then bake. [62]", fallback=[0]) == [
        ("Mix it. Let it rest.", [0, 31]),
        ("Then bake.", [62]),
    ]


def test_text_after_the_last_citation_keeps_the_last_moment() -> None:
    assert cited_spans("It opened [5]. It closed.", fallback=[0]) == [("It opened. It closed.", [5])]


def test_text_without_citations_uses_the_fallback() -> None:
    assert cited_spans("One. Two.", fallback=[7, 9]) == [("One. Two.", [7, 9])]


def test_abbreviations_and_bracketed_words_do_not_split() -> None:
    text = "St. Paul met A.J.P. Taylor and PHASEONE[big] in the U.S. Senate [4]."

    assert cited_spans(text, fallback=[0]) == [
        ("St. Paul met A.J.P. Taylor and PHASEONE[big] in the U.S. Senate.", [4])
    ]


def test_strip_moments_removes_only_numeric_marks() -> None:
    assert strip_moments("Unknown [935], says [big] one [1] [2].") == "Unknown, says [big] one."


def test_split_to_size_keeps_whole_sentences() -> None:
    assert split_to_size("First one here. Second one here. Third.", 32) == [
        "First one here. Second one here.",
        "Third.",
    ]


def test_split_to_size_cuts_a_sentence_that_is_too_long_at_a_clause_or_word() -> None:
    parts = split_to_size("alpha beta gamma; delta epsilon zeta eta theta iota", 20)

    assert all(len(part) <= 20 for part in parts)
    assert " ".join(parts) == "alpha beta gamma; delta epsilon zeta eta theta iota"
    assert parts[0] == "alpha beta gamma;"
