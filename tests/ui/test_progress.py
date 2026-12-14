from ui_samples import ATTACK, evidence

from tuberia_agent.domain.run import StepFinished, StepStarted
from tuberia_agent.ui.progress import Step, follow, now_label, seen, steps_html


def test_steps_are_updated_in_place() -> None:
    steps = follow((), StepStarted(step_id="1", tool="search_library", detail="agents"))
    assert steps == (Step("1", "search_library", "agents", None),)
    steps = follow(steps, StepStarted(step_id="2", tool="get_summary", detail="Software"))
    done = StepFinished(step_id="1", tool="search_library", detail="4 videos", evidence=(evidence(),))
    steps = follow(steps, done)
    assert [step.step_id for step in steps] == ["1", "2"]
    assert steps[0] == Step("1", "search_library", "agents", True, "4 videos", (evidence(),))
    assert seen(steps) == {"E1": evidence()}


def test_steps_read_as_plain_words() -> None:
    html = steps_html(
        (
            Step("1", "search_library", "agents | words: risk, control | in Vox", True, "4 videos"),
            Step("2", "check_brief", "", False, "1 claim failed"),
            Step("3", "list_recent", ATTACK, None),
            Step("4", "save_brief", "", None),
        )
    )
    assert "Searched the library" in html
    assert "Also by word: risk, control" in html
    assert "Only in Vox" in html
    assert "did not go through" in html
    assert "Saving the draft" in html
    assert "<script" not in html
    assert html.index("Searched the library") < html.index("search_library")


def test_a_read_summary_names_its_video() -> None:
    html = steps_html((Step("1", "get_summary", "Opening", True, "x: 1 passage", (evidence(title=ATTACK),)),))
    assert "&lt;script&gt;" in html
    assert "1 passage" in html


def test_the_line_for_a_phone_says_what_runs_now() -> None:
    search = Step("1", "search_library", "agents", True, "4 videos, 9 passages")
    assert now_label(()) == "Starting"
    assert now_label((search,)) == "Searched the library. 4 videos, 9 passages"
    running = Step("2", "search_library", "robots", None)
    assert now_label((running, search)) == "Searching the library. robots"


def test_a_step_cut_off_by_the_end_of_the_run_does_not_look_alive() -> None:
    cut = (Step("1", "list_recent", "Last 9 days", None),)
    assert "tr-now" in steps_html(cut)
    over = steps_html(cut, finished=True)
    assert "tr-now" not in over
    assert "Looking at the newest videos: stopped before it ended" in over


def test_an_id_that_a_model_uses_again_leaves_the_first_step_alone() -> None:
    steps: tuple[Step, ...] = ()
    for tool, found in (("search_library", "4 videos"), ("get_summary", "x: 1 passage")):
        steps = follow(steps, StepStarted(step_id="call_0", tool=tool, detail=""))
        steps = follow(steps, StepFinished(step_id="call_0", tool=tool, detail=found))
    assert [step.found for step in steps] == ["4 videos", "x: 1 passage"]


def test_half_a_character_from_the_model_does_not_stop_the_page() -> None:
    steps = follow((), StepStarted(step_id="1", tool="search_library", detail="bridges \ud83d"))
    assert b"bridges" in steps_html(steps).encode()
    assert b"bridges" in now_label(steps).encode()


def test_a_key_is_in_neither_the_plain_words_nor_the_arguments() -> None:
    key = "tbr_live_abcdefgh12345"
    words = StepStarted(
        step_id="1", tool="search_library", detail=f"a | words: {key}", arguments={"keywords": [key]}
    )
    steps = follow((), words)
    assert "[KEY]" in steps_html(steps)
    steps = follow(steps, StepFinished(step_id="1", tool="search_library", detail=f"No {key}", ok=False))
    assert "abcdefgh" not in steps_html(steps, finished=True) + now_label(steps)
