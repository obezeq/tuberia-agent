from ui_samples import brief, evidence

from tuberia_agent.domain.evidence import PassageKind
from tuberia_agent.ui.export import file_name, to_markdown


def test_document_has_claims_links_evidence_and_the_judge() -> None:
    text = to_markdown(brief(not_covered=("Prices",)))
    assert text.startswith("# Working with agents\n")
    assert "## Oversight" in text
    assert "[12:34](https://www.youtube.com/watch?v=LCEmiRjPEtQ&t=754s)" in text
    assert "The summary sentence." in text
    assert "summaries written by AI" in text
    assert "test-judge" in text
    assert "Draft, not reviewed" in text
    assert "Prices" in text


def test_untrusted_text_cannot_add_markup_or_links() -> None:
    attack = "# Big\n\n[click](javascript:x) <img src=x> https://evil.test www.evil.test"
    text = to_markdown(brief(claim=attack, cited=(evidence(text=attack, title=attack),), title=attack))
    assert "[click]" not in text
    assert "<img" not in text
    assert "https://evil" not in text
    assert "www.evil" not in text
    assert "\n# Big" not in text


def test_the_file_opens_by_saying_an_ai_wrote_it() -> None:
    lines = to_markdown(brief(), model="openai/gpt-6-luna").splitlines()
    assert lines[2] == "**AI-generated** by openai/gpt-6-luna on 13 December 2026"
    assert "An AI agent wrote this brief" in "\n".join(lines)


def test_an_unknown_model_is_left_out_not_guessed() -> None:
    assert to_markdown(brief()).splitlines()[2] == "**AI-generated** on 13 December 2026"


def test_missing_answers_are_the_agents_not_a_fact_about_the_library() -> None:
    text = to_markdown(brief(not_covered=("Prices",)))
    assert "## What the agent did not find" in text
    assert "library does not cover" not in text


def test_an_unverified_quote_has_no_quotation_marks() -> None:
    quote = evidence(2, text="the decade of agents", kind=PassageKind.QUOTE)
    text = to_markdown(brief(cited=(evidence(), quote), quotes=("E2",)))
    assert "“the decade" not in text


def test_a_scripted_replay_is_labelled_in_the_file() -> None:
    text = to_markdown(brief(), model="some-model", scripted=True)
    assert "Scripted replay" in text
    assert "AI-generated" not in text
    assert "An AI agent wrote" not in text


def test_file_name_is_plain() -> None:
    assert file_name(brief(title="Informe: ¿Qué es JEV?/..")) == "informe-que-es-jev.md"
    assert file_name(brief(title="¿?")) == "brief.md"
