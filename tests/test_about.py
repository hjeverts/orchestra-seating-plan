# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The window about the app."""

import re
from pathlib import Path

import pytest
from PyQt6.QtCore import QUrl, qVersion
from PyQt6.QtGui import QColor, QDesktopServices, QGuiApplication, QPalette

from orchestra_seating import __version__
from orchestra_seating.ui.about import AboutDialog, licence_text
from orchestra_seating.ui.main_window import MainWindow


@pytest.fixture
def opened(monkeypatch):
    """The addresses that would have been opened outside the app."""
    urls = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: urls.append(url.toString()))
    return urls


@pytest.fixture
def dialog(qtbot, session, tmp_path):
    result = AboutDialog(None, tmp_path)
    qtbot.addWidget(result)
    return result


def test_opens_from_the_help_menu(qtbot, session, monkeypatch):
    shown = []
    monkeypatch.setattr(AboutDialog, "exec", lambda self: shown.append(self._data_folder))
    window = MainWindow(session)
    qtbot.addWidget(window)
    window.about_action.trigger()
    assert shown == [session.data_folder]


def test_copied_versions_do_not_tell_who_the_user_is(dialog, tmp_path):
    dialog.copy.click()
    copied = QGuiApplication.clipboard().text()
    assert f"Orchestra Seating Plan: {__version__}" in copied
    assert f"Qt: {qVersion()}" in copied
    assert str(tmp_path) not in copied


def test_open_the_data_folder(qtbot, session, dialog, opened, tmp_path):
    dialog.open_folder.click()
    assert opened == [QUrl.fromLocalFile(str(tmp_path)).toString()]
    missing = AboutDialog(None, tmp_path / "missing")
    qtbot.addWidget(missing)
    assert not missing.open_folder.isEnabled()


def test_licences_open_in_the_window_and_websites_in_the_browser(dialog, opened):
    assert "PyQt6" in dialog.licence.toPlainText()
    assert not dialog.back.isEnabled()
    dialog.licence.anchorClicked.emit(QUrl("LICENSES/LGPL-3.0.txt"))
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in dialog.licence.toPlainText()
    dialog.back.click()
    assert "Third-party software" in dialog.licence.toPlainText()
    assert opened == []
    dialog.licence.anchorClicked.emit(QUrl("https://www.qt.io/"))
    assert opened == ["https://www.qt.io/"]


@pytest.mark.parametrize(("background", "color"), [("#eeeeee", "#0b57d0"), ("#303030", "#8ab4f8")])
def test_links_are_readable_in_every_theme(qtbot, qapp, session, tmp_path, background, color):
    before = qapp.palette()
    qapp.setPalette(QPalette(QColor(background)))
    try:
        dialog = AboutDialog(None, tmp_path)
        qtbot.addWidget(dialog)
        cursor = dialog.licence.document().find("PyQt6")
        assert cursor.charFormat().isAnchor()
        assert cursor.charFormat().foreground().color().name() == color
    finally:
        qapp.setPalette(before)


def test_every_licence_in_the_overview_comes_with_the_app():
    overview = (Path(__file__).parents[1] / "THIRD-PARTY.md").read_text(encoding="utf-8")
    names = set(re.findall(r"\]\((LICENSE[^)]*)\)", overview))
    assert len(names) > 5
    assert [name for name in sorted(names) if not licence_text(name)] == []
