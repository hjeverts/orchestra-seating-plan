# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The stage with the risers, objects and chairs. Those can be dragged, and musicians can be dropped on a chair."""

import math
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from typing import NamedTuple
from uuid import UUID

from PyQt6.QtCore import QEvent, QLocale, QPoint, QPointF, QRect, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QKeySequence, QPainter, QPainterPath, QPen, QTextLayout, QTextOption
from PyQt6.QtWidgets import QFrame, QGraphicsItem, QGraphicsScene, QGraphicsView, QMenu, QRubberBand

from .. import texts
from ..core.arrangement import Chair
from ..core.geometry import CHAIR_DIAMETER, CONDUCTOR, distance
from ..core.objects import OBSTACLES, ObjectKind, StageObject, towards_conductor
from ..core.stage import MAX_RISER_HEIGHT, RISER_STEP, Riser, Stage
from ..i18n import current_language, tr
from ..session import Session
from . import object_drawings, style
from .widgets import plain_tooltip

#: The kind of data that is dragged from the musician list: the id of the musician.
MUSICIAN_MIME_TYPE = "application/x-orchestra-seating-musician"

_RADIUS = CHAIR_DIAMETER / 2
_CIRCLE = QRectF(-_RADIUS, -_RADIUS, CHAIR_DIAMETER, CHAIR_DIAMETER)

#: Room for text on a chair, left and right of its centre.
TEXT_WIDTH = CHAIR_DIAMETER - 8

#: Distance between the lines of the grid: 1 metre.
GRID_STEP = 100

#: Room for the numbers of the grid, on the left of the stage and below it.
_GRID_MARGIN = 24

# What is on top of what; the chairs are at 0.
_FLOOR_LEVEL, _GRID_LEVEL, _RISER_LEVEL, _TEXT_LEVEL, _OBJECT_LEVEL = -5, -4, -3, -2, -1


class _Colors(NamedTuple):
    floor: str
    conductor: str
    conductor_text: str
    audience: str
    grid: str


_LIGHT = _Colors("#F4EFE6", "#3A3A3A", "white", "#8A8070", "#D3C9B6")
_DARK = _Colors("#2B2824", "#D8D2C8", "black", "#A89E8E", "#4A453D")


#: The colour around what stands over an edge.
_WARNING = QColor("#D32F2F")

#: Objects are moved in steps of this size.
OBJECT_STEP = 5

#: While dragging the handle, the object snaps to the direction of the conductor and to every 45
#: degrees from this many degrees away.
ROTATION_SNAP = 3

HANDLE_RADIUS = 13.0
_HANDLE = QColor("#1565C0")

#: The colour around what is selected.
_SELECTED = QColor("#1E88E5")

#: How far the arrow keys move the selection, in centimetres; with Shift it is 1.
KEY_STEP = 5
_ARROWS = {
    Qt.Key.Key_Left: (-1, 0),
    Qt.Key.Key_Right: (1, 0),
    Qt.Key.Key_Up: (0, -1),
    Qt.Key.Key_Down: (0, 1),
}


def label_font() -> QFont:
    return style.font(10)


def name_font() -> QFont:
    return style.font(11, QFont.Weight.DemiBold)


def conductor_font() -> QFont:
    return style.font(11)


def riser_color(floor: str, height: float) -> QColor:
    """The higher a riser, the more its colour differs from the floor."""
    color = QColor(floor)
    share = min(height, 100) / 100
    return color.darker(round(104 + 18 * share)) if color.lightness() > 128 else color.lighter(round(120 + 60 * share))


def wrap_name(name: str, font: QFont, width: float, max_lines: int = 2) -> list[str]:
    """The name in at most ``max_lines`` lines, the last one shortened with "…" if needed."""
    layout = QTextLayout(name, font)
    option = QTextOption(Qt.AlignmentFlag.AlignLeft)
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    layout.beginLayout()
    lines: list[str] = []
    # Positions in a QTextLayout count UTF-16 units.
    units = name.encode("utf-16-le", errors="surrogatepass")
    while (line := layout.createLine()).isValid():
        line.setLineWidth(width)
        start, length = line.textStart(), line.textLength()
        if len(lines) == max_lines - 1:
            rest = units[2 * start :].decode("utf-16-le", errors="replace").strip()
            lines.append(QFontMetricsF(font).elidedText(rest, Qt.TextElideMode.ElideRight, width))
            break
        lines.append(units[2 * start : 2 * (start + length)].decode("utf-16-le", errors="replace").strip())
    layout.endLayout()
    return lines


