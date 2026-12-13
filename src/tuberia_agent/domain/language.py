"""The languages a brief can be written in: the ones TuberIA writes summaries in."""

import re
from enum import StrEnum
from typing import Self


class Language(StrEnum):
    ENGLISH = "en"
    SPANISH = "es"
    PORTUGUESE = "pt-BR"
    FRENCH = "fr"
    GERMAN = "de"
    ITALIAN = "it"

    @property
    def english_name(self) -> str:
        return _NAMES[self][0]

    @property
    def native_name(self) -> str:
        return _NAMES[self][1]

    @property
    def flag(self) -> str:
        """One country that speaks it. Some systems draw it as letters, so always add the name."""
        return _NAMES[self][2]

    @classmethod
    def from_locale(cls, locale: str | None) -> Self | None:
        """`es-MX` is Spanish, `pt-PT` is Portuguese. None for a language we do not write."""
        spoken = re.split(r"[-_]", locale or "")[0].casefold()
        return next((language for language in cls if language.split("-")[0] == spoken), None)

    @classmethod
    def of(cls, text: str) -> Self | None:
        """The language of a text, by its most common words. None when it is too short or not clear."""
        scores = _scores(text)
        first, second = sorted(scores, key=lambda language: scores[language], reverse=True)[:2]
        return cls(first) if scores[first] >= 1.5 and scores[first] >= 1.5 * scores[second] else None

    def is_contradicted_by(self, text: str) -> Self | None:
        """The other language a text is clearly in. Needs more proof than `of`."""
        scores = _scores(text)
        first = max(scores, key=lambda language: scores[language])
        clear = scores[first] >= 2.5 and scores[first] >= 2.5 * scores[self]
        return type(self)(first) if clear else None


def _scores(text: str) -> dict["Language", float]:
    # Words with a capital are left out: names such as "Los Angeles" say nothing about the language.
    words = [word for word in re.findall(r"[^\W\d_]+", text) if word in _WEIGHT]
    return {
        language: sum(_WEIGHT[word] for word in words if word in common)
        for language, common in _COMMON.items()
    }


_NAMES = {
    Language.ENGLISH: ("English", "English", "🇬🇧"),
    Language.SPANISH: ("Spanish", "Español", "🇪🇸"),
    Language.PORTUGUESE: ("Brazilian Portuguese", "Português", "🇧🇷"),
    Language.FRENCH: ("French", "Français", "🇫🇷"),
    Language.GERMAN: ("German", "Deutsch", "🇩🇪"),
    Language.ITALIAN: ("Italian", "Italiano", "🇮🇹"),
}

# No one-letter words: `a` and `o` mean something in several of these languages.
_COMMON = {
    language: frozenset(words.split())
    for language, words in {
        Language.ENGLISH: """
            the and of to in is it that for with are was what how do does not from by as
            which on or an be can when why his her they this""",
        Language.SPANISH: """
            el la los las de del que en un una es por con para no se su como más qué cómo ni
            sobre son al lo está esta puede cuando pero""",
        Language.PORTUGUESE: """
            os as de do da que em um uma por com para não se como mais dos das no na são ao
            ou pode quando mas seu sua isso""",
        Language.FRENCH: """
            le la les de des du que et en un une est par avec pour ne pas se sa dans il qui
            sur au sont ou ce cette peut quand mais""",
        Language.GERMAN: """
            der die das und in ist zu den mit von für nicht ein eine auf sich des dem im wie
            was sind oder kann wenn aber aus bei""",
        Language.ITALIAN: """
            il lo la gli di del della che un una per con non si su come più le nel dei sono
            al può quando ma sulla delle""",
    }.items()
}
# Related languages share words such as `de` and `que`, so a word counts less the more languages use it.
_WEIGHT = {
    word: 1 / sum(word in common for common in _COMMON.values())
    for word in frozenset().union(*_COMMON.values())
}
