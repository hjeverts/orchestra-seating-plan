# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The windows for the size of the stage, and for the size and height of a riser."""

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
from ..core.stage import (
    MAX_RISER_HEIGHT,
    MAX_RISER_SIZE,
    MAX_STAGE_SIZE,
    MIN_RISER_HEIGHT,
    MIN_RISER_SIZE,
    MIN_STAGE_SIZE,
    Stage,
)
from ..i18n import Text, current_language, tr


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

    def _add(self, label: Text, box: QAbstractSpinBox) -> None:
        self.form.addRow(tr(label), box)


class StageSizeDialog(_SizeDialog):
    def __init__(self, parent: QWidget | None, stage: Stage) -> None:
        super().__init__(parent, texts.STAGE_SIZE_TITLE, texts.STAGE_SIZE_HELP, texts.COMMON_SAVE)
        self.stage_width = _MetresBox(stage.width, MIN_STAGE_SIZE, MAX_STAGE_SIZE)
        self.stage_depth = _MetresBox(stage.depth, MIN_STAGE_SIZE, MAX_STAGE_SIZE)
        self._add(texts.SIZE_WIDTH, self.stage_width)
        self._add(texts.SIZE_DEPTH, self.stage_depth)
        self.stage_width.selectAll()

    def size_in_cm(self) -> tuple[float, float]:
        return self.stage_width.centimetres(), self.stage_depth.centimetres()


class RiserDialog(_SizeDialog):
    def __init__(
        self, parent: QWidget | None, stage: Stage, width: float, depth: float, height: float, new: bool = False
    ) -> None:
        button = texts.COMMON_ADD if new else texts.COMMON_SAVE
        super().__init__(parent, texts.RISER_TITLE, texts.RISER_HELP, button)
        # Not larger than the stage.
        self.riser_width = _MetresBox(width, MIN_RISER_SIZE, min(MAX_RISER_SIZE, stage.width))
        self.riser_depth = _MetresBox(depth, MIN_RISER_SIZE, min(MAX_RISER_SIZE, stage.depth))
        self.riser_height = QSpinBox()
        self.riser_height.setLocale(QLocale(current_language()))
        self.riser_height.setRange(int(MIN_RISER_HEIGHT), int(MAX_RISER_HEIGHT))
        self.riser_height.setSingleStep(10)
        self.riser_height.setSuffix(" cm")
        self.riser_height.setValue(round(height))
        self._add(texts.SIZE_WIDTH, self.riser_width)
        self._add(texts.SIZE_DEPTH, self.riser_depth)
        self._add(texts.SIZE_HEIGHT, self.riser_height)
        self.riser_width.selectAll()

    def size_in_cm(self) -> tuple[float, float, float]:
        return self.riser_width.centimetres(), self.riser_depth.centimetres(), float(self.riser_height.value())
