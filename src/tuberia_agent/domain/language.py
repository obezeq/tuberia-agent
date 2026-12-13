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
        words = [word for word in re.findall(r"[^\W\d_]+", text.casefold()) if word in _WEIGHT]
        scores = {
            language: sum(_WEIGHT[word] for word in words if word in common)
            for language, common in _COMMON.items()
        }
        first, second = sorted(scores, key=lambda language: scores[language], reverse=True)[:2]
        return cls(first) if scores[first] >= 1.5 and scores[first] >= 1.5 * scores[second] else None


_NAMES = {
    Language.ENGLISH: ("English", "English", "🇬🇧"),
    Language.SPANISH: ("Spanish", "Español", "🇪🇸"),
    Language.PORTUGUESE: ("Brazilian Portuguese", "Português", "🇧🇷"),
    Language.FRENCH: ("French", "Français", "🇫🇷"),
    Language.GERMAN: ("German", "Deutsch", "🇩🇪"),
    Language.ITALIAN: ("Italian", "Italiano", "🇮🇹"),
}

_COMMON = {
    language: frozenset(words.split())
    for language, words in {
        Language.ENGLISH: "the and of to in is that it for with are was what how do not from by as which",
        Language.SPANISH: "el la los las de del que y en un una es por con para no se su como más qué",
        Language.PORTUGUESE: "o a os as de do da que e em um uma é por com para não se como mais dos no na",
        Language.FRENCH: "le la les de des du que et en un une est par avec pour ne pas se sa dans il qui",
        Language.GERMAN: "der die das und in ist zu den mit von für nicht ein eine auf sich des dem im",
        Language.ITALIAN: "il lo la gli di del della che e in un una è per con non si su come più i le nel",
    }.items()
}
# Related languages share words such as `de` and `que`, so a word counts less the more languages use it.
_WEIGHT = {
    word: 1 / sum(word in common for common in _COMMON.values())
    for word in frozenset().union(*_COMMON.values())
}