class ChairItem(QGraphicsItem):
    """A chair on the stage; its position is the centre of the chair."""

    def __init__(self, session: Session, chair_id: UUID) -> None:
        super().__init__()
        self.chair_id = chair_id
        self._session = session
        self._grabbed_at: QPointF | None = None
        self._color = QColor()
        self._label = ""
        self._name_lines: list[str] = []
        self._safe = True
        #: Whether to mark the chair if it stands over an edge or is selected.
        self.show_marks = True
        self.selected = False
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    def show_chair(self, chair: Chair) -> None:
        """Takes over what there is to see of the chair."""
        musician = self._session.musician(chair.musician_id)
        self._color = style.instrument_color(self._session.catalog.find(chair.instrument_id).color)
        self._label = self._session.chair_label(chair)
        self._name_lines = wrap_name(musician.name, name_font(), TEXT_WIDTH) if musician else []
        self._safe = self._session.is_safe(chair)
        self.setToolTip(plain_tooltip(self._session.chair_tooltip(chair)))
        self.setPos(chair.x, chair.y)
        self.update()

    def boundingRect(self) -> QRectF:
        return _CIRCLE.adjusted(-5, -5, 5, 5)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addEllipse(_CIRCLE)
        return path

    def contains(self, point: QPointF) -> bool:
        return point.x() ** 2 + point.y() ** 2 <= _RADIUS**2

    def paint(self, painter: QPainter, option, widget=None) -> None:
        warn = self.show_marks and not self._safe
        painter.setPen(QPen(_WARNING, 4) if warn else QPen(QColor(0, 0, 0, 0x55), 1))
        painter.setBrush(QBrush(self._color))
        inset = painter.pen().widthF() / 2
        painter.drawEllipse(_CIRCLE.adjusted(inset, inset, -inset, -inset))
        if self.selected and self.show_marks:
            painter.setPen(QPen(_SELECTED, 4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(_CIRCLE.adjusted(-2, -2, 2, 2))

        rows = [(self._label, label_font(), QColor("#555555"))]
        rows += [(text, name_font(), QColor("black")) for text in self._name_lines]
        # An empty chair keeps its label where it is when someone sits down with a short name.
        heights = [QFontMetricsF(font).height() for _, font, _ in rows]
        if len(rows) == 1:
            heights.append(QFontMetricsF(name_font()).height())
        y = -sum(heights) / 2
        for (text, font, color), height in zip(rows, heights, strict=False):
            painter.setFont(font)
            painter.setPen(color)
            area = QRectF(-_RADIUS, y, CHAIR_DIAMETER, height)
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextDontClip, text)
            y += height

    # --- Dragging ---

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._grabbed_at = event.scenePos() - self.pos()
            self.setZValue(1)
        else:
            event.ignore()

    def mouseMoveEvent(self, event) -> None:
        if self._grabbed_at is not None:
            target = event.scenePos() - self._grabbed_at
            self.setPos(*self._session.stage.keep_on((target.x(), target.y())))

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._grabbed_at is not None:
            self._grabbed_at = None
            self.setZValue(0)
            self._session.move_chair(self.chair_id, self.x(), self.y())


class RiserItem(QGraphicsItem):
    """A riser on the stage; its position is the left back corner."""

    def __init__(self, session: Session, index: int) -> None:
        super().__init__()
        self.index = index
        self._session = session
        self._riser = session.stage.risers[index]
        self._grabbed_at: QPointF | None = None
        self._fill = QColor()
        self._line = QColor()
        self._grid_color = QColor()
        self.grid = True
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    def show_riser(self, riser: Riser) -> None:
        self.prepareGeometryChange()
        self._riser = riser
        locale = QLocale(current_language())
        width, depth = (locale.toString(size / 100, "f", 1) for size in (riser.width, riser.depth))
        self.setToolTip(plain_tooltip(tr(texts.RISER_TOOL_TIP, width, depth, f"{riser.height:g}")))
        # Where risers overlap the highest one counts, so that one is on top.
        self.setZValue(_RISER_LEVEL + riser.height / (MAX_RISER_HEIGHT + 1))
        self.setPos(riser.x, riser.y)
        self.update()

    def show_colors(self, colors: _Colors) -> None:
        self._fill = riser_color(colors.floor, self._riser.height)
        self._line = QColor(colors.audience)
        self._grid_color = QColor(colors.grid)
        self.update()

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self._riser.width, self._riser.depth)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        area = self.boundingRect()
        painter.fillRect(area, self._fill)
        if self.grid:
            # The grid goes on over the riser, but its lines are below the edge of the riser.
            painter.save()
            painter.translate(-self.pos())
            _draw_grid_lines(painter, self._session.stage, area.translated(self.pos()), self._grid_color)
            painter.restore()
        painter.setPen(QPen(self._line, 1.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(area.adjusted(0.75, 0.75, -0.75, -0.75))
        painter.setFont(label_font())
        painter.drawText(area.adjusted(5, 3, 0, 0), Qt.TextFlag.TextDontClip, f"+{self._riser.height:g} cm")

    # --- Dragging ---

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._grabbed_at = event.scenePos() - self.pos()
        else:
            event.ignore()

    def mouseMoveEvent(self, event) -> None:
        if self._grabbed_at is not None:
            target = event.scenePos() - self._grabbed_at
            # In small steps, seen from the corner of the stage, so risers fit against each other.
            stage = self._session.stage
            x = stage.left + round((target.x() - stage.left) / RISER_STEP) * RISER_STEP
            y = stage.back + round((target.y() - stage.back) / RISER_STEP) * RISER_STEP
            riser = stage.inside(replace(self._riser, x=x, y=y))
            self.setPos(riser.x, riser.y)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._grabbed_at is not None:
            self._grabbed_at = None
            self._session.move_riser(self.index, self.x(), self.y())


class ObjectItem(QGraphicsItem):
    """A large instrument or an obstacle; its position is its centre."""

    def __init__(self, session: Session, index: int) -> None:
        super().__init__()
        self.index = index
        self._session = session
        self._object = session.stage.objects[index]
        self._level = True
        #: Whether to mark the object if it stands over the edge of a riser or is selected.
        self.show_marks = True
        self.selected = False
        self._grabbed_at: QPointF | None = None
        self.setZValue(_OBJECT_LEVEL)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setAcceptHoverEvents(True)
        self.handle = RotateHandle(self)

    def show_object(self, item: StageObject) -> None:
        self.prepareGeometryChange()
        self._object = item
        # Stairs and columns belong to the hall; only an instrument can fall off a riser.
        self._level = item.kind in OBSTACLES or self._session.stage.object_fits(item)
        name = item.label or tr(texts.OBJECT_KINDS[item.kind])
        text = tr(texts.OBJECT_TOOL_TIP, name, f"{item.width:g}", f"{item.depth:g}")
        self.setToolTip(plain_tooltip(text if self._level else tr(texts.OBJECT_TOOL_TIP_UNSAFE, text)))
        self.setRotation(item.rotation)
        self.handle.setToolTip(plain_tooltip(tr(texts.OBJECT_ROTATE_HANDLE)))
        self.setPos(item.x, item.y)
        if self.handle.isVisible():
            self._place_handle()
        self.update()

    def _place_handle(self) -> None:
        """Puts the handle on a corner, if possible one without a chair on it and within the stage."""
        x, y = self._object.width / 2, self._object.depth / 2
        stage, chairs = self._session.stage, self._session.chairs

        def is_free(corner: QPointF) -> bool:
            p = self.mapToScene(corner)
            on_stage = stage.left <= p.x() <= stage.right and stage.back <= p.y() <= stage.front
            room = CHAIR_DIAMETER / 2 + HANDLE_RADIUS
            return on_stage and all(distance((p.x(), p.y()), (c.x, c.y)) >= room for c in chairs)

        corners = [QPointF(x, y), QPointF(-x, y), QPointF(x, -y), QPointF(-x, -y)]
        self.handle.setPos(next(filter(is_free, corners), corners[0]))

    def rotate(self, rotation: float) -> None:
        self._session.rotate_object(self.index, rotation)

    # --- The handle, only while the mouse is on the object ---

    def hoverEnterEvent(self, event) -> None:
        self._show_handle()

    def hoverMoveEvent(self, event) -> None:
        # After dragging the handle, the mouse can still be on the object.
        self._show_handle()

    def _show_handle(self) -> None:
        # A round column looks the same from all sides.
        if self.handle.isVisible():
            return
        if self._object.kind is not ObjectKind.COLUMN or self._object.width != self._object.depth:
            self._place_handle()
            self.handle.show()

    def hoverLeaveEvent(self, event) -> None:
        self.handle.hide()

    def _area(self) -> QRectF:
        width, depth = self._object.width, self._object.depth
        return QRectF(-width / 2, -depth / 2, width, depth)

    def boundingRect(self) -> QRectF:
        return self._area().adjusted(-6, -6, 6, 6)

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self._area())
        return path

    def paint(self, painter: QPainter, option, widget=None) -> None:
        item, area = self._object, self._area()
        object_drawings.draw(painter, item.kind, item.width, item.depth)
        if item.kind is ObjectKind.OTHER and item.label:
            painter.setFont(label_font())
            painter.setPen(QColor("black"))
            wrap = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
            painter.drawText(area.adjusted(3, 3, -3, -3), wrap, item.label)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.show_marks and not self._level:
            painter.setPen(QPen(_WARNING, 4))
            painter.drawRect(area)
        if self.show_marks and self.selected:
            painter.setPen(QPen(_SELECTED, 3))
            painter.drawRect(area.adjusted(-4, -4, 4, 4))

    # --- Dragging ---

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._grabbed_at = event.scenePos() - self.pos()
        else:
            event.ignore()

    def mouseMoveEvent(self, event) -> None:
        if self._grabbed_at is not None:
            target = event.scenePos() - self._grabbed_at
            x, y = round(target.x() / OBJECT_STEP) * OBJECT_STEP, round(target.y() / OBJECT_STEP) * OBJECT_STEP
            item = self._session.stage.object_inside(replace(self._object, x=x, y=y))
            self.setPos(item.x, item.y)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._grabbed_at is not None:
            self._grabbed_at = None
            # Only an actual move counts, not a click.
            if (self.x(), self.y()) != (self._object.x, self._object.y):
                self._session.move_object(self.index, self.x(), self.y())


class RotateHandle(QGraphicsItem):
    """A round handle on the corner of an object: drag it around the object to rotate that."""

    def __init__(self, parent: ObjectItem) -> None:
        super().__init__(parent)
        self._item = parent
        #: The rotation of the object minus the direction of the mouse, while dragging.
        self._offset: float | None = None
        self._before = 0.0
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hide()

    def boundingRect(self) -> QRectF:
        r = HANDLE_RADIUS + 2
        return QRectF(-r, -r, 2 * r, 2 * r)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setPen(QPen(QColor("white"), 2))
        painter.setBrush(_HANDLE)
        painter.drawEllipse(QPointF(0, 0), HANDLE_RADIUS, HANDLE_RADIUS)
        # An arrow that goes round.
        r = HANDLE_RADIUS * 0.5
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(-r, -r, 2 * r, 2 * r), 0, 270 * 16)
        painter.drawPolyline([QPointF(-r * 0.7, r * 0.4), QPointF(0, r), QPointF(-r * 0.7, r * 1.6)])

    def _direction(self, position: QPointF) -> float:
        middle = self._item.scenePos()
        return math.degrees(math.atan2(position.y() - middle.y(), position.x() - middle.x()))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._before = self._item.rotation()
            self._offset = self._before - self._direction(event.scenePos())
        else:
            event.ignore()

    def mouseMoveEvent(self, event) -> None:
        if self._offset is not None:
            rotation = self._direction(event.scenePos()) + self._offset
            middle = self._item.scenePos()
            for target in (towards_conductor((middle.x(), middle.y())), *range(0, 360, 45)):
                if abs((rotation - target + 180) % 360 - 180) <= ROTATION_SNAP:
                    rotation = target
                    break
            self._item.setRotation(round(rotation) % 360)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._offset is not None:
            self._offset = None
            if self._item.rotation() != self._before:
                self._item.rotate(self._item.rotation())


