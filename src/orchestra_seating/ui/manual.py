# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The window with the manual, from manual/<language>.md, so it works without internet."""

from pathlib import Path

from PyQt6.QtCore import QEvent, Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QTextCursor
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QListWidget, QListWidgetItem, QTextBrowser, QWidget

from .. import texts
from ..i18n import BASE_LANGUAGE, current_language, tr
from .widgets import show_markdown

FOLDER = Path(__file__).parents[1] / "manual"


def manual_text() -> str:
    """The manual in the current language, or in English if there is none."""
    file = FOLDER / f"{current_language()}.md"
    if not file.is_file():
        file = FOLDER / f"{BASE_LANGUAGE}.md"
    return file.read_text(encoding="utf-8")


class ManualWindow(QDialog):
    """Can stay open next to the main window."""

    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(860, 640)
        self.chapters = QListWidget()
        self.chapters.setFixedWidth(250)
        self.chapters.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chapters.setSpacing(2)
        self.chapters.currentItemChanged.connect(self._go_to)
        self.text = QTextBrowser()
        self.text.setOpenLinks(False)
        self.text.anchorClicked.connect(self._open_website)
        self.text.document().setDocumentMargin(16)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addWidget(self.chapters)
        layout.addWidget(self.text, 1)
        self.refresh()

    def refresh(self) -> None:
        """Shows the manual in the current language."""
        self.setWindowTitle(tr(texts.MANUAL_TITLE))
        show_markdown(self.text, manual_text())
        self.chapters.clear()
        block = self.text.document().begin()
        while block.isValid():
            if block.blockFormat().headingLevel() == 2:
                item = QListWidgetItem(block.text())
                item.setData(Qt.ItemDataRole.UserRole, block.position())
                self.chapters.addItem(item)
            block = block.next()

    def _go_to(self, item: QListWidgetItem | None) -> None:
        if item:
            # From the end up, so the heading comes at the top of the window.
            self.text.moveCursor(QTextCursor.MoveOperation.End)
            cursor = self.text.textCursor()
            cursor.setPosition(item.data(Qt.ItemDataRole.UserRole))
            self.text.setTextCursor(cursor)

    def _open_website(self, url: QUrl) -> None:
        QDesktopServices.openUrl(url)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        # The links have another colour with a dark theme.
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "text"):
            self.refresh()
