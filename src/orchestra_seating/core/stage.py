# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The floor the chairs stand on: the size of the stage, the risers on it, and the room per chair,
and the things that are in the way.

All sizes are in centimetres. The conductor always has the same coordinates, at the front in the
middle: a wider stage grows to the left and the right, a deeper one to the back. So the chairs keep
their place around the conductor when the size of the stage changes, and coordinates can be negative.
"""

import heapq
import math
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace

from .geometry import CHAIR_DIAMETER, CONDUCTOR, STAGE_HEIGHT, STAGE_WIDTH, Point, clamp, distance
from .objects import StageObject

#: The smallest and largest width and depth of a stage.
MIN_STAGE_SIZE, MAX_STAGE_SIZE = 200.0, 4000.0

#: The smallest and largest width and depth of a riser. A chair needs CHAIR_DIAMETER.
MIN_RISER_SIZE, MAX_RISER_SIZE = 50.0, 2000.0

MIN_RISER_HEIGHT, MAX_RISER_HEIGHT = 5.0, 300.0

#: Risers are moved in steps of this size, so it is easy to put them against each other.
RISER_STEP = 10.0

#: A new or shifted chair may not be closer than this to another chair.
CLEARANCE = CHAIR_DIAMETER + 2

#: From one chair to the next in a row, and from one row to the next, centre to centre. Until version
#: 2.2 there was no choice; those arrangements keep the distances they were made with.
OLD_CHAIR_SPACING, OLD_ROW_SPACING = 66.0, 80.0

#: For new arrangements: with room for a music stand in front of every chair. Wenger, a maker of
#: orchestra risers, counts on 32 inch (81 cm) per chair and has risers 4 feet (122 cm) deep.
CHAIR_SPACING, ROW_SPACING = 80.0, 120.0

MIN_SPACING, MAX_SPACING = 65.0, 200.0

#: The part of the wanted distance that will do: chairs are in whole centimetres, and next to each other
#: in an arc they are a little closer than along the arc.
_ENOUGH = 0.96

_EDGE = CHAIR_DIAMETER / 2


@dataclass(frozen=True)
class Riser:
    """A raised part of the stage; ``x`` and ``y`` are its left back corner."""

    x: float
    y: float
    width: float
    depth: float
    height: float

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def front(self) -> float:
        return self.y + self.depth

    def overlaps(self, left: float, back: float, right: float, front: float) -> bool:
        """Whether part of the riser is within this rectangle; touching it does not count."""
        return self.x < right and self.right > left and self.y < front and self.front > back


@dataclass(frozen=True)
class Stage:
    width: float = STAGE_WIDTH
    depth: float = STAGE_HEIGHT
    #: Risers against each other with the same height are one floor. Where risers overlap, the
    #: highest one counts.
    risers: tuple[Riser, ...] = ()
    chair_spacing: float = OLD_CHAIR_SPACING
    row_spacing: float = OLD_ROW_SPACING
    #: Large instruments and obstacles; no chair can stand there.
    objects: tuple[StageObject, ...] = ()

    @property
    def left(self) -> float:
        return CONDUCTOR[0] - self.width / 2

    @property
    def right(self) -> float:
        return CONDUCTOR[0] + self.width / 2

    @property
    def back(self) -> float:
        return STAGE_HEIGHT - self.depth

    @property
    def front(self) -> float:
        return STAGE_HEIGHT

    # --- Chairs on the stage -----------------------------------------------------------

    @property
    def has_old_spacing(self) -> bool:
        """The distances of version 2.2 and earlier: chairs only have to stay clear of each other."""
        return (self.chair_spacing, self.row_spacing) == (OLD_CHAIR_SPACING, OLD_ROW_SPACING)

    def have_room(self, a: Point, b: Point) -> bool:
        """Whether two chairs are far enough apart: beside each other by the distance between chairs,
        and in front of each other by the distance between rows."""
        apart = distance(a, b)
        if self.has_old_spacing or apart < CLEARANCE:
            return apart >= CLEARANCE
        if apart >= max(self.chair_spacing, self.row_spacing):
            return True
        dx, dy = b[0] - a[0], b[1] - a[1]
        # "In front" is towards the conductor in an arc, and towards the audience in a straight row.
        x, y = CONDUCTOR[0] - (a[0] + b[0]) / 2, CONDUCTOR[1] - (a[1] + b[1]) / 2
        length = math.hypot(x, y)
        to_front = [(0.0, 1.0)] + ([(x / length, y / length)] if length else [])
        return any(
            math.hypot((dx * fy - dy * fx) / self.chair_spacing, (dx * fx + dy * fy) / self.row_spacing) >= _ENOUGH
            for fx, fy in to_front
        )

    def fits(self, chair: Point) -> bool:
        """Whether a chair stands safely: fully on the stage, not over the edge of a riser, and
        not on an object."""
        left, back, right, front = chair[0] - _EDGE, chair[1] - _EDGE, chair[0] + _EDGE, chair[1] + _EDGE
        if left < self.left or right > self.right or back < self.back or front > self.front:
            return False
        if any(o.distance_to(chair) < _EDGE for o in self.objects):
            return False
        return self._is_level(left, back, right, front)

    def object_fits(self, item: StageObject) -> bool:
        """Whether an object stands level: not over the edge of a riser."""
        return self._is_level(*item.bounds)

    def _is_level(self, left: float, back: float, right: float, front: float) -> bool:
        under = [r for r in self.risers if r.overlaps(left, back, right, front)]
        if not under:
            return True
        # The highest floor has to be below the whole rectangle.
        top = max(r.height for r in under)
        return _covers([r for r in under if r.height == top], left, back, right, front)

    def is_free(self, position: Point, chairs: Iterable[Point]) -> bool:
        """Whether a new chair can stand here: safely, not in front of or on the conductor, and
        with enough room to the other chairs."""
        return self._is_possible(position) and all(self.have_room(position, p) for p in chairs)

    def _is_possible(self, position: Point) -> bool:
        return (
            position[1] <= CONDUCTOR[1]
            and distance(position, CONDUCTOR) >= CHAIR_DIAMETER + 10
            and self.fits(position)
        )

    def nearest_free(self, target: Point, chairs: Sequence[Point]) -> Point | None:
        """The free place closest to ``target`` (in steps of 10); None if the stage is full.

        If there is no place with enough room, it is one where the chair just fits.
        """
        places = [
            (distance((x, y), target), x, y)
            for x in _steps(self.left, self.right)
            for y in _steps(self.back, self.front)
        ]
        heapq.heapify(places)
        just_fits = None
        while places:
            _, x, y = heapq.heappop(places)
            if not self._is_possible((x, y)) or any(distance((x, y), p) < CLEARANCE for p in chairs):
                continue
            if all(self.have_room((x, y), p) for p in chairs):
                return x, y
            just_fits = just_fits or (x, y)
        return just_fits

    def keep_on(self, chair: Point) -> Point:
        """The position, or the nearest one that is within the edges of the stage."""
        return (
            clamp(chair[0], self.left + _EDGE, self.right - _EDGE),
            clamp(chair[1], self.back + _EDGE, self.front - _EDGE),
        )

    def limit_move(
        self, chairs: Iterable[Point], objects: Iterable[StageObject], dx: float, dy: float
    ) -> tuple[float, float]:
        """How far these can move together without one of them leaving the stage."""
        areas = [(x - _EDGE, y - _EDGE, x + _EDGE, y + _EDGE) for x, y in chairs]
        areas += [o.bounds for o in objects]
        # What is over the edge already does not have to come back, but may not go further.
        return (
            clamp(
                dx,
                min(0.0, max((self.left - a[0] for a in areas), default=0.0)),
                max(0.0, min((self.right - a[2] for a in areas), default=0.0)),
            ),
            clamp(
                dy,
                min(0.0, max((self.back - a[1] for a in areas), default=0.0)),
                max(0.0, min((self.front - a[3] for a in areas), default=0.0)),
            ),
        )

    # --- Changing the stage --------------------------------------------------------------

    def resized(self, width: float, depth: float) -> "Stage":
        """The stage with another size; risers that would stick out move or become smaller."""
        stage = replace(self, width=width, depth=depth, risers=(), objects=())
        return replace(
            stage,
            risers=tuple(stage.inside(r) for r in self.risers),
            objects=tuple(stage.object_inside(o) for o in self.objects),
        )

    def with_riser(self, riser: Riser, index: int | None = None) -> "Stage":
        """The stage with one more riser, or with another one in place of riser ``index``."""
        risers = list(self.risers)
        if index is None:
            risers.append(self.inside(riser))
        else:
            risers[index] = self.inside(riser)
        return replace(self, risers=tuple(risers))

    def without_riser(self, index: int) -> "Stage":
        return replace(self, risers=self.risers[:index] + self.risers[index + 1 :])

    def inside(self, riser: Riser) -> Riser:
        """The riser within the edges of the stage; one larger than the stage is made to fit."""
        width, depth = min(riser.width, self.width), min(riser.depth, self.depth)
        return replace(
            riser,
            x=clamp(riser.x, self.left, self.right - width),
            y=clamp(riser.y, self.back, self.front - depth),
            width=width,
            depth=depth,
        )

    def with_object(self, item: StageObject, index: int | None = None) -> "Stage":
        """The stage with one more object, or with another one in place of object ``index``."""
        objects = list(self.objects)
        if index is None:
            objects.append(self.object_inside(item))
        else:
            objects[index] = self.object_inside(item)
        return replace(self, objects=tuple(objects))

    def without_object(self, index: int) -> "Stage":
        return replace(self, objects=self.objects[:index] + self.objects[index + 1 :])

    def object_inside(self, item: StageObject) -> StageObject:
        """The object within the edges of the stage; one that is too large is in the middle."""
        half_width, half_depth = item.half_size
        x = clamp(item.x, self.left + half_width, self.right - half_width)
        y = clamp(item.y, self.back + half_depth, self.front - half_depth)
        if half_width > self.width / 2:
            x = (self.left + self.right) / 2
        if half_depth > self.depth / 2:
            y = (self.back + self.front) / 2
        return replace(item, x=x, y=y)

    def place_for_object(self, item: StageObject, chairs: Sequence[Point]) -> StageObject:
        """The object at the nearest place without chairs and other objects, or where it is if there
        is no such place."""
        item = self.object_inside(item)
        half_width, half_depth = item.half_size
        places = [
            (distance((x, y), (item.x, item.y)), x, y)
            for x in _steps(self.left, self.right, half_width)
            for y in _steps(self.back, self.front, half_depth)
        ]
        heapq.heapify(places)
        while places:
            _, x, y = heapq.heappop(places)
            place = replace(item, x=x, y=y)
            if (
                all(place.distance_to(c) >= _EDGE for c in chairs)
                and place.is_clear_of_conductor(CHAIR_DIAMETER)
                and self.object_fits(place)
                and not any(place.overlaps(o) for o in self.objects)
            ):
                return place
        return item

    def place_for_riser(self, width: float, depth: float) -> Point:
        """The left back corner for a new riser: as far back as possible, and then close to the
        middle. Several risers of one size so form a row from the middle to the sides."""
        lefts = {CONDUCTOR[0] - width / 2}
        lefts |= {x for r in self.risers for x in (r.x - width, r.x, r.right, r.right - width)}
        backs = {self.back} | {r.front for r in self.risers}
        for y in sorted(backs):
            for x in sorted(lefts, key=lambda x: (abs(x + width / 2 - CONDUCTOR[0]), x)):
                inside = self.left <= x and x + width <= self.right and y + depth <= self.front
                if inside and not any(r.overlaps(x, y, x + width, y + depth) for r in self.risers):
                    return x, y
        return CONDUCTOR[0] - width / 2, self.back


#: The stage of a new arrangement: with these distances an orchestra needs more than 12 by 7 metres.
NEW_STAGE = Stage(1400.0, 900.0, chair_spacing=CHAIR_SPACING, row_spacing=ROW_SPACING)


def _covers(risers: Sequence[Riser], left: float, back: float, right: float, front: float) -> bool:
    """Whether the risers together cover the whole rectangle."""
    # Cut the rectangle along the edges of the risers; each piece is then covered or bare.
    xs = sorted({left, right} | {x for r in risers for x in (r.x, r.right) if left < x < right})
    ys = sorted({back, front} | {y for r in risers for y in (r.y, r.front) if back < y < front})
    return all(
        any(r.overlaps(x1, y1, x2, y2) for r in risers)
        for x1, x2 in zip(xs, xs[1:], strict=False)
        for y1, y2 in zip(ys, ys[1:], strict=False)
    )


def _steps(low: float, high: float, half_size: float = _EDGE) -> Iterator[float]:
    """Where the centre of a chair or an object can be between two edges."""
    value = low + half_size
    while value <= high - half_size:
        yield value
        value += 10
