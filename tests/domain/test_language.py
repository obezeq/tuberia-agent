import pytest

from tuberia_agent.domain.language import Language


@pytest.mark.parametrize(
    ("locale", "language"),
    [
        ("es-MX", Language.SPANISH),
        ("pt-PT", Language.PORTUGUESE),
        ("EN_us", Language.ENGLISH),
        ("ja-JP", None),
        ("", None),
        (None, None),
    ],
)
def test_a_browser_locale_gives_a_language_we_write(locale: str | None, language: Language | None) -> None:
    assert Language.from_locale(locale) is language


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("Karpathy says that agents need a person to check the work before it is used.", Language.ENGLISH),
        (
            "Karpathy sostiene que los agentes necesitan supervisión y que la autonomía llegará.",
            Language.SPANISH,
        ),
        (
            "Karpathy afirma que os agentes precisam de supervisão e que a autonomia não chegou.",
            Language.PORTUGUESE,
        ),
        (
            "Karpathy affirme que les agents ont besoin d'une supervision et que ce n'est pas résolu.",
            Language.FRENCH,
        ),
        (
            "Karpathy sagt, dass die Agenten Aufsicht brauchen und das Problem nicht gelöst ist.",
            Language.GERMAN,
        ),
        (
            "Karpathy dice che gli agenti hanno bisogno di controllo e che il problema non è risolto.",
            Language.ITALIAN,
        ),
    ],
)
def test_a_sentence_shows_its_language(text: str, language: Language) -> None:
    assert Language.of(text) is language


@pytest.mark.parametrize("text", ["", "Jev", "Jev: 0.0046", "Andrej Karpathy"])
def test_an_unclear_text_has_no_language(text: str) -> None:
    assert Language.of(text) is None


def test_every_language_can_be_shown() -> None:
    assert [f"{language.flag} {language.native_name}" for language in Language][:2] == [
        "🇬🇧 English",
        "🇪🇸 Español",
    ]
