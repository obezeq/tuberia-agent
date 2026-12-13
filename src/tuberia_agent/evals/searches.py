"""The three searches that are compared: by words, by meaning, and both merged as the agent gets them."""

import re
from collections.abc import Callable, Mapping, Sequence

from tuberia_agent.domain.evidence import SearchHit
from tuberia_agent.evals.retrieval import TOLERANCE_SEC, Question, Retriever, rank
from tuberia_agent.ports import Library
from tuberia_agent.research.retrieval import search_library, word_query

MAX_KEYWORDS = 3

Keywords = Callable[[str], list[str]]


def longest_words(question: str) -> list[str]:
    """Stands in for the agent, which picks up to three keywords itself. Long words often carry the topic."""
    words = dict.fromkeys(re.findall(r"[^\W_]+", question))
    return sorted(words, key=len, reverse=True)[:MAX_KEYWORDS]


def names_first(question: str) -> list[str]:
    """Words with a capital letter after the first word, then the longest of the rest."""
    words = list(dict.fromkeys(re.findall(r"[^\W_]+", question)))
    names = [word for word in words[1:] if word != word.lower()]
    return [*names, *(word for word in longest_words(question) if word not in names)][:MAX_KEYWORDS]


def searches(library: Library, keywords: Keywords = names_first) -> Mapping[str, Retriever]:
    def by_words(question: str) -> Sequence[SearchHit]:
        return library.search_summaries(word_query(question, keywords(question)))

    def by_meaning(question: str) -> Sequence[SearchHit]:
        return library.search_moments(question)

    def merged(question: str) -> Sequence[SearchHit]:
        return search_library(library, question, keywords(question)).hits

    return {"words": by_words, "meaning": by_meaning, "merged": merged}


def reachable(library: Library, questions: Sequence[Question], tolerance_sec: int = TOLERANCE_SEC) -> int:
    """How many questions have a passage near the right second at all. No search can do better on moments."""
    summaries = {q.youtube_id: library.get_summary(q.youtube_id) for q in questions}

    def exists(question: Question) -> bool:
        summary = summaries[question.youtube_id]
        hit = SearchHit(video=summary.video, passages=summary.passages)
        return rank(question, [hit], tolerance_sec).moment is not None

    return sum(map(exists, questions))
