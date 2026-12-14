"""Which YouTube addresses count as named by a person, and which only look like it."""

import pytest

from tuberia_agent.actions.addresses import Address, find, parse

VIDEO_ID = "Ab3dEf6hIj9"
VIDEO = Address("video", f"https://www.youtube.com/watch?v={VIDEO_ID}")
CHANNEL_ID = "UCsolarLabExample0000001"


@pytest.mark.parametrize(
    "text",
    [
        f"https://youtu.be/{VIDEO_ID}?si=abc",
        f"https://www.youtube.com/watch?v={VIDEO_ID}&list=PL123&t=40s",
        f"https://www.youtube.com/watch?app=desktop&v={VIDEO_ID}#top",
        f"http://m.youtube.com/watch?v={VIDEO_ID}",
        f"https://music.youtube.com/watch?v={VIDEO_ID}",
        f"https://youtube.com/shorts/{VIDEO_ID}",
        f"https://www.youtube.com/live/{VIDEO_ID}?feature=share",
        f"https://www.youtube-nocookie.com/embed/{VIDEO_ID}",
        f"youtu.be/{VIDEO_ID}/",
        f"HTTPS://WWW.YouTube.com/watch?v={VIDEO_ID}",
        f"(https://youtu.be/{VIDEO_ID}).",
        f"<https://youtu.be/{VIDEO_ID}>,",
        f"  “youtu.be/{VIDEO_ID}”\n",
    ],
)
def test_a_video_link_has_one_standard_form(text: str) -> None:
    assert parse(text) == VIDEO


@pytest.mark.parametrize(
    ("text", "canonical"),
    [
        ("@SolarLabExample", "@solarlabexample"),
        ("¿@SolarLabExample?", "@solarlabexample"),
        ("https://www.youtube.com/@SolarLabExample", "@solarlabexample"),
        ("youtube.com/@solar.lab_x-1/videos?view=0", "@solar.lab_x-1"),
        (CHANNEL_ID, CHANNEL_ID),
        (f"https://www.youtube.com/channel/{CHANNEL_ID}/videos", CHANNEL_ID),
        ("https://youtube.com/c/SolarLab", "https://www.youtube.com/c/SolarLab"),
        ("m.youtube.com/user/SolarLab/", "https://www.youtube.com/user/SolarLab"),
    ],
)
def test_a_channel_has_one_standard_form(text: str, canonical: str) -> None:
    assert parse(text) == Address("channel", canonical)


@pytest.mark.parametrize("video_id", ["Ab3dEf6hIj-", "Ab3dEf6hIj_", "-b3dEf6hIj9", "AB3DEF6HIJ9"])
def test_a_video_id_is_kept_letter_by_letter(video_id: str) -> None:
    found = parse(f"https://youtu.be/{video_id}.")
    assert found == Address("video", f"https://www.youtube.com/watch?v={video_id}")


@pytest.mark.parametrize(
    "text",
    [
        f"https://youtube.com.evil.example/watch?v={VIDEO_ID}",
        f"https://evil-youtube.com/watch?v={VIDEO_ID}",
        f"https://evil.youtube.com/watch?v={VIDEO_ID}",
        f"https://www.youtube.com@evil.example/watch?v={VIDEO_ID}",
        f"https://evil.example@www.youtube.com/watch?v={VIDEO_ID}",
        f"https://evil.example\\@www.youtube.com/watch?v={VIDEO_ID}",
        f"https://youtube.com:8443/watch?v={VIDEO_ID}",
        f"https://youtube.com./watch?v={VIDEO_ID}",
        f"https://y\u043eutube.com/watch?v={VIDEO_ID}",
        f"https://xn--yutube-wqf.com/watch?v={VIDEO_ID}",
        f"https://evil.example/?next=https://youtu.be/{VIDEO_ID}",
        f"https://www.youtube.com/redirect?q=https://youtu.be/{VIDEO_ID}",
        f"//www.youtube.com/watch?v={VIDEO_ID}",
        f"ftp://www.youtube.com/watch?v={VIDEO_ID}",
        f"javascript:https://youtu.be/{VIDEO_ID}",
        "https://bit.ly/abc",
        "https://vimeo.com/1",
    ],
)
def test_another_host_is_refused(text: str) -> None:
    assert parse(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Veritasium",
        VIDEO_ID,
        "@ab",
        "@" + "a" * 31,
        "me@solarlab.example",
        "solarlab@youtube.com",
        "@solarlab@evil",
        "@solarlab/videos",
        CHANNEL_ID[:-1],
        CHANNEL_ID.lower(),
        "https://www.youtube.com",
        "https://www.youtube.com/playlist?list=PL123",
        "https://www.youtube.com/watch?list=PL123",
        f"https://www.youtube.com/watch?v={VIDEO_ID}x",
        f"https://www.youtube.com/watch?v={VIDEO_ID}&v=Zz3dEf6hIj9",
        "https://www.youtube.com/SolarLab",
        "https://www.youtube.com/c/..",
        "https://youtu.be/@solarlab",
        "https://www.youtube.com/channel/solarlab",
        "https://www.youtube.com/results?search_query=solar",
        "https://www.youtube.com/embed/videoseries?list=PL123",  # a playlist, not a video with that id
        f"https://www.youtube.com/embed/live_stream?channel={CHANNEL_ID}",
    ],
)
def test_what_is_not_an_address_is_never_guessed(text: str) -> None:
    assert parse(text) is None
    assert find(text) == ()


@pytest.mark.parametrize(
    "text",
    [
        "@sol\u0430rlab",  # Cyrillic a
        "\uff20solarlab",  # full-width at sign
        "@solar\u200blab",  # zero-width space
        "@solar\u2009lab",  # thin space
        "@solar\x1flab",  # invisible separator
        "\u202e@solarlab",  # right-to-left override
        "@solarlab\u0301",  # combining accent
        "@solarl\u2026",  # cut short
        "@solarl...",
        "youtube.com/@solarl...",
    ],
)
def test_odd_characters_never_leave_a_shorter_address(text: str) -> None:
    assert parse(text) is None
    assert find(f"Follow {text} please") == ()


def test_a_message_gives_its_addresses_once_and_in_order() -> None:
    message = (
        f"Follow @SolarLabExample, @GridTalksExample and Veritasium (not me@mail.example!).\n"
        f"Also @solarlabexample, then summarize\u00a0https://youtu.be/{VIDEO_ID}."
    )
    assert find(message) == (
        Address("channel", "@solarlabexample"),
        Address("channel", "@gridtalksexample"),
        VIDEO,
    )


def test_a_list_without_spaces_counts_only_when_every_part_is_an_address() -> None:
    assert [one.canonical for one in find("Follow @solarlab,@gridtalks.")] == ["@solarlab", "@gridtalks"]
    assert find("Follow @solarlab,gridtalks") == ()
    assert find("See https://www.youtube.com,@evil.example/") == ()


def test_a_longer_handle_is_not_its_beginning() -> None:
    assert parse("@solarlab") not in find("Follow @solarlabexample")
