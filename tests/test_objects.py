# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""Large instruments and obstacles on the stage: chairs go around them."""

import math
from dataclasses import replace

import pytest

from orchestra_seating.core import standard_arrangements
from orchestra_seating.core.alignment import align, chairs_without_room
from orchestra_seating.core.objects import STANDARD_SIZES, ObjectKind, StageObject, player_place, timpani_layout, towards_conductor
from orchestra_seating.core.percussion import without_instruments
from orchestra_seating.core.placement import find_place
from orchestra_seating.core.stage import NEW_STAGE, Riser, Stage
from orchestra_seating.core.standard_arrangements import OrchestraType

COLUMN = StageObject(ObjectKind.COLUMN, 300, 350, 50, 50)
BOX = StageObject(ObjectKind.OTHER, 600, 300, 200, 100)


def test_every_kind_has_a_size():
    assert STANDARD_SIZES.keys() == set(ObjectKind)


def test_distance_to_an_object():
    assert BOX.distance_to((600, 300)) == 0
    assert BOX.distance_to((730, 300)) == 30 and BOX.distance_to((600, 200)) == 50
    turned = replace(BOX, rotation=90)
    assert turned.distance_to((600, 200)) == pytest.approx(0) and turned.distance_to((730, 300)) == pytest.approx(80)
    assert COLUMN.distance_to((330, 390)) == 25, "a column is round"


def test_the_player_fits_between_the_timpani():
    for width, count in ((235, 4), (180, 3), (130, 2), (70, 1)):
        assert len(timpani_layout(width, 135).drums) == count
    for rotation in (0, 90, 200):
        timpani = StageObject(ObjectKind.TIMPANI, 600, 200, 235, 135, rotation)
        assert timpani.distance_to((600, 200)) < 30, "on the drums"
    x, y = timpani_layout(235, 135).player
    assert StageObject(ObjectKind.TIMPANI, 600, 200, 235, 135).distance_to((600 + x, 200 + y)) > 40


def test_the_drummer_fits_between_the_drums():
    x, y = player_place(ObjectKind.DRUM_KIT, 180, 120)
    assert y > -60, "within the kit"
    for rotation in (0, 90, 215):
        kit = StageObject(ObjectKind.DRUM_KIT, 600, 200, 180, 120, rotation)
        turn = math.radians(rotation)
        stool = 600 + x * math.cos(turn) - y * math.sin(turn), 200 + x * math.sin(turn) + y * math.cos(turn)
        assert Stage(objects=(kit,)).fits(stool)
        assert kit.distance_to((600, 200)) < 30, "on the drums"
    for width, depth in ((100, 80), (300, 120), (180, 60)):
        kit = StageObject(ObjectKind.DRUM_KIT, 0, 0, width, depth)
        assert kit.distance_to(player_place(kit.kind, width, depth)) >= 30


def test_the_direction_of_the_conductor():
    assert towards_conductor((600, 100)) == 0
    assert towards_conductor((1100, 140)) == 45, "clockwise, on the right"
    assert towards_conductor((100, 140)) == 315


def test_the_player_turns_along_with_the_instrument(session):
    session.standard_arrangement(OrchestraType.FANFARE_BAND)
    index = [o.kind for o in session.stage.objects].index(ObjectKind.GLOCKENSPIEL)
    before = session.stage.objects[index]
    player = min(session.chairs, key=lambda c: math.dist((c.x, c.y), before.player))
    others = [(c.x, c.y) for c in session.chairs if c is not player]
    place = player.x, player.y
    session.rotate_object(index, 90)
    after = session.stage.objects[index]
    assert (after.x, after.y, after.rotation) == (before.x, before.y, 90)
    assert (player.x, player.y) == pytest.approx(after.player, abs=1) and player.x > after.x
    assert [(c.x, c.y) for c in session.chairs if c is not player] == others
    session.undo()
    assert session.stage.objects[index] == before
    assert place in [(c.x, c.y) for c in session.chairs]


