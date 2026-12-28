# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
"""The arrangement being worked on, and everything the user can do with it, without any window.

The windows show what is in here and call its methods. Every action that changes the arrangement
can be undone.
"""

import re
from collections import deque
from collections.abc import Callable, Collection, Sequence
from copy import deepcopy
from dataclasses import replace
from functools import cmp_to_key
from pathlib import Path
from typing import NamedTuple
from uuid import UUID, uuid4

from PyQt6.QtCore import QCollator, QLocale, QObject, Qt, pyqtSignal

from . import texts
from .catalog import InstrumentCatalog
from .core import standard_arrangements
from .core.alignment import align, chairs_without_room, cramped_chairs
from .core.arrangement import Arrangement, Chair, Musician
from .core.geometry import CHAIR_DIAMETER, CONDUCTOR, Point, distance, rounded
from .core.instruments import CUSTOM_ID_PREFIX, Instrument, InstrumentGroup
from .core.objects import OBSTACLES, STANDARD_SIZES, ObjectKind, StageObject, player_place
from .core.percussion import PLAYERS, add_percussion, without_instruments
from .core.placement import find_place
from .core.stage import NEW_STAGE, Riser, Stage
from .core.standard_arrangements import OrchestraType
from .i18n import Text, current_language, tr
from .storage import seating_file
from .storage.migration import MigrationReport
from .storage.seating_file import NewerFormatError, SeatingFileError
from .storage.store import ArrangementStore, InvalidArrangementNameError

#: How many actions "Undo" can take back.
MAX_UNDO = 10

#: A chair this close to where the player of an instrument belongs (in cm) is that of its player.
PLAYER_REACH = 25.0


class MemberListEntry(NamedTuple):
    """One line in the member list: a musician with their instrument and part."""

    name: str
    instrument: str
    part: str


class _Remembered(NamedTuple):
    #: Gives the name of the action, so it follows a language switch.
    action: Callable[[], str]
    #: The arrangement as it was before the action.
    state: Arrangement
    #: For an action that shows another arrangement: under which name the one before it was saved.
    saved_as: str | None = None
    replaces: bool = False


