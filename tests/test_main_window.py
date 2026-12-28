# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The main window, used as a user would: with the mouse and the keyboard."""

import math

import pytest
from PyQt6.QtCore import QPoint, QPointF, QSize, Qt
from PyQt6.QtGui import QColor, QDragEnterEvent, QDragMoveEvent, QDropEvent, QFontMetricsF, QIcon, QPalette
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QComboBox, QLabel, QMenuBar, QMessageBox, QPushButton, QToolButton

from orchestra_seating.core.arrangement import Arrangement, Chair
from orchestra_seating.core.objects import ObjectKind
from orchestra_seating.core.stage import NEW_STAGE
from orchestra_seating.core.standard_arrangements import OrchestraType
from orchestra_seating.settings import Settings
from orchestra_seating.storage import seating_file
from orchestra_seating.ui import pdf, stage, style, widgets
from orchestra_seating.ui.main_window import MainWindow, suggested_file_name
from orchestra_seating.ui.open_arrangement import OpenArrangementDialog
from orchestra_seating.ui.stage import TEXT_WIDTH, wrap_name
from orchestra_seating.ui.stage_dialogs import ObjectDialog, RiserDialog, StageDialog
from orchestra_seating.ui.widgets import ElidedLabel

LANGUAGES = ["en", "nl", "de"]
LEFT = Qt.MouseButton.LeftButton


@pytest.fixture
def window(qtbot, session):
    window = MainWindow(session)
    qtbot.addWidget(window)
    with qtbot.waitExposed(window):
        window.show()
    window.activateWindow()
    return window


def position(window, chair):
    """Where a chair is in the view of the stage."""
    return window.stage.mapFromScene(QPointF(chair.x, chair.y))


def drag(window, start, end):
    viewport = window.stage.viewport()
    QTest.mousePress(viewport, LEFT, pos=start)
    QTest.mouseMove(viewport, (start + end) / 2)
    QTest.mouseMove(viewport, end)
    QTest.mouseRelease(viewport, LEFT, pos=end)


