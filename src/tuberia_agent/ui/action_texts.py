"""The words of a change to an account: what will happen, and what happened to each part of it.

Pure functions. The codes of TuberIA are turned into sentences here and never shown.
"""

from collections.abc import Sequence
from html import escape as esc

from tuberia_agent.domain.action import ActionKind, ActionResult, ActionStatus, Proposal
from tuberia_agent.ui.labels import (
    FOLLOW_CHANNELS,
    SUMMARIZE_VIDEOS,
    address_url,
    count,
    time_of_day_label,
)
from tuberia_agent.ui.markup import link_html, visible

_COST = "1 credit, plus 1 for each started hour after the first"
_NOT_DONE = "Not done yet: "
"""How the message of a run introduces the part of the request that it left."""

_DONE = (ActionStatus.FOLLOWED, ActionStatus.ALREADY_FOLLOWED, ActionStatus.READY)

_PERMISSION = {ActionKind.FOLLOW: FOLLOW_CHANNELS, ActionKind.SUMMARIZE: SUMMARIZE_VIDEOS}

_MARKS = {
    ActionStatus.PROCESSING: "open",
    # Not a failure: one may have worked, and the other never started.
    ActionStatus.UNKNOWN: "unsure",
    ActionStatus.NOT_TRIED: "unsure",
}

_STATUS = {
    ActionStatus.FOLLOWED: "Followed. Its new videos will be summarized.",
    ActionStatus.ALREADY_FOLLOWED: "You already followed it, so nothing changed.",
    ActionStatus.READY: "It is in your TuberIA.",
    ActionStatus.PROCESSING: "TuberIA is working on it.",
    ActionStatus.NOT_FOUND: "TuberIA found nothing at this address.",
    ActionStatus.REFUSED: "TuberIA did not accept it, so nothing changed.",
    ActionStatus.UNKNOWN: "It was sent, but no clear answer came back. It may have worked. "
    "Look in TuberIA before you try again.",
    ActionStatus.NOT_TRIED: "Not tried, so nothing changed.",
}

_NO_CHANNEL = "TuberIA found no channel at this address. Check how it is written."
_NO_VIDEO = "TuberIA found no video at this link. Check that you copied it whole."

_REASONS = {
    "PLAN_LIMIT_REACHED": "You reached a limit of your plan. TuberIA shows what is left.",
    "INSUFFICIENT_CREDITS": "You do not have enough credits left in TuberIA.",
    "FEATURE_NOT_IN_PLAN": "Your TuberIA plan does not include this.",
    "RESOURCE_OVER_PLAN_LIMIT": "Your account is over a limit of its plan. Look in TuberIA first.",
    "COST_GUARD_PAUSED": "TuberIA has paused new summaries for now. Try again later.",
    "CONCURRENT_JOB_LIMIT": "TuberIA is already working on other videos of yours. "
    "Try again when they are ready.",
    "API_KEY_INVALID": "TuberIA does not accept your key any more. Connect again with a new one.",
    "RATE_LIMITED": "TuberIA is receiving too many requests from your key. "
    "Nothing changed. Wait a minute, then ask again.",
    "CHANNEL_NOT_FOUND": _NO_CHANNEL,
    "INVALID_CHANNEL_INPUT": _NO_CHANNEL,
    "UNSUPPORTED_HOST": "TuberIA only takes YouTube addresses.",
    "NOT_A_VIDEO_URL": "This link does not open one single video.",
    "INVALID_VIDEO_URL": _NO_VIDEO,
    "VIDEO_TOO_LONG": "This video is too long for TuberIA to summarize.",
    "VIDEO_NOT_SUMMARIZABLE": "TuberIA cannot summarize this video.",
}


def proposal_html(proposal: Proposal, *, question: str, rest: str = "") -> str:
    """Everything to know before confirming: what exactly, what it starts, its cost, and no way back here."""
    follows = proposal.action is ActionKind.FOLLOW
    number = len(proposal.targets)
    if follows:
        title = f"Follow {'this channel' if number == 1 else count(number, 'channel')}?"
        these = "this channel" if number == 1 else "these channels"
        facts = (
            f"TuberIA will summarize every new video from {these}, starting "
            "with the latest one, and send the summary wherever you get yours.",
            f"Each summary uses {_COST}.",
            "It cannot be undone here. You can unfollow in TuberIA.",
        )
    else:
        title = "Summarize this video?"
        facts = (
            f"It uses {_COST}, and one of the video links of your plan.",
            "The summary stays in your TuberIA. A long video can take a while.",
            "It cannot be undone here.",
        )
    targets = "".join(f"<li>{_address(target)}</li>" for target in proposal.targets)
    waits = (
        f'<h2 class="tr-sub">Not done yet</h2><p>{esc(rest)}</p>'
        '<p class="tr-small tr-quiet">You can ask for it after this.</p>'
        if rest
        else ""
    )
    return visible(
        f'<h1 class="tr-head" tabindex="-1" data-tr-focus="{proposal.proposal_id}">{title}</h1>'
        f'<p class="tr-asked">You asked: {esc(question)}</p><ul class="tr-targets">{targets}</ul>'
        f'{left_out_html(proposal)}<h2 class="tr-sub">If you confirm</h2>'
        f'<ul class="tr-facts">{"".join(f"<li>{fact}</li>" for fact in facts)}</ul>{waits}'
    )


