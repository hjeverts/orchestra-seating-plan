# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""Things on the stage that take up room: large percussion instruments and obstacles."""

import math
from dataclasses import dataclass
from enum import Enum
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
    ObjectKind.TIMPANI: _Standard(260, 120, ("timpani",)),
    ObjectKind.DRUM_KIT: _Standard(180, 120, ("drum-kit",)),
    ObjectKind.BASS_DRUM: _Standard(110, 80, ("percussion",)),
    ObjectKind.TUBULAR_BELLS: _Standard(90, 60, ("percussion", "mallets")),
    ObjectKind.MARIMBA: _Standard(250, 100, ("mallets", "percussion")),
    ObjectKind.XYLOPHONE: _Standard(140, 75, ("mallets", "percussion")),
    ObjectKind.GLOCKENSPIEL: _Standard(80, 50, ("mallets", "percussion")),
    ObjectKind.STAIRS: _Standard(120, 90),
    ObjectKind.COLUMN: _Standard(50, 50),
    ObjectKind.OTHER: _Standard(100, 100),
}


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
        along = abs(dx * math.cos(turn) + dy * math.sin(turn))
        across = abs(dy * math.cos(turn) - dx * math.sin(turn))
        if self.kind is ObjectKind.COLUMN and self.width == self.depth:
            return max(0.0, distance(p, (self.x, self.y)) - self.width / 2)
        return math.hypot(max(0.0, along - self.width / 2), max(0.0, across - self.depth / 2))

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
