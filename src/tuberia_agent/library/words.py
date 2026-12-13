"""Search by words: BM25 over weighted fields, with web-search syntax. Plain Python, no database."""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

# Usual BM25 values: how fast repeated words stop helping, and how much long documents are held back.
_K1 = 1.2
_B = 0.75
_WORD = re.compile(r"[^\W_]+")
_QUERY_PART = re.compile(r'(-?)(?:"([^"]*)"|(\S+))')
# Ignored in a query unless quoted, so a question is not lost because a summary never says "does".
# fmt: off
_COMMON = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "did", "do", "does", "for", "from", "had",
    "has", "have", "how", "in", "is", "it", "its", "of", "on", "or", "that", "the", "their", "this",
    "to", "was", "were", "what", "when", "where", "which", "who", "why", "will", "with", "you", "your",
}
# fmt: on


def tokenize(text: str) -> list[str]:
    """Lowercase words without accents or plural endings. Works for any alphabet."""
    plain = re.sub(r"['’]s\b", "", text.casefold())  # noqa: RUF001
    letters = unicodedata.normalize("NFKD", plain)
    unaccented = "".join(c for c in letters if not unicodedata.combining(c))
    return [_singular(word) for word in _WORD.findall(unicodedata.normalize("NFC", unaccented))]


def _singular(word: str) -> str:
    """Give singular and plural the same form. The form itself need not be a word: movie, movies -> movi."""
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    if len(word) > 3 and word.endswith("ie"):
        return word[:-1]
    if len(word) > 3 and word.endswith("y"):
        return word[:-1] + "i"
    return word


@dataclass(frozen=True)
class _Phrase:
    """Neighbouring words, often just one."""

    tokens: tuple[str, ...]
    excluded: bool

    def is_in(self, text: str) -> bool:
        return f" {' '.join(self.tokens)} " in text


@dataclass(frozen=True)
class Query:
    """Alternatives joined by `or`. Inside one alternative every phrase must hold."""

    alternatives: tuple[tuple[_Phrase, ...], ...]

    @property
    def terms(self) -> set[str]:
        return {t for phrases in self.alternatives for p in phrases if not p.excluded for t in p.tokens}


def parse_query(query: str) -> Query:
    """Read `two words`, `"exact phrase"`, `this or that` and `-without`."""
    alternatives: list[list[_Phrase]] = [[]]
    for minus, quoted, word in _QUERY_PART.findall(query):
        if word.lower() == "or" and not minus:
            alternatives.append([])
            continue
        tokens = tuple(tokenize(quoted or word))
        if tokens and (quoted or minus or not _COMMON.issuperset(tokens)):
            alternatives[-1].append(_Phrase(tokens, excluded=bool(minus)))
    return Query(tuple(tuple(a) for a in alternatives if any(not phrase.excluded for phrase in a)))


@dataclass(frozen=True)
class Field:
    text: str
    weight: float


class WordIndex:
    def __init__(self, documents: Sequence[Sequence[Field]]) -> None:
        tokens = [[(tokenize(field.text), field.weight) for field in fields] for fields in documents]
        self._texts = [[f" {' '.join(words)} " for words, _ in fields] for fields in tokens]
        self._counts = [_weighted_counts(fields) for fields in tokens]
        self._lengths = [sum(counts.values()) for counts in self._counts]
        self._mean_length = sum(self._lengths) / max(len(self._lengths), 1)
        self._documents_with = Counter(word for counts in self._counts for word in counts)

    def search(self, query: str) -> list[int]:
        """Positions of the documents that match, best first."""
        parsed = parse_query(query)
        found = [i for i, texts in enumerate(self._texts) if _matches(parsed, texts)]
        return sorted(found, key=lambda i: (-self._score(parsed.terms, i), i))

    def _score(self, terms: set[str], document: int) -> float:
        counts, total = self._counts[document], len(self._counts)
        held_back = _K1 * (1 - _B + _B * self._lengths[document] / self._mean_length)
        score = 0.0
        for term in sorted(terms & counts.keys()):  # a fixed order, so equal documents get equal scores
            having = self._documents_with[term]
            rarity = math.log(1 + (total - having + 0.5) / (having + 0.5))
            score += rarity * counts[term] * (_K1 + 1) / (counts[term] + held_back)
        return score


def _weighted_counts(fields: Sequence[tuple[list[str], float]]) -> dict[str, float]:
    counts: dict[str, float] = {}
    for words, weight in fields:
        for word in words:
            counts[word] = counts.get(word, 0.0) + weight
    return counts


def _matches(query: Query, texts: Sequence[str]) -> bool:
    return any(
        all(any(phrase.is_in(text) for text in texts) != phrase.excluded for phrase in phrases)
        for phrases in query.alternatives
    )