class GridItem(QGraphicsItem):
    """Lines at every metre, with numbers: from the middle to both sides, and from the front to the
    back. With a tape measure the chairs can be put in the same place in the hall."""

    def __init__(self) -> None:
        super().__init__()
        self._stage = Stage()
        self._colors = _LIGHT
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setZValue(_GRID_LEVEL)

    def show_stage(self, stage: Stage) -> None:
        self.prepareGeometryChange()
        self._stage = stage
        self.update()

    def show_colors(self, colors: _Colors) -> None:
        self._colors = colors
        self.update()

    def boundingRect(self) -> QRectF:
        return _area(self._stage).adjusted(-_GRID_MARGIN, 0, 0, _GRID_MARGIN)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        stage = self._stage
        _draw_grid_lines(painter, stage, _area(stage), QColor(self._colors.grid))
        painter.setFont(label_font())
        painter.setPen(QColor(self._colors.audience))
        centred = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextDontClip
        for metre, x in _grid_columns(stage):
            number = QRectF(x - GRID_STEP / 2, stage.front, GRID_STEP, _GRID_MARGIN)
            painter.drawText(number, centred, str(abs(metre)) if metre else "0 m")
        for metre, y in _grid_rows(stage):
            number = QRectF(stage.left - _GRID_MARGIN, y - _GRID_MARGIN / 2, _GRID_MARGIN, _GRID_MARGIN)
            # Not cut off at the back edge of the stage.
            number.moveTop(max(number.top(), stage.back - 4))
            painter.drawText(number, centred, str(metre))


