"""Each kind of answer as HTML. Everything in them comes from outside, so all of it has to be escaped."""

import re
from pathlib import Path

import pytest
from ui_samples import ATTACK

from tuberia_agent.domain.answer import (
    AnswerPart,
    ChannelList,
    CitedMoment,
    LatestList,
    LimitTopic,
    MomentList,
    NotAvailable,
    QuickAnswer,
    SummaryView,
)
from tuberia_agent.domain.evidence import Channel, Passage, PassageKind, SearchHit, Video, VideoSummary
from tuberia_agent.research.retrieval import NOT_NAMED
from tuberia_agent.ui.answers import Shown, answer_html, not_available_html

K = PassageKind
TURNED = "‮gnp.exe"
"""A right-to-left override shows the text after it backwards."""


def video(title: str = "Kilns", youtube_id: str = "Ab3dEf6hIj9") -> Video:
    return Video(video_id="v", youtube_id=youtube_id, title=title, channel="Clay", duration_sec=1000)


def summary(title: str = "Kilns", text: str = "Heat it slowly.") -> VideoSummary:
    of = video(title)

    def passage(kind: PassageKind, words: str, second: int | None = None, **more: str) -> Passage:
        return Passage(video=of, text=words, kind=kind, start_sec=second, **more)

    return VideoSummary(
        video=of,
        headline="Slow heat wins",
        passages=(
            passage(K.OVERVIEW, "The short version."),
            passage(K.KEY_POINT, text, 90),
            passage(K.OVERVIEW, "The long introduction."),
            passage(K.SUMMARY, "Cracks come from water.", 200, heading="Cracks"),
            passage(K.SUMMARY, "So dry it first.", 210, heading="Cracks"),
            passage(K.QUOTE, "Never rush a kiln.", 300, speaker="Mei"),
            passage(K.DISAGREEMENT, "Ana: yes. Luis: no.", 400, heading="Glaze"),
            passage(K.OPEN_QUESTION, "What about gas?"),
        ),
    )


def shown(answer: Shown, *, connected: bool = True) -> str:
    return answer_html(answer, question="my question", run_id="r1", connected=connected)


def channels(*items: Channel) -> ChannelList:
    return ChannelList(as_of="2026-10-24", channels=items)


# Channels


def test_channels_have_links_made_here_and_the_date_of_the_list() -> None:
    html = shown(
        channels(
            Channel(channel_id="1", title="Clay", handle="@clay", url="https://evil.example/"),
            Channel(channel_id="2", title="Boats", youtube_id="UC" + "a" * 22),
            Channel(channel_id="3", title="No address"),
        )
    )
    assert "You follow 3 channels" in html
    assert 'href="https://www.youtube.com/@clay"' in html
    assert f'href="https://www.youtube.com/channel/UC{"a" * 22}"' in html
    assert "No address" in html
    assert "evil.example" not in html
    assert "24 October 2026" in html
    assert "You asked: my question" in html


def test_the_demo_does_not_say_that_anyone_follows_its_channels() -> None:
    html = shown(channels(Channel(channel_id="1", title="Clay")), connected=False)
    assert "The demo library has 1 channel" in html
    assert "You follow" not in html


def test_no_channels_says_what_to_do() -> None:
    assert "You do not follow any channel yet" in shown(channels())


# Latest


def latest(*items: VideoSummary, channel: str | None = None) -> LatestList:
    return LatestList(as_of="2026-10-24", days=7, channel=channel, items=items)


def test_new_videos_show_their_overview_and_key_points() -> None:
    html = shown(latest(summary(), channel="Clay"))
    assert "1 new video" in html
    assert "The last 7 days, up to 24 October 2026" in html
    assert "Only from Clay" in html
    assert "The short version." in html
    assert "1 key point" in html
    assert "&amp;t=90s" in html
    assert "The long introduction." not in html


def test_nothing_new_offers_a_longer_time() -> None:
    html = shown(latest())
    assert "No new videos" in html
    assert "Ask for more days" in html


# One summary


def test_a_long_summary_opens_with_its_main_points_and_keeps_the_rest_closed() -> None:
    html = shown(SummaryView(summary=summary()))
    above, rest = html.split("<details", 1)
    for text in ("Slow heat wins", "Kilns", "The short version.", "Heat it slowly.", "1:30", "16:40"):
        assert text in above
    for text in (
        "The long introduction.",
        "Cracks come from water.",
        "Never rush a kiln.",
        "What about gas?",
    ):
        assert text not in above
        assert text in rest
    assert not rest.startswith(" open")
    assert rest.count(">Cracks</h3>") == 1, "one heading for the sentences that share it"
    assert "wording not verified" in rest


def test_a_short_summary_has_nothing_to_open() -> None:
    short = summary().model_copy(update={"passages": summary().passages[:2], "headline": None})
    html = shown(SummaryView(summary=short))
    assert "The rest of the summary" not in html
    assert ">Kilns</h1>" in html