def test_adding_a_musician_with_the_keyboard_and_undo(window, session):
    assert not window.add_musician_button.isEnabled()
    QTest.keyClicks(window.musician_name, "Anna")
    assert window.add_musician_button.isEnabled()
    QTest.keyClick(window.musician_name, Qt.Key.Key_Return)
    assert [m.name for m in session.musicians] == ["Anna"]
    assert (window.musicians.count(), window.musician_name.text()) == (1, "")
    assert window.summary.text() == "0 of 1 musicians seated · 0 of 68 chairs occupied"

    # The cursor is still in the name field, but there is no typing to undo there.
    QTest.keyClick(window.musician_name, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert (session.musicians, window.musicians.count()) == ([], 0)
    assert not window.undo_action.isEnabled()

    # With typing to undo, Ctrl+Z is for the field.
    session.add_musician("Bram", "violin")
    QTest.keyClicks(window.musician_name, "C")
    QTest.keyClick(window.musician_name, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert (window.musician_name.text(), len(session.musicians)) == ("", 1)


def test_dragging_a_chair(window, session):
    chair = session.chairs[0]
    start, x, y = position(window, chair), chair.x, chair.y
    # Grab it next to its centre: the chair must not jump to the mouse.
    drag(window, start + QPoint(8, 8), start + QPoint(-32, -22))
    scale = window.stage.transform().m11()
    assert (chair.x, chair.y) == pytest.approx((x - 40 / scale, y - 30 / scale), abs=1.5)
    assert session.undo_tooltip() == "Undo: move chair (Ctrl+Z)"
    session.undo()
    assert (session.chairs[0].x, session.chairs[0].y) == (x, y)
    assert window.stage.chair_item(chair.id).pos() == QPointF(x, y)


def test_a_chair_stays_on_the_stage_and_a_click_does_nothing(window, session):
    chair = session.chairs[0]
    QTest.mouseClick(window.stage.viewport(), LEFT, pos=position(window, chair))
    assert not session.can_undo
    drag(window, position(window, chair), QPoint(-500, -500))
    assert (chair.x, chair.y) == (-70, -170), "in the corner of a stage of 14 by 9 metres"


def drop(window, row, target):
    data = window.musicians.mime_data(row)
    viewport, action, none = window.stage.viewport(), Qt.DropAction.CopyAction, Qt.KeyboardModifier.NoModifier
    QApplication.sendEvent(viewport, QDragEnterEvent(target, action, data, LEFT, none))
    move = QDragMoveEvent(target, action, data, LEFT, none)
    QApplication.sendEvent(viewport, move)
    if move.isAccepted():
        QApplication.sendEvent(viewport, QDropEvent(QPointF(target), action, data, LEFT, none))
    return move.isAccepted()


def test_dropping_a_musician_on_a_chair(window, session):
    session.add_musician("Anna", "violin")
    chair = session.chairs[0]
    assert not drop(window, 0, QPoint(3, 3)), "not next to a chair"
    assert session.seated_ids() == set()
    assert drop(window, 0, position(window, chair))
    assert chair.musician_id == session.musicians[0].id
    assert window.stage.chair_item(chair.id).toolTip() == "Anna – Violin (1)"
    assert window.summary.text() == "1 of 1 musicians seated · 1 of 68 chairs occupied"


def test_picture_while_dragging_a_musician(window, session):
    session.add_musician("Anna with a very long name that does not fit at all", "violin")
    assert window.musicians._drag_picture(window.musicians.item(0)).deviceIndependentSize().width() == 240


def test_context_menus(window, session):
    session.add_musician("Anna", "violin")
    chair, anna = session.chairs[0].id, session.musicians[0].id
    clear, remove = window.stage.chair_menu(chair).actions()
    assert (clear.text(), clear.isEnabled(), remove.text()) == ("Empty chair", False, "Remove chair")

    session.seat(anna, chair)
    window.stage.chair_menu(chair).actions()[0].trigger()
    assert session.seated_ids() == set()
    window.stage.chair_menu(chair).actions()[1].trigger()
    assert len(session.chairs) == len(window.stage._chairs) == 67
    edit, remove = window.musicians.musician_menu(anna).actions()
    assert (edit.text(), remove.text()) == ("Edit…", "Remove")
    remove.trigger()
    assert session.musicians == []


def test_saving_and_opening(window, session, monkeypatch):
    assert not window.open_action.isEnabled()
    window.arrangement_name.clear()
    QTest.keyClicks(window.arrangement_name, "Kerst & Co")
    QTest.keyClick(window.arrangement_name, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert (session.saved, window.open_action.isEnabled()) == (["Kerst & Co"], True)
    session.remove_chair(session.chairs[0].id)

    def choose(dialog):
        assert dialog.name == "Kerst & Co"
        dialog.open_button.click()
        return dialog.result()

    monkeypatch.setattr(OpenArrangementDialog, "exec", choose)
    QTest.keyClick(window.arrangement_name, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)
    assert len(session.chairs) == 68
    assert window.message.text() == "Arrangement “Kerst & Co” opened."


@pytest.mark.parametrize(
    ("answer", "name", "sizes"),
    [
        ("Overwrite", "Kerst", {"Kerst": 18}),
        ("Save as “Kerst (2)”", "Kerst (2)", {"Kerst": 1, "Kerst (2)": 18}),
        ("Cancel", "Kerst", {"Kerst": 1}),
    ],
)
def test_saving_under_the_name_of_another_arrangement(window, session, store, monkeypatch, answer, name, sizes):
    store.save(Arrangement("Kerst", chairs=[Chair(instrument_id="harp")]))
    session.load()
    session.standard_arrangement(OrchestraType.BIG_BAND)
    window.arrangement_name.clear()
    QTest.keyClicks(window.arrangement_name, "Kerst")
    asked = []

    def click(box):
        asked.append(box.text())
        next(b for b in box.buttons() if b.text() == answer).click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", click)
    window.save_action.trigger()
    assert len(asked) == 1 and "another arrangement “Kerst”" in asked[0]
    assert (window.arrangement_name.text(), session.name) == (name, name)
    assert {saved: len(store.load(saved).chairs) for saved in store.names()} == sizes
    if answer != "Cancel":
        window.save_action.trigger()
        assert len(asked) == 1, "from now on it is the same arrangement"


def test_standard_arrangement(window, session):
    next(a for a in window.standard_menu.actions() if a.text() == "Big band").trigger()
    assert len(session.chairs) == len(window.stage._chairs) == 18


def test_adding_a_chair(window, session):
    window.chair_instrument.setCurrentIndex(window.chair_instrument.findData("harp"))
    QTest.keyClicks(window.chair_part, "2")
    window.add_chair_button.click()
    assert (session.chairs[-1].instrument_id, session.chairs[-1].part) == ("harp", "2")


@pytest.mark.parametrize(
    ("answer", "saved"),
    [("Overwrite", ["Kerst"]), ("Save as “Kerst (2)”", ["Kerst", "Kerst (2)"]), ("Cancel", ["Kerst"])],
)
def test_importing_an_arrangement_with_a_name_that_exists(window, session, tmp_path, monkeypatch, answer, saved):
    file = tmp_path / "import.json"
    file.write_text(seating_file.write(Arrangement("Kerst", chairs=[Chair(instrument_id="harp")])), "utf-8")
    window.import_file(file)
    assert (session.saved, len(session.chairs)) == (["Kerst"], 1)
    session.standard_arrangement(OrchestraType.BIG_BAND)

    def click(box):
        next(b for b in box.buttons() if b.text() == answer).click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", click)
    window.import_file(file)
    assert session.saved == saved
    assert len(session.chairs) == (18 if answer == "Cancel" else 1)


def test_switching_the_language_updates_the_open_window_at_once(window, session):
    session.add_musician("Anna", "trumpet")
    window.chair_instrument.setCurrentIndex(window.chair_instrument.findData("harp"))
    window.switch_language("nl")
    assert (window.save_action.text(), window.save_action.iconText()) == ("Opslaan", "Opslaan")
    assert window.pdf_action.text() == "Stoelenplan als PDF…"
    assert window.arrangement_name.text() == "Nieuwe opstelling"
    assert window.standard_menu.actions()[0].text() == "Symfonieorkest"
    assert window.summary.text() == "0 van 1 musici geplaatst · 0 van 68 stoelen bezet"
    assert window.message.text() == "De taal is nu Nederlands."
    assert [code for code, a in window.language_actions.items() if a.isChecked()] == ["nl"]
    assert (window.chair_instrument.currentText(), window.chair_instrument.currentData()) == ("Harp", "harp")
    assert window.musicians.item(0).toolTip() == "Anna – Trompet"
    assert window.stage.chair_item(session.chairs[0].id).toolTip() == "Viool (1) – leeg"


def test_every_toolbar_button_is_in_a_menu_with_an_icon_and_a_full_name(window):
    def items(menu):
        for action in menu.actions():
            yield action
            if action.menu():
                yield from items(action.menu())

    in_menus = list(items(window.findChild(QMenuBar)))
    assert len(window.tool_buttons) == 14
    for button in window.tool_buttons:
        action = button.defaultAction()
        assert action in in_menus
        assert not action.icon().isNull(), action.text()
        assert button.text() == action.iconText()
        assert button.accessibleName() == action.text()
        assert button.toolTip()


def test_menu_titles_have_different_shortcut_letters(window):
    for language in LANGUAGES:
        window.switch_language(language)
        titles = [action.text() for action in window.findChild(QMenuBar).actions()]
        letters = {title[title.index("&") + 1].lower() for title in titles}
        assert len(letters) == len(titles) == 5, titles


def test_words_below_the_icons_can_be_switched_off(qtbot, session):
    settings, saved = Settings(), []
    window = MainWindow(session, settings=settings, save_settings=lambda: saved.append(settings.toolbar_text))
    qtbot.addWidget(window)
    window.toolbar_text_action.trigger()
    assert saved == [False]
    assert {b.toolButtonStyle() for b in window.tool_buttons} == {Qt.ToolButtonStyle.ToolButtonIconOnly}
    again = MainWindow(session, settings=settings)
    qtbot.addWidget(again)
    assert not again.toolbar_text_action.isChecked()
    assert again.tool_buttons[0].toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly


def test_buttons_drawn_for_macos_have_no_border(window, monkeypatch):
    monkeypatch.setattr(widgets, "_DRAW_TOOL_BUTTONS", True)
    for button in window.tool_buttons:
        image = button.grab().toImage()
        background = image.pixelColor(0, 0)
        edge = [image.pixelColor(x, 0) for x in range(image.width())]
        edge += [image.pixelColor(0, y) for y in range(image.height())]
        assert set(c.name() for c in edge) == {background.name()}, button.text()
        inside = {image.pixelColor(x, y).name() for x in range(image.width()) for y in range(image.height())}
        assert len(inside) > 5, "the icon and the word are there"


def test_buttons_drawn_for_macos_show_which_one_has_a_menu(window, monkeypatch):
    monkeypatch.setattr(widgets, "_DRAW_TOOL_BUTTONS", True)

    def corner(button):
        """The colours in the bottom right corner, where the arrow is."""
        image = button.grab().toImage()
        width, height = image.width(), image.height()
        return {image.pixelColor(x, y).name() for x in range(width - 7, width) for y in range(height - 6, height)}

    with_arrow = [b.defaultAction().text() for b in window.tool_buttons if len(corner(b)) > 1]
    assert with_arrow == ["Standard arrangement", "Add object"]


def test_icons_of_disabled_buttons_are_faded_on_macos_too(qapp):
    palette = QPalette(QColor("#eeeeee"))
    # As on macOS: the palette does not tell disabled buttons apart.
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("black"))
    icon = style.action_icon("undo", palette)

    def darkest(mode):
        image = icon.pixmap(QSize(24, 24), 1.0, mode).toImage()
        pixels = [image.pixelColor(x, y) for x in range(24) for y in range(24)]
        return min(p.lightness() for p in pixels if p.alpha() == 255)

    assert darkest(QIcon.Mode.Normal) < 30
    assert darkest(QIcon.Mode.Disabled) > 120


def test_icons_follow_the_text_colour(window):
    def colour(action):
        """The colour of the most solid pixel."""
        image = action.icon().pixmap(QSize(24, 24)).toImage()
        pixels = (image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height()))
        return max(pixels, key=lambda pixel: pixel.alpha()).name()

    palette = window.palette()
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#ffeedd"))
    window.setPalette(palette)
    assert colour(window.save_action) == "#ffeedd"


def test_adding_a_musician_from_the_menu_starts_with_the_name(window, session):
    window.stage.setFocus()
    window.add_musician_action.trigger()
    assert window.musician_name.hasFocus() and session.musicians == []


def test_names_that_look_like_html_are_shown_as_they_are(window, session):
    session.add_musician("<b>Anna</b>", "violin")
    assert window.musicians.item(0).toolTip() == "<span>&lt;b&gt;Anna&lt;/b&gt; – Violin</span>"


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("size", [(1400, 850), (900, 600)])
def test_texts_fit(window, session, language, size):
    window.switch_language(language)
    window.resize(*size)
    session.add_musician("Anna", "violin")
    QApplication.processEvents()
    assert (window.width(), window.height()) == size

    cut_off = []
    for widget in window.findChildren((QPushButton, QToolButton, QLabel, QComboBox)):
        if isinstance(widget, ElidedLabel) or not widget.isVisible():
            continue
        if isinstance(widget, QLabel) and widget.wordWrap():
            fits = widget.height() >= widget.heightForWidth(widget.width())
        elif widget in (window.musician_instrument, window.chair_instrument):
            continue  # a fixed width; the list that opens shows the whole text
        else:
            fits = widget.width() >= widget.sizeHint().width() and widget.height() >= widget.sizeHint().height()
        inside = window.rect().contains(widget.mapTo(window, widget.rect().bottomRight()))
        if not (fits and inside):
            cut_off.append(widget.toolTip() or getattr(widget, "text", widget.objectName)())
    assert cut_off == []
    assert window.stage.width() > 500 and window.musicians.height() >= 58


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("orchestra", OrchestraType, ids=lambda o: o.value)
def test_texts_on_the_stage_fit(window, session, language, orchestra):
    window.switch_language(language)
    session.standard_arrangement(orchestra)
    metrics = QFontMetricsF(stage.label_font())
    labels = {session.chair_label(chair) for chair in session.chairs}
    assert [label for label in labels if metrics.horizontalAdvance(label) > TEXT_WIDTH] == []
    assert window.stage._conductor.boundingRect().width() <= 58


def test_dark_stage_with_a_dark_theme_but_a_light_pdf(window, session, tmp_path, monkeypatch):
    def floor():
        return window.stage._floor.brush().color().name()

    window.setPalette(QPalette(QColor("#eeeeee")))
    assert floor() == "#f4efe6"
    window.setPalette(QPalette(QColor("#303030")))
    assert floor() == "#2b2824"

    printed = []
    original = pdf.seating_plan
    monkeypatch.setattr(pdf, "seating_plan", lambda *args: printed.append(floor()) or original(*args))
    monkeypatch.setattr(window, "_ask_path", lambda *args: tmp_path / "plan.pdf")
    window.pdf_action.trigger()
    assert (printed, floor()) == (["#f4efe6"], "#2b2824")
    assert (tmp_path / "plan.pdf").exists()


def test_long_names_are_shortened(session):
    font = stage.name_font()
    assert wrap_name("Anna de Wit", font, TEXT_WIDTH) == ["Anna de", "Wit"]
    metrics = QFontMetricsF(font)
    for name in [
        "Wolfeschlegelsteinhausen Jan-Willem",
        "🎻" * 40,
        "Jan Peter van der Berg-de Vries",
    ]:
        lines = wrap_name(name, font, TEXT_WIDTH)
        assert len(lines) == 2 and lines[-1].endswith("…")
        assert all(metrics.horizontalAdvance(text) <= TEXT_WIDTH + 1 for text in lines)
        assert "\ufffd" not in "".join(lines)


def test_suggested_file_name():
    assert suggested_file_name(" Kerst 12/25: finale ", ".json") == "Kerst 12-25- finale.json"


def test_dragging_a_riser(window, session):
    session.chairs.clear()
    session.add_riser(200, 100, 20)
    start = window.stage.mapFromScene(QPointF(600, -150))
    # To a place 1.03 m to the right and 4.98 m to the front: the riser goes in steps of 10 cm.
    drag(window, start, window.stage.mapFromScene(QPointF(703, 348)))
    [riser] = session.stage.risers
    assert (riser.x, riser.y) == (600, 300)
    assert session.undo_tooltip() == "Undo: move riser (Ctrl+Z)"
    assert window.stage.riser_item(0).toolTip() == "Riser of 2.0 × 1.0 m, 20 cm high"

    drag(window, window.stage.mapFromScene(QPointF(700, 350)), QPoint(5000, 5000))
    assert (session.stage.risers[0].x, session.stage.risers[0].y) == (1100, 600), "it stays on the stage"
    session.undo()
    assert window.stage.riser_item(0).pos() == QPointF(600, 300)


def test_a_chair_on_a_riser_can_still_be_dragged(window, session):
    session.add_riser(1200, 700, 20)
    chair = session.chairs[0]
    x = chair.x
    drag(window, position(window, chair), position(window, chair) + QPoint(20, 0))
    assert chair.x > x and session.stage.risers[0].x == 0


def test_the_menu_of_a_riser(window, session, monkeypatch):
    session.add_riser(200, 100, 20)
    change, duplicate, remove = window.stage.riser_menu(0).actions()

    def fill_in(dialog):
        dialog.riser_width.setValue(3.5)
        dialog.riser_height.setValue(60)
        dialog.save_button.click()
        return dialog.result()

    monkeypatch.setattr(RiserDialog, "exec", fill_in)
    change.trigger()
    assert [(r.width, r.depth, r.height) for r in session.stage.risers] == [(350, 100, 60)]
    window.stage.riser_menu(0).actions()[1].trigger()
    first, second = session.stage.risers
    assert (second.width, second.height) == (350, 60) and second.right == first.x
    window.stage.riser_menu(0).actions()[2].trigger()
    assert session.stage.risers == (second,)
    # The next new riser starts with the size of the last one that was added with the window.
    window.add_riser_action.trigger()
    assert window._riser_size == (350, 100, 60)


@pytest.mark.parametrize("language", LANGUAGES)
def test_changing_the_size_of_the_stage(window, session, monkeypatch, language):
    window.switch_language(language)

    def fill_in(dialog):
        assert dialog.stage_width.text() == ("14.0 m" if language == "en" else "14,0 m")
        dialog.stage_width.setValue(9)
        dialog.stage_depth.setValue(8.3)
        dialog.row_spacing.setValue(110)
        dialog.save_button.click()
        return dialog.result()

    monkeypatch.setattr(StageDialog, "exec", fill_in)
    window.stage_action.trigger()
    stage_now = session.stage
    assert (stage_now.width, stage_now.depth, stage_now.chair_spacing, stage_now.row_spacing) == (900, 830, 80, 110)
    # Everything is in the picture, also the chairs that are now next to the stage.
    assert all(window.stage.sceneRect().contains(QPointF(c.x, c.y)) for c in session.chairs)
    assert window.stage._floor.rect().getRect() == (150, -130, 900, 830)


def test_chairs_over_an_edge_are_marked_but_not_in_the_pdf(window, session):
    chair = session.chairs[0]
    chair.x, chair.y = 100, 300
    session.add_riser(100, 100, 20)
    session.move_riser(0, 100, 300)

    def edge():
        picture = window.stage.grab().toImage()
        point = window.stage.mapFromScene(QPointF(chair.x - 28, chair.y))
        return picture.pixelColor(point)

    assert edge().red() > 180 and edge().green() < 90
    with window.stage.on_paper():
        assert edge().green() > 90
    assert edge().green() < 90


def test_the_grid_can_be_switched_off(qtbot, session):
    settings, saved = Settings(), []
    window = MainWindow(session, settings=settings, save_settings=lambda: saved.append(settings.grid))
    qtbot.addWidget(window)
    assert window.stage._grid.isVisible() and window.grid_action.isChecked()
    window.grid_action.trigger()
    assert saved == [False] and not window.stage._grid.isVisible()
    again = MainWindow(session, settings=settings)
    qtbot.addWidget(again)
    assert not again.grid_action.isChecked() and not again.stage._grid.isVisible()


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_object_can_be_added_from_the_menu_and_has_its_own_drawing(window, session, language):
    window.switch_language(language)
    session.chairs.clear()
    session.stage = NEW_STAGE
    actions = [a for a in window.object_menu.actions() if not a.isSeparator()]
    assert len(actions) == len(ObjectKind)
    pictures = set()
    for action in actions:
        action.trigger()
        item = window.stage.object_item(0)
        assert item.toolTip().startswith(action.text() + ", ")
        assert session.message.startswith(action.text())
        session.move_object(0, 600, 300)
        window.stage.show_grid(False)
        picture = window.stage.grab().toImage()
        pictures.add(bytes(picture.constBits().asarray(picture.sizeInBytes())))
        session.remove_object(0)
    assert len(pictures) == len(ObjectKind)


def test_dragging_and_changing_an_object(window, session, monkeypatch):
    session.chairs.clear()
    session.stage = NEW_STAGE
    session.add_object(ObjectKind.OTHER)
    [item] = session.stage.objects
    start = window.stage.mapFromScene(QPointF(item.x, item.y))
    QTest.mouseClick(window.stage.viewport(), LEFT, pos=start)
    assert session.undo_tooltip() == "Undo: add object (Ctrl+Z)", "a click is not a move"
    drag(window, start, window.stage.mapFromScene(QPointF(700, 300)))
    [item] = session.stage.objects
    assert (item.x, item.y) == pytest.approx((700, 300), abs=5)

    def fill_in(dialog):
        dialog.object_width.setValue(150)
        dialog.rotation.setValue(30)
        dialog.label.setText(" Grand piano ")
        dialog.save_button.click()
        return dialog.result()

    monkeypatch.setattr(ObjectDialog, "exec", fill_in)
    change, rotate, _, _ = window.stage.object_menu(0).actions()
    change.trigger()
    [item] = session.stage.objects
    assert (item.width, item.depth, item.rotation, item.label) == (150, 100, 30, "Grand piano")
    assert window.stage.object_item(0).toolTip() == "Grand piano, 150 × 100 cm"
    window.stage.object_menu(0).actions()[1].trigger()
    assert session.stage.objects[0].rotation == window.stage.object_item(0).rotation() == 75
    window.stage.object_menu(0).actions()[2].trigger()
    first, second = session.stage.objects
    assert second.label == "Grand piano" and not first.overlaps(second)
    window.stage.object_menu(0).actions()[3].trigger()
    assert session.stage.objects == (second,)


def test_rotating_an_object_with_its_handle(window, session):
    session.chairs.clear()
    session.stage = NEW_STAGE
    session.add_object(ObjectKind.MARIMBA)
    session.move_object(0, 600, 300)
    item = window.stage.object_item(0)
    assert not item.handle.isVisible()

    def at(x, y):
        return window.stage.mapFromScene(QPointF(x, y))

    QTest.mouseMove(window.stage.viewport(), at(600, 300))
    assert item.handle.isVisible() and item.handle.toolTip() == "Drag to rotate"
    corner = item.handle.scenePos()
    assert (corner.x(), corner.y()) == (725, 350)
    QTest.mouseClick(window.stage.viewport(), LEFT, pos=at(725, 350))
    assert session.undo_tooltip() == "Undo: move object (Ctrl+Z)", "a click is not a rotation"
    # A quarter of a circle, clockwise; it snaps from a few degrees away.
    drag(window, at(725, 350), at(546, 425))
    [marimba] = session.stage.objects
    assert (marimba.x, marimba.y, marimba.rotation) == (600, 300, 90)
    assert session.message == "Marimba changed."
    session.undo()
    assert session.stage.objects[0].rotation == item.rotation() == 0
    with window.stage.on_paper():
        assert not item.handle.isVisible()
    QTest.mouseMove(window.stage.viewport(), at(900, 600))
    assert not item.handle.isVisible()


def test_the_handle_is_not_under_a_chair(window, session):
    session.stage = NEW_STAGE
    del session.chairs[1:]
    session.add_object(ObjectKind.MARIMBA)
    session.move_object(0, 600, 300)
    session.move_chair(session.chairs[0].id, 725, 385)
    QTest.mouseMove(window.stage.viewport(), window.stage.mapFromScene(QPointF(600, 300)))
    corner = window.stage.object_item(0).handle.scenePos()
    assert (corner.x(), corner.y()) == (475, 350)


def test_an_instrument_can_follow_the_arc_of_the_orchestra(window, session):
    session.chairs.clear()
    session.stage = NEW_STAGE
    session.add_object(ObjectKind.MARIMBA)
    session.move_object(0, 900, 240)
    turn = next(a for a in window.stage.object_menu(0).actions() if a.text() == "Turn towards the conductor")
    turn.trigger()
    assert session.stage.objects[0].rotation == 37
    session.undo()
    # With the handle, to about 38 and to 20 degrees.
    for rotation, expected in ((38.5, 37), (20, 20)):
        # Qt skips the first movement after a mouse button is released.
        for x in (880, 900):
            QTest.mouseMove(window.stage.viewport(), window.stage.mapFromScene(QPointF(x, 240)))
        handle = window.stage.object_item(0).handle.scenePos()
        angle = math.atan2(handle.y() - 240, handle.x() - 900) + math.radians(rotation)
        end = QPointF(900 + 300 * math.cos(angle), 240 + 300 * math.sin(angle))
        drag(window, window.stage.mapFromScene(handle), window.stage.mapFromScene(end))
        assert session.stage.objects[0].rotation == pytest.approx(expected, abs=0 if expected == 37 else 1)
        session.undo()
    session.stage = NEW_STAGE
    session.add_object(ObjectKind.COLUMN)
    assert "Turn towards the conductor" not in [a.text() for a in window.stage.object_menu(0).actions()]
