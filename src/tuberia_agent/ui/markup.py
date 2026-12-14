"""The small pieces of HTML that several parts of the page share.

Every text that enters a tag goes through `esc`, and only `link_html` writes an address from outside.
"""

import re
from collections.abc import Iterable, Sequence
from html import escape as esc

from tuberia_agent.domain.evidence import Evidence, Passage, PassageKind
from tuberia_agent.keys import redact
from tuberia_agent.ui.labels import exact_words, moment_label, passage_text, safe_url

_INVISIBLE = re.compile(
    r"[\u200b\u200e\u200f\u061c\u2060\ufeff\u202a-\u202e\u2066-\u2069\x00-\x08\x0e-\x1f\x7f\ud800-\udfff]"
)
"""Characters that hide, or that turn the text after them around, and halves of a character, which no page
can be written with. Not the joiners of an emoji."""


def visible(html: str) -> str:
    """Without the characters that could make one name or address look like another."""
    return _INVISIBLE.sub("", html)


def without_keys(text: str) -> str:
    """For text of the model. Invisible characters go first: a key with one inside does not look like a key."""
    return redact(visible(text))


def link_html(url: str, label: str, *, css: str = "", name: str = "") -> str:
    """A link that opens in a new tab, or just the label when the address is not safe."""
    safe = safe_url(url)
    if safe is None:
        return f'<span class="{css}">{esc(label)}</span>'
    aria = f' aria-label="{esc(name)}"' if name else ""
    return (
        f'<a class="{css}" href="{esc(safe)}" target="_blank" rel="noopener noreferrer"{aria}>'
        f"{esc(label)}</a>"
    )


def moment_html(passage: Passage, *, css: str) -> str:
    label = moment_label(passage)
    name = f"{label}, open {passage.video.title} on YouTube in a new tab"
    return link_html(passage.link, label, css=css, name=name)


def source_html(passage: Passage) -> str:
    """Who says it: the video, the channel and what kind of text it is."""
    return (
        f'<p class="tr-src"><strong>{esc(passage.video.title)}</strong>'
        f"<span>{esc(passage.video.channel)}. {esc(_kind(passage))}</span></p>"
    )


def _kind(passage: Passage) -> str:
    if passage.kind is not PassageKind.QUOTE:
        return "AI-written summary"
    speaker = f"{passage.speaker}, " if passage.speaker else ""
    if exact_words(passage):
        return f"{speaker}exact words"
    return f"{speaker}translated quote" if passage.translated else f"{speaker}wording not verified"


def proofs_html(cited: Iterable[Evidence]) -> str:
    """The passages behind a claim. Those of one video follow each other and name it once."""
    items, before = [], None
    for passage in _by_video([item.passage for item in cited]):
        same = (
            before is not None
            and before.video.youtube_id == passage.video.youtube_id
            and PassageKind.QUOTE not in (before.kind, passage.kind)
        )
        before = passage
        items.append(
            f'<li class="{"tr-same" if same else ""}">{moment_html(passage, css="tr-jump")}'
            f"<div>{'' if same else source_html(passage)}"
            f'<p class="tr-said">{esc(passage_text(passage))}</p></div></li>'
        )
    return f'<ul class="tr-proofs">{"".join(items)}</ul>'


def points_html(passages: Iterable[Passage]) -> str:
    """Passages of one video that is already named above them, each with its time."""
    items = []
    for passage in passages:
        who = f'<p class="tr-small tr-quiet">{esc(_kind(passage))}</p>'
        items.append(
            f"<li>{moment_html(passage, css='tr-jump')}<div>"
            f'<p class="tr-said">{esc(passage_text(passage))}</p>'
            f"{who if passage.kind is PassageKind.QUOTE else ''}</div></li>"
        )
    return f'<ul class="tr-proofs tr-points">{"".join(items)}</ul>'


def _by_video(passages: Sequence[Passage]) -> list[Passage]:
    first = {passage.video.youtube_id: place for place, passage in reversed(list(enumerate(passages)))}
    return sorted(passages, key=lambda passage: first[passage.video.youtube_id])


def note_html(kind: str, title: str, text: str = "", *, role: str = "", extra: str = "") -> str:
    """A notice in a soft tint. `kind` is good, bad, warn or plain, `extra` is HTML made here."""
    spoken = f' role="{role}"' if role else ""
    strong = f"<strong>{esc(title)}</strong>" if title else ""
    return f'<div class="tr-note tr-{kind}"{spoken}><div>{strong}{esc(text)}{extra}</div></div>'