class Session(QObject):
    #: The name, musicians, chairs, stage or undo history changed.
    changed = pyqtSignal()
    #: The list of saved arrangements, or the chosen one in it, changed.
    saved_changed = pyqtSignal()
    #: Instruments were added or removed.
    instruments_changed = pyqtSignal()
    #: There is a new message for the status bar.
    message_changed = pyqtSignal(str)

    def __init__(self, store: ArrangementStore) -> None:
        super().__init__()
        self._store = store
        self._history: deque[_Remembered] = deque(maxlen=MAX_UNDO)
        #: The last message about what is selected.
        self._selected_message = ""
        #: The action in the history that later steps with the keyboard belong to, and what they move.
        self._last_steps: tuple[_Remembered, tuple[frozenset[UUID], frozenset[int]]] | None = None
        self._default_name = tr(texts.MAIN_DEFAULT_NAME)
        self.catalog = InstrumentCatalog()
        self.name = self._default_name
        self.musicians: list[Musician] = []
        self.stage = NEW_STAGE
        self.chairs: list[Chair] = []
        self._set_out(OrchestraType.SYMPHONY_ORCHESTRA)
        self.saved: list[str] = []
        self.selected_saved: str | None = None
        #: The name under which this arrangement was opened or saved last.
        self._saved_as: str | None = None
        self.message = tr(texts.MAIN_WELCOME)

    def load(self, migrate: Callable[[], MigrationReport] | None = None) -> None:
        """Loads the saved data; ``migrate`` first converts data of an older version."""
        # One by one: a damaged list of instruments must not hide the saved arrangements.
        report = (self._try_to_load(migrate) if migrate else None) or MigrationReport()
        for instrument in self._try_to_load(self._store.custom_instruments) or []:
            self.catalog.add(instrument)
        self._try_to_load(self._refresh_saved)
        self.instruments_changed.emit()
        self.changed.emit()

        if report.failed:
            self._say(texts.MIGRATION_PARTLY, ", ".join(report.failed), report.backup_folder)
        elif report.migrated:
            self._say(texts.MIGRATION_DONE, report.backup_folder)

    def _try_to_load[T](self, load: Callable[[], T]) -> T | None:
        """The result of ``load``; None if that fails, with a message in the status bar."""
        try:
            return load()
        except (OSError, SeatingFileError) as ex:
            self._say(texts.MAIN_LOAD_FAILED, _describe(ex))
            return None

    def language_changed(self) -> None:
        """After a language switch: texts that were put together before get the new language."""
        # An arrangement that still has the default name gets the one of the new language.
        default = tr(texts.MAIN_DEFAULT_NAME)
        if self.name == self._default_name:
            self.name = default
        self._default_name = default
        self.changed.emit()
        self._say(texts.LANGUAGE_CHANGED)

    # --- What is there -------------------------------------------------------------

    def musician(self, musician_id: UUID | None) -> Musician | None:
        return next((m for m in self.musicians if m.id == musician_id), None)

    def chair(self, chair_id: UUID) -> Chair:
        return next(c for c in self.chairs if c.id == chair_id)

    def seated_ids(self) -> set[UUID]:
        return {c.musician_id for c in self.chairs if c.musician_id}

    def is_in_use(self, instrument_id: str) -> bool:
        return any(item.instrument_id == instrument_id for item in (*self.chairs, *self.musicians))

    def chair_label(self, chair: Chair) -> str:
        """The small text at the top of the chair, e.g. "Kl 2" or "Cor Solo"."""
        return f"{self.catalog.abbreviation(chair.instrument_id)} {chair.part}".strip()

    def chair_tooltip(self, chair: Chair) -> str:
        description = self._describe_chair(chair.instrument_id, chair.part)
        musician = self.musician(chair.musician_id)
        text = f"{musician.name} – {description}" if musician else tr(texts.CHAIR_TOOL_TIP_EMPTY, description)
        return text if self.is_safe(chair) else tr(texts.CHAIR_TOOL_TIP_UNSAFE, text)

    def is_safe(self, chair: Chair) -> bool:
        """Whether the chair is fully on the stage, not over the edge of a riser, and not on an object."""
        return self.stage.fits((chair.x, chair.y))

    def summary(self) -> str:
        occupied = sum(c.musician_id is not None for c in self.chairs)
        return tr(texts.MAIN_SUMMARY, len(self.seated_ids()), len(self.musicians), occupied, len(self.chairs))

    def member_list(self) -> list[MemberListEntry]:
        """All musicians, sorted by instrument, part and name.

        The part is the part of the chair the musician sits on (empty if they are not seated).
        """
        parts = {c.musician_id: c.part for c in self.chairs if c.musician_id}
        name_key, part_key = _collation(), _collation(numeric=True)
        ordered = sorted(
            self.musicians,
            key=lambda m: (
                self.catalog.sort_order(m.instrument_id),
                part_key(parts.get(m.id, "")),
                name_key(m.name),
            ),
        )
        return [MemberListEntry(m.name, self.catalog.name(m.instrument_id), parts.get(m.id, "")) for m in ordered]

    def _describe_chair(self, instrument_id: str, part: str) -> str:
        name = self.catalog.name(instrument_id)
        return f"{name} ({part})" if part else name

    # --- Musicians -----------------------------------------------------------------

    def add_musician(self, name: str, instrument_id: str) -> None:
        name = name.strip()
        if not name:
            return
        self._remember(texts.ACTION_ADD_MUSICIAN, name)
        self.musicians.append(Musician(name=name, instrument_id=instrument_id))
        self._sort_musicians()
        self.changed.emit()

    def edit_musician(self, musician_id: UUID, name: str, instrument_id: str) -> None:
        """Changes the name and/or instrument; a musician who has a chair stays there."""
        name = name.strip()
        musician = self.musician(musician_id)
        if not musician or not name or (name, instrument_id) == (musician.name, musician.instrument_id):
            return

        old_name = musician.name
        self._remember(texts.ACTION_EDIT_MUSICIAN, old_name)
        musician.name, musician.instrument_id = name, instrument_id
        self._sort_musicians()
        self.changed.emit()

        chair = next((c for c in self.chairs if c.musician_id == musician_id), None)
        instrument = self.catalog.name(instrument_id)
        if chair and chair.instrument_id != instrument_id:
            self._say(texts.EDIT_MUSICIAN_WRONG_INSTRUMENT, name, instrument, self.catalog.name(chair.instrument_id))
        elif name != old_name:
            self._say(texts.EDIT_MUSICIAN_RENAMED, old_name, name)
        else:
            self._say(texts.EDIT_MUSICIAN_NEW_INSTRUMENT, name, instrument)

    def remove_musician(self, musician_id: UUID) -> None:
        musician = self.musician(musician_id)
        if not musician:
            return
        self._remember(texts.ACTION_REMOVE_MUSICIAN, musician.name)
        self._empty_chairs_of(musician_id)
        self.musicians.remove(musician)
        self.changed.emit()

    def seat(self, musician_id: UUID, chair_id: UUID) -> None:
        """Puts a musician on a chair.

        If the musician already had a chair, that one becomes free; someone who was on the new
        chair is "not seated" again.
        """
        musician, chair = self.musician(musician_id), self.chair(chair_id)
        if not musician or chair.musician_id == musician_id:
            return
        self._remember(texts.ACTION_SEAT, musician.name)
        self._empty_chairs_of(musician_id)
        chair.musician_id = musician_id
        self.changed.emit()
        if musician.instrument_id != chair.instrument_id:
            own, other = self.catalog.name(musician.instrument_id), self.catalog.name(chair.instrument_id)
            self._say(texts.SEAT_WRONG_INSTRUMENT, musician.name, own, other)

    def seat_automatically(self) -> None:
        """Seats everyone without a chair on an empty chair for their own instrument.

        In the order of the musician list: highest part first (Solo, 1, Rep, 2, …) and within a
        part from the front (near the conductor) to the back.
        """
        before = self._snapshot()
        free = sorted(
            (c for c in self.chairs if c.musician_id is None),
            key=lambda c: (_part_rank(c.part), distance((c.x, c.y), CONDUCTOR)),
        )
        seated = self.seated_ids()
        no_chair = []
        for musician in self.musicians:
            if musician.id in seated:
                continue
            chair = next((c for c in free if c.instrument_id == musician.instrument_id), None)
            if chair is None:
                no_chair.append(musician.name)
                continue
            chair.musician_id = musician.id
            free.remove(chair)

        if self.seated_ids() != seated:
            self._remember(texts.ACTION_AUTO_SEAT, state=before)
        self.changed.emit()
        if no_chair:
            self._say(texts.AUTO_SEAT_NO_CHAIR, ", ".join(no_chair))
        else:
            self._say(texts.AUTO_SEAT_DONE)

    def _empty_chairs_of(self, musician_id: UUID) -> None:
        for chair in self.chairs:
            if chair.musician_id == musician_id:
                chair.musician_id = None

    def _sort_musicians(self) -> None:
        """By instrument and then name."""
        name_key = _collation()
        self.musicians.sort(key=lambda m: (self.catalog.sort_order(m.instrument_id), name_key(m.name)))

    # --- Chairs ----------------------------------------------------------------------

    def add_chair(self, instrument_id: str, part: str) -> None:
        """Puts a new chair next to the chairs it belongs with, in the same row if possible.

        The chairs in that row shift a little to make room when needed.
        """
        part = part.strip()
        neighbours, next_to = self._choose_neighbours(instrument_id, part)
        place = find_place(self._positions(), neighbours, self.stage)

        self._remember(texts.ACTION_ADD_CHAIR)
        self._place_chairs(place.chairs)
        x, y = place.new_chair
        self.chairs.append(Chair(instrument_id=instrument_id, part=part, x=x, y=y))
        self.changed.emit()

        description, shifted = self._describe_chair(instrument_id, part), place.shifted_count
        if not neighbours:
            self._say(texts.ADD_CHAIR_DONE, description)
        elif not shifted:
            self._say(texts.ADD_CHAIR_DONE_NEXT_TO, description, next_to)
        else:
            self._say(texts.ADD_CHAIR_DONE_NEXT_TO_SHIFTED, description, next_to, shifted, count=shifted)

    def _choose_neighbours(self, instrument_id: str, part: str) -> tuple[list[int], str]:
        """The chairs a new chair belongs with, and a description of them for the status bar.

        That is the same part of the same instrument, otherwise the same instrument, otherwise
        the same instrument group.
        """
        name = self.catalog.name(instrument_id)
        same_instrument = [i for i, c in enumerate(self.chairs) if c.instrument_id == instrument_id]
        same_part = [i for i in same_instrument if self.chairs[i].part.casefold() == part.casefold()]
        if part and same_part:
            return same_part, tr(texts.NEXT_TO_SAME_PART, name, part)
        if same_instrument:
            return same_instrument, tr(texts.NEXT_TO_SAME_INSTRUMENT, name)

        # "Other" is a collection of unrelated instruments, not a section to sit next to.
        group = self.catalog.find(instrument_id).group
        if group is not InstrumentGroup.OTHER:
            same_group = [i for i, c in enumerate(self.chairs) if self.catalog.find(c.instrument_id).group is group]
            if same_group:
                return same_group, tr(texts.NEXT_TO_GROUP[group])
        return [], ""

    def move_chair(self, chair_id: UUID, x: float, y: float) -> None:
        chair = self.chair(chair_id)
        # Only an actual move counts as an action for "Undo", not a click.
        if (chair.x, chair.y) != (x, y):
            self._remember(texts.ACTION_MOVE_CHAIR)
            chair.x, chair.y = x, y
            self.changed.emit()
            if not self.is_safe(chair):
                self._say_unsafe_chairs()

    def clear_chair(self, chair_id: UUID) -> None:
        chair = self.chair(chair_id)
        musician = self.musician(chair.musician_id)
        if musician:
            self._remember(texts.ACTION_CLEAR_CHAIR, musician.name)
            chair.musician_id = None
            self.changed.emit()

    def remove_chair(self, chair_id: UUID) -> None:
        self._remember(texts.ACTION_REMOVE_CHAIR)
        self.chairs.remove(self.chair(chair_id))
        self.changed.emit()

    # --- Several chairs and objects at once ----------------------------------------------

    def limit_move(self, chair_ids: Collection[UUID], objects: Collection[int], dx: float, dy: float) -> Point:
        """The part of a move, in whole centimetres, with which all of them stay on the stage."""
        chairs = [(c.x, c.y) for c in self.chairs if c.id in chair_ids]
        dx, dy = self.stage.limit_move(chairs, [self.stage.objects[i] for i in objects], round(dx), round(dy))
        # Towards zero, so a chair does not end up over the edge.
        return float(int(dx)), float(int(dy))

    def move_together(
        self, chair_ids: Collection[UUID], objects: Collection[int], dx: float, dy: float, in_steps: bool = False
    ) -> None:
        """Moves chairs and objects by the same distance.

        ``in_steps``: with the keyboard; the steps that follow each other are one action for "Undo".
        """
        dx, dy = self.limit_move(chair_ids, objects, dx, dy)
        if not (dx or dy):
            return
        selection = frozenset(chair_ids), frozenset(objects)
        if not (in_steps and self._is_next_step(selection)):
            self._remember(texts.ACTION_MOVE_SELECTION)
        self._last_steps = (self._history[-1], selection) if in_steps else None

        for chair in self.chairs:
            if chair.id in chair_ids:
                chair.x, chair.y = chair.x + dx, chair.y + dy
        self.stage = replace(
            self.stage,
            objects=tuple(
                replace(o, x=o.x + dx, y=o.y + dy) if i in objects else o for i, o in enumerate(self.stage.objects)
            ),
        )
        self.changed.emit()
        if not self._say_unsafe_chairs():
            count = len(chair_ids) + len(objects)
            self._say(texts.SELECTION_MOVED, count, count=count)

    def _is_next_step(self, selection: tuple[frozenset[UUID], frozenset[int]]) -> bool:
        if not self._history or self._last_steps is None:
            return False
        action, moved = self._last_steps
        return action is self._history[-1] and moved == selection

    def remove_together(self, chair_ids: Collection[UUID], objects: Collection[int]) -> None:
        count = len(chair_ids) + len(objects)
        if not count:
            return
        self._remember(texts.ACTION_REMOVE_SELECTION)
        self.chairs = [c for c in self.chairs if c.id not in chair_ids]
        self.stage = replace(
            self.stage, objects=tuple(o for i, o in enumerate(self.stage.objects) if i not in objects)
        )
        self.changed.emit()
        self._say(texts.SELECTION_REMOVED, count, count=count)

    def say_selected(self, count: int) -> None:
        if count:
            self._say(texts.SELECTION_MADE, count, count=count)
            self._selected_message = self.message
        elif self.message == self._selected_message:
            # It is no longer true.
            self.message = self._selected_message = ""
            self.message_changed.emit("")

    def standard_arrangement(self, orchestra: OrchestraType) -> None:
        self._remember(texts.ACTION_STANDARD_ARRANGEMENT)
        left_out = self._set_out(orchestra)
        self.changed.emit()
        no_room = self._say_no_room()
        if left_out:
            chairs_message = self.message if no_room else ""
            self._say(texts.PERCUSSION_NO_ROOM, ", ".join(tr(texts.OBJECT_KINDS[kind]) for kind in left_out))
            if chairs_message:
                self.message += " " + chairs_message
                self.message_changed.emit(self.message)
        elif not no_room:
            self._say(texts.STANDARD_ARRANGEMENT_DONE, tr(texts.ORCHESTRA_TYPES_IN_SENTENCE[orchestra]))

    def _set_out(self, orchestra: OrchestraType) -> list[ObjectKind]:
        """Replaces the chairs and the percussion instruments; returns the instruments that do not fit.

        The size of the stage, the distances, the risers and the obstacles stay as they are; the
        arrangement adapts to them. An instrument that was on the stage keeps its size.
        """
        sizes = {o.kind: (o.width, o.depth) for o in reversed(self.stage.objects)}
        self.stage = without_instruments(self.stage)
        self.chairs = standard_arrangements.create(orchestra, self.stage)
        # The players of the percussion get another place anyway.
        if not all(self.is_safe(c) for c in self.chairs if c.instrument_id not in PLAYERS):
            self._place_chairs(align(self._positions(), self.stage))
        percussion = add_percussion(
            orchestra, self.stage, self._positions(), [c.instrument_id for c in self.chairs], sizes
        )
        self.stage = percussion.stage
        self._place_chairs(percussion.chairs)
        return percussion.left_out

    def align_chairs(self) -> None:
        """Puts rows on one arc (or straight line) with equal spacing, in the same order, and moves
        chairs away from the edges of the stage and the risers."""
        self._remember(texts.ACTION_ALIGN_CHAIRS)
        self._place_chairs(align(self._positions(), self.stage))
        self.changed.emit()
        if not self._say_no_room():
            self._say(texts.ALIGN_CHAIRS_DONE)

    def _positions(self) -> list[tuple[float, float]]:
        return [(c.x, c.y) for c in self.chairs]

    def _place_chairs(self, positions: Sequence[tuple[float, float]]) -> None:
        for chair, (x, y) in zip(self.chairs, positions, strict=True):
            chair.x, chair.y = x, y

    # --- The stage ---------------------------------------------------------------------

    def set_stage(self, width: float, depth: float, chair_spacing: float, row_spacing: float) -> None:
        """Changes the size and the distances (in cm); the chairs stay where they are."""
        stage = replace(self.stage.resized(width, depth), chair_spacing=chair_spacing, row_spacing=row_spacing)
        self._change_stage(stage, texts.ACTION_STAGE, texts.STAGE_DONE)

    def add_riser(self, width: float, depth: float, height: float) -> None:
        """Adds a riser at the back of the stage, next to the ones that are there."""
        x, y = self.stage.place_for_riser(width, depth)
        stage = self.stage.with_riser(Riser(x, y, width, depth, height))
        self._change_stage(stage, texts.ACTION_ADD_RISER, texts.RISER_ADDED)

    def edit_riser(self, index: int, width: float, depth: float, height: float) -> None:
        """Changes the size of a riser; its left back corner stays in place if possible."""
        riser = replace(self.stage.risers[index], width=width, depth=depth, height=height)
        self._change_stage(self.stage.with_riser(riser, index), texts.ACTION_EDIT_RISER, texts.RISER_EDITED)

    def move_riser(self, index: int, x: float, y: float) -> None:
        """Moves a riser; the chairs stay where they are."""
        riser = replace(self.stage.risers[index], x=x, y=y)
        self._change_stage(self.stage.with_riser(riser, index), texts.ACTION_MOVE_RISER, texts.RISER_MOVED)

    def remove_riser(self, index: int) -> None:
        self._change_stage(self.stage.without_riser(index), texts.ACTION_REMOVE_RISER, texts.RISER_REMOVED)

    def add_object(self, kind: ObjectKind) -> None:
        """Adds a large instrument or an obstacle, in front of the chairs of its players if possible."""
        standard = STANDARD_SIZES[kind]
        x, y = (self.stage.left + self.stage.right) / 2, self.stage.back
        for instrument_id in standard.players:
            chairs = [c for c in self.chairs if c.instrument_id == instrument_id]
            if chairs:
                x = sum(c.x for c in chairs) / len(chairs)
                y = max(c.y for c in chairs) + (CHAIR_DIAMETER + standard.depth) / 2
                if kind in (ObjectKind.TIMPANI, ObjectKind.DRUM_KIT):
                    # Around the player, if there are no other objects; chairs can make room.
                    player = player_place(kind, standard.width, standard.depth)
                    x, y = rounded((chairs[0].x - player[0], chairs[0].y - player[1]))
                    item = self.stage.object_inside(StageObject(kind, x, y, standard.width, standard.depth))
                    if self.stage.object_fits(item) and not any(item.overlaps(o) for o in self.stage.objects):
                        self._add_object(item, move=False)
                        return
                break
        self._add_object(StageObject(kind, x, y, standard.width, standard.depth))

    def duplicate_object(self, index: int) -> None:
        self._add_object(self.stage.objects[index])

    def _add_object(self, item: StageObject, move: bool = True) -> None:
        """``move``: whether to look for a place without chairs."""
        if move:
            item = self.stage.place_for_object(item, self._positions())
        stage = self.stage.with_object(item)
        self._change_stage(stage, texts.ACTION_ADD_OBJECT, texts.OBJECT_ADDED, tr(texts.OBJECT_KINDS[item.kind]))

    def edit_object(self, index: int, width: float, depth: float, rotation: float, label: str) -> None:
        item = replace(
            self.stage.objects[index], width=width, depth=depth, rotation=rotation % 360, label=label.strip()
        )
        old, stage = self.stage.objects[index], self.stage.with_object(item, index)
        new = stage.objects[index]
        # The player stays at the instrument.
        player = min(self.chairs, key=lambda c: distance((c.x, c.y), old.player), default=None)
        if old.kind in OBSTACLES or not player or distance((player.x, player.y), old.player) > PLAYER_REACH:
            player = None
        kind = tr(texts.OBJECT_KINDS[item.kind])
        self._change_stage(
            stage,
            texts.ACTION_EDIT_OBJECT,
            texts.OBJECT_EDITED,
            kind,
            player=(player, rounded(stage.keep_on(new.player))) if player else None,
        )

    def rotate_object(self, index: int, rotation: float) -> None:
        item = self.stage.objects[index]
        self.edit_object(index, item.width, item.depth, rotation, item.label)

    def move_object(self, index: int, x: float, y: float) -> None:
        item = replace(self.stage.objects[index], x=x, y=y)
        self._replace_object(index, item, texts.ACTION_MOVE_OBJECT, texts.OBJECT_MOVED)

    def _replace_object(self, index: int, item: StageObject, action: Text, done: Text) -> None:
        kind = tr(texts.OBJECT_KINDS[item.kind])
        self._change_stage(self.stage.with_object(item, index), action, done, kind)

    def remove_object(self, index: int) -> None:
        kind = tr(texts.OBJECT_KINDS[self.stage.objects[index].kind])
        self._change_stage(self.stage.without_object(index), texts.ACTION_REMOVE_OBJECT, texts.OBJECT_REMOVED, kind)

    def _change_stage(self, stage: Stage, action: Text, done: Text, *args: object, player: tuple[Chair, Point] | None = None) -> None:
        """``player``: a chair that moves along, and its new place."""
        if stage == self.stage:
            return
        self._remember(action)
        self.stage = stage
        if player:
            chair, (chair.x, chair.y) = player
        self.changed.emit()
        if self._say_unsafe_chairs():
            return
        cramped = cramped_chairs(self._positions(), stage)
        if cramped:
            self._say(texts.CHAIRS_CRAMPED, cramped, count=cramped)
        else:
            self._say(done, *args)

    def _say_unsafe_chairs(self) -> bool:
        """Warns about chairs over an edge, and how to solve that; False if there are none."""
        count = sum(not self.is_safe(c) for c in self.chairs)
        if count:
            self._say(texts.CHAIRS_UNSAFE, count, count=count)
        return count > 0

    def _say_no_room(self) -> bool:
        """After aligning: warns about chairs with no or little room; False if there are none."""
        for count, message in (
            (chairs_without_room(self._positions(), self.stage), texts.CHAIRS_NO_ROOM),
            (cramped_chairs(self._positions(), self.stage), texts.CHAIRS_STILL_CRAMPED),
        ):
            if count:
                self._say(message, count, count=count)
                return True
        return False

    # --- Instruments -------------------------------------------------------------------

    def instrument_exists(self, name: str) -> bool:
        return name.casefold() in (self.catalog.name(i.id).casefold() for i in self.catalog.all)

    def add_instrument(self, name: str, abbreviation: str, group: InstrumentGroup, color: str) -> str:
        """Adds a custom instrument and saves it; returns a message for the user."""
        name, abbreviation = name.strip(), abbreviation.strip()
        id_ = CUSTOM_ID_PREFIX + uuid4().hex[:12]
        self.catalog.add(Instrument(id_, name, abbreviation or name[:4], group, color))
        return self._save_instruments(tr(texts.MANAGE_INSTRUMENTS_ADDED, name))

    def remove_instrument(self, instrument_id: str) -> str:
        """Removes a custom instrument that is not used here; returns a message for the user."""
        name = self.catalog.name(instrument_id)
        if self.is_in_use(instrument_id):
            return tr(texts.MANAGE_INSTRUMENTS_IN_USE, name)
        self.catalog.remove(instrument_id)
        return self._save_instruments(tr(texts.MANAGE_INSTRUMENTS_REMOVED, name))

    def _save_instruments(self, done: str) -> str:
        self.instruments_changed.emit()
        try:
            self._store.save_custom_instruments(self.catalog.custom)
        except OSError as ex:
            return tr(texts.MANAGE_INSTRUMENTS_SAVE_FAILED, _describe(ex))
        return done

    # --- Saving and opening ------------------------------------------------------------

    @property
    def data_folder(self) -> Path:
        """Where the arrangements and instruments are."""
        return self._store.base_folder

    def overwrites_another(self) -> bool:
        """Whether saving would replace an arrangement other than the one that is open."""
        name = self.name.strip().casefold()
        return self.name_exists(name) and name != (self._saved_as or "").casefold()

    def rename(self, name: str) -> None:
        self.name = name
        self.changed.emit()

    def save(self) -> None:
        arrangement = self._current()
        try:
            self._store.save(arrangement)
            self._saved_as = arrangement.name
            self._refresh_saved(arrangement.name)
        except (OSError, SeatingFileError, InvalidArrangementNameError) as ex:
            self._say(texts.SAVE_FAILED, _describe(ex))
        else:
            self._say(texts.SAVE_DONE, arrangement.name)

    def open(self, name: str) -> None:
        try:
            arrangement = self._store.load(name)
            if arrangement is None:
                self._say(texts.OPEN_NOT_FOUND, name)
                return
            self._remember(texts.ACTION_OPEN, arrangement.name, replaces=True)
            # The name in the list, which comes from the file name; the one in the file can differ.
            arrangement.name = self._saved_as = name
            self._show_with_instruments(arrangement)
        except (OSError, SeatingFileError, InvalidArrangementNameError) as ex:
            self._say(texts.OPEN_FAILED, _describe(ex))
        else:
            self._say(texts.OPEN_DONE, arrangement.name)

    def export(self, path: Path) -> None:
        """Writes the arrangement to a file of the user's choice."""
        try:
            seating_file.write_text(path, seating_file.write(self._current()))
        except OSError as ex:
            self._say(texts.EXPORT_FAILED, _describe(ex))
        else:
            self._say(texts.EXPORT_DONE, path.name)

    def save_pdf(self, path: Path, content: bytes, done: Text) -> None:
        try:
            path.write_bytes(content)
        except OSError as ex:
            self._say(texts.PDF_FAILED, _describe(ex))
        else:
            self._say(done, path.name)

    def read_import(self, path: Path) -> Arrangement | None:
        """Reads an exported arrangement, also one of an older version.

        Without a name in the file, the file name is used. If the file is unusable the result is
        None, with a message in the status bar.
        """
        try:
            arrangement = seating_file.read(seating_file.read_text(path)).data
        except NewerFormatError:
            self._say(texts.IMPORT_TOO_NEW, path.name)
        except SeatingFileError:
            self._say(texts.IMPORT_INVALID, path.name)
        except OSError as ex:
            self._say(texts.IMPORT_FAILED, _describe(ex))
        else:
            if isinstance(arrangement, Arrangement) and (arrangement.chairs or arrangement.musicians):
                arrangement.name = arrangement.name.strip() or path.stem
                return arrangement
            self._say(texts.IMPORT_NO_ARRANGEMENT, path.name)
        return None

    def import_arrangement(self, arrangement: Arrangement) -> None:
        """Saves an imported arrangement in the user's list and shows it."""
        try:
            self._store.save(arrangement)
            self._remember(texts.ACTION_IMPORT, arrangement.name, replaces=True)
            self._saved_as = arrangement.name
            self._show_with_instruments(arrangement)
            self._refresh_saved(arrangement.name)
        except (OSError, SeatingFileError, InvalidArrangementNameError) as ex:
            self._say(texts.IMPORT_FAILED, _describe(ex))
        else:
            self._say(texts.IMPORT_DONE, arrangement.name)

    def name_exists(self, name: str) -> bool:
        return name.strip().casefold() in (saved.casefold() for saved in self.saved)

    def free_name(self, name: str) -> str:
        """First free variant of a name: "Name (2)", "Name (3)", …"""
        name = re.sub(r" \(\d+\)$", "", name.strip())
        number = 2
        while self.name_exists(f"{name} ({number})"):
            number += 1
        return f"{name} ({number})"

    def _refresh_saved(self, selected: str | None = None) -> None:
        self.saved = self._store.names()
        self.selected_saved = selected
        self.saved_changed.emit()

    def _current(self) -> Arrangement:
        """The arrangement as shown on screen, including the custom instruments it uses."""
        return Arrangement(
            self.name.strip(),
            self.musicians,
            self.chairs,
            self._used_instruments(),
            self.stage,
        )

    def _used_instruments(self) -> list[Instrument]:
        """The custom instruments used in this arrangement."""
        return [i for i in self.catalog.custom if self.is_in_use(i.id)]

    def _show_with_instruments(self, arrangement: Arrangement) -> None:
        """Shows an arrangement and adopts custom instruments from it that are not known yet."""
        unknown = [i for i in arrangement.custom_instruments if not self.catalog.exists(i.id)]
        for instrument in unknown:
            self.catalog.add(instrument)
        if unknown:
            self.instruments_changed.emit()
        self._show(arrangement)
        if unknown:
            self._store.save_custom_instruments(self.catalog.custom)

    def _show(self, arrangement: Arrangement) -> None:
        """Replaces everything on screen (name, musicians, chairs and stage)."""
        self.name = arrangement.name
        # Risers outside the stage are possible in a file edited by hand.
        self.stage = arrangement.stage.resized(arrangement.stage.width, arrangement.stage.depth)
        self.musicians = _with_unique_ids(arrangement.musicians)
        self.chairs = _with_unique_ids(arrangement.chairs)
        known = {m.id for m in self.musicians}
        for chair in self.chairs:
            chair.part = chair.part.strip()
            if chair.musician_id not in known:
                chair.musician_id = None
        self._sort_musicians()
        self.changed.emit()

    # --- Undo ----------------------------------------------------------------------------

    @property
    def can_undo(self) -> bool:
        return bool(self._history)

    def undo_tooltip(self) -> str:
        return tr(texts.UNDO_TOOL_TIP, self._history[-1].action()) if self._history else tr(texts.UNDO_NOTHING)

    def undo(self) -> None:
        if self._history:
            action, state, saved_as, replaces = self._history.pop()
            if replaces:
                self._saved_as = saved_as
            try:
                self._show_with_instruments(state)
            except OSError as ex:
                self._say(texts.MANAGE_INSTRUMENTS_SAVE_FAILED, _describe(ex))
            else:
                self._say(texts.UNDO_DONE, action())

    def _remember(self, action: Text, *args: object, state: Arrangement | None = None, replaces: bool = False) -> None:
        """Keeps the state from before an action, so "Undo" can go back to it."""
        before = state or self._snapshot()
        self._history.append(_Remembered(lambda: tr(action, *args), before, self._saved_as, replaces))

    def _snapshot(self) -> Arrangement:
        # With the custom instruments, because one can be removed before the user chooses "Undo".
        return deepcopy(Arrangement(self.name, self.musicians, self.chairs, self._used_instruments(), self.stage))

    def _say(self, message: Text, *args: object, count: int | None = None) -> None:
        self.message = tr(message, *args, count=count)
        self.message_changed.emit(self.message)


