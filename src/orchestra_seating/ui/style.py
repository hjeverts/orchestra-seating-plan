# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""Fonts, colours and icons."""

from pathlib import Path

from PyQt6.QtCore import QBuffer, QByteArray, QSize
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QIcon, QImageReader, QPalette, QPixmap

ASSETS = Path(__file__).parents[1] / "assets"

FONT_FAMILY = "Inter"


def load_fonts() -> None:
    """Makes the font that comes with the app available, so it looks the same everywhere."""
    for file in sorted(ASSETS.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(file))


def font(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """The font of the app; the size is in pixels."""
    result = QFont(FONT_FAMILY)
    result.setPixelSize(size)
    result.setWeight(weight)
    # The stage is drawn at every size; without hinting the text keeps its width.
    result.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    # Inter replaces characters depending on their neighbours, such as "-" between digits. That makes
    # copying and searching in a PDF go wrong, and "->" in a name would become an arrow.
    result.setFeature(QFont.Tag("calt"), 0)
    return result


def icon() -> QIcon:
    return QIcon(str(ASSETS / "icon.png"))


def action_icon(name: str, palette: QPalette) -> QIcon:
    """An icon from assets/icons in the text colour of ``palette``, so it fits a dark theme too."""
    svg = (ASSETS / "icons" / f"{name}.svg").read_text(encoding="utf-8")
    result = QIcon()
    text, background = palette.buttonText().color(), palette.window().color()
    # Mixed here, because on macOS the palette has the same colour for disabled buttons.
    faded = QColor(*(round(0.3 * t + 0.7 * b) for t, b in zip(text.getRgb()[:3], background.getRgb()[:3], strict=True)))
    for mode, color in ((QIcon.Mode.Normal, text), (QIcon.Mode.Disabled, faded)):
        buffer = QBuffer()
        buffer.setData(QByteArray(svg.replace("currentColor", color.name()).encode()))
        # For menus (16) and the toolbar (24), also on screens with a scale of 2 or 3.
        for size in (16, 24, 32, 48, 72):
            buffer.open(QBuffer.OpenModeFlag.ReadOnly)
            reader = QImageReader(buffer, b"svg")
            reader.setScaledSize(QSize(size, size))
            result.addPixmap(QPixmap.fromImage(reader.read()), mode)
            buffer.close()
    return result


def instrument_color(value: str) -> QColor:
    """The colour of an instrument; an unusable value becomes grey."""
    color = QColor.fromString(value)
    return color if color.isValid() else QColor("#DDDDDD")
