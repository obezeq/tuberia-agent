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
