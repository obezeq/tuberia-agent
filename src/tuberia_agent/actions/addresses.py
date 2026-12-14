"""Find YouTube channels and videos in text. Only a complete, exact address counts: nothing is guessed.

This decides what a person really named, so it is stricter than it needs to be to open a page. It follows
the forms TuberIA accepts and never opens a link.
"""

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import parse_qs

_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "www.youtube-nocookie.com",
}
_SHORT_HOST = "youtu.be"

_SPACE = re.compile(r"[ \t\r\n\xa0]+")
"""Only spaces a person can see. An invisible separator must not cut an address into a shorter one."""
_OPENING = "([{<\"'`*«“‘¿¡"  # noqa: RUF001
_CLOSING = ".,;:!?)]}>\"'`*»”’"  # noqa: RUF001

_LINK = re.compile(r"(?:https?://)?([^/?#]+)/([^?#]*)(?:\?([^#]*))?(?:#.*)?", re.IGNORECASE)
_HANDLE = re.compile(r"@[A-Za-z0-9._-]{2,29}[A-Za-z0-9_-]")
_CHANNEL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_PLAYERS = ("videoseries", "live_stream")
"""As long as a video id, but /embed/ opens a playlist or a live channel with them."""
_OLD_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")


@dataclass(frozen=True)
class Address:
    kind: Literal["channel", "video"]
    canonical: str
    """A lower-case @handle, a UC id, or a full link. Two ways to write one address give the same text."""


def find(text: str) -> tuple[Address, ...]:
    """Every address in a message, once each, in the order they appear."""
    found = (address for word in _SPACE.split(text) for address in _in_word(word))
    return tuple(dict.fromkeys(found))


def parse(text: str) -> Address | None:
    """The address this text is, or None when it is anything else."""
    word = _trimmed(text.strip(" \t\r\n"))
    if not (word.isascii() and word.isprintable()):
        return None
    return _bare_channel(word) or _link(word)


def _in_word(word: str) -> tuple[Address, ...]:
    """One address, or a list such as "@one,@two" in which every part is an address."""
    whole = parse(word)
    if whole:
        return (whole,)
    parts = [parse(part) for part in _trimmed(word).split(",")]
    return tuple(part for part in parts if part) if all(parts) else ()


def _trimmed(word: str) -> str:
    """Without the punctuation around it. A word that ends in dots was cut short, so it is no address."""
    word = word.lstrip(_OPENING)
    core = word.rstrip(_CLOSING)
    return "" if word[len(core) :].startswith("..") else core


def _bare_channel(word: str) -> Address | None:
    if _HANDLE.fullmatch(word):
        return Address("channel", word.lower())
    if _CHANNEL_ID.fullmatch(word):
        return Address("channel", word)
    return None


def _link(word: str) -> Address | None:
    parts = _LINK.fullmatch(word)
    if not parts:
        return None
    host, path, query = parts[1].lower(), parts[2].strip("/").split("/"), parts[3] or ""
    if host == _SHORT_HOST:
        return _video(path[0]) if len(path) == 1 else None
    if host not in _HOSTS:  # the whole host, so a user name or a port in it is refused too
        return None
    match path:
        case ["watch"]:
            ids = parse_qs(query).get("v", [])
            return _video(ids[0]) if len(ids) == 1 else None
        case ["shorts" | "live" | "embed", video_id]:
            return _video(video_id)
        case ["channel", channel_id, *_] if _CHANNEL_ID.fullmatch(channel_id):
            return Address("channel", channel_id)
        case ["c" | "user" as style, name, *_] if _OLD_NAME.fullmatch(name):
            return Address("channel", f"https://www.youtube.com/{style}/{name}")
        case [handle, *_] if _HANDLE.fullmatch(handle):
            return _bare_channel(handle)
    return None


def _video(video_id: str) -> Address | None:
    if not _VIDEO_ID.fullmatch(video_id) or video_id in _PLAYERS:
        return None
    return Address("video", f"https://www.youtube.com/watch?v={video_id}")