def _describe(ex: Exception) -> str:
    """A readable explanation of an error for the status bar."""
    if isinstance(ex, InvalidArrangementNameError):
        return tr(texts.ERROR_INVALID_NAME, ex.name)
    if isinstance(ex, NewerFormatError):
        return tr(texts.ERROR_FILE_TOO_NEW)
    if isinstance(ex, SeatingFileError):
        return tr(texts.ERROR_FILE_INVALID)
    return str(ex)


def _part_rank(part: str) -> float:
    """Order in which parts are filled; unknown parts come last.

    "Rep" (repiano, brass band) falls between the 1st and 2nd cornets.
    """
    named = {"": 0, "solo": 0, "rep": 1.5, "repiano": 1.5}
    if part.casefold() in named:
        return named[part.casefold()]
    try:
        return int(part)
    except ValueError:
        return 100


def _collation(numeric: bool = False) -> Callable[[str], object]:
    """A sort key for the alphabetical order of the chosen language, whatever the case.

    With ``numeric`` numbers are in numeric order: "2" before "10".
    """
    collator = QCollator(QLocale(current_language()))
    collator.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    collator.setNumericMode(numeric)
    return cmp_to_key(collator.compare)


def _with_unique_ids[T: (Musician, Chair)](items: list[T]) -> list[T]:
    """The same items; one with an id that was already used (a file edited by hand) gets a new id."""
    seen: set[UUID] = set()
    for item in items:
        if item.id in seen:
            item.id = uuid4()
        seen.add(item.id)
    return items
