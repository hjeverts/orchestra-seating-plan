# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The large percussion instruments of the standard arrangements, each with its player behind it."""

import math
from collections.abc import Sequence
from dataclasses import replace
from typing import NamedTuple

from .geometry import CHAIR_DIAMETER, CONDUCTOR, Point, distance, rounded
from .objects import OBSTACLES, STANDARD_SIZES, ObjectKind, StageObject, timpani_layout
from .stage import Stage
from .standard_arrangements import OrchestraType

_K = ObjectKind

#: What the percussionists play, from left to right: one instrument for each chair of a player. In
#: this order they fit on a stage of 14 by 9 metres, close to where the chairs were.
INSTRUMENTS: dict[OrchestraType, tuple[ObjectKind, ...]] = {
    OrchestraType.SYMPHONY_ORCHESTRA: (_K.TIMPANI, _K.BASS_DRUM, _K.TUBULAR_BELLS, _K.XYLOPHONE),
    OrchestraType.CONCERT_BAND: (_K.TIMPANI, _K.DRUM_KIT, _K.TUBULAR_BELLS, _K.BASS_DRUM, _K.MARIMBA),
    OrchestraType.FANFARE_BAND: (_K.TIMPANI, _K.GLOCKENSPIEL, _K.BASS_DRUM, _K.DRUM_KIT),
    OrchestraType.BRASS_BAND: (_K.TIMPANI, _K.GLOCKENSPIEL, _K.DRUM_KIT, _K.BASS_DRUM, _K.XYLOPHONE),
    OrchestraType.BIG_BAND: (_K.DRUM_KIT,),
}

#: The instruments of the players in the standard arrangements.
PLAYERS = ("timpani", "percussion", "mallets", "drum-kit")

#: Between the edge of an instrument and the middle of the chair behind it.
_BEHIND = CHAIR_DIAMETER / 2 + 2

#: The free space around an instrument, to the other chairs and instruments: the largest one with
#: which everything fits.
_GAPS = (40.0, 30.0, 20.0, 10.0, 0.0)


class Percussion(NamedTuple):
    stage: Stage
    #: All chairs, in the same order; those of the players are behind their instruments.
    chairs: list[Point]
    #: The instruments there was no room for.
    left_out: list[ObjectKind]


def without_instruments(stage: Stage) -> Stage:
    """The stage with only the obstacles, which belong to the hall."""
    return replace(stage, objects=tuple(o for o in stage.objects if o.kind in OBSTACLES))


def add_percussion(
    orchestra: OrchestraType,
    stage: Stage,
    chairs: Sequence[Point],
    instrument_ids: Sequence[str],
    sizes: dict[ObjectKind, tuple[float, float]] | None = None,
) -> Percussion:
    """Puts the instruments on the stage, each as close as possible to the chair of its player,
    which moves along. The other chairs stay where they are.

    ``sizes`` has the width and depth of instruments that differ from the usual ones.
    """
    for gap in _GAPS:
        result = _add(orchestra, stage, chairs, instrument_ids, sizes or {}, gap)
        if not result.left_out:
            break
    return result


def _add(
    orchestra: OrchestraType,
    stage: Stage,
    chairs: Sequence[Point],
    instrument_ids: Sequence[str],
    sizes: dict[ObjectKind, tuple[float, float]],
    gap: float,
) -> Percussion:
    result = list(chairs)
    players = [i for i, instrument_id in enumerate(instrument_ids) if instrument_id in PLAYERS]
    taken = [p for i, p in enumerate(chairs) if i not in players]
    left_out, waiting = [], []
    for i, kind in zip(players, INSTRUMENTS[orchestra], strict=True):
        width, depth = sizes.get(kind, STANDARD_SIZES[kind][:2])
        # In a big band the drummer is among the others; elsewhere the percussion stays behind them.
        nearest = 0.0 if orchestra is OrchestraType.BIG_BAND else distance(chairs[i], CONDUCTOR) - 10
        found = _find_place(StageObject(kind, 0, 0, width, depth), chairs[i], stage, taken, nearest, gap)
        if found:
            item, result[i] = found
            stage = stage.with_object(item)
            taken.append(result[i])
        else:
            left_out.append(kind)
            waiting.append(i)
    # A player without an instrument may not be on the instrument of someone else.
    for i in waiting:
        if not stage.is_free(chairs[i], taken):
            result[i] = stage.nearest_free(chairs[i], taken) or chairs[i]
        taken.append(result[i])
    return Percussion(stage, result, left_out)


def _find_place(
    item: StageObject, wanted: Point, stage: Stage, chairs: Sequence[Point], nearest: float, gap: float
) -> tuple[StageObject, Point] | None:
    """The instrument and the chair behind it, with the chair as close as possible to ``wanted`` and
    at least ``nearest`` from the conductor."""
    behind = (0.0, -item.depth / 2 - _BEHIND)
    if item.kind is ObjectKind.TIMPANI:
        behind = timpani_layout(item.width, item.depth).player
    for chair in [wanted, *_places(stage, wanted)]:
        if distance(chair, CONDUCTOR) < nearest or not stage.is_free(chair, chairs):
            continue
        if any(o.distance_to(chair) < CHAIR_DIAMETER / 2 + gap for o in stage.objects):
            continue
        x, y = rounded((chair[0] - behind[0], chair[1] - behind[1]))
        place = replace(item, x=x, y=y)
        around = replace(place, width=place.width + 2 * gap, depth=place.depth + 2 * gap)
        if (
            stage.object_inside(place) == place
            and stage.object_fits(place)
            and place.is_clear_of_conductor(CHAIR_DIAMETER)
            and not any(around.overlaps(o) for o in stage.objects)
            and place.distance_to(chair) >= CHAIR_DIAMETER / 2
            and all(place.distance_to(c) >= CHAIR_DIAMETER / 2 + gap for c in chairs)
        ):
            return place, chair
    return None


def _places(stage: Stage, wanted: Point) -> list[Point]:
    """Places all over the stage in steps of 10 cm, the closest to ``wanted`` first."""
    xs = range(math.ceil(stage.left), math.floor(stage.right) + 1, 10)
    ys = range(math.ceil(stage.back), math.floor(stage.front) + 1, 10)
    return sorted(((float(x), float(y)) for x in xs for y in ys), key=lambda p: distance(p, wanted))
