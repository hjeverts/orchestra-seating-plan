# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The windows for the stage with the distances between chairs, a riser, and an object."""

from PyQt6.QtCore import QLocale
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import texts
from ..core.objects import MAX_OBJECT_SIZE, MIN_OBJECT_SIZE, ObjectKind, StageObject
from ..core.stage import (
    MAX_RISER_HEIGHT,
    MAX_RISER_SIZE,
    MAX_SPACING,
    MAX_STAGE_SIZE,
    MIN_RISER_HEIGHT,
    MIN_RISER_SIZE,
    MIN_SPACING,
    MIN_STAGE_SIZE,
    Stage,
)
from ..i18n import Text, current_language, tr
from .widgets import LineEdit


class _MetresBox(QDoubleSpinBox):
    """A size in metres, in steps of 10 cm."""

    def __init__(self, size: float, low: float, high: float) -> None:
        super().__init__()
        self.setLocale(QLocale(current_language()))
        self.setDecimals(1)
        self.setRange(low / 100, high / 100)
        self.setSingleStep(0.5)
        self.setSuffix(" m")
        self.setValue(size / 100)

    def centimetres(self) -> float:
        return float(round(self.value() * 10) * 10)


class _CentimetresBox(QSpinBox):
    def __init__(self, size: float, low: float, high: float, step: int) -> None:
        super().__init__()
        self.setLocale(QLocale(current_language()))
        self.setRange(int(low), int(high))
        self.setSingleStep(step)
        self.setSuffix(" cm")
        self.setValue(round(size))


class _SizeDialog(QDialog):
    def __init__(self, parent: QWidget | None, title: Text, help_text: Text, button: Text) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr(title))
        self.form = QFormLayout()
        explanation = QLabel(tr(help_text))
        explanation.setWordWrap(True)
        buttons = QDialogButtonBox()
        self.save_button = buttons.addButton(tr(button), QDialogButtonBox.ButtonRole.AcceptRole)
        self.save_button.setDefault(True)
        buttons.addButton(tr(texts.COMMON_CANCEL), QDialogButtonBox.ButtonRole.RejectRole).setAutoDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        layout.addLayout(self.form)
        layout.addWidget(explanation)
        layout.addWidget(buttons)
        self.setFixedWidth(380)

    def _add(self, label: Text, box: QAbstractSpinBox | LineEdit) -> None:
        self.form.addRow(tr(label), box)


class StageDialog(_SizeDialog):
    def __init__(self, parent: QWidget | None, stage: Stage) -> None:
        super().__init__(parent, texts.STAGE_TITLE, texts.STAGE_HELP, texts.COMMON_SAVE)
        self.stage_width = _MetresBox(stage.width, MIN_STAGE_SIZE, MAX_STAGE_SIZE)
        self.stage_depth = _MetresBox(stage.depth, MIN_STAGE_SIZE, MAX_STAGE_SIZE)
        self._add(texts.SIZE_WIDTH, self.stage_width)
        self._add(texts.SIZE_DEPTH, self.stage_depth)
        self.chair_spacing = _CentimetresBox(stage.chair_spacing, MIN_SPACING, MAX_SPACING, 5)
        self.row_spacing = _CentimetresBox(stage.row_spacing, MIN_SPACING, MAX_SPACING, 5)
        self._add(texts.CHAIR_SPACING, self.chair_spacing)
        self._add(texts.ROW_SPACING, self.row_spacing)
        self.stage_width.selectAll()

    def values(self) -> tuple[float, float, float, float]:
        """Width, depth, and the distances between chairs and between rows, in centimetres."""
        return (
            self.stage_width.centimetres(),
            self.stage_depth.centimetres(),
            float(self.chair_spacing.value()),
            float(self.row_spacing.value()),
        )


class RiserDialog(_SizeDialog):
    def __init__(
        self, parent: QWidget | None, stage: Stage, width: float, depth: float, height: float, new: bool = False
    ) -> None:
        button = texts.COMMON_ADD if new else texts.COMMON_SAVE
        super().__init__(parent, texts.RISER_TITLE, texts.RISER_HELP, button)
        # Not larger than the stage.
        self.riser_width = _MetresBox(width, MIN_RISER_SIZE, min(MAX_RISER_SIZE, stage.width))
        self.riser_depth = _MetresBox(depth, MIN_RISER_SIZE, min(MAX_RISER_SIZE, stage.depth))
        self.riser_height = _CentimetresBox(height, MIN_RISER_HEIGHT, MAX_RISER_HEIGHT, 10)
        self._add(texts.SIZE_WIDTH, self.riser_width)
        self._add(texts.SIZE_DEPTH, self.riser_depth)
        self._add(texts.SIZE_HEIGHT, self.riser_height)
        self.riser_width.selectAll()

    def size_in_cm(self) -> tuple[float, float, float]:
        return self.riser_width.centimetres(), self.riser_depth.centimetres(), float(self.riser_height.value())


class ObjectDialog(_SizeDialog):
    def __init__(self, parent: QWidget | None, item: StageObject) -> None:
        super().__init__(parent, texts.OBJECT_KINDS[item.kind], texts.OBJECT_HELP, texts.COMMON_SAVE)
        self.object_width = _CentimetresBox(item.width, MIN_OBJECT_SIZE, MAX_OBJECT_SIZE, 5)
        self.object_depth = _CentimetresBox(item.depth, MIN_OBJECT_SIZE, MAX_OBJECT_SIZE, 5)
        self.rotation = QSpinBox()
        self.rotation.setRange(0, 359)
        self.rotation.setWrapping(True)
        self.rotation.setSingleStep(15)
        self.rotation.setSuffix("°")
        self.rotation.setValue(round(item.rotation) % 360)
        self.label = LineEdit(item.label)
        self._add(texts.SIZE_WIDTH, self.object_width)
        self._add(texts.SIZE_DEPTH, self.object_depth)
        self._add(texts.OBJECT_ROTATION, self.rotation)
        if item.kind is ObjectKind.OTHER:
            self._add(texts.OBJECT_LABEL, self.label)
        self.object_width.selectAll()

    def values(self) -> tuple[float, float, float, str]:
        """Width and depth in centimetres, the rotation in degrees, and the text."""
        return (
            float(self.object_width.value()),
            float(self.object_depth.value()),
            float(self.rotation.value()),
            self.label.text(),
        )
