# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The tour and the manual in the Help menu."""

import re

import pytest
from PyQt6.QtCore import QSize, Qt, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QMenuBar

from orchestra_seating import i18n
from orchestra_seating.settings import Settings
from orchestra_seating.ui.main_window import MainWindow
from orchestra_seating.ui.manual import FOLDER, manual_text
from orchestra_seating.updates import Updates

LANGUAGES = ["en", "nl", "de"]


@pytest.fixture
def window(qtbot, session):
    result = MainWindow(session)
    qtbot.addWidget(result)
    result.show()
    return result


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("size", [(900, 600), (1400, 850)])
def test_every_step_of_the_tour_is_readable_and_next_to_what_it_is_about(window, qapp, language, size):
    window.resize(QSize(*size))
    window.switch_language(language)
    window.tour_action.trigger()
    qapp.processEvents()
    tour = window.tour
    for number in range(1, 6):
        assert str(number) in tour.count.text()
        assert "{" not in tour.text.text()
        bubble = tour.bubble.geometry()
        assert tour.rect().contains(bubble)
        assert not bubble.intersects(tour.holes()[0]), (number, bubble, tour.holes()[0])
        assert all(hole.width() > 12 and hole.height() > 12 for hole in tour.holes())
        for label in (tour.title, tour.text):
            assert label.height() >= label.heightForWidth(label.width())
        tour.next.click()
        qapp.processEvents()
    assert window.tour is None


def test_the_tour_with_the_keyboard(window, session, qapp):
    window.start_tour()
    tour = window.tour
    assert not tour.back.isEnabled()
    QTest.keyClick(tour, Qt.Key.Key_Right)
    assert tour.count.text() == "Step 2 of 5"
    QTest.keyClick(tour, Qt.Key.Key_Left)
    assert tour.count.text() == "Step 1 of 5"
    for _ in range(4):
        tour.focusNextPrevChild(True)
        assert qapp.focusWidget() in (tour.stop, tour.back, tour.next)
    QTest.keyClick(tour, Qt.Key.Key_Escape)
    assert window.tour is None
    assert window.musician_name.hasFocus()


def test_the_tour_follows_the_window_and_the_language(window, qapp, qtbot):
    window.start_tour()
    window.start_tour()  # a second time does nothing
    window.resize(1000, 700)
    window.switch_language("nl")
    qapp.processEvents()
    assert window.tour.size() == window.size()
    assert window.tour.count.text() == "Stap 1 van 5"
    # Step 4 is about the bottom of the window, so the explanation has to move along.
    window.tour.go(3)
    window.resize(1000, 900)
    qtbot.waitUntil(lambda: not window.tour._place_soon.isActive())
    placed = window.tour.bubble.geometry()
    window.tour._place()
    assert window.tour.bubble.geometry() == placed


@pytest.mark.parametrize("start", [True, False])
def test_the_tour_is_offered_once(qtbot, session, start):
    settings, saved = Settings(), []
    updates = Updates(settings)
    window = MainWindow(
        session,
        updates=updates,
        settings=settings,
        save_settings=lambda: saved.append(settings.tour_offered),
    )
    qtbot.addWidget(window)
    window.offer_tour()
    window.show()
    updates.start()
    assert window.tour_bar.isVisible()
    assert not window.update_bar.isVisible(), "one question at a time"
    (window.tour_bar.yes if start else window.tour_bar.no).click()
    assert saved == [True]
    assert not window.tour_bar.isVisible()
    assert bool(window.tour) == start
    if start:
        assert not window.update_bar.isVisible()
        window.tour.stop.click()
    assert window.update_bar.isVisible()


def test_the_manual_stays_open_and_follows_the_language(window):
    window.manual_action.trigger()
    manual = window.manual
    assert manual.isVisible() and not manual.isModal()
    assert manual.chapters.item(0).text() == "From empty stage to seating plan"
    window.switch_language("de")
    assert manual.windowTitle() == "Handbuch"
    assert manual.chapters.item(0).text() == "Von der leeren Bühne zum Sitzplan"
    window.manual_action.trigger()
    assert window.manual is manual


def test_a_chapter_comes_at_the_top(window, qapp):
    window.manual_action.trigger()
    manual = window.manual
    qapp.processEvents()
    manual.chapters.setCurrentRow(3)
    title = manual.text.cursorRect(manual.text.textCursor())
    assert manual.text.textCursor().block().text() == "Stage and risers"
    assert 0 <= title.top() < 40


def test_links_in_the_manual_open_in_the_browser(window, monkeypatch):
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    window.manual_action.trigger()
    window.manual.text.anchorClicked.emit(QUrl("https://example.org/"))
    assert opened == ["https://example.org/"]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_manual_names_every_action_as_in_the_menus(window, language):
    window.switch_language(language)
    text = manual_text()
    assert text == (FOLDER / f"{language}.md").read_text(encoding="utf-8")

    def names(menu):
        for action in menu.actions():
            # Not the choices in a menu within a menu: those are the types of orchestra and the languages.
            if not action.isSeparator():
                yield action.text()

    in_menus = {name for menu in window.findChild(QMenuBar).actions() for name in names(menu.menu())}
    in_manual = set(re.findall(r"\*\*(.+?)\*\*", text))
    for name in in_menus - {window.quit_action.text(), window.manual_action.text()}:
        assert name in in_manual, name


def test_every_manual_has_the_same_chapters():
    shapes = {
        file.stem: re.findall(r"^(#+|\d+\.|-|\|)", file.read_text(encoding="utf-8"), re.MULTILINE)
        for file in FOLDER.glob("*.md")
    }
    assert set(shapes) == set(LANGUAGES)
    assert shapes["nl"] == shapes["de"] == shapes["en"]


def test_a_language_without_a_manual_shows_the_english_one(monkeypatch):
    monkeypatch.setattr(i18n, "_language", "fr")
    assert manual_text().startswith("# Manual")
