"""What a person reads before and after they confirm a change."""

import pytest
from ui_samples import ATTACK

from tuberia_agent.domain.action import ActionKind, ActionResult, ActionStatus, Proposal
from tuberia_agent.ui.action_texts import proposal_html, results_html, what_is_left

S = ActionStatus
LINK = "https://www.youtube.com/watch?v=Ab3dEf6hIj9"
CODES = (
    "INSUFFICIENT_SCOPE",
    "PLAN_LIMIT_REACHED",
    "INSUFFICIENT_CREDITS",
    "FEATURE_NOT_IN_PLAN",
    "RESOURCE_OVER_PLAN_LIMIT",
    "COST_GUARD_PAUSED",
    "CONCURRENT_JOB_LIMIT",
    "API_KEY_INVALID",
    "RATE_LIMITED",
    "CHANNEL_NOT_FOUND",
    "INVALID_CHANNEL_INPUT",
    "UNSUPPORTED_HOST",
    "NOT_A_VIDEO_URL",
    "INVALID_VIDEO_URL",
    "VIDEO_TOO_LONG",
    "VIDEO_NOT_SUMMARIZABLE",
)


def follow(*targets: str, left_out: tuple[str, ...] = ()) -> Proposal:
    return Proposal(run_id="r1", action=ActionKind.FOLLOW, targets=targets, left_out=left_out)


SUMMARIZE = Proposal(run_id="r1", action=ActionKind.SUMMARIZE, targets=(LINK,))


def told(proposal: Proposal, *results: ActionResult) -> str:
    return results_html(proposal, results, question="q")


def test_the_person_sees_the_exact_addresses_and_what_follows() -> None:
    html = proposal_html(follow("@clay", "UC" + "a" * 22, left_out=("Veritasium",)), question="my question")
    assert "Follow 2 channels?" in html
    assert 'href="https://www.youtube.com/@clay"' in html
    assert f"https://www.youtube.com/channel/UC{'a' * 22}</a>" in html
    assert "every new video from these channels" in html
    assert "1 credit" in html
    assert "cannot be undone here" in html
    assert "Not included: Veritasium" in html
    assert "You asked: my question" in html


def test_a_video_says_its_cost() -> None:
    html = proposal_html(SUMMARIZE, question="q")
    assert "Summarize this video?" in html
    assert f">{LINK}</a>" in html
    assert "1 credit, plus 1 for each started hour after the first" in html
    assert "cannot be undone here" in html


def test_each_result_is_said_by_itself() -> None:
    proposal = follow("@a", "@b", "@c", "@d")
    html = told(
        proposal,
        ActionResult(target="@a", status=S.FOLLOWED, title="Clay"),
        ActionResult(target="@b", status=S.ALREADY_FOLLOWED, title="Boats"),
        ActionResult(target="@c", status=S.NOT_FOUND, code="CHANNEL_NOT_FOUND"),
        ActionResult(target="@d", status=S.UNKNOWN),
    )
    assert "2 of 4 channels followed" in html
    assert html.count("<li") == 4
    assert "Clay" in html
    assert "You already followed it" in html
    assert "no channel at this address" in html
    assert "Look in TuberIA before you try again" in html


@pytest.mark.parametrize(
    ("statuses", "title"),
    [
        ((S.FOLLOWED,), "You follow this channel now"),
        ((S.FOLLOWED, S.ALREADY_FOLLOWED), "You follow these 2 channels now"),
        ((S.REFUSED, S.NOT_TRIED), "No channel was followed"),
        ((S.UNKNOWN, S.NOT_TRIED), "TuberIA gave no clear answer"),
    ],
)
def test_the_title_never_says_more_than_the_results(statuses: tuple[S, ...], title: str) -> None:
    targets = [f"@name{place}" for place in range(len(statuses))]
    results = [ActionResult(target=t, status=s) for t, s in zip(targets, statuses, strict=True)]
    assert title in told(follow(*targets), *results)


