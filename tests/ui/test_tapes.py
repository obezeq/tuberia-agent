import re
from pathlib import Path

import pytest
from ui_samples import ATTACK, brief, evidence

from tuberia_agent.domain.evidence import Channel, Evidence, LibraryInfo, Passage, PassageKind, Video
from tuberia_agent.ui.overview import LibraryOverview
from tuberia_agent.ui.placement import Mark, place
from tuberia_agent.ui.progress import Step
from tuberia_agent.ui.tapes import (
    MOST_BARS,
    cited_html,
    library_html,
    pipe_html,
    searched_html,
    shown_videos,
    tapes,
)


def video(name: str, *, title: str = "A talk", duration: int | None = 1000) -> Video:
    return Video(video_id=name, youtube_id=name, title=title, channel="Vox", duration_sec=duration)


def found(number: int, of: Video, second: int | None) -> Evidence:
    passage = Passage(video=of, text=f"Passage {number}", kind=PassageKind.SUMMARY, start_sec=second)
    return Evidence(evidence_id=f"E{number}", passage=passage)


def overview(*videos: Video, mode: str = "snapshot") -> LibraryOverview:
    info = LibraryInfo(mode=mode, as_of="2026-10-24", channels=(Channel(channel_id="c", title="Vox"),))
    return LibraryOverview(info, videos, {"a": (0, 250, 500)})


A, B = video("a"), video("b")
SEARCH = Step("1", "search_library", "q", True, "", (found(1, A, 100), found(2, A, None), found(3, B, 5)))
AGAIN = Step("2", "search_library", "q", True, "", (found(1, A, 100), found(4, A, 900)))
READ = Step("3", "get_summary", "q", True, "", (found(1, A, 100), found(5, A, 700)))


def test_only_the_newest_pins_move() -> None:
    tape = tapes((SEARCH, AGAIN), newest="2")["a"]
    assert tape.pins == {100, 900}
    assert tape.fresh == {900}
    assert tape.passages == 3
    assert tapes((SEARCH, AGAIN))["a"].fresh == frozenset()


def test_a_summary_fills_its_bar_without_new_pins() -> None:
    tape = tapes((SEARCH, READ), newest="3")["a"]
    assert tape.read
    assert tape.just_read
    assert tape.pins == {100}
    assert not tapes((SEARCH, READ))["a"].just_read


def test_the_library_lights_up_where_the_agent_looked() -> None:
    html = library_html(overview(A, B), tapes((SEARCH,), newest="1"))
    assert 'class="tr-pin tr-new" style="left:10.00%' in html
    assert "2 passages" in html
    assert "Passage found" in html
    assert "tr-pin" not in library_html(overview(A, B))


def test_the_titles_are_links_only_when_the_page_stays_still() -> None:
    assert "<a " in library_html(overview(A))
    assert "<a " not in library_html(overview(A), links=False)


def test_library_says_whether_it_is_a_snapshot() -> None:
    attack = video("abcdefghijk", title=ATTACK)
    html = library_html(overview(attack))
    assert "Snapshot of 24 October 2026: 1 video from 1 channel" in html
    assert "<script" not in html
    live = library_html(overview(attack, mode="live"))
    assert "Your TuberIA" in live
    assert "Read on 24 October 2026: 1 video and 1 channel" in live
    assert "Snapshot" not in live


def test_a_large_library_keeps_the_videos_the_run_touched() -> None:
    many = [video(f"v{n}") for n in range(40)]
    touched = tapes((SEARCH, Step("9", "search_library", "", True, "", (found(9, many[30], 1),))))
    shown = [item.youtube_id for item in shown_videos(many, touched)]
    assert len(shown) == MOST_BARS
    assert {"v30", "a", "b"} <= set(shown)
    assert f"{MOST_BARS} of 40 videos are drawn" in library_html(overview(*many))


def test_a_bar_is_cut_where_the_chapters_change() -> None:
    assert pipe_html(A, (0, 250, 500)).count("tr-seg") == 3
    assert pipe_html(A).count("tr-seg") == 1
    assert pipe_html(video("x", duration=None), (10, 20)).count("tr-seg") == 1


