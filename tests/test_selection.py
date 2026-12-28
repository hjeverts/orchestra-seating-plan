# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""Selecting several chairs and instruments, and moving or removing them together."""

import pytest
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtTest import QTest

from orchestra_seating.core.arrangement import Chair
from orchestra_seating.core.objects import ObjectKind, StageObject
from orchestra_seating.core.stage import NEW_STAGE, Riser
from orchestra_seating.ui.main_window import MainWindow

LEFT, CONTROL, SHIFT = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
MARIMBA = StageObject(ObjectKind.MARIMBA, 600, 200, 250, 100)


@pytest.fixture
def stage(session, qtbot):
    """Two violins, a viola further away, and a marimba."""
    session.stage = NEW_STAGE.with_object(MARIMBA)
    places = (("violin", 200, 300), ("violin", 300, 300), ("viola", 1000, 400))
    session.chairs = [Chair(instrument_id=instrument, x=x, y=y) for instrument, x, y in places]
    window = MainWindow(session)
    qtbot.addWidget(window)
    window.resize(1300, 850)
    window.show()
    session.changed.emit()
    # Keep the window alive as long as its stage.
    window.stage.window_of_test = window
    return window.stage


def at(stage, x, y):
    return stage.mapFromScene(QPointF(x, y))


def drag(stage, start, end, modifier=NONE):
    view, start, end = stage.viewport(), at(stage, *start), at(stage, *end)
    QTest.mousePress(view, LEFT, modifier, start)
    QTest.mouseMove(view, (start + end) / 2)
    QTest.mouseMove(view, end)
    QTest.mouseRelease(view, LEFT, modifier, end)


def places(session):
    return [(c.x, c.y) for c in session.chairs]


def test_a_frame_selects_and_dragging_moves_all(stage, session):
    drag(stage, (120, 100), (700, 380))
    assert stage.selection == ({c.id for c in session.chairs[:2]}, {0})
    assert session.message.startswith("3 items selected. Drag one of them")
    assert session.undo_tooltip() == "There is nothing to undo", "selecting is not a change"
    drag(stage, (200, 300), (250, 340))
    (x1, y1), (x2, y2), viola = places(session)
    assert (x1, y1) == pytest.approx((250, 340), abs=2)
    assert (x2 - x1, y2 - y1) == (100, 0) and viola == (1000, 400)
    [marimba] = session.stage.objects
    assert (marimba.x - x1, marimba.y - y1) == (400, -100)
    assert session.message == "3 items moved together."
    assert len(stage.selection[0]) == 2, "still selected"
    # Taking hold of the instrument works too.
    drag(stage, (marimba.x, marimba.y), (marimba.x, marimba.y - 40))
    assert places(session)[0] == pytest.approx((x1, y1 - 40), abs=2)
    session.undo()
    session.undo()
    assert places(session) == [(200, 300), (300, 300), (1000, 400)] and session.stage.objects == (MARIMBA,)


def test_control_click_adds_and_takes_away(stage, session):
    violin, _, viola = session.chairs
    for x, y in ((200, 300), (1000, 400), (600, 200)):
        QTest.mouseClick(stage.viewport(), LEFT, CONTROL, at(stage, x, y))
    assert stage.selection == ({violin.id, viola.id}, {0})
    QTest.mouseClick(stage.viewport(), LEFT, CONTROL, at(stage, 200, 300))
    assert stage.selection == ({viola.id}, {0})
    # A click on something else, or on nothing, ends it.
    QTest.mouseClick(stage.viewport(), LEFT, NONE, at(stage, 200, 300))
    assert stage.selection == (set(), set()) and session.message == ""
    stage.select([viola.id])
    QTest.mouseClick(stage.viewport(), LEFT, NONE, at(stage, 800, 550))
    assert stage.selection == (set(), set())


def test_a_chair_that_is_not_selected_moves_alone(stage, session):
    stage.select([session.chairs[0].id])
    drag(stage, (1000, 400), (1050, 400))
    assert places(session)[0] == (200, 300) and places(session)[2][0] == pytest.approx(1050, abs=2)
    assert stage.selection == (set(), set())