@pytest.mark.parametrize(
    ("status", "title"),
    [
        (S.READY, "The summary is ready"),
        (S.PROCESSING, "TuberIA is summarizing the video"),
        (S.NOT_FOUND, "The video was not summarized"),
        (S.REFUSED, "The video was not summarized"),
        (S.NOT_TRIED, "The video was not summarized"),
        (S.UNKNOWN, "TuberIA gave no clear answer"),
    ],
)
def test_a_video_has_a_title_for_every_status(status: S, title: str) -> None:
    assert title in told(SUMMARIZE, ActionResult(target=LINK, status=status))


@pytest.mark.parametrize("code", CODES)
def test_every_known_code_has_plain_words(code: str) -> None:
    plain = told(SUMMARIZE, ActionResult(target=LINK, status=S.REFUSED))
    html = told(SUMMARIZE, ActionResult(target=LINK, status=S.REFUSED, code=code))
    assert html != plain
    assert code not in html


def test_what_may_have_worked_is_not_marked_as_a_failure() -> None:
    html = told(
        follow("@aaa", "@bbb", "@ccc"),
        ActionResult(target="@aaa", status=S.UNKNOWN),
        ActionResult(target="@bbb", status=S.NOT_TRIED),
        ActionResult(target="@ccc", status=S.REFUSED),
    )
    assert html.count('class="tr-unsure"') == 2
    assert html.count('class="tr-not"') == 1


def test_an_unknown_code_is_not_shown() -> None:
    assert "SOMETHING" not in told(
        follow("@aaa"), ActionResult(target="@aaa", status=S.REFUSED, code="SOMETHING")
    )


@pytest.mark.parametrize(
    ("proposal", "permission"),
    [(follow("@aaa"), "Follow and unfollow channels"), (SUMMARIZE, "Summarize videos (uses allowance)")],
)
def test_a_missing_permission_is_named(proposal: Proposal, permission: str) -> None:
    html = told(
        proposal, ActionResult(target=proposal.targets[0], status=S.REFUSED, code="INSUFFICIENT_SCOPE")
    )
    assert permission in html
    assert "research still works" in html


def test_what_was_not_tried_says_so_with_its_reason_once() -> None:
    html = told(
        follow("@aaa", "@bbb", "@ccc"),
        ActionResult(target="@aaa", status=S.REFUSED, code="PLAN_LIMIT_REACHED"),
        ActionResult(target="@bbb", status=S.NOT_TRIED, code="PLAN_LIMIT_REACHED"),
        ActionResult(target="@ccc", status=S.NOT_TRIED, code="PLAN_LIMIT_REACHED"),
    )
    assert html.count("reached a limit of your plan") == 1
    assert html.count("Not tried, so nothing changed.") == 2


def test_credits_are_said_only_when_known() -> None:
    assert "2 credits used" in told(SUMMARIZE, ActionResult(target=LINK, status=S.READY, credits=2))
    assert "No credits used" in told(SUMMARIZE, ActionResult(target=LINK, status=S.READY, credits=0))
    assert "used" not in told(SUMMARIZE, ActionResult(target=LINK, status=S.READY))


def test_a_long_video_says_when_to_come_back() -> None:
    later = ActionResult(target=LINK, status=S.PROCESSING, ready_at="2026-12-14T18:30:00Z")
    assert "14 December 2026 at 18:30 UTC" in told(SUMMARIZE, later)


def test_text_from_outside_is_escaped() -> None:
    result = ActionResult(target="@aaa", status=S.FOLLOWED, title=ATTACK + "‮", code=ATTACK, ready_at=ATTACK)
    html = results_html(follow("@aaa"), (result,), question=ATTACK)
    html += proposal_html(follow('"><b>', "javascript:alert(1)", left_out=(ATTACK,)), question=ATTACK)
    assert "<script" not in html
    assert "<b>" not in html
    assert 'href="javascript' not in html
    assert "‮" not in html


def test_what_is_left_comes_back_as_a_request() -> None:
    assert what_is_left(follow("@aaa"), "Nothing has changed yet.") == ""
    assert what_is_left(follow("@aaa"), "Nothing yet. Not done yet: compare the two") == "compare the two"
    assert what_is_left(follow("@aaa", left_out=("@bbb", "Vox")), "") == "Follow @bbb, Vox"
    both = what_is_left(follow("@aaa", left_out=("Vox",)), "x Not done yet: compare them")
    assert both == "Follow Vox\ncompare them"
    assert what_is_left(None, "x Not done yet: compare them") == "compare them"
