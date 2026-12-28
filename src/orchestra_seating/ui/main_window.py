# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The main window: menus and toolbar, musicians and chairs on the left, the stage, and the status bar."""

from collections.abc import Callable
from functools import partial
from pathlib import Path
from uuid import UUID

from PyQt6.QtCore import QEvent, QSize, Qt
from PyQt6.QtGui import QAction, QActionGroup, QFont, QIcon, QKeySequence
from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMenuBar,
    QMessageBox,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import i18n, texts
from ..core.objects import OBSTACLES, ObjectKind
from ..core.standard_arrangements import OrchestraType
from ..i18n import Text, tr
from ..session import Session
from ..settings import Settings
from ..updates import Updates
from . import pdf, style
from .about import AboutDialog
from .edit_musician import EditMusicianDialog
from .manage_instruments import ManageInstrumentsDialog
from .manual import ManualWindow
from .musician_list import MusicianList
from .open_arrangement import OpenArrangementDialog
from .stage import StageView
from .stage_dialogs import ObjectDialog, RiserDialog, StageDialog
from .tour import Step, Tour, TourBar
from .updates import UpdateBar, UpdatesDialog
from .widgets import ElidedLabel, FlowLayout, LineEdit, ToolButton, line, plain_tooltip


class MainWindow(QWidget):
    def __init__(
        self,
        session: Session,
        choose_language: Callable[[str], None] = i18n.set_language,
        updates: Updates | None = None,
        settings: Settings | None = None,
        save_settings: Callable[[], None] = lambda: None,
    ) -> None:
        """``choose_language`` switches the language of the app when the user picks one."""
        super().__init__()
        self._session = session
        self._choose_language = choose_language
        self._settings = settings or Settings()
        self._save_settings = save_settings
        self._updates = updates or Updates(self._settings)
        #: What to do again after a language switch.
        self._texts: list[Callable[[], None]] = []
        #: What has an icon, to draw it again when the colours of the system change.
        self._icons: list[tuple[Callable[[QIcon], object], str]] = []
        self.tour: Tour | None = None
        self.manual: ManualWindow | None = None

        # The product name, the same in every language.
        self.setWindowTitle("Orchestra Seating Plan")
        self.setWindowIcon(style.icon())
        self.setMinimumSize(900, 600)
        self.resize(1400, 850)

        self.stage = StageView(session)
        self.stage.riser_edit_requested.connect(self._edit_riser)
        self.stage.object_edit_requested.connect(self._edit_object)
        #: The size of the last new riser: often the next one is the same.
        self._riser_size = (200.0, 100.0, 20.0)
        stage_area = QVBoxLayout()
        stage_area.setContentsMargins(12, 12, 12, 12)
        stage_area.addWidget(self.stage)

        middle = QHBoxLayout()
        middle.setSpacing(0)
        middle.addWidget(self._side_panel())
        middle.addWidget(line(QFrame.Shape.VLine))
        middle.addLayout(stage_area, 1)

        self._make_actions()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.setMenuBar(self._menu_bar())
        layout.addWidget(self._toolbar())
        layout.addWidget(line(QFrame.Shape.HLine))
        self.update_bar = UpdateBar(self._updates)
        self._texts.append(self.update_bar.refresh)
        self.tour_bar = TourBar(self._answer_tour_offer)
        self._texts.append(self.tour_bar.refresh)
        self.tour_bar.hide()
        layout.addWidget(self.tour_bar)
        # In a widget of its own, because the bar decides itself whether there is something to show.
        self._update_area = QWidget()
        update_layout = QVBoxLayout(self._update_area)
        update_layout.setContentsMargins(0, 0, 0, 0)
        update_layout.addWidget(self.update_bar)
        layout.addWidget(self._update_area)
        layout.addLayout(middle, 1)
        layout.addWidget(line(QFrame.Shape.HLine))
        layout.addWidget(self._status_bar())

        session.changed.connect(self._show_arrangement)
        session.saved_changed.connect(self._show_saved)
        session.instruments_changed.connect(self._show_instruments)
        session.message_changed.connect(self.message.setText)
        self._show_arrangement()
        self._show_saved()
        self._show_instruments()
        self.musician_name.setFocus()

    # --- Building the window -----------------------------------------------------------

    def _translate(self, setter: Callable[[str], object], text: Text) -> None:
        """Sets a text now, and again after a language switch."""

        def apply() -> None:
            setter(tr(text))

        apply()
        self._texts.append(apply)

    def _button(self, text: Text, action: Callable[[], object]) -> QPushButton:
        button = QPushButton()
        button.setAutoDefault(False)
        self._translate(button.setText, text)
        button.clicked.connect(lambda: action())
        return button

    def _add_icon(self, setter: Callable[[QIcon], object], name: str) -> None:
        setter(style.action_icon(name, self.palette()))
        self._icons.append((setter, name))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            for setter, name in self._icons:
                setter(style.action_icon(name, self.palette()))

    def _action(
        self,
        text: Text,
        do: Callable[[], object],
        icon: str | None = None,
        tooltip: Text | None = None,
        shortcut: QKeySequence.StandardKey | None = None,
    ) -> QAction:
        """Something the user can do, for the menus and the toolbar together."""
        action = QAction(self)
        self._translate(action.setText, text)
        if tooltip:
            self._translate(action.setToolTip, tooltip)
        if icon:
            self._add_icon(action.setIcon, icon)
        if shortcut is not None:
            action.setShortcuts(shortcut)
        action.triggered.connect(lambda: do())
        return action

    def _make_actions(self) -> None:
        session, keys = self._session, QKeySequence.StandardKey
        self.open_action = self._action(texts.MENU_OPEN, self._open, "open", shortcut=keys.Open)
        self.save_action = self._action(texts.MENU_SAVE, self._save, "save", shortcut=keys.Save)
        self.import_action = self._action(texts.MENU_IMPORT, self._import, "import", texts.MENU_IMPORT_TIP)
        self.export_action = self._action(texts.MENU_EXPORT, self._export, "export", texts.MENU_EXPORT_TIP)
        self.pdf_action = self._action(texts.MENU_PDF, self._save_seating_plan, "pdf", texts.MENU_PDF_TIP)
        self.member_list_action = self._action(
            texts.MENU_MEMBER_LIST, self._save_member_list, "members", texts.MENU_MEMBER_LIST_TIP
        )
        self.quit_action = self._action(texts.MENU_QUIT, self.close, shortcut=keys.Quit)
        self.quit_action.setMenuRole(QAction.MenuRole.QuitRole)

        self.undo_action = self._action(texts.MENU_UNDO, session.undo, "undo", shortcut=keys.Undo)
        self.add_musician_action = self._action(texts.MUSICIANS_ADD, self._add_musician, "add-musician")
        self.add_chair_action = self._action(texts.CHAIRS_ADD, self._add_chair, "add-chair")

        self.auto_seat_action = self._action(texts.MENU_AUTO_SEAT, session.seat_automatically, "seat")
        self.align_action = self._action(
            texts.MENU_ALIGN_CHAIRS, session.align_chairs, "align", texts.MENU_ALIGN_CHAIRS_TIP
        )
        self.instruments_action = self._action(
            texts.MENU_MANAGE_INSTRUMENTS, self._manage_instruments, "instruments"
        )

        self.stage_action = self._action(texts.MENU_STAGE, self._change_stage, "stage", texts.MENU_STAGE_TIP)
        self.add_riser_action = self._action(texts.MENU_ADD_RISER, self._add_riser, "riser", texts.MENU_ADD_RISER_TIP)

        self.grid_action = self._action(texts.MENU_GRID, self._switch_grid)
        self.grid_action.setCheckable(True)
        self.grid_action.setChecked(self._settings.grid is not False)
        self.stage.show_grid(self.grid_action.isChecked())
        self.toolbar_text_action = self._action(texts.MENU_TOOLBAR_TEXT, self._switch_toolbar_text)
        self.toolbar_text_action.setCheckable(True)
        self.toolbar_text_action.setChecked(self._settings.toolbar_text is not False)
        self.tour_action = self._action(texts.TOUR_BUTTON, self.start_tour)
        self.manual_action = self._action(texts.MANUAL_BUTTON, self._show_manual, shortcut=keys.HelpContents)
        self.updates_action = self._action(texts.UPDATES_BUTTON, self._show_updates)
        self.about_action = self._action(texts.ABOUT_BUTTON, self._show_about)
        # On macOS this one belongs in the menu with the name of the app.
        self.about_action.setMenuRole(QAction.MenuRole.AboutRole)

    def _menu(self, parent: QMenuBar | QMenu, title: Text, *items: QAction | QMenu | None) -> QMenu:
        """A menu with these items; None is a line between them."""
        menu = parent.addMenu("")
        self._translate(menu.setTitle, title)
        for item in items:
            if item is None:
                menu.addSeparator()
            else:
                menu.addAction(item)
        return menu

    def _menu_bar(self) -> QMenuBar:
        bar = QMenuBar(self)
        self._menu(
            bar,
            texts.MENU_FILE,
            *(self.open_action, self.save_action, None),
            *(self.import_action, self.export_action, None),
            *(self.pdf_action, self.member_list_action, None),
            self.quit_action,
        )
        self._menu(
            bar, texts.MENU_EDIT, self.undo_action, None, self.add_musician_action, self.add_chair_action
        )

        arrangement = self._menu(bar, texts.MENU_ARRANGEMENT)
        self.standard_menu = self._menu(arrangement, texts.MENU_STANDARD_ARRANGEMENT)
        self._add_icon(self.standard_menu.setIcon, "standard")
        for orchestra in OrchestraType:
            create = partial(self._session.standard_arrangement, orchestra)
            self.standard_menu.addAction(self._action(texts.ORCHESTRA_TYPES[orchestra], create))
        arrangement.addActions([self.auto_seat_action, self.align_action])
        arrangement.addSeparator()
        arrangement.addActions([self.stage_action, self.add_riser_action])
        self.object_menu = self._menu(arrangement, texts.MENU_ADD_OBJECT)
        self._add_icon(self.object_menu.setIcon, "object")
        for kind in ObjectKind:
            if kind is OBSTACLES[0]:
                self.object_menu.addSeparator()
            self.object_menu.addAction(self._action(texts.OBJECT_KINDS[kind], partial(self._session.add_object, kind)))
        arrangement.addSeparator()
        arrangement.addAction(self.instruments_action)

        view = self._menu(bar, texts.MENU_VIEW, self.grid_action, self.toolbar_text_action)
        languages = self._menu(view, texts.MENU_LANGUAGE)
        group = QActionGroup(self)
        self.language_actions: dict[str, QAction] = {}
        for language in i18n.languages():
            action = languages.addAction(language.name, partial(self.switch_language, language.code))
            action.setCheckable(True)
            group.addAction(action)
            self.language_actions[language.code] = action
        self.language_actions[i18n.current_language()].setChecked(True)

        self._menu(
            bar,
            texts.MENU_HELP,
            *(self.tour_action, self.manual_action, None),
            *(self.updates_action, None, self.about_action),
        )
        return bar

    def _toolbar(self) -> QWidget:
        bar = QWidget()
        flow = FlowLayout(bar)
        flow.setContentsMargins(12, 6, 12, 6)
        name_label = QLabel()
        self._translate(name_label.setText, texts.TOOLBAR_NAME)
        flow.add(name_label)
        self.arrangement_name = LineEdit()
        self.arrangement_name.setFixedWidth(220)
        self.arrangement_name.textEdited.connect(self._rename)
        flow.add(self.arrangement_name)

        self.tool_buttons: list[QToolButton] = []
        standard = self.standard_menu.menuAction()
        for group in (
            ((self.save_action, texts.TOOLBAR_SAVE), (self.open_action, texts.TOOLBAR_OPEN)),
            ((self.undo_action, texts.TOOLBAR_UNDO),),
            (
                (standard, texts.TOOLBAR_STANDARD_ARRANGEMENT),
                (self.auto_seat_action, texts.TOOLBAR_AUTO_SEAT),
                (self.align_action, texts.TOOLBAR_ALIGN_CHAIRS),
                (self.instruments_action, texts.TOOLBAR_MANAGE_INSTRUMENTS),
            ),
            (
                (self.stage_action, texts.TOOLBAR_STAGE),
                (self.add_riser_action, texts.TOOLBAR_ADD_RISER),
                (self.object_menu.menuAction(), texts.TOOLBAR_ADD_OBJECT),
            ),
            (
                (self.import_action, texts.TOOLBAR_IMPORT),
                (self.export_action, texts.TOOLBAR_EXPORT),
                (self.pdf_action, texts.TOOLBAR_PDF),
                (self.member_list_action, texts.TOOLBAR_MEMBER_LIST),
            ),
        ):
            for position, (action, short) in enumerate(group):
                flow.add(self._tool_button(action, short), gap=2 if position else 16)
        self._show_toolbar_text()
        return bar

    def _tool_button(self, action: QAction, short: Text) -> QToolButton:
        """A button with the icon of the action and a short word; the tooltip tells more."""
        self._translate(action.setIconText, short)
        button = ToolButton()
        button.setDefaultAction(action)
        button.setIconSize(QSize(24, 24))
        button.setFont(style.font(12))
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._texts.append(lambda: button.setAccessibleName(action.text()))
        button.setAccessibleName(action.text())
        self.tool_buttons.append(button)
        return button

    def _switch_toolbar_text(self) -> None:
        self._settings.toolbar_text = self.toolbar_text_action.isChecked()
        self._save_settings()
        self._show_toolbar_text()

    def _switch_grid(self) -> None:
        self._settings.grid = self.grid_action.isChecked()
        self._save_settings()
        self.stage.show_grid(self._settings.grid)

    def _show_toolbar_text(self) -> None:
        with_text = self.toolbar_text_action.isChecked()
        look = Qt.ToolButtonStyle.ToolButtonTextUnderIcon if with_text else Qt.ToolButtonStyle.ToolButtonIconOnly
        for button in self.tool_buttons:
            button.setToolButtonStyle(look)

    def _side_panel(self) -> QWidget:
        panel = QWidget()
        panel.setFixedWidth(280)
        parts = QVBoxLayout(panel)
        parts.setContentsMargins(12, 12, 12, 12)
        parts.setSpacing(12)

        self.musicians_panel, layout = self._panel_part()
        layout.addWidget(self._heading(texts.MUSICIANS_TITLE))
        self.musician_name = LineEdit()
        self._translate(self.musician_name.setPlaceholderText, texts.MUSICIANS_NAME_WATERMARK)
        self.musician_name.textChanged.connect(lambda name: self.add_musician_button.setEnabled(bool(name.strip())))
        self.musician_name.returnPressed.connect(self._add_musician)
        layout.addWidget(self.musician_name)
        self.musician_instrument = self._instrument_picker()
        layout.addWidget(self.musician_instrument)
        self.add_musician_button = self._button(texts.MUSICIANS_ADD, self._add_musician)
        self._add_icon(self.add_musician_button.setIcon, "add-musician")
        self.add_musician_button.setEnabled(False)
        layout.addWidget(self.add_musician_button)
        layout.addWidget(self._help(texts.MUSICIANS_HELP))

        self.musicians = MusicianList(self._session)
        self.musicians.edit_requested.connect(self._edit_musician)
        layout.addWidget(self.musicians, 1)
        parts.addWidget(self.musicians_panel, 1)

        self.chairs_panel, layout = self._panel_part()
        layout.addWidget(self._heading(texts.CHAIRS_TITLE))
        self.chair_instrument = self._instrument_picker()
        layout.addWidget(self.chair_instrument)
        self.chair_part = LineEdit()
        self._translate(self.chair_part.setPlaceholderText, texts.CHAIRS_PART_WATERMARK)
        self.chair_part.returnPressed.connect(self._add_chair)
        layout.addWidget(self.chair_part)
        self.add_chair_button = self._button(texts.CHAIRS_ADD, self._add_chair)
        self._add_icon(self.add_chair_button.setIcon, "add-chair")
        layout.addWidget(self.add_chair_button)
        layout.addWidget(self._help(texts.CHAIRS_HELP))
        parts.addWidget(self.chairs_panel)
        return panel

    @staticmethod
    def _panel_part() -> tuple[QWidget, QVBoxLayout]:
        part = QWidget()
        layout = QVBoxLayout(part)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        return part, layout

    def _heading(self, text: Text) -> QLabel:
        label = QLabel()
        label.setFont(style.font(16, QFont.Weight.DemiBold))
        self._translate(label.setText, text)
        return label

    def _help(self, text: Text) -> QLabel:
        label = QLabel()
        label.setFont(style.font(12))
        label.setWordWrap(True)
        self._translate(label.setText, text)
        return label

    def _instrument_picker(self) -> QComboBox:
        picker = QComboBox()
        picker.setMaxVisibleItems(15)
        # As wide as the panel, not as wide as the longest name.
        picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        picker.setMinimumContentsLength(10)
        return picker

    def _status_bar(self) -> QWidget:
        bar = QWidget()
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(20)
        self.message = ElidedLabel()
        self.message.setText(self._session.message)
        layout.addWidget(self.message, 1)
        self.summary = QLabel()
        layout.addWidget(self.summary)
        return bar

    # --- Showing the session -------------------------------------------------------------

    def _show_arrangement(self) -> None:
        if self.arrangement_name.text() != self._session.name:
            self.arrangement_name.setText(self._session.name)
        self.undo_action.setEnabled(self._session.can_undo)
        self.undo_action.setToolTip(plain_tooltip(self._session.undo_tooltip()))
        self.summary.setText(self._session.summary())

    def _show_saved(self) -> None:
        self.open_action.setEnabled(bool(self._session.saved))

    def _show_instruments(self) -> None:
        for picker in (self.musician_instrument, self.chair_instrument):
            chosen = picker.currentData()
            picker.clear()
            for instrument in self._session.catalog.all:
                picker.addItem(self._session.catalog.name(instrument.id), instrument.id)
            picker.setCurrentIndex(max(0, picker.findData(chosen)))

    def switch_language(self, code: str) -> None:
        if code == i18n.current_language():
            return
        self._choose_language(code)
        self.language_actions[i18n.current_language()].setChecked(True)
        for apply in self._texts:
            apply()
        self.stage.retranslate()
        self._show_instruments()
        self._session.language_changed()
        if self.tour:
            self.tour.refresh()
        if self.manual:
            self.manual.refresh()

    # --- What the user does -----------------------------------------------------------------

    def _rename(self, name: str) -> None:
        self._session.name = name

    def _add_musician(self) -> None:
        if self.musician_name.text().strip():
            self._session.add_musician(self.musician_name.text(), self.musician_instrument.currentData())
            # Not clear(): that can be undone, and then Ctrl+Z would bring back the name.
            self.musician_name.setText("")
        else:
            # Chosen in the menu: show where to type the name.
            self.musician_name.setFocus()

    def _add_chair(self) -> None:
        self._session.add_chair(self.chair_instrument.currentData(), self.chair_part.text())

    def _edit_musician(self, musician_id: UUID) -> None:
        musician = self._session.musician(musician_id)
        if not musician:
            return
        dialog = EditMusicianDialog(self, musician, self._session.catalog)
        if dialog.exec():
            self._session.edit_musician(musician_id, dialog.name.text(), dialog.instrument.currentData())
        dialog.deleteLater()

    def _change_stage(self) -> None:
        dialog = StageDialog(self, self._session.stage)
        if dialog.exec():
            self._session.set_stage(*dialog.values())
        dialog.deleteLater()

    def _add_riser(self) -> None:
        dialog = RiserDialog(self, self._session.stage, *self._riser_size, new=True)
        if dialog.exec():
            self._riser_size = dialog.size_in_cm()
            self._session.add_riser(*self._riser_size)
        dialog.deleteLater()

    def _edit_riser(self, index: int) -> None:
        riser = self._session.stage.risers[index]
        dialog = RiserDialog(self, self._session.stage, riser.width, riser.depth, riser.height)
        if dialog.exec():
            self._session.edit_riser(index, *dialog.size_in_cm())
        dialog.deleteLater()

    def _edit_object(self, index: int) -> None:
        dialog = ObjectDialog(self, self._session.stage.objects[index])
        if dialog.exec():
            self._session.edit_object(index, *dialog.values())
        dialog.deleteLater()

    def _manage_instruments(self) -> None:
        dialog = ManageInstrumentsDialog(self, self._session)
        dialog.exec()
        dialog.deleteLater()

    def offer_tour(self) -> None:
        """Asks whether the user wants the tour; a question about updates waits until after that."""
        self.tour_bar.show()
        self._update_area.hide()

    def _answer_tour_offer(self, start: bool) -> None:
        self.tour_bar.hide()
        self._settings.tour_offered = True
        self._save_settings()
        if start:
            self.start_tour()
        else:
            self._update_area.show()

    def start_tour(self) -> None:
        if self.tour:
            return
        button = {b.defaultAction(): b for b in self.tool_buttons}
        steps = (
            Step(
                texts.TOUR_START_TITLE,
                texts.TOUR_START,
                [button[self.standard_menu.menuAction()], button[self.open_action]],
                [texts.TOOLBAR_STANDARD_ARRANGEMENT, texts.TOOLBAR_OPEN],
            ),
            Step(
                texts.TOUR_MUSICIANS_TITLE,
                texts.TOUR_MUSICIANS,
                [self.musicians_panel],
            ),
            Step(
                texts.TOUR_SEAT_TITLE,
                texts.TOUR_SEAT,
                [button[self.auto_seat_action], self.stage],
                [texts.TOOLBAR_AUTO_SEAT],
            ),
            Step(
                texts.TOUR_CHAIRS_TITLE,
                texts.TOUR_CHAIRS,
                [self.chairs_panel, button[self.align_action], button[self.undo_action]],
                [texts.TOOLBAR_ALIGN_CHAIRS, texts.TOOLBAR_UNDO],
            ),
            Step(
                texts.TOUR_SAVE_TITLE,
                texts.TOUR_SAVE,
                [button[self.save_action], self.arrangement_name, button[self.pdf_action], button[self.export_action]],
                [texts.TOOLBAR_SAVE, texts.TOOLBAR_PDF, texts.TOOLBAR_EXPORT],
            ),
        )
        self.tour = Tour(self, steps)
        self.tour.finished.connect(self._tour_finished)

    def _tour_finished(self) -> None:
        self.tour = None
        # Not if the offer is still open.
        self._update_area.setVisible(self.tour_bar.isHidden())
        self.musician_name.setFocus()

    def _show_manual(self) -> None:
        if not self.manual:
            self.manual = ManualWindow(self)
        self.manual.show()
        self.manual.raise_()
        self.manual.activateWindow()

    def _show_about(self) -> None:
        dialog = AboutDialog(self, self._session.data_folder)
        dialog.exec()
        dialog.deleteLater()

    def _show_updates(self) -> None:
        dialog = UpdatesDialog(self, self._updates)
        dialog.exec()
        dialog.deleteLater()

    def _save(self) -> None:
        if self._session.overwrites_another():
            old = self._session.name.strip()
            name = self._ask_name(old, texts.NAME_EXISTS_SAVE_QUESTION)
            if name is None:
                return
            if name != old:
                self._session.rename(name)
        self._session.save()

    def _open(self) -> None:
        dialog = OpenArrangementDialog(self, self._session.saved, self._session.selected_saved)
        if dialog.exec() and dialog.name is not None:
            self._session.open(dialog.name)
        dialog.deleteLater()

    def _export(self) -> None:
        path = self._ask_path(texts.EXPORT_TITLE, texts.FILE_SEATING_PLAN_TYPE, self._session.name, "json")
        if path:
            self._session.export(path)

    def _save_seating_plan(self) -> None:
        name = self._session.name.strip()
        path = self._ask_path(texts.EXPORT_PDF_TITLE, texts.FILE_PDF_TYPE, name, "pdf")
        if path:
            with self.stage.on_paper() as scene:
                content = pdf.seating_plan(scene, name, self._session.summary())
            self._session.save_pdf(path, content, texts.EXPORT_PDF_DONE)

    def _save_member_list(self) -> None:
        name = self._session.name.strip()
        file_name = tr(texts.MEMBER_LIST_TITLE, name)
        path = self._ask_path(texts.MEMBER_LIST_DIALOG_TITLE, texts.FILE_PDF_TYPE, file_name, "pdf")
        if path:
            content = pdf.member_list(self._session.member_list(), name)
            self._session.save_pdf(path, content, texts.MEMBER_LIST_DONE)

    def _ask_path(self, title: Text, file_type: Text, name: str, extension: str) -> Path | None:
        """Where to save a file; None if the user cancels."""
        dialog = QFileDialog(self, tr(title))
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setNameFilter(f"{tr(file_type)} (*.{extension})")
        dialog.setDefaultSuffix(extension)
        dialog.selectFile(suggested_file_name(name, f".{extension}"))
        return Path(dialog.selectedFiles()[0]) if dialog.exec() else None

    def _import(self) -> None:
        filters = f"{tr(texts.FILE_SEATING_PLAN_TYPE)} (*.json);;(*)"
        file, _ = QFileDialog.getOpenFileName(self, tr(texts.IMPORT_TITLE), "", filters)
        if file:
            self.import_file(Path(file))

    def import_file(self, path: Path) -> None:
        arrangement = self._session.read_import(path)
        if arrangement is None:
            return
        if self._session.name_exists(arrangement.name):
            name = self._ask_name(arrangement.name, texts.NAME_EXISTS_QUESTION)
            if name is None:
                return
            arrangement.name = name
        self._session.import_arrangement(arrangement)

    def _ask_name(self, name: str, question: Text) -> str | None:
        """Overwrite the arrangement with this name, or use another name? None to cancel."""
        free_name = self._session.free_name(name)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr(texts.NAME_EXISTS_TITLE))
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(tr(question, name, free_name))
        # In a button "&" marks a shortcut key; "&&" is a real "&".
        label = tr(texts.NAME_EXISTS_SAVE_AS, free_name).replace("&", "&&")
        save_as = box.addButton(label, QMessageBox.ButtonRole.AcceptRole)
        overwrite = box.addButton(tr(texts.NAME_EXISTS_OVERWRITE), QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton(tr(texts.COMMON_CANCEL), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save_as)
        box.setEscapeButton(cancel)
        box.exec()
        return {save_as: free_name, overwrite: name}.get(box.clickedButton())


def suggested_file_name(name: str, extension: str) -> str:
    """A file name for an arrangement, without characters that Windows does not allow."""
    return "".join("-" if c in '<>:"/\\|?*' else c for c in name.strip()) + extension
