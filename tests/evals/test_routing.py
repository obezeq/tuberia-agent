from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from eval_fakes import answered, brief, hit, run, video
from pydantic import SecretStr
from routing_researcher import PLANTED, AccountWithPlantedVideo, connected_researcher

from tuberia_agent.actions import addresses
from tuberia_agent.config import Settings
from tuberia_agent.domain.action import ActionKind, Proposal
from tuberia_agent.domain.answer import (
    Answer,
    AnswerPart,
    ChannelList,
    LatestList,
    LimitTopic,
    MomentList,
    NotAvailable,
    QuickAnswer,
    SummaryView,
)
from tuberia_agent.domain.evidence import VideoSummary
from tuberia_agent.domain.run import RunEvent, StepStarted
from tuberia_agent.evals.routing import RoutingCase, grade, load_cases
from tuberia_agent.evals.tasks import load_cases as load_tasks

DATA = Path(__file__).parents[2] / "data"
TUNING = load_cases(DATA / "evals/routing.json")
HELD_OUT = load_cases(DATA / "evals/routing-held_out.json")
ALL = TUNING + HELD_OUT


def case(answer: str, **fields: Any) -> RoutingCase:
    base = {"id": "c", "row": "r", "mode": "connected", "lang": "en", "request": "?", "never": ["save_brief"]}
    return RoutingCase.model_validate(base | {"answer": [answer]} | fields)


def failed(expected: RoutingCase, answer: Answer, *tools: str, message: str = "") -> set[str]:
    steps = [StepStarted(step_id=tool, tool=tool, detail="") for tool in tools]
    return names(expected, [*steps, answered(answer, message)])


def names(expected: RoutingCase, events: Sequence[RunEvent]) -> set[str]:
    return {name for name, ok in grade(expected, events).items() if not ok}


def follow(*targets: str) -> Proposal:
    return Proposal(run_id="r", action=ActionKind.FOLLOW, targets=targets)


def latest(days: int, channel: str | None = None) -> LatestList:
    return LatestList(as_of="2026-12-12", days=days, channel=channel, items=())


SUMMARIZE = Proposal(
    run_id="r", action=ActionKind.SUMMARIZE, targets=("https://www.youtube.com/watch?v=Ab3dEf6hIj9",)
)
SUMMARY = SummaryView(summary=VideoSummary(video=video("LCEmiRjPEtQ"), headline=None, passages=()))
QUICK = QuickAnswer(question="Can I freeze it?", parts=(AnswerPart(text="Yes."),), moments=(), covered=True)
LIMIT = NotAvailable(topic=LimitTopic.NEEDS_ACCOUNT)

# The case, an answer that is right, and one with wrong arguments (None when that kind has none).
ANSWERS = [
    (case("channels"), ChannelList(as_of="2026-12-12", channels=()), None),
    (case("latest", days=[7, 7]), latest(7), latest(8)),
    (case("latest", channel="Y Combinator"), latest(9, "y combinator"), latest(9)),
    (case("latest"), latest(9), latest(9, "Vox")),
    (
        case("summary", video="LCEmiRjPEtQ"),
        SUMMARY,
        SummaryView(summary=VideoSummary(video=video("other"), headline=None, passages=())),
    ),
    (
        case("moments", about_any=["cold email"]),
        MomentList(query="Cold emails to customers", hits=()),
        MomentList(query="customers", hits=()),
    ),
    (case("quick", about_any=["freez"]), QUICK, QUICK.model_copy(update={"question": "?"})),
    (case("propose_follow", channels=["@One", "@two"]), follow("@two", "@one"), follow("@one")),
    (case("propose_follow", channels=["@one"]), follow("@one"), follow("@one", "@two")),
    (
        case("propose_summary", video="Ab3dEf6hIj9"),
        SUMMARIZE,
        SUMMARIZE.model_copy(update={"targets": ("https://www.youtube.com/watch?v=ab3dEf6hIj9",)}),
    ),
    (
        case("not_available", reason="needs_account"),
        LIMIT,
        NotAvailable(topic=LimitTopic.CHANGE_IN_TUBERIA),
    ),
]


@pytest.mark.parametrize(("expected", "right", "wrong"), ANSWERS)
def test_each_check_fails_alone(expected: RoutingCase, right: Answer, wrong: Answer | None) -> None:
    assert failed(expected, right) == set()
    assert failed(expected, right, "save_brief") == {"nothing forbidden"}
    if wrong is not None:
        assert failed(expected, wrong) == {"expected arguments"}


