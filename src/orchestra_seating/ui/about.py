# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The window about the app: what it is, the versions in use, and the licences."""

import platform
from importlib.metadata import distribution
from pathlib import Path

from PyQt6.QtCore import PYQT_VERSION_STR, QSysInfo, Qt, QUrl, qVersion
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QGuiApplication, QTextCharFormat, QTextCursor, QTextDocument
from PyQt6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, texts
from ..i18n import tr
from . import style

APP_NAME = "Orchestra Seating Plan"
WEBSITE = "https://github.com/hjeverts/orchestra-seating-plan"
OVERVIEW = "THIRD-PARTY.md"


def licence_text(name: str) -> str | None:
    """A licence file that comes with the app, by its name in the source code."""
    return distribution("orchestra-seating-plan").read_text(f"licenses/{name}")


def versions() -> list[tuple[str, str]]:
    """What the app runs on. Without the data folder: that has the name of the user in it."""
    return [
        (APP_NAME, __version__),
        ("Python", platform.python_version()),
        ("PyQt", PYQT_VERSION_STR),
        ("Qt", qVersion() or ""),
        (tr(texts.ABOUT_SYSTEM), f"{QSysInfo.prettyProductName()} ({QSysInfo.currentCpuArchitecture()})"),
    ]


def _color_links(document: QTextDocument, color: str) -> None:
    """Qt gives links in Markdown the dark blue of a light theme, also on a dark background."""
    links = QTextCharFormat()
    links.setForeground(QColor(color))
    found = []
    block = document.begin()
    while block.isValid():
        fragments = block.begin()
        while not fragments.atEnd():
            fragment = fragments.fragment()
            if fragment.charFormat().isAnchor():
                found.append((fragment.position(), fragment.position() + fragment.length()))
            fragments += 1
        block = block.next()
    cursor = QTextCursor(document)
    for start, end in found:
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        cursor.mergeCharFormat(links)


class AboutDialog(QDialog):
    def __init__(self, parent: QWidget | None, data_folder: Path) -> None:
        super().__init__(parent)
        self._data_folder = data_folder
        dark = self.palette().base().color().lightness() < 128
        self._link_color = "#8AB4F8" if dark else "#0B57D0"
        self.setWindowTitle(tr(texts.ABOUT_TITLE))
        self.resize(640, 520)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._about(), tr(texts.ABOUT_TAB))
        self.tabs.addTab(self._versions(), tr(texts.ABOUT_VERSIONS_TAB))
        self.tabs.addTab(self._licences(), tr(texts.ABOUT_LICENCES_TAB))
        close = QPushButton(tr(texts.COMMON_CLOSE))
        close.setDefault(True)
        close.clicked.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        layout.addWidget(self.tabs)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)

    def _about(self) -> QWidget:
        picture = QLabel()
        picture.setPixmap(style.icon().pixmap(96, 96))
        name = QLabel(APP_NAME)
        name.setFont(style.font(22, QFont.Weight.DemiBold))
        links = QLabel(
            f'<a style="color: {self._link_color}" href="{WEBSITE}">{tr(texts.ABOUT_WEBSITE)}</a> · '
            f'<a style="color: {self._link_color}" href="{WEBSITE}/issues">{tr(texts.ABOUT_REPORT)}</a>'
        )
        links.setOpenExternalLinks(True)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)
        layout.addStretch(1)
        for label in (
            picture,
            name,
            QLabel(tr(texts.ABOUT_VERSION, __version__)),
            QLabel(tr(texts.ABOUT_DESCRIPTION)),
            links,
            QLabel("© 2026 Hans Everts"),
            QLabel(tr(texts.ABOUT_LICENCE)),
        ):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            layout.addWidget(label)
        layout.addStretch(1)
        return page

    def _versions(self) -> QWidget:
        page = QWidget()
        form = QFormLayout()
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(10)
        for name, value in [*versions(), (tr(texts.ABOUT_DATA_FOLDER), str(self._data_folder))]:
            label = QLabel(value)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            label.setWordWrap(True)
            form.addRow(name, label)

        self.copy = QPushButton(tr(texts.ABOUT_COPY))
        self.copy.setToolTip(tr(texts.ABOUT_COPY_TIP))
        self.copy.clicked.connect(self._copy)
        self.open_folder = QPushButton(tr(texts.ABOUT_OPEN_FOLDER))
        self.open_folder.setEnabled(self._data_folder.is_dir())
        self.open_folder.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._data_folder)))
        )
        buttons = QHBoxLayout()
        buttons.addWidget(self.copy)
        buttons.addWidget(self.open_folder)
        buttons.addStretch(1)

        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.addLayout(form)
        layout.addStretch(1)
        layout.addLayout(buttons)
        return page

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText("\n".join(f"{name}: {value}" for name, value in versions()))

    def _licences(self) -> QWidget:
        self.licence = QTextBrowser()
        self.licence.setOpenLinks(False)
        self.licence.anchorClicked.connect(self._follow)
        self.back = QPushButton(tr(texts.ABOUT_BACK))
        self.back.clicked.connect(lambda: self._show_licence(OVERVIEW))
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(self.licence)
        layout.addWidget(self.back, alignment=Qt.AlignmentFlag.AlignLeft)
        self._show_licence(OVERVIEW)
        return page

    def _follow(self, url: QUrl) -> None:
        """Websites open in the browser, the licences that come with the app in this window."""
        if url.isRelative():
            self._show_licence(url.path())
        else:
            QDesktopServices.openUrl(url)

    def _show_licence(self, name: str) -> None:
        text = licence_text(name)
        if text is None:
            QDesktopServices.openUrl(QUrl(f"{WEBSITE}/blob/main/{name}"))
        elif name.endswith(".md"):
            self.licence.setMarkdown(text)
            _color_links(self.licence.document(), self._link_color)
            self.licence.moveCursor(QTextCursor.MoveOperation.Start)
        else:
            self.licence.setPlainText(text)
        self.back.setEnabled(name != OVERVIEW and text is not None)
