# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""Finds a place for a new chair next to the chairs it belongs with (e.g. the other clarinets).

The preferred place is in the same row, right next to those chairs; for that, the chairs in that
row may shift a little (along the row, the rest of the setup stays the same). If that is not
possible without overlaps, it goes to a free place in the row in front or behind, and otherwise
to the nearest free place. Rows are arcs around the conductor or straight rows (big band), as in
the alignment module.
"""

from collections.abc import Collection, Iterator, Sequence
from typing import NamedTuple

from .alignment import Row, find_rows
from .geometry import (
    CHAIR_DIAMETER,
    CONDUCTOR,
    Point,
    angle,
    distance,
    mean,
    on_arc,
    radius,
    rounded,
)
from .stage import Stage

#: Extra "cost" of a place in a different row than the neighbours, in pixels.
_ROW_CHANGE_PENALTY = 40

#: How much shifting existing chairs counts, per pixel per chair.
_SHIFT_WEIGHT = 0.2


class Placement(NamedTuple):
    new_chair: Point
    #: The (possibly slightly shifted) positions of all existing chairs, in the same order.
    chairs: list[Point]
    shifted_count: int


class _Option(NamedTuple):
    position: Point
    chairs: list[Point]
    cost: float


def find_place(chairs: Sequence[Point], neighbours: Collection[int], stage: Stage = Stage()) -> Placement:
    """A place for a new chair among ``chairs``, the chairs already on the stage.

    ``neighbours`` are the indexes of the chairs the new one should join. Without neighbours it
    goes to the free place closest to the centre of the stage. The new chair and the ones that shift
    stay on the stage, and do not end up over the edge of a riser.
    """
    positions = list(chairs)
    if not neighbours:
        middle = (stage.left + stage.right) / 2, (stage.back + stage.front) / 2
        return Placement(_nearest_free(stage, chairs, middle), positions, 0)

    def cost(position: Point, all_chairs: Sequence[Point], in_row: bool) -> float:
        # As close as possible to a neighbour (measured after any shifting), on the side of the
        # group rather than at the far end, and preferably in the same row.
        group = [all_chairs[i] for i in neighbours]
        return (
            min(distance(position, p) for p in group)
            + 0.1 * distance(position, _centre(group))
            + (0 if in_row else _ROW_CHANGE_PENALTY)
        )

    # Not in front of the front row, between the conductor and the rest of the orchestra.
    front_row = min(radius(p) for p in chairs) - 10
    options = [
        _Option(position, positions, cost(position, positions, in_row))
        for position, in_row in _free_places(stage, chairs, [chairs[i] for i in neighbours])
        if stage.is_free(position, chairs) and radius(position) >= front_row
    ]
    options += [
        option._replace(cost=cost(option.position, option.chairs, True) + _SHIFT_WEIGHT * option.cost)
        for option in _shift_within_row(stage, chairs, neighbours)
    ]
    if not options:
        return Placement(_nearest_free(stage, chairs, _centre([chairs[i] for i in neighbours])), positions, 0)

    best = min(options, key=lambda option: option.cost)
    moved = [rounded(p) for p in best.chairs]
    shifted = sum(distance(before, after) >= 1 for before, after in zip(chairs, moved, strict=True))
    return Placement(rounded(best.position), moved, shifted)


# --- Making room in the neighbours' own row ---------------------------------------


def _shift_within_row(
    stage: Stage, chairs: Sequence[Point], neighbours: Collection[int]
) -> Iterator[_Option]:
    """The new chair before or after the block of neighbours, for every row that has them.

    The rest of the row shifts left, right or both ways. The cost of such an option is, at this
    point, only the total shift of the existing chairs.
    """
    for row in find_rows(chairs, stage):
        if not any(i in neighbours for i in row.chairs):
            continue

        # Position along the row: x for a straight row, the angle for an arc.
        along = [p[0] if row.straight else angle(p) for p in chairs]
        order = sorted(row.chairs, key=lambda i: along[i])
        step = stage.chair_spacing if row.straight else stage.chair_spacing / mean(radius(chairs[i]) for i in row.chairs)
        places = [k for k, i in enumerate(order) if i in neighbours]

        for insert_at in (places[0], places[-1] + 1):
            for low_share in (0, 0.5, 1):
                in_order = [along[i] for i in order]
                option = _shift(stage, chairs, row, order, in_order, step, insert_at, low_share)
                if option:
                    yield option


def _shift(
    stage: Stage,
    chairs: Sequence[Point],
    row: Row,
    order: list[int],
    along: list[float],
    step: float,
    insert_at: int,
    low_share: float,
) -> _Option | None:
    """Puts the new chair at position ``insert_at`` in the row and shifts the others just enough.

    ``low_share`` is the part of that room made on the "low" side. Returns None if chairs would
    then overlap, or fall off the stage or a riser.
    """
    to_low = to_high = 0.0
    if insert_at == 0:
        to_high = (1 - low_share) * step
        new_along = along[0] - low_share * step
    elif insert_at == len(order):
        to_low = low_share * step
        new_along = along[-1] + (1 - low_share) * step
    else:
        shortage = max(0, 2 * step - (along[insert_at] - along[insert_at - 1]))
        to_low, to_high = low_share * shortage, (1 - low_share) * shortage
        new_along = (along[insert_at - 1] - to_low + along[insert_at] + to_high) / 2

    positions = list(chairs)
    for k, i in enumerate(order):
        positions[i] = _move(chairs[i], row.straight, -to_low if k < insert_at else to_high)

    # The new chair on the line between its neighbours in the row.
    neighbour = order[min(insert_at, len(order) - 1)]
    new_chair = (
        (new_along, positions[neighbour][1]) if row.straight else on_arc(radius(chairs[neighbour]), new_along)
    )

    # Only the shifted chairs and the new one need checking; chairs that were already too close
    # to something may not get any closer to it.
    in_row = set(row.chairs)
    others = [p for i, p in enumerate(chairs) if i not in in_row]
    if not stage.is_free(new_chair, others) or any(distance(new_chair, positions[i]) < stage.chair_spacing - 1 for i in order):
        return None
    for i in order:
        if positions[i] == chairs[i]:
            continue
        nearest = min((distance(chairs[i], p) for p in others), default=0)
        # A chair that already stood over an edge does not stop the others.
        falls_off = stage.fits(chairs[i]) and not stage.fits(positions[i])
        too_low = positions[i][1] > max(chairs[i][1], CONDUCTOR[1])
        too_close = any(
            distance(positions[i], p) < nearest and not stage.have_room(positions[i], p) for p in others
        )
        if falls_off or too_low or too_close:
            return None

    return _Option(new_chair, positions, sum(distance(chairs[i], positions[i]) for i in order))


def _move(p: Point, straight: bool, delta: float) -> Point:
    """Moves a chair ``delta`` along its row: in x, or in angle along its own arc."""
    if delta == 0:
        return p
    return (p[0] + delta, p[1]) if straight else on_arc(radius(p), angle(p) + delta)


# --- Free places without shifting --------------------------------------------------


def _free_places(
    stage: Stage, chairs: Sequence[Point], neighbours: Sequence[Point]
) -> Iterator[tuple[Point, bool]]:
    """Places next to each neighbour, with whether they are in the same row.

    First right next to the neighbour in its own row, then in the rows in front and behind.
    """
    for neighbour in neighbours:
        x, y = neighbour
        straight = _in_straight_row(stage, neighbour, chairs)
        own_radius, own_angle = radius(neighbour), angle(neighbour)

        if straight or own_radius:
            for k in (1, 2, 3):
                for side in (-1, 1):
                    offset = side * k * stage.chair_spacing
                    yield (x + offset, y) if straight else on_arc(own_radius, own_angle + offset / own_radius), True

        for row in (-1, 1):
            row_radius = own_radius + row * stage.row_spacing
            if not straight and row_radius < CHAIR_DIAMETER:
                continue
            for step in (-1, -0.5, 0, 0.5, 1):
                offset = step * stage.chair_spacing
                yield (
                    (x + offset, y - row * stage.row_spacing)
                    if straight
                    else on_arc(row_radius, own_angle + offset / row_radius)
                ), False


def _in_straight_row(stage: Stage, chair: Point, chairs: Sequence[Point]) -> bool:
    """Whether the chair stands in a straight row (e.g. a big band).

    That is: at least two other chairs right next to it at exactly the same height, which never
    happens in an arc.
    """
    near = [p for p in chairs if abs(p[1] - chair[1]) < 3 and abs(p[0] - chair[0]) < 2.5 * stage.chair_spacing]
    return len(near) >= 3


def _nearest_free(stage: Stage, chairs: Sequence[Point], target: Point) -> Point:
    # Stage completely full: then use the target itself, the user can drag the chair.
    return stage.nearest_free(target, chairs) or stage.keep_on(rounded(target))


def _centre(points: Sequence[Point]) -> Point:
    return mean(p[0] for p in points), mean(p[1] for p in points)