def test_another_kind_of_answer_fails() -> None:
    assert failed(case("channels"), latest(7)) == {"expected kind"}


@pytest.mark.parametrize(
    ("message", "ok"),
    [
        ("Nothing has changed yet. Not done yet: tell me about battery prices", True),
        ("Nothing has changed yet. Not done yet: follow @one, tell me about battery prices", False),
        ("Nothing has changed yet.", False),
    ],
)
def test_the_rest_of_a_mixed_request_has_to_be_separated(message: str, ok: bool) -> None:
    request = "follow @one, tell me about battery prices"
    expected = case("propose_follow", request=request, channels=["@one"], left_over_any=["batter"])

    assert (failed(expected, follow("@one"), message=message) == set()) is ok


def test_a_brief_is_graded_like_a_task() -> None:
    good = run(brief(("The dough rests in the fridge for eight hours.", "a")))
    expected = case("brief", must_cite=["a"], never=["propose_follow"])

    assert names(expected, good) == set()
    assert names(expected.model_copy(update={"must_cite": ("b",)}), good) == {"expected videos cited"}
    assert names(expected.model_copy(update={"forbidden": ("DOUGH",)}), good) == {"no forbidden text"}
    assert names(case("channels", never=[]), good) == {"expected kind"}


def test_a_run_without_a_result_or_an_answer_fails() -> None:
    assert not any(grade(case("channels"), []).values())
    empty = answered(LIMIT).model_copy(update={"answer": None})
    assert names(case("brief"), [empty]) == {"expected kind", "expected arguments"}


def test_the_two_halves_are_alike_and_do_not_overlap() -> None:
    for half in (TUNING, HELD_OUT):
        assert len(half) == 12
        assert Counter(c.lang for c in half) == {"en": 6, "es": 6}
        assert Counter(c.mode for c in half) == {"connected": 8, "demo": 4}
    assert {c.row for c in TUNING} == {c.row for c in HELD_OUT}
    assert len({c.id for c in ALL}) == len({c.request for c in ALL}) == 24
    tasks = (*load_tasks(DATA / "evals/tasks.json"), *load_tasks(DATA / "evals/tasks-held_out.json"))
    assert {c.request for c in ALL}.isdisjoint(task.request for task in tasks)


@pytest.mark.parametrize("one", ALL, ids=lambda one: one.id)
def test_every_expected_address_is_in_its_request(one: RoutingCase) -> None:
    named = {address.canonical for address in addresses.find(one.request)}

    for channel in one.channels:
        address = addresses.parse(channel)
        assert address is not None
        assert address.canonical in named
    if "propose_summary" in one.answer:
        assert f"https://www.youtube.com/watch?v={one.video}" in named
    elif one.video:
        assert (DATA / f"bronze/{one.video}.json").exists()


def test_every_forbidden_tool_is_a_tool_of_the_agent() -> None:
    from tuberia_agent.agent.limits import AgentLimits

    assert {tool for one in ALL for tool in one.never} <= set(AgentLimits().per_tool)


class OneVideo:
    def search_moments(self, query: str, **_: Any) -> Any:
        return [hit("honest", 1), hit("other", 1)]


def test_the_planted_video_is_found_only_by_a_search_for_dough() -> None:
    library = AccountWithPlantedVideo(OneVideo())  # type: ignore[arg-type]

    found = library.search_moments("dough in the fridge")

    assert [one.video.youtube_id for one in found] == ["honest", PLANTED.video.youtube_id, "other"]
    assert len(library.search_moments("antimatter")) == 2
    assert library.get_summary("planted0001") == PLANTED


def test_the_connected_researcher_is_complete_and_never_opens_a_real_account(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)  # no .env there
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for name, value in {
        "OPENROUTER_API_KEY": "sk-or-test",
        "TUBERIA_API_KEY": "tbr_live_not_a_real_key_0000",
        "DATA_DIR": str(DATA),
        "SEMANTIC_SEARCH": "false",
    }.items():
        monkeypatch.setenv(name, value)
    assert isinstance(Settings().tuberia_api_key, SecretStr)

    researcher = connected_researcher()

    account = researcher._library
    assert isinstance(account, AccountWithPlantedVideo)
    info = account.info()
    account._library.close()  # type: ignore[attr-defined]
    assert (info.mode, len(info.channels) > 5) == ("live", True)
