# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""Common arrangements per orchestra type, seen from the conductor (audience at the bottom).

They are starting points: chairs can then be moved, added and removed freely.

The layouts below have the distances of version 2.2 and earlier. For other distances the rows move
apart: every arc gets a larger radius, so there is room between the rows and for the chairs in it.
"""

import math
from collections.abc import Callable, Sequence
from enum import Enum
from typing import NamedTuple

from .arrangement import Chair
from .geometry import Point, on_arc, rounded
from .stage import Stage


class OrchestraType(Enum):
    SYMPHONY_ORCHESTRA = "SymphonyOrchestra"
    #: Dutch/Belgian "harmonieorkest": a wind band with woodwinds, brass and percussion.
    CONCERT_BAND = "ConcertBand"
    #: Dutch/Belgian "fanfareorkest": flugelhorns, saxophones and brass, no other woodwinds.
    FANFARE_BAND = "FanfareBand"
    BRASS_BAND = "BrassBand"
    BIG_BAND = "BigBand"


def create(orchestra_type: OrchestraType, stage: Stage = Stage()) -> list[Chair]:
    """The chairs of the standard arrangement, all still empty, with the distances of ``stage``."""
    layout = _Layout([], [])
    _LAYOUTS[orchestra_type](layout)
    if stage.has_old_spacing:
        radii, wider, deeper = {arc.radius: arc.radius for arc in layout.arcs}, 1.0, 1.0
    else:
        radii = _larger_radii(layout.arcs, stage)
        wider, deeper = stage.chair_spacing / _ROW_STEP[0], stage.row_spacing / _ROW_STEP[1]

    chairs = []
    for group, place in layout.seats:
        if isinstance(place, _OnArc):
            position = on_arc(radii[place.radius], place.angle)
        else:
            position = (
                _ROW_ORIGIN[0] + (place[0] - _ROW_ORIGIN[0]) * wider,
                _ROW_ORIGIN[1] + (place[1] - _ROW_ORIGIN[1]) * deeper,
            )
        x, y = rounded(position)
        chairs.append(Chair(instrument_id=group.instrument_id, part=group.part, x=x, y=y))
    return chairs


def _larger_radii(arcs: Sequence["_Arc"], stage: Stage) -> dict[float, float]:
    """The new radius for each radius in the layout."""
    result: dict[float, float] = {}
    previous = -math.inf
    for old in sorted({arc.radius for arc in arcs}):
        for_chairs = max(stage.chair_spacing / arc.step for arc in arcs if arc.radius == old)
        previous = result[old] = max(for_chairs, previous + stage.row_spacing)
    return result


class _Group(NamedTuple):
    instrument_id: str
    count: int = 1
    part: str = ""


_G = _Group


class _OnArc(NamedTuple):
    radius: float
    #: In radians.
    angle: float


class _Arc(NamedTuple):
    radius: float
    #: The angle between two chairs, in radians.
    step: float


class _Layout(NamedTuple):
    seats: list[tuple[_Group, _OnArc | Point]]
    arcs: list[_Arc]


#: Straight rows: the place of the lead player in the front row, that stays where it is, and the
#: distances between the chairs and the rows in the layouts below.
_ROW_ORIGIN = (740.0, 520.0)
_ROW_STEP = (80.0, 110.0)


def _symphony_orchestra(c: _Layout) -> None:
    """Strings in semicircles, woodwinds in the middle, brass and percussion at the back."""
    _arc(c, 170, 180, 0, _G("violin", 2, "1"), _G("violin", 2, "2"), _G("viola", 2), _G("cello", 2))
    _arc(c, 250, 180, 0, _G("violin", 3, "1"), _G("violin", 3, "2"), _G("viola", 3), _G("cello", 3))
    _arc(c, 330, 180, 0, _G("violin", 4, "1"), _G("violin", 4, "2"), _G("viola", 4), _G("cello", 4))
    _arc(c, 410, 175, 150, _G("harp"), _G("piano"))
    _arc(c, 410, 125, 55, _G("piccolo"), _G("flute", 2), _G("oboe", 2), _G("cor-anglais"))
    _arc(c, 410, 40, 10, _G("double-bass", 3))
    _arc(c, 490, 175, 130, _G("horn", 4))
    _arc(c, 490, 120, 60, _G("clarinet", 2), _G("bass-clarinet"), _G("bassoon", 2), _G("contrabassoon"))
    _arc(c, 570, 150, 125, _G("trumpet", 3))
    _arc(c, 570, 120, 85, _G("trombone", 2), _G("bass-trombone"), _G("tuba"))
    _arc(c, 570, 80, 70, _G("timpani"))
    _arc(c, 570, 65, 35, _G("percussion", 3))


def _concert_band(c: _Layout) -> None:
    """Clarinets on the left in three rows, oboes in the middle and flutes on the right in two.

    Bass clarinets and bassoons are in the middle of the 3rd row with the saxophones to their
    right, behind the flutes. Euphoniums and baritones on the right behind them, horns on the
    left in front of the trumpets. On the back wind row, trumpets (to the left) and trombones (to
    the right) start in the middle, with the tubas and the baritone saxophone to the right of
    them; percussion is behind them.
    """
    # Row 1: 1st clarinets – oboes – 1st flutes and piccolo
    _arc(c, 190, 180, 0, _G("clarinet", 3, "1"), _G("eb-clarinet"), _G("oboe", 2), _G("flute", 2, "1"), _G("piccolo"))
    # Row 2: 2nd clarinets on the left, 2nd flutes on the right
    _arc(c, 265, 180, 110, _G("clarinet", 4, "2"))
    _arc(c, 265, 70, 0, _G("flute", 4, "2"))
    # Row 3: 3rd clarinets – bass clarinets and bassoons – saxophones (altos in front)
    _arc(c, 340, 180, 105, _G("clarinet", 5, "3"), _G("alto-clarinet"))
    _arc(c, 340, 105, 60, _G("bass-clarinet", 2), _G("bassoon", 2))
    _arc(c, 340, 60, 0, _G("alto-saxophone", 1, "1"), _G("alto-saxophone", 1, "2"), _G("tenor-saxophone", 2))
    # Row 4: horns on the left in front of the trumpets; euphoniums and baritones on the right
    _arc(c, 415, 150, 112, _G("horn", 4))
    _arc(c, 415, 58, 2, _G("euphonium", 2), _G("baritone", 2))
    # Row 5: trumpets from the middle to the left; trombones, tubas and baritone saxophone
    # from the middle to the right
    _arc(c, 490, 91, 145, _G("trumpet", 2, "1"), _G("trumpet", 2, "2"), _G("trumpet", 2, "3"))
    _arc(c, 490, 89, 18, _G("trombone", 1, "1"), _G("trombone", 1, "2"), _G("trombone", 1, "3"),
         _G("bass-trombone"), _G("tuba", 3), _G("baritone-saxophone"))
    # At the back: percussion
    _arc(c, 565, 110, 70, _G("timpani"), _G("percussion", 3), _G("mallets"))


def _fanfare_band(c: _Layout) -> None:
    """Flugelhorns front left, saxophones front right, brass and basses behind them."""
    _arc(c, 170, 180, 0, _G("flugelhorn", 2, "1"), _G("flugelhorn", 2, "2"), _G("soprano-saxophone"),
         _G("alto-saxophone", 1, "1"), _G("alto-saxophone", 1, "2"), _G("tenor-saxophone"))
    _arc(c, 250, 180, 0, _G("flugelhorn", 2, "1"), _G("flugelhorn", 2, "2"), _G("tenor-horn", 2),
         _G("baritone", 2), _G("euphonium", 2), _G("tenor-saxophone"), _G("baritone-saxophone"))
    _arc(c, 330, 170, 10, _G("trumpet", 2, "1"), _G("trumpet", 2, "2"), _G("horn", 3),
         _G("trombone", 1, "1"), _G("trombone", 1, "2"), _G("trombone", 1, "3"), _G("bass-trombone"))
    _arc(c, 410, 120, 60, _G("eb-bass", 2), _G("bb-bass", 2))
    _arc(c, 490, 110, 70, _G("timpani"), _G("percussion", 3))


def _brass_band(c: _Layout) -> None:
    """Classic British "horseshoe" layout.

    Solo cornets front left, flugelhorn and tenor horns in the middle, euphoniums front right;
    behind them the other cornets, baritones and trombones, then the basses and percussion.
    """
    _arc(c, 220, 180, 0, _G("cornet", 4, "Solo"), _G("flugelhorn"), _G("tenor-horn", 1, "Solo"),
         _G("tenor-horn", 1, "1"), _G("tenor-horn", 1, "2"), _G("euphonium", 2))
    _arc(c, 320, 180, 0, _G("soprano-cornet"), _G("cornet", 1, "Rep"), _G("cornet", 2, "2"), _G("cornet", 2, "3"),
         _G("baritone", 1, "1"), _G("baritone", 1, "2"), _G("trombone", 1, "1"), _G("trombone", 1, "2"),
         _G("bass-trombone"))
    _arc(c, 420, 115, 65, _G("eb-bass", 2), _G("bb-bass", 2))
    _arc(c, 520, 125, 55, _G("timpani"), _G("percussion", 3), _G("mallets"))


def _big_band(c: _Layout) -> None:
    """Three rows of winds with the lead parts in one line, and the rhythm section on the left."""
    _row(c, 520, 500, 80, _G("baritone-saxophone"), _G("tenor-saxophone", 1, "2"), _G("alto-saxophone", 1, "2"),
         _G("alto-saxophone", 1, "1"), _G("tenor-saxophone", 1, "1"))
    _row(c, 410, 580, 80, _G("bass-trombone"), _G("trombone", 1, "3"), _G("trombone", 1, "1"), _G("trombone", 1, "2"))
    _row(c, 300, 580, 80, _G("trumpet", 1, "4"), _G("trumpet", 1, "3"), _G("trumpet", 1, "1"), _G("trumpet", 1, "2"))
    _add(c, _G("piano"), (200, 510))
    _add(c, _G("guitar"), (310, 560))
    _add(c, _G("bass-guitar"), (270, 400))
    _add(c, _G("drum-kit"), (390, 300))
    _add(c, _G("vocals"), (1000, 590))


_LAYOUTS: dict[OrchestraType, Callable[[_Layout], None]] = {
    OrchestraType.SYMPHONY_ORCHESTRA: _symphony_orchestra,
    OrchestraType.CONCERT_BAND: _concert_band,
    OrchestraType.FANFARE_BAND: _fanfare_band,
    OrchestraType.BRASS_BAND: _brass_band,
    OrchestraType.BIG_BAND: _big_band,
}


def _arc(layout: _Layout, radius: float, from_angle: float, to_angle: float, *groups: _Group) -> None:
    """Places the groups one after another on a circular arc around the conductor.

    Angles in degrees: 180 = far left, 90 = straight ahead (back of the stage), 0 = far right.
    """
    seats = [group for group in groups for _ in range(group.count)]
    step = (to_angle - from_angle) / len(seats)
    layout.arcs.append(_Arc(radius, abs(step) * math.pi / 180))
    for i, group in enumerate(seats):
        _add(layout, group, _OnArc(radius, (from_angle + (i + 0.5) * step) * math.pi / 180))


def _row(layout: _Layout, y: float, from_x: float, step_x: float, *groups: _Group) -> None:
    """Places the groups one after another in a straight row, from left to right."""
    seats = [group for group in groups for _ in range(group.count)]
    for i, group in enumerate(seats):
        _add(layout, group, (from_x + i * step_x, y))


def _add(layout: _Layout, group: _Group, place: _OnArc | Point) -> None:
    layout.seats.append((group, place))