# Moments


def test_moments_are_grouped_by_video_and_drawn_on_its_bar() -> None:
    hit = SearchHit(video=video(), passages=summary().passages[3:5])
    html = shown(MomentList(query="cracks", hits=(hit,), warning="One of the two searches failed."))
    assert "2 moments about “cracks”" in html
    assert html.count('class="tr-pin"') == 2
    assert "3:20" in html
    assert "One of the two searches failed." in html
    assert "Nobody has checked them" in html


def test_near_videos_are_not_called_moments_about_the_topic() -> None:
    near = SearchHit(video=video("Near"), passages=())

    html = shown(MomentList(query="Elon Musk", hits=(near,), warning=NOT_NAMED))

    assert "No summary names “Elon Musk”" in html
    assert "about “Elon Musk”" not in html


def test_no_moments() -> None:
    html = shown(MomentList(query="cracks", hits=()))
    assert "Nothing found about “cracks”" in html
    assert "tr-band" not in html


# The quick answer


def quick(*, covered: bool = True, text: str = "Slowly.", left: int | None = 4) -> QuickAnswer:
    return QuickAnswer(
        question="How?",
        parts=(
            AnswerPart(text=text, cites=(1,)),
            AnswerPart(text="In stages."),
            AnswerPart(text="Dry it", bullet=True, cites=(1, 9)),
            AnswerPart(text="Fire it", bullet=True),
            AnswerPart(text="That is all.", new_paragraph=True),
        ),
        moments=(CitedMoment(number=1, video=video(), start_sec=90),),
        covered=covered,
        left_today=left,
    )


def test_a_quick_answer_says_whose_it_is_and_that_nobody_here_checked_it() -> None:
    html = shown(quick())
    assert "An answer from TuberIA" in html
    assert "This agent did not check it" in html
    assert "4 questions left today" in html
    assert "Slowly. <a" in html, "a cited moment follows its sentence"
    assert html.count("&amp;t=90s") == 3, (
        "two sentences and the list, and no link for a moment that is missing"
    )
    assert re.search(r"<ul[^>]*><li>Dry it.*</li><li>Fire it</li></ul><p[^>]*>That is all\.", html)
    assert "left today" not in shown(quick(left=None))


def test_a_quick_answer_without_an_answer() -> None:
    html = shown(quick(covered=False))
    assert "TuberIA found no answer" in html
    assert "This agent did not check it" in html


# Not available


@pytest.mark.parametrize(
    ("topic", "told"),
    [
        (LimitTopic.NEEDS_ACCOUNT, "needs your own TuberIA"),
        (LimitTopic.NEEDS_CHANNEL_ADDRESS, "Which channel"),
        (LimitTopic.NEEDS_VIDEO_LINK, "Which video"),
        (LimitTopic.CHANGE_IN_TUBERIA, "in TuberIA itself"),
    ],
)
def test_what_is_not_possible_says_what_to_do(topic: LimitTopic, told: str) -> None:
    html = not_available_html(NotAvailable(topic=topic, names=("Veritasium",)), question="q", run_id="r1")
    assert told in html
    assert "Veritasium" in html
    assert "You asked: q" in html


# All of them


HOSTILE: tuple[Shown, ...] = (
    channels(Channel(channel_id="1", title=ATTACK + TURNED, handle='@"onclick="x', youtube_id="javascript:")),
    latest(summary(ATTACK + TURNED, ATTACK), channel=ATTACK),
    SummaryView(summary=summary(ATTACK + TURNED, ATTACK)),
    MomentList(query=ATTACK + TURNED, hits=(SearchHit(video=video(ATTACK), passages=()),), warning=ATTACK),
    quick(text=ATTACK + TURNED),
)


@pytest.mark.parametrize("answer", HOSTILE, ids=lambda answer: answer.kind)
def test_nothing_from_outside_becomes_html(answer: Shown) -> None:
    html = answer_html(answer, question=ATTACK, run_id="r1", connected=True, made=("", ""))
    assert "<script" not in html
    assert "&lt;script&gt;" in html
    assert "onclick=" not in html.replace("&quot;onclick=&quot;", "")
    assert 'href="javascript' not in html
    assert "‮" not in html


def test_names_in_a_request_that_is_not_available_are_escaped() -> None:
    wrong = NotAvailable(topic=LimitTopic.NEEDS_CHANNEL_ADDRESS, names=(ATTACK,))
    assert "<script" not in not_available_html(wrong, question=ATTACK, run_id="r1")


def test_every_class_of_an_answer_has_a_rule() -> None:
    css = (Path(__file__).parents[2] / "src/tuberia_agent/ui/style.css").read_text(encoding="utf-8")
    html = "".join(shown(answer) for answer in HOSTILE)
    used = {name for names in re.findall(r'class="([^"]*)"', html) for name in names.split()}
    assert {name for name in used if f".{name}" not in css} == set()
