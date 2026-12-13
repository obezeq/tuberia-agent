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


@pytest.mark.parametrize(
    "text",
    [
        "Is a sauna a good idea?",
        "Does a nap give a boost?",
        "Can a robot do a backflip?",
        "¿Ayuda a dormir o a adelgazar?",
    ],
)
def test_one_letter_words_do_not_decide(text: str) -> None:
    assert Language.of(text) in (None, Language.ENGLISH, Language.SPANISH)


@pytest.mark.parametrize(
    ("language", "text"),
    [
        (Language.ENGLISH, "Hiring a CTO\nA founder needs a partner.\nA strong CTO ships a product."),
        (Language.ENGLISH, "Los Angeles housing\nNo video covers Los Angeles or Las Vegas rents."),
        (Language.ENGLISH, 'Jev\nCarlos says "el modelo de la empresa" is cheap.'),
        (
            Language.SPANISH,
            "Jev: qué es\nAyuda a decidir o a clasificar. Carlos lo llama modelo generalista.",
        ),
        (Language.ITALIAN, "Batterie\nUna batteria perde capacità a ogni ciclo e a ogni ricarica."),
        (Language.PORTUGUESE, "Baterias\nOs vídeos não falam de baterias de lítio."),
        (Language.FRENCH, "Batteries\nLes vidéos ne parlent pas de la batterie au lithium."),
        (Language.GERMAN, "Batterien\nDie Videos sagen nichts über Batterien."),
    ],
)
def test_a_good_draft_is_not_taken_for_another_language(language: Language, text: str) -> None:
    assert language.is_contradicted_by(text) is None


def test_a_draft_in_another_language_is_noticed() -> None:
    spanish = (
        "Degradación de capacidad de baterías de litio\nLa biblioteca no ofrece evidencia sobre los "
        "mecanismos por los que las baterías pierden capacidad con el tiempo ni sobre "
        "las condiciones que aceleran esa pérdida."
    )
    english = "Control\nKarpathy says that agents need a person to check the work before it is used."

    assert Language.ENGLISH.is_contradicted_by(spanish) is Language.SPANISH
    assert Language.SPANISH.is_contradicted_by(english) is Language.ENGLISH