def test_the_band_marks_the_cited_seconds_in_red() -> None:
    cited = (found(1, A, 100), found(2, A, 700))
    html = cited_html(brief(cited=cited, claim=ATTACK), {"a": (0, 500)}, (SEARCH, READ, AGAIN))
    assert html.count('class="tr-rest"') == 2
    assert html.count('class="tr-tick"') == 1, "900 was seen and not cited"
    assert 'href="#claim-1"' in html
    assert 'id="claim-1"' not in html
    assert "1:40" in html
    assert "<script" not in html


def test_a_quote_has_its_own_place_in_the_band() -> None:
    quote = found(2, A, 700)
    html = cited_html(brief(cited=(found(1, A, 100), quote), quotes=("E2",)), {}, ())
    assert 'href="#claim-1"' in html, "the claim comes first when both use the second"


@pytest.mark.parametrize("item", [evidence(), found(1, A, None)])
def test_there_is_no_band_without_a_known_second(item: Evidence) -> None:
    assert cited_html(brief(cited=(item,)), {}, ()) == ""


def test_a_brief_without_claims_shows_the_search_in_white() -> None:
    html = searched_html(overview(A, B), tapes((SEARCH,)))
    assert "3 passages came closest" in html
    assert "tr-pin" in html
    assert "tr-rest" not in html
    assert "No passage came close" in searched_html(overview(A, B), {})


def boxes(marks: list[Mark], width: float) -> list[tuple[int, float, float]]:
    """Level, left and right edge of every time that was placed."""
    edges = []
    for mark, slot in zip(marks, place(marks, width), strict=True):
        if slot is not None:
            centre, half = mark.at * width + slot.shift, len(mark.label) * 4.4
            edges.append((slot.level, centre - half, centre + half))
    return edges


@pytest.mark.parametrize("width", [326, 385, 820])
@pytest.mark.parametrize(
    "places",
    [(0.0, 1.0), (0.4, 0.5, 0.51, 0.66), (0.1, 0.11, 0.12, 0.13), tuple(n / 36 for n in range(36))],
)
def test_times_never_cover_each_other(places: tuple[float, ...], width: int) -> None:
    placed = boxes([Mark(at, "15:51") for at in places], width)
    assert len(placed) >= min(len(places), 4)
    for place_, (level, left, right) in enumerate(placed):
        assert left >= -7
        assert right <= width + 7
        for other_level, other_left, other_right in placed[:place_]:
            assert level != other_level or left >= other_right or right <= other_left


@pytest.mark.parametrize("width", [326, 820])
def test_two_pins_on_one_spot_cost_only_one_time(width: int) -> None:
    """Cited seconds of a saved brief about a video of almost four hours. 3:21:33 and 3:22:04 touch."""
    seconds = (1581, 3441, 4508, 10666, 12093, 12124, 12513, 12546)
    labels = ("26:21", "57:21", "1:15:08", "2:57:46", "3:21:33", "3:22:04", "3:28:33", "3:29:06")
    marks = [Mark(at / 13907, label) for at, label in zip(seconds, labels, strict=True)]
    hidden = [mark.label for mark, slot in zip(marks, place(marks, width), strict=True) if slot is None]
    assert hidden == ["3:22:04", "3:29:06"]


def test_one_level_is_used_when_there_is_room() -> None:
    slots = place([Mark(0.2, "5:19"), Mark(0.8, "19:51")], 326)
    assert [slot and (slot.level, slot.shift) for slot in slots] == [(0, 0), (0, 0)]


def test_every_class_of_the_page_has_a_rule() -> None:
    """A renamed class would leave a part of the page without its style, and no other test would see it."""
    css = (Path(__file__).parents[2] / "src/tuberia_agent/ui/style.css").read_text(encoding="utf-8")
    html = cited_html(brief(cited=(found(1, A, 100),)), {}, (SEARCH,)) + library_html(
        overview(A, B), tapes((SEARCH, READ), newest="3")
    )
    used = {name for names in re.findall(r'class="([^"]*)"', html) for name in names.split()}
    unstyled = {name for name in used if f".{name}" not in css}
    assert unstyled <= {"tr-idle"}
