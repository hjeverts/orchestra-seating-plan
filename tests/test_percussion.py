# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The standard arrangements include the large percussion instruments."""

from itertools import combinations

import pytest

from orchestra_seating.core.alignment import cramped_chairs
from orchestra_seating.core.geometry import CONDUCTOR, distance
from orchestra_seating.core.objects import ObjectKind, StageObject, towards_conductor
from orchestra_seating.core.percussion import INSTRUMENTS, PLAYERS
from orchestra_seating.core.stage import NEW_STAGE, Stage
from orchestra_seating.core.standard_arrangements import OrchestraType, create

every_orchestra = pytest.mark.parametrize("orchestra", OrchestraType, ids=lambda o: o.value)


@every_orchestra
def test_one_instrument_for_each_player(orchestra):
    assert len(INSTRUMENTS[orchestra]) == sum(c.instrument_id in PLAYERS for c in create(orchestra))


@every_orchestra
@pytest.mark.parametrize("stage", [NEW_STAGE, Stage()], ids=["new", "old"])
def test_a_standard_arrangement_has_its_percussion(session, orchestra, stage):
    session.stage = stage
    session.standard_arrangement(orchestra)
    objects = session.stage.objects
    assert tuple(o.kind for o in objects) == INSTRUMENTS[orchestra]
    assert session.message.startswith("Standard arrangement for ")
    assert all(map(session.is_safe, session.chairs))
    assert cramped_chairs([(c.x, c.y) for c in session.chairs], session.stage) == 0
    assert not any(a.overlaps(b) for a, b in combinations(objects, 2))

    players = [c for c in session.chairs if c.instrument_id in PLAYERS]
    others = [c for c in session.chairs if c.instrument_id not in PLAYERS]
    for player, item in zip(players, objects, strict=True):
        assert 30 <= item.distance_to((player.x, player.y)) < 60, "the player is at the instrument"
        assert distance((player.x, player.y), item.player) < 2, "behind it"
        if orchestra is OrchestraType.BIG_BAND:
            assert item.rotation == 0
        else:
            # In the arc of the orchestra: the conductor is straight ahead.
            assert item.rotation == towards_conductor((player.x, player.y))
        if item.kind is ObjectKind.DRUM_KIT:
            assert distance((item.x, item.y), (player.x, player.y)) < 60, "the drummer is between the drums"
        if stage == NEW_STAGE:
            assert all(item.distance_to((c.x, c.y)) >= 40 for c in others), "not against the chairs of others"
    # The others are where they were without percussion, or a few centimetres from there if one of
    # them was over the edge of the stage.
    expected = [c for c in create(orchestra, stage) if c.instrument_id not in PLAYERS]
    assert all(distance((a.x, a.y), (b.x, b.y)) < 5 for a, b in zip(others, expected, strict=True))

    session.align_chairs()
    assert session.stage.objects == objects
    for player, item in zip(players, objects, strict=True):
        assert 30 <= item.distance_to((player.x, player.y)) < 70, "still at the instrument"


def test_the_percussion_is_behind_the_orchestra(session):
    session.standard_arrangement(OrchestraType.CONCERT_BAND)
    farthest = max(distance((c.x, c.y), CONDUCTOR) for c in session.chairs if c.instrument_id == "trumpet")
    assert all(distance((c.x, c.y), CONDUCTOR) > farthest for c in session.chairs if c.instrument_id in PLAYERS)


def test_a_new_arrangement_starts_with_percussion(session):
    assert tuple(o.kind for o in session.stage.objects) == INSTRUMENTS[OrchestraType.SYMPHONY_ORCHESTRA]


def test_obstacles_stay_and_instruments_keep_their_size(session):
    column = StageObject(ObjectKind.COLUMN, 300, 350, 50, 50)
    session.stage = NEW_STAGE.with_object(column).with_object(StageObject(ObjectKind.DRUM_KIT, 900, 0, 150, 110))
    before = session.stage
    session.standard_arrangement(OrchestraType.BIG_BAND)
    obstacle, drum_kit = session.stage.objects
    assert obstacle == column
    assert (drum_kit.kind, drum_kit.width, drum_kit.depth) == (ObjectKind.DRUM_KIT, 150, 110)
    session.standard_arrangement(OrchestraType.FANFARE_BAND)
    assert len(session.stage.objects) == 5, "no second drum kit"
    session.undo()
    session.undo()
    assert session.stage == before


def test_an_instrument_without_room_is_left_out_and_mentioned(session):
    session.stage = NEW_STAGE.with_object(StageObject(ObjectKind.DRUM_KIT, 0, 0, 1000, 1000))
    session.standard_arrangement(OrchestraType.BIG_BAND)
    assert session.stage.objects == ()
    assert session.message == "Standard arrangement set out, but there is no room on the stage for: Drum kit."
    assert all(map(session.is_safe, session.chairs))


def test_a_small_stage_mentions_the_instruments_and_the_chairs(session):
    session.set_stage(1200, 700, 80, 120)
    session.standard_arrangement(OrchestraType.CONCERT_BAND)
    assert 0 < len(session.stage.objects) < len(INSTRUMENTS[OrchestraType.CONCERT_BAND])
    assert "there is no room on the stage for: " in session.message
    assert session.message.endswith("Make the stage larger or the distances smaller.")
