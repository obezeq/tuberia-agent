"""Cut summary text into cited spans and size-limited pieces.

Some summaries write their moments inside the text, as `[95]` or `[95] [130]`, in seconds.
"""

import re

_MOMENT = re.compile(r"\[(\d+)\]")
_MOMENT_WITH_SPACE = re.compile(r"\s*\[\d+\]")
# A sentence ends at . ! or ? (plus closing quotes and any moments) before a capital, a digit or the end.
_SENTENCE_END = re.compile(r"[.!?][\"”’)]*(?:\s*\[\d+\])*(?=\s+[\"“‘(]?[A-Z0-9]|\s*$)")  # noqa: RUF001
_ABBREVIATION = re.compile(r"(?:^|[\s(.])(?:[A-Z]|St|Dr|Mr|Mrs|Ms|Jr|Sr|vs|No)\.$")
_CLAUSE_END = re.compile(r"(?<=[;:,])\s+")


def strip_moments(text: str) -> str:
    """Remove the numeric moment marks and the space before them."""
    return _MOMENT_WITH_SPACE.sub("", text).strip()


def split_sentences(text: str) -> list[str]:
    """Split at sentence ends, keeping moment marks with the sentence they follow."""
    sentences: list[str] = []
    start = 0
    for match in _SENTENCE_END.finditer(text):
        is_last = not text[match.end() :].strip()
        if not is_last and _ABBREVIATION.search(text[start : match.start() + 1]):
            continue
        sentences.append(text[start : match.end()].strip())
        start = match.end()
    if rest := text[start:].strip():
        sentences.append(rest)
    return sentences


def cited_spans(text: str, fallback: list[int]) -> list[tuple[str, list[int]]]:
    """Group sentences up to each citation, so every span carries the moments that support it.

    Text after the last citation joins the last span. Text with no citation at all gets `fallback`.
    """
    spans: list[tuple[list[str], list[int]]] = []
    waiting: list[str] = []
    for sentence in split_sentences(text):
        waiting.append(strip_moments(sentence))
        if moments := [int(second) for second in _MOMENT.findall(sentence)]:
            spans.append((waiting, moments))
            waiting = []
    if waiting and spans:
        spans[-1][0].extend(waiting)
    elif waiting:
        spans.append((waiting, list(fallback)))
    return [(" ".join(sentences), moments) for sentences, moments in spans]


def split_to_size(text: str, max_chars: int) -> list[str]:
    """Pack whole sentences into pieces of at most `max_chars`.

    A sentence that is too long on its own is cut at a clause, and only then between words.
    """
    units: list[str] = []
    for sentence in split_sentences(text):
        if len(sentence) <= max_chars:
            units.append(sentence)
            continue
        for clause in _CLAUSE_END.split(sentence):
            units.extend([clause] if len(clause) <= max_chars else clause.split())
    return _pack(units, max_chars)


def _pack(units: list[str], max_chars: int) -> list[str]:
    pieces: list[str] = []
    for unit in units:
        if pieces and len(pieces[-1]) + 1 + len(unit) <= max_chars:
            pieces[-1] = f"{pieces[-1]} {unit}"
        else:
            pieces.append(unit)
    return pieces
