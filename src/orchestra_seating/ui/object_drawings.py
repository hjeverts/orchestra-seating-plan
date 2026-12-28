# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""Drawings of the large percussion instruments and obstacles, to scale and from above.

The bass drum and the tubular bells are as seen from the front: nobody would recognise them from above.

Each function draws in centimetres around the middle, ``w`` wide and ``d`` deep. The player is at the
back (the top of the drawing), so at the player's left hand is the right of the drawing.
"""

import math
from collections.abc import Callable

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen

from ..core.objects import (
    CRASH,
    DRUM_KIT_SIZE,
    FLOOR_TOM,
    HI_HAT,
    KICK_DRUM,
    RIDE,
    SNARE_DRUM,
    TOMS,
    ObjectKind,
    timpani_layout,
)

_OUTLINE = QColor("#4A4A4A")
_SKIN = QColor("#F7F3E8")
_COPPER = QColor("#C98B5B")
_SHELL = QColor("#9A4B4B")
_BRASS = QColor("#E3C565")
_WOOD = QColor("#A8693F")
_DARK_WOOD = QColor("#7F4A2B")
_STEEL = QColor("#C9CFD6")
_FRAME = QColor("#6B6F75")
_STONE = QColor("#A9A59D")


def draw(painter: QPainter, kind: ObjectKind, w: float, d: float) -> None:
    painter.save()
    painter.setPen(QPen(_OUTLINE, 1.2))
    _DRAWINGS[kind](painter, w, d)
    painter.restore()


def _disc(p: QPainter, x: float, y: float, r: float, color: QColor) -> None:
    p.setBrush(color)
    p.drawEllipse(QPointF(x, y), r, r)


def _drum(p: QPainter, x: float, y: float, r: float, shell: QColor) -> None:
    _disc(p, x, y, r, shell)
    _disc(p, x, y, r * 0.86, _SKIN)


def _cymbal(p: QPainter, x: float, y: float, r: float) -> None:
    _disc(p, x, y, r, _BRASS)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(x, y), r * 0.6, r * 0.6)
    _disc(p, x, y, r * 0.18, _BRASS.darker(115))


def _box(p: QPainter, x: float, y: float, w: float, d: float, color: QColor) -> None:
    p.setBrush(color)
    p.drawRect(QRectF(x, y, w, d))


def _timpani(p: QPainter, w: float, d: float) -> None:
    for drum in timpani_layout(w, d).drums:
        _drum(p, drum.x, drum.y, drum.radius - 0.6, _COPPER)


def _drum_kit(p: QPainter, w: float, d: float) -> None:
    p.save()
    p.scale(w / DRUM_KIT_SIZE[0], d / DRUM_KIT_SIZE[1])
    _box(p, *KICK_DRUM, _SHELL)
    _box(p, -30, 54, 60, 5, _SHELL.darker(120))
    _drum(p, *FLOOR_TOM, _SHELL)
    _drum(p, *SNARE_DRUM, _STEEL)
    for tom in TOMS:
        _drum(p, *tom, _SHELL)
    for cymbal in (HI_HAT, CRASH, RIDE):
        _cymbal(p, *cymbal)
    p.restore()


def _bass_drum(p: QPainter, w: float, d: float) -> None:
    """As seen from the front, like the tubular bells: a large skin in a stand, with a beater."""
    r = min(w * 0.42, d * 0.47)
    y = r - d / 2
    # The stand: a foot on both sides, and a bar below the drum.
    p.setPen(QPen(_OUTLINE, 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for side in (-1, 1):
        p.drawLine(QPointF(side * r * 0.9, y), QPointF(side * (w / 2 - 3), d / 2 - 3))
    p.drawLine(QPointF(3 - w / 2, d / 2 - 3), QPointF(w / 2 - 3, d / 2 - 3))
    p.setPen(QPen(_OUTLINE, 1.2))
    _disc(p, 0, y, r, _SHELL)
    _disc(p, 0, y, r * 0.88, _SKIN)
    # The rods that hold the hoop.
    for k in range(10):
        turn = 2 * math.pi * k / 10
        _disc(p, r * 0.94 * math.sin(turn), y + r * 0.94 * math.cos(turn), r * 0.045, _STEEL)
    p.setPen(QPen(_DARK_WOOD, r * 0.08, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(r * 1.1, y + r * 0.62), QPointF(r * 0.25, y + r * 0.1))
    p.setPen(QPen(_OUTLINE, 1.2))
    _disc(p, r * 0.25, y + r * 0.1, r * 0.2, _STONE.lighter(125))


def _tubular_bells(p: QPainter, w: float, d: float) -> None:
    """The size is the real one, but the tubes are as seen from the front: from above they would only be
    dots, and nobody would recognise them."""
    post = w * 0.05
    _box(p, -w / 2, d * 0.42, w, d * 0.08, _FRAME)
    for x in (-w / 2, w / 2 - post):
        _box(p, x, -d / 2, post, d, _FRAME)
    count = 9
    step = (w - 2 * post) / count
    p.setPen(QPen(_OUTLINE, 0.8))
    for k in range(count):
        # The longest at the player's left.
        length = d * (0.5 + 0.3 * (k + 1) / count)
        tube = QRectF(-w / 2 + post + (k + 0.18) * step, -d * 0.42, step * 0.64, length)
        p.setBrush(_BRASS)
        p.drawRoundedRect(tube, step * 0.2, step * 0.2)
        p.fillRect(QRectF(tube.left() + tube.width() * 0.25, tube.top() + 2, tube.width() * 0.2, length - 4), _SKIN)
    p.setPen(QPen(_OUTLINE, 1.2))
    _box(p, -w / 2, -d / 2, w, d * 0.12, _FRAME)


def _bars(octaves_per_metre: float, natural: QColor, sharp: QColor) -> Callable[[QPainter, float, float], None]:
    """A keyboard of bars: the low ones, at the player's left, are longer."""

    def paint(p: QPainter, w: float, d: float) -> None:
        _box(p, -w / 2, -d * 0.08, w, d * 0.05, _FRAME)
        count = max(8, round(w / 100 * octaves_per_metre * 7) + 1)
        step = w / count
        p.setPen(QPen(_OUTLINE, 0.6))
        for k in range(count):
            low = 1 - k / count  # from 1 at the low end to 0
            length = d * (0.26 + 0.22 * low)
            x = w / 2 - (k + 1) * step
            _box(p, x + step * 0.08, -d * 0.01 - length, step * 0.84, length, natural)
            # No bar between E and F, and between B and C.
            if k < count - 1 and k % 7 not in (2, 6):
                _box(p, x - step * 0.42, d * 0.02, step * 0.84, length, sharp)

    return paint


