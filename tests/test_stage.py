# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The size of the stage and the risers: no chair stands over an edge after aligning."""

from dataclasses import replace
from itertools import combinations

import pytest

from orchestra_seating.core import standard_arrangements
from orchestra_seating.core.alignment import align, chairs_without_room, cramped_chairs
from orchestra_seating.core.geometry import CONDUCTOR, distance
from orchestra_seating.core.placement import find_place
from orchestra_seating.core.percussion import without_instruments
from orchestra_seating.core.stage import NEW_STAGE, Riser, Stage
from orchestra_seating.core.standard_arrangements import OrchestraType

STAGES = {
    "narrow": Stage(1000, 700),
    "shallow": Stage(1200, 600),
    "small": Stage(900, 600),
    "one riser": Stage(risers=(Riser(200, 0, 800, 200, 40),)),
    "steps": Stage(
        1400,
        800,
        (Riser(-100, -100, 1400, 200, 60), Riser(-100, 100, 1400, 150, 40), Riser(0, 250, 1200, 100, 20)),
    ),
    "loose parts": Stage(risers=tuple(Riser(200 + 200 * i, 100 * j, 200, 100, 20) for i in range(4) for j in range(2))),
    "islands": Stage(risers=(Riser(0, 0, 200, 200, 40), Riser(1000, 0, 200, 200, 40), Riser(500, 0, 200, 100, 60))),
}
every_stage = pytest.mark.parametrize("stage", STAGES.values(), ids=STAGES.keys())
every_orchestra = pytest.mark.parametrize("orchestra", OrchestraType, ids=lambda o: o.value)


def positions(orchestra):
    return [(c.x, c.y) for c in standard_arrangements.create(orchestra)]


@every_stage
@every_orchestra
def test_after_aligning_every_chair_is_safe(stage, orchestra):
    aligned = align(positions(orchestra), stage)
    assert [p for p in aligned if not stage.fits(p)] == []
    assert min(distance(a, b) for a, b in combinations(aligned, 2)) >= 59
    assert chairs_without_room(aligned, stage) == 0
    # Aligning again changes next to nothing.
    assert max(distance(a, b) for a, b in zip(aligned, align(aligned, stage), strict=True)) <= 3


@every_stage
@every_orchestra
def test_a_new_chair_is_safe_and_pushes_no_chair_over_an_edge(stage, orchestra):
    chairs = align(positions(orchestra), stage)
    for neighbour in range(0, len(chairs), 5):
        place = find_place(chairs, [neighbour], stage)
        assert all(stage.fits(p) for p in [*place.chairs, place.new_chair])


def test_a_row_keeps_its_order_and_line_when_a_chair_moves_off_an_edge():
    # The edge of the riser, at x = 600, is right below the middle chair.
    stage = Stage(risers=(Riser(600, 0, 400, 400, 40),))
    row = [(400.0 + 100 * i, 200.0) for i in range(5)]
    aligned = align(row, stage)
    assert [p for p in aligned if not stage.fits(p)] == []
    assert aligned == sorted(aligned)
    assert {y for _, y in aligned} == {200}
    assert aligned[2] in ((570, 200), (630, 200))
    assert (aligned[0], aligned[-1]) == (row[0], row[-1])


def test_a_whole_row_moves_when_it_stands_along_an_edge():
    stage = Stage(risers=(Riser(0, 0, 1200, 200, 40),))
    aligned = align([(300.0 + 100 * i, 190.0) for i in range(6)], stage)
    assert aligned == [(300 + 100 * i, 170) for i in range(6)]


def test_a_full_stage_reports_the_chairs_without_room():
    stage = Stage(200, 200)
    aligned = align(positions(OrchestraType.BIG_BAND), stage)
    assert len(aligned) == 18
    assert 10 < chairs_without_room(aligned, stage) < 18


def test_edges():
    stage = Stage(risers=(Riser(100, 100, 200, 100, 20), Riser(300, 100, 200, 100, 20), Riser(500, 100, 200, 100, 40)))
    assert stage.fits((30, 30)) and not stage.fits((29, 30)) and not stage.fits((30, 671))
    assert stage.fits((130, 130)) and not stage.fits((129, 130)), "on the riser, and over its edge"
    assert stage.fits((300, 150)), "on the seam between two risers of the same height"
    assert not stage.fits((500, 150)), "half on a higher riser"
    assert stage.fits((70, 150)), "against the riser"


def test_the_highest_riser_counts():
    stage = Stage(risers=(Riser(100, 100, 400, 400, 20), Riser(200, 200, 100, 100, 40)))
    assert stage.fits((250, 250)) and not stage.fits((200, 250)) and stage.fits((400, 400))


def test_another_size_keeps_the_conductor_in_the_middle_and_the_risers_on_the_stage():
    stage = Stage(risers=(Riser(0, 0, 400, 100, 20), Riser(100, 0, 1000, 100, 40))).resized(600, 500)
    assert (stage.left + stage.right) / 2 == CONDUCTOR[0]
    assert (stage.left, stage.back, stage.front) == (300, 200, 700)
    assert stage.risers == (Riser(300, 200, 400, 100, 20), Riser(300, 200, 600, 100, 40))