def test_the_group_stays_on_the_stage_in_the_same_shape(stage, session):
    stage.select([c.id for c in session.chairs[:2]])
    drag(stage, (300, 300), (-90, 300))
    assert places(session)[:2] == [(-70, 300), (30, 300)]


def test_the_keyboard_moves_removes_and_deselects(stage, session):
    ids = [c.id for c in session.chairs[:2]]
    stage.select(ids, [0])
    for _ in range(3):
        QTest.keyClick(stage, Qt.Key.Key_Right)
    QTest.keyClick(stage, Qt.Key.Key_Up, SHIFT)
    assert places(session)[:2] == [(215, 299), (315, 299)]
    assert (session.stage.objects[0].x, session.stage.objects[0].y) == (615, 199)
    session.undo()
    assert places(session)[0] == (200, 300), "the steps are one action"
    QTest.keyClick(stage, Qt.Key.Key_Right)
    session.move_chair(session.chairs[2].id, 900, 400)
    QTest.keyClick(stage, Qt.Key.Key_Right)
    session.undo()
    assert places(session)[0] == (205, 300), "but not with something else in between"

    QTest.keyClick(stage, Qt.Key.Key_Delete)
    assert [c.instrument_id for c in session.chairs] == ["viola"] and session.stage.objects == ()
    assert session.message == "3 items removed together."
    session.undo()
    assert len(session.chairs) == 3 and len(session.stage.objects) == 1

    QTest.keyClick(stage, Qt.Key.Key_A, CONTROL)
    assert len(stage.selection[0]) == 3 and stage.selection[1] == {0}
    QTest.keyClick(stage, Qt.Key.Key_Escape)
    assert stage.selection == (set(), set())
    QTest.keyClick(stage, Qt.Key.Key_Delete)
    assert len(session.chairs) == 3


def test_escape_while_dragging_puts_everything_back(stage, session):
    stage.select([c.id for c in session.chairs[:2]])
    QTest.mousePress(stage.viewport(), LEFT, NONE, at(stage, 200, 300))
    QTest.mouseMove(stage.viewport(), at(stage, 300, 400))
    item = stage.chair_item(session.chairs[1].id)
    assert item.x() > 350
    QTest.keyClick(stage, Qt.Key.Key_Escape)
    QTest.mouseRelease(stage.viewport(), LEFT, NONE, at(stage, 300, 400))
    assert (item.x(), item.y()) == (300, 300) and places(session)[1] == (300, 300)
    assert session.undo_tooltip() == "There is nothing to undo"


def test_a_frame_from_a_riser_needs_shift(stage, session):
    session.stage = session.stage.with_riser(Riser(100, 200, 400, 200, 20))
    session.changed.emit()
    drag(stage, (120, 220), (420, 380), SHIFT)
    assert len(stage.selection[0]) == 2 and session.stage.risers[0].x == 100
    drag(stage, (120, 220), (160, 220))
    assert session.stage.risers[0].x == 140 and stage.selection == (set(), set())


def test_a_group_over_an_edge_gives_a_warning(stage, session):
    stage.select([c.id for c in session.chairs[:2]])
    session.move_together(*stage.selection, 300, -100)
    assert session.message.startswith("Note: 2 chairs stand over an edge or an object.")


def test_the_context_menu_of_a_selection(stage, session):
    stage.select([c.id for c in session.chairs[:2]])
    [remove] = stage.selection_menu().actions()
    assert remove.text() == "Remove selection"
    remove.trigger()
    assert len(session.chairs) == 1 and stage.selection == (set(), set())


def test_the_selection_forgets_an_object_that_is_replaced(stage, session):
    stage.select([session.chairs[0].id], [0])
    session.remove_object(0)
    session.add_object(ObjectKind.COLUMN)
    assert stage.selection == ({session.chairs[0].id}, set())


def test_the_selection_is_not_printed(stage, session):
    def picture():
        with stage.on_paper():
            image = stage.grab().toImage()
            return bytes(image.constBits().asarray(image.sizeInBytes()))

    before, on_screen = picture(), stage.grab().toImage()
    stage.select([session.chairs[0].id], [0])
    assert stage.grab().toImage() != on_screen
    assert picture() == before
