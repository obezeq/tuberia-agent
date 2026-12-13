"""Puts the times over the pins of a bar so that none covers another.

The page cannot measure itself without a script, so this works with the narrowest bar a layout can have.
A wider bar only moves the times further apart.
"""

from collections.abc import Sequence
from dataclasses import dataclass

LEVELS = 5
_CHAR_PX = 9.2
_PADDING_PX = 8.0
_OVERHANG_PX = 6.0
_TOUCHING_PX = 3.0
_MAX_TRIES = 4000


@dataclass(frozen=True)
class Mark:
    at: float
    """Where on the bar, from 0 to 1."""
    label: str


@dataclass(frozen=True)
class Slot:
    level: int
    shift: int
    """Pixels from the pin to the middle of its time."""


@dataclass(frozen=True)
class _Box:
    x: float
    centre: float
    width: float
    level: int

    def clear_of(self, other: "_Box") -> bool:
        """`other` is already placed, at the same pin or to the left."""
        if self.level == other.level:
            return self.centre - other.centre >= (self.width + other.width) / 2
        low, high = sorted((self, other), key=lambda box: box.level)
        return abs(high.x - low.centre) >= low.width / 2 + 1


def place(marks: Sequence[Mark], bar_px: float) -> list[Slot | None]:
    """One slot for each mark, which must be in order of time. None means there is no room for that time."""
    for tried in (marks, _apart(marks, bar_px)):
        for levels in range(1, LEVELS + 1):
            if boxes := _search(tried, bar_px, levels):
                slots = {mark: _slot(box) for mark, box in zip(tried, boxes, strict=True)}
                return [slots.get(mark) for mark in marks]
    return _as_many_as_fit(marks, bar_px)


def _apart(marks: Sequence[Mark], bar_px: float) -> list[Mark]:
    """Without the pins that touch the one before: no two times fit over the same spot."""
    kept: list[Mark] = []
    for mark in marks:
        if not kept or (mark.at - kept[-1].at) * bar_px >= _TOUCHING_PX:
            kept.append(mark)
    return kept


def _slot(box: _Box) -> Slot:
    return Slot(box.level, round(box.centre - box.x))


def _options(mark: Mark, bar_px: float, levels: int) -> list[_Box]:
    x, width = mark.at * bar_px, len(mark.label) * _CHAR_PX + _PADDING_PX
    centres = (x, x + width / 2 - 2, x - width / 2 + 2)
    inside = [c for c in centres if c - width / 2 >= -_OVERHANG_PX and c + width / 2 <= bar_px + _OVERHANG_PX]
    return [_Box(x, centre, width, level) for level in range(levels) for centre in inside]


def _search(marks: Sequence[Mark], bar_px: float, levels: int) -> list[_Box] | None:
    """Try every option in order and step back when one leaves no room. Gives up after `_MAX_TRIES`."""
    options = [_options(mark, bar_px, levels) for mark in marks]
    placed: list[_Box] = []
    tried = [0] * len(marks)
    for _ in range(_MAX_TRIES):
        turn = len(placed)
        if turn == len(marks):
            return placed
        if tried[turn] == len(options[turn]):
            if not placed:
                return None
            tried[turn] = 0
            placed.pop()
            continue
        box = options[turn][tried[turn]]
        tried[turn] += 1
        if all(box.clear_of(other) for other in placed):
            placed.append(box)
    return None


def _as_many_as_fit(marks: Sequence[Mark], bar_px: float) -> list[Slot | None]:
    placed: list[_Box] = []
    slots: list[Slot | None] = []
    for mark in marks:
        fits = (b for b in _options(mark, bar_px, LEVELS) if all(b.clear_of(other) for other in placed))
        box = next(fits, None)
        placed += [box] if box else []
        slots.append(_slot(box) if box else None)
    return slots
