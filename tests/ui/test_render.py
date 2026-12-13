import re

import pytest
from ui_samples import ATTACK, brief, brief_with_confidence, evidence

from tuberia_agent.domain.brief import CheckReport, ClaimProblem, Review
from tuberia_agent.domain.evidence import PassageKind
from tuberia_agent.domain.language import Language
from tuberia_agent.domain.run import Usage
from tuberia_agent.ui.labels import date_label, language_label, safe_url, time_label, usage_label
from tuberia_agent.ui.render import brief_html, decided_html, decision_html, problems_html, review_html


@pytest.mark.parametrize(("second", "label"), [(0, "0:00"), (754, "12:34"), (3661, "1:01:01")])
def test_time_label(second: int, label: str) -> None:
    assert time_label(second) == label


def test_date_label_keeps_text_it_cannot_read() -> None:
    assert date_label("2026-10-24") == "24 October 2026"
    assert date_label("soon") == "soon"


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "data:text/html,x",
        "//evil.test",
        "https://",
        'https://a.test/"onclick=',
        "ftp://a.test",
        "",
    ],
)
def test_only_plain_web_links_are_safe(url: str) -> None:
    assert safe_url(url) is None


def test_claim_links_to_the_second_in_the_video() -> None:
    html = brief_html(brief())
    assert 'href="https://www.youtube.com/watch?v=LCEmiRjPEtQ&amp;t=754s"' in html
    assert "12:34" in html
    assert 'rel="noopener noreferrer"' in html


def test_claim_without_a_time_links_to_the_video() -> None:
    html = brief_html(brief(cited=(evidence(start_sec=None),)))
    assert 'href="https://www.youtube.com/watch?v=LCEmiRjPEtQ"' in html
    assert "Video" in html


def test_everything_from_the_model_and_the_library_is_escaped() -> None:
    cited = (evidence(text=ATTACK, title=ATTACK),)
    html = brief_html(
        brief(claim=ATTACK, cited=cited, not_covered=(ATTACK,), question=ATTACK, title=ATTACK),
        trace_url="javascript:alert(1)",
    )
    assert "<script" not in html
    assert "javascript:" not in html
    assert html.count("&lt;script&gt;") >= 6


def test_the_text_says_its_language_to_a_screen_reader() -> None:
    html = brief_html(brief(), language=Language.SPANISH)
    assert '<span lang="es">People must verify the work.</span>' in html
    assert "Written in 🇪🇸 Español" in html
    assert language_label(Language.PORTUGUESE) == "🇧🇷 Português"


def test_a_broken_video_id_never_becomes_a_link() -> None:
    html = brief_html(brief(cited=(evidence(youtube_id='x" onclick="alert(1)'),)))
    assert "onclick" not in html
    assert "youtube.com" not in html
    assert "_blank" not in html


def test_quotation_marks_only_for_verified_words() -> None:
    def shown(**kwargs: bool) -> str:
        quote = evidence(2, text="the decade of agents", kind=PassageKind.QUOTE, **kwargs)
        return brief_html(brief(cited=(evidence(), quote), quotes=("E2",)))

    assert "“the decade of agents”" in shown(verified=True)
    unchecked = shown()
    assert "“the decade of agents”" not in unchecked
    assert "wording not verified" in unchecked
    assert "translated" in shown(translated=True)


def test_brief_names_the_judge_and_warns_about_the_sources() -> None:
    html = brief_html(brief(), trace_url="https://cloud.langfuse.com/t/1")
    assert "test-judge" in html
    assert "0.93" in html
    assert "summaries written by AI" in html
    assert 'href="https://cloud.langfuse.com/t/1"' in html


def test_brief_without_claims_says_what_is_missing() -> None:
    html = brief_html(brief(sections=False, not_covered=("How batteries age",)))
    assert "How batteries age" in html
    assert "no claims to check" in html
    assert "What the agent did not find" in html
    assert "library does not cover" not in html


def test_brief_says_an_agent_wrote_it_and_what_was_not_checked() -> None:
    html = brief_html(brief())
    assert "An AI agent wrote this brief" in html
    assert "The title, the headings and any list of what was not found were not checked" in html


def shown_claims(html: str) -> list[str]:
    return re.findall(r"Claim \d+", html)