def left_out_html(proposal: Proposal) -> str:
    if not proposal.left_out:
        return ""
    names = ", ".join(esc(name) for name in proposal.left_out)
    return visible(
        f'<p class="tr-small tr-quiet">Not included: {names}. A channel needs its @handle or its link, and '
        "one request takes 10 at most.</p>"
    )


def working_html(proposal: Proposal) -> str:
    """While it happens. Nothing to press."""
    number = len(proposal.targets)
    doing = (
        f"Following {count(number, 'channel')}" if proposal.action is ActionKind.FOLLOW else "Asking TuberIA"
    )
    targets = "".join(f"<li>{_address(target, link=False)}</li>" for target in proposal.targets)
    return visible(
        f'<h1 class="tr-head" tabindex="-1" data-tr-focus="{proposal.proposal_id}-working">{doing}</h1>'
        '<p class="tr-why" data-tr-say="1">Waiting for TuberIA to answer. Keep this page open.</p>'
        f'<ul class="tr-targets">{targets}</ul>'
    )


def results_html(proposal: Proposal, results: Sequence[ActionResult], *, question: str) -> str:
    """Each part by itself. A reason that stopped the rest is said where it happened, and not again."""
    rows, said = [], set[str]()
    for result in results:
        told = _told(proposal.action, result)
        if result.status is ActionStatus.NOT_TRIED and result.code in said:
            told = _STATUS[ActionStatus.NOT_TRIED]
        said.add(result.code)
        done = result.status in _DONE
        css = "done" if done else _MARKS.get(result.status, "not")
        name = f"<strong>{esc(result.title)}</strong>" if result.title else ""
        rows.append(f'<li class="tr-{css}">{name}{_address(result.target)}<p>{told}</p></li>')
    return visible(
        f'<h1 class="tr-head" tabindex="-1" data-tr-focus="{proposal.proposal_id}-{_state(results)}">'
        f'{_title(proposal.action, results)}</h1><p class="tr-asked">You asked: {esc(question)}</p>'
        f'<ul class="tr-results">{"".join(rows)}</ul>'
    )


def ready_text(result: ActionResult) -> str:
    """One line for the top of a summary that has just been made."""
    return f"{_STATUS[ActionStatus.READY]}{_credits(result)}"


def what_is_left(proposal: Proposal | None, message: str) -> str:
    """The part of the request that was not done, as a new request. Empty when nothing is left."""
    named = f"Follow {', '.join(proposal.left_out)}" if proposal and proposal.left_out else ""
    return "\n".join(filter(None, (named, message.partition(_NOT_DONE)[2].strip())))


def _state(results: Sequence[ActionResult]) -> str:
    """A name that changes with the results, so the page moves to its title when there is news."""
    return "-".join(result.status.value for result in results)


def _title(action: ActionKind, results: Sequence[ActionResult]) -> str:
    statuses = [result.status for result in results]
    done = sum(status in _DONE for status in statuses)
    if not done and ActionStatus.UNKNOWN in statuses:
        return "TuberIA gave no clear answer"
    if action is ActionKind.SUMMARIZE:
        if ActionStatus.PROCESSING in statuses:
            return "TuberIA is summarizing the video"
        return "The summary is ready" if done else "The video was not summarized"
    if not done:
        return "No channel was followed"
    if done < len(results):
        return f"{done} of {count(len(results), 'channel')} followed"
    return "You follow this channel now" if done == 1 else f"You follow these {done} channels now"


def _told(action: ActionKind, result: ActionResult) -> str:
    """One or two sentences. Fixed words, except for the time that TuberIA gave."""
    if result.status is ActionStatus.READY:
        return ready_text(result)
    if result.status is ActionStatus.PROCESSING:
        when = f" Expected on {esc(time_of_day_label(result.ready_at))}." if result.ready_at else ""
        return f"{_STATUS[result.status]}{when}{_credits(result)}"
    if result.status in (ActionStatus.NOT_FOUND, ActionStatus.REFUSED, ActionStatus.NOT_TRIED):
        if result.code == "INSUFFICIENT_SCOPE":
            return (
                f"Your key does not have the permission <b>{_PERMISSION[action]}</b>. Create one that "
                "has it, then connect again. With this key, research still works."
            )
        return _REASONS.get(result.code, _STATUS[result.status])
    return _STATUS[result.status]


def _credits(result: ActionResult) -> str:
    if result.credits is None:
        return ""
    return f" {count(result.credits, 'credit') if result.credits else 'No credits'} used."


def _address(target: str, *, link: bool = True) -> str:
    """The whole address, so a person can read where it goes. Code makes the link from it."""
    url = address_url(target)
    if url and link:
        return link_html(url, url, css="tr-address")
    return f'<span class="tr-address">{esc(url or target)}</span>'
