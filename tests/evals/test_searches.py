from eval_fakes import hit

from tuberia_agent.domain.evidence import SearchHit
from tuberia_agent.evals.searches import longest_words, names_first, searches


class FakeLibrary:
    def __init__(self) -> None:
        self.word_queries: list[str] = []

    def search_moments(self, query: str, *, channel: str | None = None, limit: int = 20) -> list[SearchHit]:
        return [hit("meaning", 1), hit("both", 1)]

    def search_summaries(self, query: str, *, channel: str | None = None, limit: int = 25) -> list[SearchHit]:
        self.word_queries.append(query)
        return [hit("both", 1), hit("words", 1)]


def test_keywords_are_the_longest_words() -> None:
    assert longest_words("How hot should the oven be before baking?") == ["should", "before", "baking"]


def test_names_come_before_long_words() -> None:
    assert names_first("What did Truman decide about the GPT-5 thing?") == ["Truman", "GPT", "decide"]


def test_the_merged_search_is_the_one_the_agent_uses() -> None:
    library = FakeLibrary()
    found = {
        name: [h.video.youtube_id for h in search("Why is bread gummy?")]
        for name, search in searches(library).items()  # type: ignore[arg-type]
    }

    assert found["words"] == ["both", "words"]
    assert found["meaning"] == ["meaning", "both"]
    assert found["merged"][0] == "both"
    assert library.word_queries == ["bread or gummy or Why"] * 2
