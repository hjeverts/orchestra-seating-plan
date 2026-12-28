# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The window to choose a saved arrangement."""

from collections.abc import Sequence

from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QListWidget, QVBoxLayout, QWidget

from .. import texts
from ..i18n import tr


class OpenArrangementDialog(QDialog):
    def __init__(self, parent: QWidget | None, names: Sequence[str], selected: str | None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr(texts.OPEN_TITLE))
        self.resize(420, 460)
        self.list = QListWidget()
        self.list.addItems(names)
        self.list.setCurrentRow(names.index(selected) if selected in names else 0)
        self.list.itemDoubleClicked.connect(self.accept)

        buttons = QDialogButtonBox()
        self.open_button = buttons.addButton(tr(texts.OPEN_BUTTON), QDialogButtonBox.ButtonRole.AcceptRole)
        self.open_button.setDefault(True)
        buttons.addButton(tr(texts.COMMON_CANCEL), QDialogButtonBox.ButtonRole.RejectRole).setAutoDefault(False)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        layout.addWidget(self.list)
        layout.addWidget(buttons)
        self.list.setFocus()

    @property
    def name(self) -> str | None:
        """The chosen arrangement."""
        item = self.list.currentItem()
        return item.text() if item else None
