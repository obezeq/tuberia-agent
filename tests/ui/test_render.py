import re

import pytest
from ui_samples import ATTACK, brief, brief_with_confidence, evidence

from tuberia_agent.domain.brief import CheckReport, ClaimProblem, Review
from tuberia_agent.domain.evidence import Channel, LibraryInfo, PassageKind, Video
from tuberia_agent.domain.run import StepFinished, StepStarted, Usage
from tuberia_agent.ui.render import (
    LibraryOverview,
    Step,
    brief_html,
    date_label,
    follow,
    library_html,
    problems_html,
    review_html,
    safe_url,
    steps_html,
    time_label,
    usage_label,
)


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


def test_a_broken_video_id_never_becomes_a_link() -> None:
    html = brief_html(brief(cited=(evidence(youtube_id='x" onclick="alert(1)'),)))
    assert "onclick" not in html
    assert "<a " not in html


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
    assert html.count(">Y Combinator<") == 1
    assert "Y Combinator, " not in html
    assert "<details" not in html


def test_review_escapes_and_is_empty_without_claims() -> None:
    html = review_html(brief(claim=ATTACK, cited=(evidence(text=ATTACK, title=ATTACK),)))
    assert "<script" not in html
    assert review_html(brief(sections=False, not_covered=("Prices",))) == ""


def test_brief_shows_the_decision() -> None:
    draft = brief()
    review = Review(
        approved=False, draft_id=draft.draft.draft_id, reviewed_at=draft.created_at, note="Too short <b>"
    )
    html = brief_html(draft.reviewed(review))
    assert "Rejected on 13 December 2026" in html
    assert "Too short &lt;b&gt;" in html


def test_problems_name_each_claim_and_reason() -> None:
    problem = ClaimProblem(claim=ATTACK, evidence_ids=("E1",), reason="The judge found partial support.")
    report = CheckReport(draft_id="d", passed=False, problems=(problem,), checks_left=0)
    html = problems_html(report)
    assert "&lt;script&gt;" in html
    assert "<script" not in html
    assert "The judge found partial support." in html


def test_steps_are_updated_in_place() -> None:
    steps = follow((), StepStarted(step_id="1", tool="search_library", detail="agents"))
    assert steps == (Step("1", "search_library", "agents", None),)
    steps = follow(steps, StepStarted(step_id="2", tool="get_summary", detail="Software"))
    steps = follow(steps, StepFinished(step_id="1", tool="search_library", detail="4 videos", ok=True))
    assert [step.step_id for step in steps] == ["1", "2"]
    assert steps[0].ok is True
    assert steps[0].detail == "agents"
    assert steps[0].found == "4 videos"


def test_steps_read_as_plain_words() -> None:
    html = steps_html(
        (
            Step("1", "search_library", "agents", True, "4 videos"),
            Step("2", "check_brief", "", False, "1 claim failed"),
            Step("3", "save_brief", ATTACK, None),
        )
    )
    assert "Searched the library" in html
    assert "Checked the claims" in html
    assert "did not go through" in html
    assert "Saving the draft" in html
    assert "<script" not in html
    assert "search_library" not in html


def test_library_says_whether_it_is_a_snapshot() -> None:
    videos = (Video(video_id="v", youtube_id="abcdefghijk", title=ATTACK, channel="Vox"),)
    info = LibraryInfo(mode="snapshot", as_of="2026-10-24", channels=(Channel(channel_id="c", title="Vox"),))
    html = library_html(LibraryOverview(info, videos))
    assert "Snapshot" in html
    assert "24 October 2026" in html
    assert "1 video from 1 channel" in html
    assert "<script" not in html
    live = library_html(LibraryOverview(info.model_copy(update={"mode": "live"}), videos))
    assert "Live account" in live
    assert "Snapshot" not in live


def test_usage_says_what_the_cost_covers_and_leaves_out_an_unknown_one() -> None:
    usage = Usage(model_calls=9, tool_calls=1, seconds=48.4)
    assert usage_label(usage) == "9 model calls, 1 tool call, 48 seconds"
    assert usage_label(usage.model_copy(update={"cost_usd": 0.0123})).endswith("$0.0123 (agent model only)")