def _grid_columns(stage: Stage) -> list[tuple[int, float]]:
    """The lines from the front to the back: metres from the middle, and x."""
    to_side = int(stage.width / 2 // GRID_STEP)
    return [(metre, CONDUCTOR[0] + metre * GRID_STEP) for metre in range(-to_side, to_side + 1)]


def _grid_rows(stage: Stage) -> list[tuple[int, float]]:
    """The lines from left to right: metres from the front, and y."""
    return [(metre, stage.front - metre * GRID_STEP) for metre in range(int(stage.depth // GRID_STEP) + 1)]


def _draw_grid_lines(painter: QPainter, stage: Stage, area: QRectF, color: QColor) -> None:
    """The part of the grid that is within ``area``."""
    painter.setPen(QPen(color, 1))
    for _, x in _grid_columns(stage):
        if area.left() <= x <= area.right():
            painter.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
    for _, y in _grid_rows(stage):
        if area.top() <= y <= area.bottom():
            painter.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))


def _area(stage: Stage) -> QRectF:
    return QRectF(stage.left, stage.back, stage.width, stage.depth)


class StageView(QGraphicsView):
    """Shows the whole stage, as large as fits in the window."""

    #: The user wants to change this riser (the index).
    riser_edit_requested = pyqtSignal(int)
    #: The user wants to change this object (the index).
    object_edit_requested = pyqtSignal(int)

    def __init__(self, session: Session) -> None:
        super().__init__()
        self._session = session
        self._chairs: dict[UUID, ChairItem] = {}
        self._risers: list[RiserItem] = []
        self._objects: list[ObjectItem] = []
        self._selected_chairs: set[UUID] = set()
        self._selected_objects: set[int] = set()
        #: What the selection was made of; objects have no id of their own.
        self._known_kinds: list[ObjectKind] = []
        #: Where the mouse took hold of the selection, on the stage, while dragging it.
        self._grabbed_at: QPointF | None = None
        self._band = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
        #: Where the user started to draw a frame, in the view.
        self._band_from: QPoint | None = None
        self.setScene(QGraphicsScene(self))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setBackgroundBrush(QBrush(Qt.BrushStyle.NoBrush))
        self.viewport().setAutoFillBackground(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setAcceptDrops(True)
        self.setMinimumSize(300, 175)

        self._floor = self.scene().addRect(_area(session.stage), QPen(Qt.PenStyle.NoPen))
        self._floor.setZValue(_FLOOR_LEVEL)
        self._grid = GridItem()
        self.scene().addItem(self._grid)
        x, y = CONDUCTOR
        self._conductor_circle = self.scene().addEllipse(_CIRCLE.translated(x, y), QPen(Qt.PenStyle.NoPen))
        self._conductor_circle.setZValue(_TEXT_LEVEL)
        self._conductor = self.scene().addSimpleText("", conductor_font())
        self._audience = self.scene().addSimpleText("", style.font(12))
        for item in (self._conductor, self._audience):
            item.setZValue(_TEXT_LEVEL)

        self._show_colors(self._screen_colors())
        self.retranslate()
        session.changed.connect(self.show_arrangement)
        self.show_arrangement()

    def _screen_colors(self) -> _Colors:
        """Dark if the windows of the system are dark."""
        return _DARK if self.palette().window().color().lightness() < 128 else _LIGHT

    def _show_colors(self, colors: _Colors) -> None:
        self._colors = colors
        for item in (self._grid, *self._risers):
            item.show_colors(colors)
        self._floor.setBrush(QColor(colors.floor))
        self._conductor_circle.setBrush(QColor(colors.conductor))
        self._conductor.setBrush(QColor(colors.conductor_text))
        self._audience.setBrush(QColor(colors.audience))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._show_colors(self._screen_colors())

    @contextmanager
    def on_paper(self) -> Iterator[QGraphicsScene]:
        """The scene to print: always light, whatever the colours on the screen, and without the marks
        on chairs over an edge."""
        self._show_colors(_LIGHT)
        self._show_marks(False)
        for item in self._objects:
            item.handle.hide()
        try:
            yield self.scene()
        finally:
            self._show_colors(self._screen_colors())
            self._show_marks(True)

    def _show_marks(self, show: bool) -> None:
        for item in (*self._chairs.values(), *self._objects):
            item.show_marks = show
            item.update()

    def retranslate(self) -> None:
        self._conductor.setText(tr(texts.STAGE_CONDUCTOR))
        self._audience.setText(tr(texts.STAGE_AUDIENCE))
        for item, centre_y in ((self._conductor, CONDUCTOR[1]), (self._audience, 684)):
            size = item.boundingRect()
            item.setPos(CONDUCTOR[0] - size.width() / 2, centre_y - size.height() / 2)

    def show_grid(self, show: bool) -> None:
        self._grid.setVisible(show)
        self.show_arrangement()

    def show_arrangement(self) -> None:
        """Makes everything on the stage match the arrangement."""
        self._show_stage()
        self._show_chairs()
        self._update_selection()
        self._fit()

    def _show_stage(self) -> None:
        stage = self._session.stage
        self._floor.setRect(_area(stage))
        self._grid.show_stage(stage)
        while len(self._risers) > len(stage.risers):
            self.scene().removeItem(self._risers.pop())
        while len(self._risers) < len(stage.risers):
            self._risers.append(RiserItem(self._session, len(self._risers)))
            self.scene().addItem(self._risers[-1])
        for item, riser in zip(self._risers, stage.risers, strict=True):
            item.grid = self._grid.isVisible()
            item.show_riser(riser)
            item.show_colors(self._colors)
        while len(self._objects) > len(stage.objects):
            self.scene().removeItem(self._objects.pop())
        while len(self._objects) < len(stage.objects):
            self._objects.append(ObjectItem(self._session, len(self._objects)))
            self.scene().addItem(self._objects[-1])
        for shown, item in zip(self._objects, stage.objects, strict=True):
            shown.show_object(item)

    def _fit(self) -> None:
        """Shows the whole stage, and any chairs that are next to it after it became smaller."""
        area = _area(self._session.stage)
        if self._grid.isVisible():
            area = area.united(self._grid.boundingRect())
        for item in self._chairs.values():
            area = area.united(_CIRCLE.translated(item.pos()))
        self.setSceneRect(area)
        self.scene().setSceneRect(area)
        self.fitInView(area, Qt.AspectRatioMode.KeepAspectRatio)

    def _show_chairs(self) -> None:
        """Makes the stage match the arrangement; chairs that stay keep their item."""
        current = {chair.id for chair in self._session.chairs}
        for chair_id in self._chairs.keys() - current:
            self.scene().removeItem(self._chairs.pop(chair_id))
        for chair in self._session.chairs:
            item = self._chairs.get(chair.id)
            if item is None:
                item = self._chairs[chair.id] = ChairItem(self._session, chair.id)
                self.scene().addItem(item)
            item.show_chair(chair)

    def chair_item(self, chair_id: UUID) -> ChairItem:
        return self._chairs[chair_id]

    def riser_item(self, index: int) -> RiserItem:
        return self._risers[index]

    def object_item(self, index: int) -> ObjectItem:
        return self._objects[index]

    def _object_at(self, position) -> ObjectItem | None:
        return next((i for i in self.items(position) if isinstance(i, ObjectItem)), None)

    def _riser_at(self, position) -> RiserItem | None:
        """The highest riser at a position in the view, if there is one."""
        return next((i for i in self.items(position) if isinstance(i, RiserItem)), None)

    def _chair_at(self, position) -> ChairItem | None:
        """The chair at a position in the view, if there is one."""
        point = self.mapToScene(position)
        found = self.scene().items(point)
        return next((i for i in found if isinstance(i, ChairItem) and i.contains(i.mapFromScene(point))), None)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def wheelEvent(self, event) -> None:
        event.ignore()  # the stage always fits; there is nothing to scroll

    # --- Selecting several chairs and objects, and moving them together ---

    @property
    def selection(self) -> tuple[set[UUID], set[int]]:
        """The ids of the selected chairs and the indexes of the selected objects."""
        return set(self._selected_chairs), set(self._selected_objects)

    def select(self, chairs: Iterable[UUID] = (), objects: Iterable[int] = ()) -> None:
        self._selected_chairs, self._selected_objects = set(chairs), set(objects)
        self._known_kinds = [o.kind for o in self._session.stage.objects]
        self._mark_selected()
        count = self._selected_count()
        if count:
            self.setFocus()
        self._session.say_selected(count)

    def _selected_count(self) -> int:
        return len(self._selected_chairs) + len(self._selected_objects)

    def _mark_selected(self) -> None:
        for chair_id, chair in self._chairs.items():
            chair.selected = chair_id in self._selected_chairs
            chair.update()
        for item in self._objects:
            item.selected = item.index in self._selected_objects
            item.update()

    def _update_selection(self) -> None:
        """After a change: forgets what is no longer there."""
        self._stop_dragging()
        left = self._selected_chairs & self._chairs.keys()
        another = bool(self._selected_chairs) and not left
        if another or self._known_kinds != [o.kind for o in self._session.stage.objects]:
            self._selected_objects = set()
        self._selected_chairs = left
        self._mark_selected()

    def _toggle(self, item: ChairItem | ObjectItem) -> None:
        chairs, objects = self.selection
        if isinstance(item, ChairItem):
            chairs ^= {item.chair_id}
        else:
            objects ^= {item.index}
        self.select(chairs, objects)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        position, modifiers = event.position().toPoint(), event.modifiers()
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        control = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        if isinstance(self.itemAt(position), RotateHandle):
            super().mousePressEvent(event)
            return
        item = None if shift else self._chair_at(position) or self._object_at(position)
        if item and control:
            self._toggle(item)
        elif item and item.selected:
            self._grabbed_at = self.mapToScene(position)
        elif item or (not shift and self._riser_at(position)):
            self.select()
            super().mousePressEvent(event)
        else:
            if not (control or shift):
                self.select()
            self._band_from = position

    def mouseDoubleClickEvent(self, event) -> None:
        # Two quick clicks are just that.
        self.mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        position = event.position().toPoint()
        if self._band_from is not None:
            self._band.setGeometry(QRect(self._band_from, position).normalized())
            self._band.show()
        elif self._grabbed_at is not None:
            dx, dy = self._dragged_to(position)
            for chair in self._session.chairs:
                if chair.id in self._selected_chairs:
                    self._chairs[chair.id].setPos(chair.x + dx, chair.y + dy)
            for index in self._selected_objects:
                item = self._session.stage.objects[index]
                self._objects[index].setPos(item.x + dx, item.y + dy)
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        position = event.position().toPoint()
        if event.button() == Qt.MouseButton.LeftButton and self._band_from is not None:
            area = self.mapToScene(QRect(self._band_from, position).normalized()).boundingRect()
            moved = self._band.isVisible()
            self._stop_dragging()
            if moved:
                self._select_within(area)
        elif event.button() == Qt.MouseButton.LeftButton and self._grabbed_at is not None:
            dx, dy = self._dragged_to(position)
            self._stop_dragging()
            self._session.move_together(*self.selection, dx, dy)
        else:
            super().mouseReleaseEvent(event)

    def _dragged_to(self, position: QPoint) -> tuple[float, float]:
        moved = self.mapToScene(position) - self._grabbed_at
        return self._session.limit_move(*self.selection, moved.x(), moved.y())

    def _stop_dragging(self) -> None:
        self._grabbed_at = self._band_from = None
        self._band.hide()

    def _select_within(self, area: QRectF) -> None:
        """Adds everything with its middle within the frame to the selection."""
        chairs = {c.id for c in self._session.chairs if area.contains(c.x, c.y)}
        objects = {i for i, o in enumerate(self._session.stage.objects) if area.contains(o.x, o.y)}
        self.select(self._selected_chairs | chairs, self._selected_objects | objects)

    def keyPressEvent(self, event) -> None:
        key, chairs_and_objects = event.key(), self.selection
        if event.matches(QKeySequence.StandardKey.SelectAll):
            self.select((c.id for c in self._session.chairs), range(len(self._session.stage.objects)))
        elif key == Qt.Key.Key_Escape and self._band_from is not None:
            self._stop_dragging()
        elif not self._selected_count():
            super().keyPressEvent(event)
        elif key == Qt.Key.Key_Escape:
            if self._grabbed_at is not None:
                # Everything back to where it was.
                self.show_arrangement()
            else:
                self.select()
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self._session.remove_together(*chairs_and_objects)
        elif key in _ARROWS:
            step = 1 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else KEY_STEP
            x, y = _ARROWS[key]
            self._session.move_together(*chairs_and_objects, x * step, y * step, in_steps=True)
        else:
            super().keyPressEvent(event)

    # --- The context menu of a chair, an object or a riser ---

    def contextMenuEvent(self, event) -> None:
        under_mouse = self._chair_at(event.pos()) or self._object_at(event.pos())
        if under_mouse and under_mouse.selected and self._selected_count() > 1:
            menu = self.selection_menu()
        elif chair := self._chair_at(event.pos()):
            menu = self.chair_menu(chair.chair_id)
        elif item := self._object_at(event.pos()):
            menu = self.object_menu(item.index)
        elif riser := self._riser_at(event.pos()):
            menu = self.riser_menu(riser.index)
        else:
            return
        menu.exec(event.globalPos())
        menu.deleteLater()

    def selection_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction(tr(texts.SELECTION_REMOVE), lambda: self._session.remove_together(*self.selection))
        return menu

    def object_menu(self, index: int) -> QMenu:
        item = self._session.stage.objects[index]
        menu = QMenu(self)
        menu.addAction(tr(texts.RISER_EDIT), lambda: self.object_edit_requested.emit(index))
        menu.addAction(
            tr(texts.OBJECT_ROTATE),
            lambda: self._session.rotate_object(index, item.rotation + 45),
        )
        if item.kind not in OBSTACLES:
            menu.addAction(
                tr(texts.OBJECT_FACE_CONDUCTOR),
                lambda: self._session.rotate_object(index, towards_conductor((item.x, item.y))),
            )
        menu.addAction(tr(texts.RISER_DUPLICATE), lambda: self._session.duplicate_object(index))
        menu.addAction(tr(texts.OBJECT_REMOVE), lambda: self._session.remove_object(index))
        return menu

    def riser_menu(self, index: int) -> QMenu:
        riser = self._session.stage.risers[index]
        menu = QMenu(self)
        menu.addAction(tr(texts.RISER_EDIT), lambda: self.riser_edit_requested.emit(index))
        menu.addAction(
            tr(texts.RISER_DUPLICATE), lambda: self._session.add_riser(riser.width, riser.depth, riser.height)
        )
        menu.addAction(tr(texts.RISER_REMOVE), lambda: self._session.remove_riser(index))
        return menu

    def chair_menu(self, chair_id: UUID) -> QMenu:
        menu = QMenu(self)
        clear = menu.addAction(tr(texts.CHAIR_CLEAR), lambda: self._session.clear_chair(chair_id))
        clear.setEnabled(self._session.chair(chair_id).musician_id is not None)
        menu.addAction(tr(texts.CHAIR_REMOVE), lambda: self._session.remove_chair(chair_id))
        return menu

    # --- Dropping a musician on a chair ---

    def dragEnterEvent(self, event) -> None:
        event.setAccepted(event.mimeData().hasFormat(MUSICIAN_MIME_TYPE))

    def dragMoveEvent(self, event) -> None:
        possible = event.mimeData().hasFormat(MUSICIAN_MIME_TYPE) and self._chair_at(event.position().toPoint())
        event.setAccepted(bool(possible))

    def dragLeaveEvent(self, event) -> None:
        event.accept()

    def dropEvent(self, event) -> None:
        item = self._chair_at(event.position().toPoint())
        if item and event.mimeData().hasFormat(MUSICIAN_MIME_TYPE):
            musician_id = UUID(bytes=event.mimeData().data(MUSICIAN_MIME_TYPE).data())
            self._session.seat(musician_id, item.chair_id)
            event.acceptProposedAction()
