# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""Things on the stage that take up room: large percussion instruments and obstacles."""

import math
from dataclasses import dataclass
from enum import Enum
from functools import cache
from typing import NamedTuple

from .geometry import CONDUCTOR, Point, distance

#: The smallest and largest width and depth of an object, in centimetres.
MIN_OBJECT_SIZE, MAX_OBJECT_SIZE = 20.0, 1000.0


class ObjectKind(Enum):
    TIMPANI = "timpani"
    DRUM_KIT = "drum-kit"
    BASS_DRUM = "bass-drum"
    TUBULAR_BELLS = "tubular-bells"
    MARIMBA = "marimba"
    VIBRAPHONE = "vibraphone"
    XYLOPHONE = "xylophone"
    GLOCKENSPIEL = "glockenspiel"
    STAIRS = "stairs"
    COLUMN = "column"
    #: Anything else, with a text on it.
    OTHER = "other"


#: What stands in the hall itself; the rest are instruments.
OBSTACLES = (ObjectKind.STAIRS, ObjectKind.COLUMN, ObjectKind.OTHER)


class _Standard(NamedTuple):
    width: float
    depth: float
    #: The instruments of the players: a new object goes near their chairs.
    players: tuple[str, ...] = ()


#: Usual sizes, without the player. They differ per make, so the user can change them.
STANDARD_SIZES: dict[ObjectKind, _Standard] = {
    ObjectKind.TIMPANI: _Standard(235, 135, ("timpani",)),
    ObjectKind.DRUM_KIT: _Standard(180, 120, ("drum-kit",)),
    ObjectKind.BASS_DRUM: _Standard(110, 80, ("percussion",)),
    ObjectKind.TUBULAR_BELLS: _Standard(90, 60, ("percussion", "mallets")),
    ObjectKind.MARIMBA: _Standard(250, 100, ("mallets", "percussion")),
    ObjectKind.VIBRAPHONE: _Standard(145, 80, ("mallets", "percussion")),
    ObjectKind.XYLOPHONE: _Standard(140, 75, ("mallets", "percussion")),
    ObjectKind.GLOCKENSPIEL: _Standard(80, 50, ("mallets", "percussion")),
    ObjectKind.STAIRS: _Standard(120, 90),
    ObjectKind.COLUMN: _Standard(50, 50),
    ObjectKind.OTHER: _Standard(100, 100),
}


#: The player of the timpani is in the middle of a circle through the middles of the drums.
_TIMPANI_CIRCLE = 85.0
_TIMPANI_RADII = (29.0, 33.0, 37.0, 41.0)


class Drum(NamedTuple):
    x: float
    y: float
    radius: float


class TimpaniLayout(NamedTuple):
    drums: list[Drum]
    #: Where the player is.
    player: Point


@cache
def timpani_layout(width: float, depth: float) -> TimpaniLayout:
    """The drums around the player, seen from the middle of the object; a narrower set has fewer.

    The largest is at the left hand of the player, who faces the front.
    """
    count = max(1, min(len(_TIMPANI_RADII), round(width / 60)))
    radii = _TIMPANI_RADII[-count:]
    # Against each other, with 2 cm between them.
    turns = [2 * math.asin((a + b + 2) / 2 / _TIMPANI_CIRCLE) for a, b in zip(radii, radii[1:], strict=False)]
    turn = -sum(turns) / 2
    drums = []
    for r, step in zip(radii, [*turns, 0.0], strict=True):
        drums.append(Drum(_TIMPANI_CIRCLE * math.sin(turn), _TIMPANI_CIRCLE * math.cos(turn), r))
        turn += step

    left, right = min(x - r for x, _, r in drums), max(x + r for x, _, r in drums)
    back, front = min(y - r for _, y, r in drums), max(y + r for _, y, r in drums)
    scale = min(width / (right - left), depth / (front - back))
    middle_x, middle_y = (left + right) / 2, (back + front) / 2
    return TimpaniLayout(
        [Drum((x - middle_x) * scale, (y - middle_y) * scale, r * scale) for x, y, r in drums],
        (-middle_x * scale, -middle_y * scale),
    )


@dataclass(frozen=True)
class StageObject:
    """``x`` and ``y`` are its centre. Without rotation the player is at the back, facing the
    audience; ``rotation`` is in degrees, clockwise."""

    kind: ObjectKind
    x: float
    y: float
    width: float
    depth: float
    rotation: float = 0.0
    #: The text on an object of the kind OTHER.
    label: str = ""

    @property
    def half_size(self) -> tuple[float, float]:
        """Half the width and depth of the upright rectangle around the rotated object."""
        # Rounded, because the sine of 180 degrees is not exactly 0.
        sin, cos = (abs(round(f(math.radians(self.rotation)), 9)) for f in (math.sin, math.cos))
        return (self.width * cos + self.depth * sin) / 2, (self.width * sin + self.depth * cos) / 2

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        """Left, back, right and front of that rectangle."""
        half_width, half_depth = self.half_size
        return self.x - half_width, self.y - half_depth, self.x + half_width, self.y + half_depth

    def distance_to(self, p: Point) -> float:
        """From a point to the edge of the object; 0 within it."""
        dx, dy = p[0] - self.x, p[1] - self.y
        turn = math.radians(self.rotation)
        along = dx * math.cos(turn) + dy * math.sin(turn)
        across = dy * math.cos(turn) - dx * math.sin(turn)
        if self.kind is ObjectKind.TIMPANI:
            # Not the whole rectangle: the player is between the drums.
            drums = timpani_layout(self.width, self.depth).drums
            return max(0.0, min(distance((along, across), (d.x, d.y)) - d.radius for d in drums))
        if self.kind is ObjectKind.COLUMN and self.width == self.depth:
            return max(0.0, distance(p, (self.x, self.y)) - self.width / 2)
        return math.hypot(max(0.0, abs(along) - self.width / 2), max(0.0, abs(across) - self.depth / 2))

    def overlaps(self, other: "StageObject") -> bool:
        """Whether the objects are in each other's way; touching does not count."""
        # Two rectangles are apart if there is a gap along one of their own directions.
        for turn in (self.rotation, other.rotation):
            for direction in (math.radians(turn), math.radians(turn + 90)):
                x, y = math.cos(direction), math.sin(direction)
                gap = abs((other.x - self.x) * x + (other.y - self.y) * y)
                if gap >= self._reach(direction) + other._reach(direction) - 1e-6:
                    return False
        return True

    def _reach(self, direction: float) -> float:
        """How far the object goes from its centre in a direction."""
        turn = direction - math.radians(self.rotation)
        return abs(self.width / 2 * math.cos(turn)) + abs(self.depth / 2 * math.sin(turn))

    def is_clear_of_conductor(self, room: float) -> bool:
        return self.distance_to(CONDUCTOR) >= room
