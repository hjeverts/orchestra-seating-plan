# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tidies up the spacing between chairs without rearranging the setup.

Chairs that stand close together on (roughly) the same arc around the conductor form a row; that
row is put on a single arc with equal spacing, keeping the outer chairs and the order as they
were. Straight rows (e.g. a big band) are handled the same way, but horizontally. Loose chairs
stay where they are, unless they overlap another chair or have less room than the user chose.

Rows that are closer together than the distance the user chose move to the back.

After that no chair may stand over the edge of the stage or a riser. A row where that happens keeps
its shape and order: its chairs move along the row, to one side of the edge, or the whole row moves a
little to the front or the back. Only if there is no room for the row like that, its chairs go to the
nearest free places.
"""

import math
from collections.abc import Callable, Sequence
from itertools import combinations
from statistics import median
from typing import NamedTuple

from .geometry import (
    CHAIR_DIAMETER,
    CONDUCTOR,
    Point,
    angle,
    clamp,
    distance,
    on_arc,
    radius,
    rounded,
)
from .stage import CLEARANCE, Stage

#: How often to align again after chairs had to move away from an edge.
_MAX_ROUNDS = 8

#: Chairs closer together than this belong to the same row.
_NEIGHBOUR_DISTANCE = CHAIR_DIAMETER * 1.9

#: The same, as part of the distance between chairs, if that is large.
_NEIGHBOUR_SHARE = 1.4

#: How far chairs in one row may deviate from the arc (or straight line).
_ROW_TOLERANCE = 25

#: How far a whole row may move to the front or the back to stay clear of an edge.
_MAX_ROW_SHIFT = 60

#: How often to align again after chairs had to move away from an edge.
_MAX_ROUNDS = 8

#: Chairs closer together than this overlap (positions are in whole centimetres, hence the 1).
_OVERLAP = CHAIR_DIAMETER - 1


class Row(NamedTuple):
    #: Indexes of the chairs in the row, in ascending order.
    chairs: list[int]
    straight: bool


def align(chairs: Sequence[Point], stage: Stage = Stage()) -> list[Point]:
    """Returns the new position for each chair (in the same order)."""
    positions, moved = _align_once(chairs, stage)
    # Chairs that moved away from an edge can make other rows; go on until that settles, so
    # aligning again changes nothing.
    for _ in range(_MAX_ROUNDS):
        if not moved:
            break
        before = positions
        positions, _ = _align_once(before, stage)
        moved = any(distance(a, b) > 1.5 for a, b in zip(before, positions, strict=True))
    return positions


def _align_once(chairs: Sequence[Point], stage: Stage) -> tuple[list[Point], bool]:
    """The new positions, and whether chairs had to move away from an edge."""
    positions = list(chairs)
    rows = find_rows(chairs, stage)
    for row, line in zip(rows, _lines(chairs, rows, stage), strict=True):
        if row.straight:
            _align_straight(chairs, positions, row.chairs, line, stage)
        else:
            _align_arc(chairs, positions, row.chairs, line, stage)

    _push_loose_chairs(positions, {i for row in rows for i in row.chairs}, stage)
    positions = [rounded(p) for p in positions]
    aligned = list(positions)
    _keep_from_falling(positions, rows, stage)
    return positions, positions != aligned


def chairs_without_room(aligned: Sequence[Point], stage: Stage) -> int:
    """After aligning: how many chairs there was no safe place for, because the stage is full."""
    kept: list[Point] = []
    for p in aligned:
        # On the standard stage chairs can overlap for another reason, see _keep_from_falling.
        overlaps = stage != Stage() and any(distance(p, other) < _OVERLAP for other in kept)
        if stage.fits(p) and not overlaps:
            kept.append(p)
    return len(aligned) - len(kept)


def cramped_chairs(aligned: Sequence[Point], stage: Stage) -> int:
    """After aligning: how many chairs have less room than the user chose."""
    if stage.has_old_spacing:
        return 0
    return sum(
        any(i != j and not stage.have_room(p, other) for j, other in enumerate(aligned))
        for i, p in enumerate(aligned)
    )


def find_rows(chairs: Sequence[Point], stage: Stage = Stage()) -> list[Row]:
    """Finds arcs (same distance to the conductor) and straight rows (same height).

    At the sides of an arc layout, chairs from different arcs are also at the same height; so per
    chair the largest row wins, and with equal size the arc.
    """
    near = max(_NEIGHBOUR_DISTANCE, _NEIGHBOUR_SHARE * stage.chair_spacing)
    arcs = _find_connected(chairs, near, lambda a, b: abs(radius(a) - radius(b)) < _ROW_TOLERANCE)
    lines = _find_connected(chairs, near, lambda a, b: abs(a[1] - b[1]) < _ROW_TOLERANCE)
    candidates = [Row(chairs, False) for chairs in arcs] + [Row(chairs, True) for chairs in lines]
    candidates.sort(key=lambda row: (-len(row.chairs), row.straight))

    taken: set[int] = set()
    chosen = []
    for row in candidates:
        if taken.isdisjoint(row.chairs):
            chosen.append(row)
            taken.update(row.chairs)
    return chosen


def _find_connected(
    chairs: Sequence[Point], near: float, in_line: Callable[[Point, Point], bool]
) -> list[list[int]]:
    """Groups of two or more chairs linked through neighbours (close together and in line)."""
    parent = list(range(len(chairs)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(chairs):
        for j in range(i + 1, len(chairs)):
            b = chairs[j]
            if distance(a, b) < near and in_line(a, b):
                parent[root(i)] = root(j)

    groups: dict[int, list[int]] = {}
    for i in range(len(chairs)):
        groups.setdefault(root(i), []).append(i)
    return [group for group in groups.values() if len(group) >= 2]


def _lines(chairs: Sequence[Point], rows: Sequence[Row], stage: Stage) -> list[float]:
    """The radius of each arc and the height of each straight row.

    That is where the row is now, or further to the back if it is too close to the row before it.
    """
    lines = [median(chairs[i][1] if row.straight else radius(chairs[i]) for i in row.chairs) for row in rows]
    if stage.has_old_spacing:
        return lines

    # As distances to the front, so both kinds of rows work the same. Arcs and straight rows do not
    # push each other: which one is in front is not always clear.
    for straight in (False, True):
        done: list[tuple[float, float, float]] = []
        sign = -1 if straight else 1
        for k in sorted((k for k, row in enumerate(rows) if row.straight == straight), key=lambda k: sign * lines[k]):
            along = [chairs[i][0] if straight else angle(chairs[i]) for i in rows[k].chairs]
            line = sign * lines[k]
            if not straight:
                # A half circle has to be long enough for all chairs.
                line = max(line, stage.chair_spacing * (len(along) - 1) / math.pi)
            edge = stage.chair_spacing / 2 / (1 if straight else max(line, 1))
            low, high = min(along) - edge, max(along) + edge
            for other, other_low, other_high in done:
                if low < other_high and other_low < high:
                    line = max(line, other + stage.row_spacing)
            done.append((line, low, high))
            lines[k] = sign * line
    return lines


def _align_arc(
    chairs: Sequence[Point], positions: list[Point], row: list[int], row_radius: float, stage: Stage
) -> None:
    order = sorted(row, key=lambda i: angle(chairs[i]))
    start, end = angle(chairs[order[0]]), angle(chairs[order[-1]])

    # Too tight? Then widen the row around its middle, but not past the conductor.
    needed = stage.chair_spacing / row_radius * (len(order) - 1) if row_radius else math.inf
    if end - start < needed:
        start, end = _widen(start, end, needed, 0, math.pi)

    step = (end - start) / (len(order) - 1)
    for k, i in enumerate(order):
        positions[i] = stage.keep_on(on_arc(row_radius, start + k * step))


def _align_straight(
    chairs: Sequence[Point], positions: list[Point], row: list[int], y: float, stage: Stage
) -> None:
    order = sorted(row, key=lambda i: chairs[i][0])
    start, end = chairs[order[0]][0], chairs[order[-1]][0]

    needed = stage.chair_spacing * (len(order) - 1)
    if end - start < needed:
        start, end = _widen(start, end, needed, stage.left + CHAIR_DIAMETER / 2, stage.right - CHAIR_DIAMETER / 2)

    step = (end - start) / (len(order) - 1)
    for k, i in enumerate(order):
        positions[i] = stage.keep_on((start + k * step, y))


def _widen(start: float, end: float, needed: float, low: float, high: float) -> tuple[float, float]:
    """Makes [start, end] ``needed`` wide around its middle, within [low, high]."""
    needed = min(needed, high - low)
    middle = clamp((start + end) / 2, low + needed / 2, high - needed / 2)
    return middle - needed / 2, middle + needed / 2


def _push_loose_chairs(positions: list[Point], in_row: set[int], stage: Stage) -> None:
    """Pushes loose chairs that overlap another chair a little out of the way."""
    loose = [i for i in range(len(positions)) if i not in in_row]
    for _ in range(50):
        moved = False
        for i in loose:
            for j in range(len(positions)):
                if i == j:
                    continue
                (x, y), (other_x, other_y) = positions[i], positions[j]
                apart = distance(positions[i], positions[j])
                if apart >= CLEARANCE:
                    continue

                # Away from the other chair; if they are exactly on top of each other, to the right.
                dx, dy = ((x - other_x) / apart, (y - other_y) / apart) if apart > 0.01 else (1.0, 0.0)
                # Two loose chairs each move half the way; otherwise only the loose one moves.
                push = (CLEARANCE - apart) * (1.0 if j in in_row else 0.5)
                positions[i] = stage.keep_on((x + dx * push, y + dy * push))
                moved = True
        if not moved:
            return


# --- Not over the edge of the stage or a riser ----------------------------------------


def _keep_from_falling(positions: list[Point], rows: Sequence[Row], stage: Stage) -> None:
    """Moves chairs that stand over an edge, or that no longer have room, to a safe place."""
    # On the standard stage, rows that overlap each other stay as they are, as in every version so
    # far. On a stage the user has set up there may be less room, so there they make way.
    make_way = stage != Stage()
    kept: list[Point] = []

    def is_clear(p: Point) -> bool:
        return all(distance(p, other) >= _OVERLAP for other in kept)

    def can_stay(places: Sequence[Point]) -> bool:
        return _is_safe(places, stage) and (not make_way or all(is_clear(p) for p in places))

    # First everything that can stay; the others have to find a place around it.
    to_move, homeless = [], []
    for row in rows:
        places = [positions[i] for i in row.chairs]
        if can_stay(places):
            kept += places
        else:
            to_move.append(row)
    in_row = {i for row in rows for i in row.chairs}
    for i, p in enumerate(positions):
        if i not in in_row:
            if can_stay([p]) and (stage.has_old_spacing or all(stage.have_room(p, other) for other in kept)):
                kept.append(p)
            else:
                homeless.append(i)

    for row in to_move:
        found = _fit_row(positions, row, kept, stage)
        if found:
            for i, place in found.items():
                positions[i] = place
            kept += found.values()
        else:
            for i in row.chairs:
                p = positions[i]
                if stage.fits(p) and is_clear(p):
                    kept.append(p)
                else:
                    homeless.append(i)

    for i in homeless:
        # On a full stage it stays where it is; the app shows which chairs do not fit.
        positions[i] = stage.nearest_free(positions[i], kept) or stage.keep_on(positions[i])
        kept.append(positions[i])


def _is_safe(row: Sequence[Point], stage: Stage) -> bool:
    """Whether no chair of a row falls, and there is enough room for all of them."""
    return all(stage.fits(p) for p in row) and all(distance(a, b) >= _OVERLAP for a, b in combinations(row, 2))


def _fit_row(positions: Sequence[Point], row: Row, others: Sequence[Point], stage: Stage) -> dict[int, Point] | None:
    """New places for the chairs of a row: in the same order and clear of ``others``, with as little
    movement as possible. None if there is no room."""
    along = {i: positions[i][0] if row.straight else angle(positions[i]) for i in row.chairs}
    order = sorted(row.chairs, key=lambda i: along[i])
    wanted = [along[i] for i in order]
    line = median(positions[i][1] if row.straight else radius(positions[i]) for i in order)

    # With the distances the user chose, or if that is not possible just enough.
    for spacing, has_room in (
        (stage.chair_spacing, stage.have_room),
        (CLEARANCE, lambda a, b: distance(a, b) >= CLEARANCE),
    ):
        best: list[Point] | None = None
        best_cost = math.inf
        for shift in sorted(range(-_MAX_ROW_SHIFT, _MAX_ROW_SHIFT + 1, 10), key=abs):
            shift_cost = len(order) * shift**2
            if shift_cost >= best_cost:
                break
            if not row.straight and line + shift < CHAIR_DIAMETER:
                continue
            free = _free_places_in_row(row.straight, line + shift, wanted, others, stage, has_room)
            # From here on everything is in centimetres along the row.
            scale = 1 if row.straight else line + shift
            found = _spread([w * scale for w in wanted], [a * scale for a, _ in free], spacing)
            if found and found[0] + shift_cost < best_cost:
                best_cost = found[0] + shift_cost
                best = [free[k][1] for k in found[1]]
        if best:
            return dict(zip(order, best, strict=True))
    return None


def _free_places_in_row(
    straight: bool,
    line: float,
    wanted: Sequence[float],
    others: Sequence[Point],
    stage: Stage,
    has_room: Callable[[Point, Point], bool],
) -> list[tuple[float, Point]]:
    """All places in a row (each with its position along the row) where a chair can stand safely.

    ``line`` is the height of a straight row, or the radius of an arc.
    """
    if straight:
        low, high, step = stage.left, stage.right, 5.0
    else:
        low, high, step = min(0, wanted[0]), max(math.pi, wanted[-1]), 5 / line
    # The wanted places too, so a chair that can stay there does not move at all.
    places = sorted({*wanted, *(low + k * step for k in range(int((high - low) / step) + 1))})
    result = []
    for place in places:
        p = rounded((place, line) if straight else on_arc(line, place))
        if (
            stage.fits(p)
            and distance(p, CONDUCTOR) >= CHAIR_DIAMETER + 10
            and all(has_room(p, other) for other in others)
        ):
            result.append((place, p))
    return result


def _spread(wanted: Sequence[float], free: Sequence[float], spacing: float) -> tuple[float, list[int]] | None:
    """Chooses a place in ``free`` (ascending) for each wanted position, in the same order and at
    least ``spacing`` apart, with the smallest sum of squared differences.

    Returns that sum and the indexes of the places; None if there is not enough room.
    """
    # costs[j] is the lowest cost for the chairs so far, with the last one on place j.
    costs = [0.0] * len(free)
    previous: list[list[int]] = []
    for k, target in enumerate(wanted):
        new_costs, came_from = [], []
        best, best_cost, behind = -1, 0.0 if k == 0 else math.inf, 0
        for place in free:
            while k and free[behind] <= place - spacing + 1e-6:
                if costs[behind] < best_cost:
                    best, best_cost = behind, costs[behind]
                behind += 1
            new_costs.append(best_cost + (place - target) ** 2)
            came_from.append(best)
        costs = new_costs
        previous.append(came_from)

    last = min(range(len(free)), key=lambda j: costs[j], default=None)
    if last is None or costs[last] == math.inf:
        return None
    chosen = [last]
    for came_from in reversed(previous[1:]):
        chosen.append(came_from[chosen[-1]])
    return costs[last], chosen[::-1]
