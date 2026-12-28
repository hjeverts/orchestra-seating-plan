# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""Small general building blocks for the windows."""

import sys
from html import escape

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, QSize, Qt
from PyQt6.QtGui import (
    QColor,
    QKeySequence,
    QPainter,
    QPalette,
    QPen,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PyQt6.QtWidgets import (
    QFrame,
    QLabel,
    QLayout,
    QLayoutItem,
    QLineEdit,
    QSizePolicy,
    QStyle,
    QStyleOptionToolButton,
    QStylePainter,
    QTextBrowser,
    QToolButton,
    QWidget,
)

#: macOS draws a border around every button that is not in a QToolBar.
_DRAW_TOOL_BUTTONS = sys.platform == "darwin"


def plain_tooltip(text: str) -> str:
    """The text for a tooltip, also if it looks like HTML (names come from files of others)."""
    return f"<span>{escape(text)}</span>" if Qt.mightBeRichText(text) else text


def line(shape: QFrame.Shape) -> QFrame:
    """A thin line between two parts of a window."""
    frame = QFrame()
    frame.setFrameShape(shape)
    frame.setFrameShadow(QFrame.Shadow.Sunken)
    return frame


def link_color(palette: QPalette) -> str:
    """A colour for links that is readable on the background."""
    return "#8AB4F8" if palette.base().color().lightness() < 128 else "#0B57D0"


def show_markdown(browser: QTextBrowser, text: str) -> None:
    browser.setMarkdown(text)
    _color_links(browser.document(), link_color(browser.palette()))
    _space_paragraphs(browser.document())
    browser.moveCursor(QTextCursor.MoveOperation.Start)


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


def _space_paragraphs(document: QTextDocument) -> None:
    """Qt puts no space between the paragraphs of Markdown."""
    cursor = QTextCursor(document)
    block = document.begin()
    while block.isValid():
        cursor.setPosition(block.position())
        if not cursor.currentTable():
            space = QTextBlockFormat()
            space.setTopMargin(16 if block.blockFormat().headingLevel() else 4)
            space.setBottomMargin(4)
            cursor.mergeBlockFormat(space)
        block = block.next()


class LineEdit(QLineEdit):
    """A text field that only takes Ctrl+Z for itself if there is typing to undo."""

    def event(self, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and event.matches(QKeySequence.StandardKey.Undo)
            and not self.isUndoAvailable()
        ):
            event.ignore()
            return False
        return super().event(event)


class ToolButton(QToolButton):
    """A button for the toolbar without a border, on macOS too."""

    def __init__(self) -> None:
        super().__init__()
        self.setAutoRaise(True)

    def paintEvent(self, event) -> None:
        if not _DRAW_TOOL_BUTTONS:
            super().paintEvent(event)
            return
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        painter = QStylePainter(self)
        if self.isEnabled() and (self.isDown() or self.underMouse() or self.hasFocus()):
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            color = self.palette().buttonText().color()
            color.setAlphaF(0.2 if self.isDown() else 0.1)
            painter.setBrush(color)
            painter.drawRoundedRect(self.rect(), 5, 5)
        painter.drawControl(QStyle.ControlElement.CE_ToolButtonLabel, option)
        if option.features & QStyleOptionToolButton.ToolButtonFeature.HasMenu:
            # Drawn here, because the style of macOS leaves out the arrow.
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(self.palette().buttonText().color(), 1.3))
            right, bottom = self.width() - 2, self.height() - 3
            left_end, tip, right_end = (right - 5, bottom - 2.5), (right - 2.5, bottom), (right, bottom - 2.5)
            painter.drawPolyline([QPointF(*left_end), QPointF(*tip), QPointF(*right_end)])


class ElidedLabel(QLabel):
    """One line of text, shortened with "…" if there is no room; the tooltip has all of it."""

    def __init__(self) -> None:
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(plain_tooltip(text))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)


class FlowLayout(QLayout):
    """Puts widgets next to each other, and continues on the next line when a line is full."""

    def __init__(self, parent: QWidget, line_spacing: int = 6) -> None:
        super().__init__(parent)
        self._items: list[tuple[QLayoutItem, int]] = []
        self._next_gap = 0
        self._line_spacing = line_spacing

    def add(self, widget: QWidget, gap: int = 6) -> None:
        """Adds a widget with ``gap`` pixels between it and the previous one."""
        self._next_gap = gap
        self.addWidget(widget)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append((item, self._next_gap))

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        return self._items[index][0] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        return self._items.pop(index)[0] if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._arrange(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._arrange(rect, move=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item, _ in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _arrange(self, rect: QRect, move: bool) -> int:
        """Places the items within ``rect`` (if ``move``) and returns the height they need."""
        margins = self.contentsMargins()
        area = rect.marginsRemoved(margins)
        lines: list[list[tuple[QLayoutItem, int]]] = [[]]
        x = area.x()
        for item, gap in self._items:
            left = x + gap if lines[-1] else area.x()
            if lines[-1] and left + item.sizeHint().width() > area.x() + area.width():
                lines.append([])
                left = area.x()
            lines[-1].append((item, left))
            x = left + item.sizeHint().width()

        y = area.y()
        for items in filter(None, lines):
            height = max(item.sizeHint().height() for item, _ in items)
            if move:
                for item, left in items:
                    size = item.sizeHint()
                    item.setGeometry(QRect(QPoint(left, y + (height - size.height()) // 2), size))
            y += height + self._line_spacing
        return y - self._line_spacing - rect.y() + margins.bottom()