def _vibraphone(p: QPainter, w: float, d: float) -> None:
    # The pedal, at the side of the player.
    _box(p, -w * 0.02, -d * 0.4, w * 0.04, d * 0.4, _FRAME)
    _box(p, -w * 0.12, -d / 2, w * 0.24, d * 0.09, _FRAME)
    # Three octaves, whatever the size.
    _bars(300 / w, _BRASS, _BRASS.darker(118))(p, w, d)


def _stairs(p: QPainter, w: float, d: float) -> None:
    steps = max(2, round(d / 28))
    for k in range(steps):
        _box(p, -w / 2, -d / 2 + k * d / steps, w, d / steps, _STONE.lighter(100 + 40 * k // steps))
    # The arrow points up the stairs, to the back.
    p.setPen(QPen(_OUTLINE, 2))
    tip, size = -d * 0.36, min(w, d) * 0.14
    p.drawLine(QPointF(0, d * 0.36), QPointF(0, tip))
    p.drawLine(QPointF(0, tip), QPointF(-size, tip + size))
    p.drawLine(QPointF(0, tip), QPointF(size, tip + size))


def _column(p: QPainter, w: float, d: float) -> None:
    p.setBrush(_STONE)
    p.drawEllipse(QRectF(-w / 2, -d / 2, w, d))
    a, b = w / 2 * math.sqrt(0.5), d / 2 * math.sqrt(0.5)
    p.drawLine(QPointF(-a, -b), QPointF(a, b))
    p.drawLine(QPointF(-a, b), QPointF(a, -b))


def _other(p: QPainter, w: float, d: float) -> None:
    _box(p, -w / 2, -d / 2, w, d, _STONE.lighter(125))


_DRAWINGS: dict[ObjectKind, Callable[[QPainter, float, float], None]] = {
    ObjectKind.TIMPANI: _timpani,
    ObjectKind.DRUM_KIT: _drum_kit,
    ObjectKind.BASS_DRUM: _bass_drum,
    ObjectKind.TUBULAR_BELLS: _tubular_bells,
    ObjectKind.MARIMBA: _bars(2.0, _WOOD, _DARK_WOOD),
    ObjectKind.VIBRAPHONE: _vibraphone,
    ObjectKind.XYLOPHONE: _bars(2.5, _WOOD.lighter(125), _WOOD),
    ObjectKind.GLOCKENSPIEL: _bars(3.3, _STEEL, _STEEL.darker(115)),
    ObjectKind.STAIRS: _stairs,
    ObjectKind.COLUMN: _column,
    ObjectKind.OTHER: _other,
}