def test_new_risers_form_rows_from_the_back():
    stage = Stage(600, 400)
    places = []
    for _ in range(5):
        x, y = stage.place_for_riser(200, 100)
        places.append((x, y))
        stage = stage.with_riser(Riser(x, y, 200, 100, 20))
    assert places == [(500, 300), (300, 300), (700, 300), (500, 400), (300, 400)]


@every_orchestra
@pytest.mark.parametrize("spacing", [(80, 120), (75, 100), (70, 90)], ids=str)
def test_there_is_room_for_music_stands(orchestra, spacing):
    stage = replace(NEW_STAGE, chair_spacing=spacing[0], row_spacing=spacing[1])
    new = [(c.x, c.y) for c in standard_arrangements.create(orchestra, stage)]
    # From the standard arrangement, and from one that was made with the distances of version 2.2.
    for chairs in (new, positions(orchestra)):
        aligned = align(chairs, stage)
        assert all(map(stage.fits, aligned))
        assert cramped_chairs(aligned, stage) == 0
        assert max(distance(a, b) for a, b in zip(aligned, align(aligned, stage), strict=True)) <= 3


def test_room_is_measured_along_and_across_a_row():
    stage = NEW_STAGE
    assert stage.have_room((600, 200), (680, 200)) and not stage.have_room((600, 200), (670, 200))
    assert stage.have_room((600, 200), (600, 80)) and not stage.have_room((600, 200), (600, 100))
    # At the side of an arc a row runs from the front to the back.
    assert stage.have_room((200, 640), (200, 560))
    assert Stage().have_room((600, 200), (600, 138)), "as in version 2.2"


# --- In the session and the window ----------------------------------------------------


def test_changing_the_stage_warns_and_aligning_solves_it(session):
    session.standard_arrangement(OrchestraType.CONCERT_BAND)
    session.set_stage(1400, 800, 80, 120)
    count = sum(not session.is_safe(c) for c in session.chairs)
    assert count > 1
    assert session.message == f"Note: {count} chairs stand over an edge or an object. “Align chairs” puts them in a safe place."
    unsafe = next(c for c in session.chairs if not session.is_safe(c))
    assert session.chair_tooltip(unsafe).endswith("– empty (over an edge or an object)")
    session.align_chairs()
    assert all(map(session.is_safe, session.chairs))

    session.undo()
    session.undo()
    assert without_instruments(session.stage) == NEW_STAGE
    session.set_stage(1400, 900, 80, 120)
    assert session.undo_tooltip() == "Undo: standard arrangement (Ctrl+Z)", "nothing changed"


def test_larger_distances_warn_and_aligning_applies_them(session):
    session.standard_arrangement(OrchestraType.BRASS_BAND)
    before = [(c.x, c.y) for c in session.chairs]
    session.set_stage(1400, 900, 90, 130)
    assert [(c.x, c.y) for c in session.chairs] == before
    assert "have less room than you chose. “Align chairs”" in session.message
    session.align_chairs()
    assert session.message == "Chairs aligned. Not happy with it? Use Undo."
    assert cramped_chairs([(c.x, c.y) for c in session.chairs], session.stage) == 0


def test_a_stage_that_is_too_small_for_the_distances_says_so(session):
    session.set_stage(1200, 700, 80, 120)
    session.standard_arrangement(OrchestraType.SYMPHONY_ORCHESTRA)
    assert all(map(session.is_safe, session.chairs))
    assert session.message.endswith("Make the stage larger or the distances smaller.")


def test_an_old_arrangement_keeps_its_distances(session, fixtures):
    file = fixtures / "format2/arrangements/Harmonie Zoë.json"
    session.import_arrangement(session.read_import(file))
    assert session.stage == Stage() and session.stage.has_old_spacing


def test_risers_can_be_added_changed_moved_removed_and_undone(session):
    session.chairs.clear()
    session.add_riser(200, 100, 20)
    session.edit_riser(0, 300, 100, 40)
    session.move_riser(0, 5000, 300)
    assert session.stage.risers == (Riser(1000, 300, 300, 100, 40),)
    session.remove_riser(0)
    assert session.stage.risers == ()
    for risers in ((1000, 300), (500, -200), (500, -200)):
        session.undo()
        assert (session.stage.risers[0].x, session.stage.risers[0].y) == risers
    session.undo()
    assert without_instruments(session.stage) == NEW_STAGE


def test_a_standard_arrangement_adapts_to_the_stage(session):
    session.set_stage(1000, 700, 70, 90)
    session.add_riser(800, 200, 40)
    for orchestra in OrchestraType:
        session.standard_arrangement(orchestra)
        assert all(map(session.is_safe, session.chairs))
        assert len(session.stage.risers) == 1


def test_a_stage_without_room_says_so(session):
    session.set_stage(300, 300, 80, 120)
    session.align_chairs()
    assert session.message.startswith("Note: there is no room on the stage for ")


def test_the_stage_is_saved_with_the_arrangement(session):
    session.set_stage(1000, 800, 75, 110)
    session.add_riser(400, 100, 20)
    stage = session.stage
    session.rename("Kerk")
    session.save()
    session.remove_riser(0)
    session.open("Kerk")
    assert session.stage == stage
