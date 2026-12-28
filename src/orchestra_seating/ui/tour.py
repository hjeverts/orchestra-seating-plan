# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The tour: points at the parts of the main window, one by one, with a short explanation."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PyQt6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QKeyEvent, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import texts
from ..i18n import Text, tr
from . import style

_MARGIN = 6
_GAP = 14
_ACCENT = "#E0A030"


@dataclass(frozen=True)
class Step:
    title: Text
    text: Text
    #: What to point at; the explanation comes next to the first one.
    targets: Sequence[QWidget]
    #: Names of buttons, to fill in in the text.
    names: Sequence[Text] = ()


class _Bubble(QFrame):
    """Drawn here and not with a style sheet, which would keep the old colours when the theme changes."""

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(_ACCENT), 2))
        painter.setBrush(self.palette().window())
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)


class Tour(QWidget):
    """Lies over the whole window, dark except for what the step is about."""

    finished = pyqtSignal()

    def __init__(self, window: QWidget, steps: Sequence[Step]) -> None:
        super().__init__(window)
        self._steps = steps
        self._index = 0

        self.bubble = _Bubble(self)
        self.bubble.setFixedWidth(380)
        self.count = QLabel()
        self.count.setFont(style.font(12))
        self.title = QLabel()
        self.title.setFont(style.font(17, QFont.Weight.DemiBold))
        self.text = QLabel()
        for label in (self.title, self.text):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
        self.stop = self._button(self.finish)
        self.back = self._button(lambda: self.go(-1))
        self.next = self._button(lambda: self.go(1))
        self.next.setDefault(True)
        buttons = QHBoxLayout()
        buttons.addWidget(self.stop)
        buttons.addStretch(1)
        buttons.addWidget(self.back)
        buttons.addWidget(self.next)
        layout = QVBoxLayout(self.bubble)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        for label in (self.count, self.title, self.text):
            layout.addWidget(label)
        layout.addSpacing(4)
        layout.addLayout(buttons)

        # A moment later, when the layout of the window has moved the parts to their new place.
        self._place_soon = QTimer(self, singleShot=True, interval=0)
        self._place_soon.timeout.connect(self._place)
        window.installEventFilter(self)
        self.setGeometry(window.rect())
        self.refresh()
        self.show()
        self.raise_()
        self.next.setFocus()

    def _button(self, action: Callable[[], object]) -> QPushButton:
        button = QPushButton()
        button.clicked.connect(lambda: action())
        return button

    def go(self, steps: int) -> None:
        """To the next (1) or previous (-1) step; after the last one the tour is over."""
        index = self._index + steps
        if index == len(self._steps):
            self.finish()
        elif index >= 0:
            self._index = index
            self.refresh()
            self.next.setFocus()

    def finish(self) -> None:
        self.parentWidget().removeEventFilter(self)
        self.hide()
        self.finished.emit()
        self.deleteLater()

    def refresh(self) -> None:
        """Shows the step, in the current language."""
        step, number = self._steps[self._index], self._index + 1
        self.count.setText(tr(texts.TOUR_COUNT, number, len(self._steps)))
        self.title.setText(tr(step.title))
        self.text.setText(tr(step.text, *(tr(name) for name in step.names)))
        self.stop.setText(tr(texts.TOUR_STOP))
        self.back.setText(tr(texts.TOUR_BACK))
        self.next.setText(tr(texts.TOUR_DONE if number == len(self._steps) else texts.TOUR_NEXT))
        self.back.setEnabled(number > 1)
        self._place()

    def holes(self) -> list[QRect]:
        """Where the step points at."""
        margin = _MARGIN
        return [
            QRect(target.mapTo(self.parentWidget(), QPoint()), target.size())
            .adjusted(-margin, -margin, margin, margin)
            .intersected(self.rect())
            for target in self._steps[self._index].targets
        ]

    def _place(self) -> None:
        """Puts the explanation next to what it is about, where there is room."""
        layout = self.bubble.layout()
        layout.activate()
        width = self.bubble.width()
        size = self.bubble.size()
        size.setHeight(layout.totalHeightForWidth(width))
        hole, inside = self.holes()[0], self.rect().adjusted(_GAP, _GAP, -_GAP, -_GAP)
        places = (
            QPoint(hole.left(), hole.bottom() + _GAP),
            QPoint(hole.right() + _GAP, hole.top()),
            QPoint(hole.left() - _GAP - width, hole.top()),
            QPoint(hole.left(), hole.top() - _GAP - size.height()),
        )

        def pushed_in(place: QPoint) -> QRect:
            x = max(inside.left(), min(place.x(), inside.right() - width))
            y = max(inside.top(), min(place.y(), inside.bottom() - size.height()))
            return QRect(QPoint(x, y), size)

        options = [pushed_in(place) for place in places]
        # If it fits nowhere, as with the stage, it lies over the thing itself.
        free = (option for option in options if not option.intersects(hole))
        fallback = QRect(QPoint(hole.center().x() - width // 2, hole.top() + 2 * _GAP), size)
        self.bubble.setGeometry(next(free, pushed_in(fallback.topLeft())))
        self.update()

    def paintEvent(self, event) -> None:
        dark = QPainterPath()
        dark.addRect(QRectF(self.rect()))
        holes = QPainterPath()
        for hole in self.holes():
            holes.addRoundedRect(QRectF(hole), 6, 6)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillPath(dark.subtracted(holes), QColor(0, 0, 0, 140))
        painter.setPen(QPen(QColor(_ACCENT), 2))
        painter.drawPath(holes)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.parentWidget() and event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            self.setGeometry(self.parentWidget().rect())
            self._place_soon.start()
        return False

    def keyPressEvent(self, event: QKeyEvent) -> None:
        match event.key():
            case Qt.Key.Key_Escape:
                self.finish()
            case Qt.Key.Key_Right | Qt.Key.Key_Return | Qt.Key.Key_Enter:
                self.go(1)
            case Qt.Key.Key_Left:
                self.go(-1)
            case _:
                super().keyPressEvent(event)

    def focusNextPrevChild(self, forward: bool) -> bool:
        """Tab stays within the explanation; the window below it cannot be used now."""
        buttons = [button for button in (self.stop, self.back, self.next) if button.isEnabled()]
        focus = QApplication.focusWidget()
        position = buttons.index(focus) if focus in buttons else -1
        buttons[(position + (1 if forward else -1)) % len(buttons)].setFocus(Qt.FocusReason.TabFocusReason)
        return True


class TourBar(QWidget):
    """Offers the tour, the first time the app starts."""

    def __init__(self, answer: Callable[[bool], object]) -> None:
        super().__init__()
        self.setObjectName("tourBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet("#tourBar { background: #FFF3C4; } #tourBar QLabel { color: #222222; }")
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.yes, self.no = QPushButton(), QPushButton()
        self.yes.clicked.connect(lambda: answer(True))
        self.no.clicked.connect(lambda: answer(False))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.addWidget(self.text, 1)
        for button in (self.yes, self.no):
            button.setAutoDefault(False)
            layout.addWidget(button)
        self.refresh()

    def refresh(self) -> None:
        self.text.setText(tr(texts.TOUR_OFFER))
        self.yes.setText(tr(texts.TOUR_OFFER_YES))
        self.no.setText(tr(texts.TOUR_OFFER_NO))
