# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""Personal settings of this computer, in ``settings.json`` in the data folder."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FILE_NAME = "settings.json"


@dataclass
class Settings:
    #: The chosen language ("en", "nl", …); None until the user picks one, so the system language is used.
    language: str | None = None
    #: Whether to look for a new version by itself; None until the user has answered that question.
    check_updates: bool | None = None
    #: The day of the last check, e.g. "2026-12-31".
    last_update_check: str | None = None
    #: The new version the user does not want to hear about.
    skipped_version: str | None = None
    #: Whether the buttons in the toolbar have a word below the icon; None (never changed) means yes.
    toolbar_text: bool | None = None
    #: Whether the stage shows a grid of 1 metre; None (never changed) means yes.
    grid: bool | None = None
    #: Whether the user has answered the offer of the tour; None means not yet.
    tour_offered: bool | None = None

    @classmethod
    def load(cls, path: Path) -> "Settings":
        """Reads the settings; missing or unreadable settings give the defaults."""
        try:
            content = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(content, dict):
            return cls()

        def value(name: str, kind: type) -> Any:
            return content[name] if isinstance(content.get(name), kind) else None

        return cls(
            language=value("language", str),
            check_updates=value("checkUpdates", bool),
            last_update_check=value("lastUpdateCheck", str),
            skipped_version=value("skippedVersion", str),
            toolbar_text=value("toolbarText", bool),
            grid=value("grid", bool),
            tour_offered=value("tourOffered", bool),
        )

    def save(self, path: Path) -> None:
        """Saves the settings; a failure is not worth bothering the user about, so it is ignored."""
        content = {
            "language": self.language,
            "checkUpdates": self.check_updates,
            "lastUpdateCheck": self.last_update_check,
            "skippedVersion": self.skipped_version,
            "toolbarText": self.toolbar_text,
            "grid": self.grid,
            "tourOffered": self.tour_offered,
        }
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(content, indent=2), encoding="utf-8")
        except OSError:
            pass