def test_review_starts_with_the_least_certain_claims() -> None:
    draft = brief_with_confidence(0.95, 0.81, 0.99, 0.88, 0.9)
    assert shown_claims(review_html(draft)) == ["Claim 2", "Claim 4", "Claim 5"]
    assert shown_claims(brief_html(draft)) == [f"Claim {n}" for n in range(1, 6)]


def test_review_puts_a_claim_without_confidence_first() -> None:
    assert shown_claims(review_html(brief_with_confidence(0.81, None)))[0] == "Claim 2"


def test_review_shows_the_evidence_in_the_open_with_its_moment() -> None:
    html = review_html(brief_with_confidence(0.81))
    assert "The summary sentence." in html
    assert "&amp;t=754s" in html
    assert "confidence 0.81" in html
    assert "<details open>" in html, "nobody has to look for the evidence of the weakest claim"


def test_review_escapes_and_is_empty_without_claims() -> None:
    html = review_html(brief(claim=ATTACK, cited=(evidence(text=ATTACK, title=ATTACK),)))
    assert "<script" not in html
    assert review_html(brief(sections=False, not_covered=("Prices",))) == ""


def test_brief_shows_the_decision() -> None:
    draft = brief()
    review = Review(
        approved=False, draft_id=draft.draft.draft_id, reviewed_at=draft.created_at, note="Too short <b>"
    )
    reviewed = draft.reviewed(review)
    html = brief_html(reviewed)
    assert "Rejected on 13 December 2026" in html
    assert "Go to your decision" in brief_html(draft)
    assert "Go to your decision" not in html
    for part in (html, decided_html(reviewed)):
        assert "Too short &lt;b&gt;" in part
    assert decided_html(draft) == ""
    assert "Least certain" in decision_html(draft)
    assert "Least certain" not in decision_html(reviewed)


def test_problems_name_each_claim_and_reason() -> None:
    problem = ClaimProblem(claim=ATTACK, evidence_ids=("E1",), reason="The judge found partial support.")
    report = CheckReport(draft_id="d", passed=False, problems=(problem,), checks_left=0)
    html = problems_html(report)
    assert "&lt;script&gt;" in html
    assert "<script" not in html
    assert "The judge found partial support." in html
    assert "The summary sentence." not in html
    assert "The summary sentence." in problems_html(report, {"E1": evidence()})


def test_a_reason_for_the_agent_is_not_presented_as_one_for_the_reader() -> None:
    advice = "Remove this claim or cite evidence that states it."
    reason = f'{advice}\nE1 says "The summary sentence."'
    problem = ClaimProblem(claim="Agents never fail.", evidence_ids=("E1",), reason=reason)
    verdicts = brief().report.verdicts
    report = CheckReport(draft_id="d", passed=False, problems=(problem,), verdicts=verdicts, checks_left=0)
    html = problems_html(report, {"E1": evidence()})
    assert f"The agent was told: {advice}" in html
    assert html.count("The summary sentence.") == 1, "the passage stands below with its video and its time"
    assert "The summary sentence." in problems_html(report), "the page did not see the passage"
    assert "1 of 1 claim did not hold" in html


def test_problems_found_before_the_judge_are_not_called_claims() -> None:
    """The whole brief and a quote can fail too."""
    problem = ClaimProblem(claim="The whole brief", evidence_ids=(), reason="Search at least 2 times.")
    html = problems_html(CheckReport(draft_id="d", passed=False, problems=(problem,), checks_left=0))
    assert "The check found 1 problem" in html
    assert "did not hold" not in html


def test_passages_of_one_video_name_it_once() -> None:
    cited = (evidence(1), evidence(2, start_sec=800, text="A second sentence."))
    html = brief_html(brief(cited=cited)).split("<h2>Oversight</h2>")[1].split("</details>")[0]
    assert html.count("<strong>Software is changing</strong>") == 1
    assert "Evidence from “Software is changing”" in html


def test_usage_says_what_the_cost_covers_and_leaves_out_an_unknown_one() -> None:
    usage = Usage(model_calls=9, tool_calls=1, seconds=48.4)
    assert usage_label(usage) == "9 model calls, 1 tool call, 48 seconds"
    assert usage_label(usage.model_copy(update={"cost_usd": 0.0123})).endswith("$0.0123 (agent model only)")