def test_a_chair_elsewhere_does_not_turn_along(session):
    session.stage = NEW_STAGE.with_object(StageObject(ObjectKind.MARIMBA, 600, 0, 250, 100))
    del session.chairs[1:]
    session.move_chair(session.chairs[0].id, 660, -82)
    session.rotate_object(0, 45)
    assert (session.chairs[0].x, session.chairs[0].y) == (660, -82)


def test_objects_overlap():
    assert BOX.overlaps(replace(BOX, x=790)) and not BOX.overlaps(replace(BOX, x=800))
    # Corner to corner: the rectangles around them overlap, the objects do not.
    turned = replace(BOX, rotation=45)
    assert turned.overlaps(BOX) and not turned.overlaps(replace(turned, x=680, y=220))


@pytest.mark.parametrize("orchestra", OrchestraType, ids=lambda o: o.value)
def test_chairs_go_around_objects(orchestra):
    stage = replace(NEW_STAGE, width=1500, depth=1000, objects=(COLUMN, replace(BOX, rotation=30)))
    chairs = [(c.x, c.y) for c in standard_arrangements.create(orchestra, stage)]
    aligned = align(chairs, stage)
    assert all(o.distance_to(p) >= 30 for o in stage.objects for p in aligned)
    assert all(map(stage.fits, aligned)) and chairs_without_room(aligned, stage) == 0
    for neighbour in range(0, len(chairs), 6):
        assert stage.fits(find_place(aligned, [neighbour], stage).new_chair)


def test_objects_stay_on_the_stage():
    stage = Stage().with_object(replace(BOX, x=5000, y=-5000, rotation=90))
    assert (stage.objects[0].x, stage.objects[0].y) == (1150, 100)
    [moved] = stage.resized(600, 400).objects
    assert (moved.x, moved.y) == (850, 400)
    [too_large] = Stage(200, 200).with_object(replace(BOX, width=900)).objects
    assert (too_large.x, too_large.y) == (600, 550)


def test_an_object_over_the_edge_of_a_riser_does_not_fit():
    stage = Stage(risers=(Riser(500, 0, 400, 300, 20),))
    assert not stage.object_fits(BOX)
    assert stage.object_fits(replace(BOX, x=700, y=150)) and stage.object_fits(replace(BOX, y=400))


def test_a_new_instrument_goes_near_its_player(session):
    session.set_stage(1500, 1000, 80, 120)
    session.standard_arrangement(OrchestraType.CONCERT_BAND)
    session.stage = without_instruments(session.stage)
    player = next(c for c in session.chairs if c.instrument_id == "timpani")
    session.add_object(ObjectKind.TIMPANI)
    [timpani] = session.stage.objects
    x, y = timpani_layout(timpani.width, timpani.depth).player
    assert (timpani.x + x, timpani.y + y) == pytest.approx((player.x, player.y), abs=1)
    place = player.x, player.y
    session.align_chairs()
    assert all(map(session.is_safe, session.chairs))
    assert (player.x, player.y) == pytest.approx(place, abs=20), "still between the drums"
    session.add_object(ObjectKind.MARIMBA)
    assert all(map(session.is_safe, session.chairs)), "in a place without chairs"
    session.add_object(ObjectKind.TIMPANI)
    assert not timpani.overlaps(session.stage.objects[2])


def test_adding_an_object_can_be_undone_and_is_saved(session):
    session.stage = NEW_STAGE
    session.add_object(ObjectKind.MARIMBA)
    session.edit_object(0, 200, 90, 405, "")
    assert session.stage.objects[0].rotation == 45
    stage = session.stage
    session.rename("Kerk")
    session.save()
    session.remove_object(0)
    session.open("Kerk")
    assert session.stage == stage
    for _ in range(4):
        session.undo()
    assert session.stage.objects == ()


def test_a_chair_on_an_obstacle_gives_a_warning(session):
    session.stage = NEW_STAGE
    session.add_object(ObjectKind.COLUMN)
    chair = session.chairs[0]
    session.move_object(0, chair.x, chair.y)
    assert not session.is_safe(chair)
    assert "over an edge or an object" in session.message
    session.align_chairs()
    assert all(map(session.is_safe, session.chairs))
