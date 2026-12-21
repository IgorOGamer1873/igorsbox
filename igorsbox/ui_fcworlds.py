"""The FC worlds: a list to choose, create, edit and delete the worlds that the hidden FC server plays."""
import time

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)

from .i18n import _tr
from . import fc
from .ui import EscDialog, TallRows, err_text
from .ui_look import EmptyHint, more, needs_selection

MODE_NAMES = {"survival": _tr("Survival"), "creative": _tr("Creative"), "adventure": _tr("Adventure"), "spectator": _tr("Spectator")}
DIFFICULTY_NAMES = {"peaceful": _tr("Peaceful"), "easy": _tr("Easy"), "normal": _tr("Normal"), "hard": _tr("Hard")}
TYPE_NAMES = {"minecraft:normal": _tr("Normal"), "minecraft:flat": _tr("Flat"), "minecraft:large_biomes": _tr("Large biomes"),
              "minecraft:amplified": _tr("Amplified")}


def _combo(names, current):
    box = QComboBox()
    for key, text in names.items():
        box.addItem(text, key)
    box.setCurrentIndex(max(0, box.findData(current)))
    return box


def describe(world):
    """The second line of a world in the list."""
    w = fc.settings(world)
    parts = [_tr("Hardcore") if w["hardcore"] else MODE_NAMES[w["gamemode"]], DIFFICULTY_NAMES[w["difficulty"]],
             _tr("commands on") if w["cheats"] else _tr("commands off")]
    if w["last_played"]:
        parts.append(_tr("played {}").format(time.strftime("%d/%m/%Y %H:%M", time.localtime(float(w["last_played"])))))
    elif not (world / "level.dat").exists():
        parts.append(_tr("not played yet"))
    return " · ".join(parts)


class FCWorldsDialog(EscDialog):
    """Choose the world, then `play_world(path)` of the Fusion window starts the server with it."""

    def __init__(self, parent, play_world):
        super().__init__(parent)
        self.play_world = play_world
        self.setWindowTitle(_tr("FC worlds"))
        self.setMinimumSize(560, 420)
        lay = QVBoxLayout(self)
        note = QLabel(_tr("Each world keeps its game mode, difficulty and commands. The mods are the same for every world (FC mods folder)."))
        note.setWordWrap(True)
        note.setObjectName("muted")
        self.list = QListWidget()
        self.list.setItemDelegate(TallRows(self.list))
        self.list.itemDoubleClicked.connect(lambda _i: self.play_chosen())
        EmptyHint(self.list, "globe", _tr("No world yet"), _tr("Press “New world” to make the first one."))
        self.play_btn = QPushButton(_tr("Play"))
        self.play_btn.setDefault(True)
        self.play_btn.clicked.connect(self.play_chosen)
        self.new_btn = QPushButton(_tr("New world"))
        self.new_btn.clicked.connect(self.new_world)
        self.edit_btn = QPushButton(_tr("Edit"))
        self.edit_btn.clicked.connect(self.edit_chosen)
        self.folder_btn = QPushButton(_tr("Open folder"))
        self.folder_btn.clicked.connect(self.open_chosen)
        self.delete_btn = QPushButton(_tr("Delete"))
        self.delete_btn.clicked.connect(self.delete_chosen)
        needs_selection(self.list, self.play_btn, self.edit_btn, self.folder_btn, self.delete_btn)
        row = QHBoxLayout()
        for b in (self.play_btn, self.new_btn, self.edit_btn):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(more(self.folder_btn, None, self.delete_btn, parent=self))
        lay.addWidget(note)
        lay.addWidget(self.list, 1)
        lay.addLayout(row)
        self.fill()

    def fill(self, choose=None):
        self.list.clear()
        try:
            found = fc.worlds()
        except OSError as e:
            QMessageBox.critical(self, _tr("FC worlds"), err_text(e))
            found = []
        for world in found:
            item = QListWidgetItem(fc.settings(world)["name"] + "\n" + describe(world))
            item.setData(Qt.UserRole, world)
            self.list.addItem(item)
            if world == choose or (choose is None and self.list.count() == 1):
                self.list.setCurrentItem(item)

    def chosen(self):
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item and item.isSelected() else None

    def play_chosen(self):
        world = self.chosen()
        if world is not None:
            self.accept()
            self.play_world(world)

    def new_world(self):
        d = FCWorldDialog(self)
        if d.exec():
            try:
                self.fill(fc.create_world(d.name.text(), **d.values()))
            except (OSError, ValueError) as e:
                QMessageBox.critical(self, _tr("New world"), err_text(e))

    def edit_chosen(self):
        world = self.chosen()
        if world is None:
            return
        d = FCWorldDialog(self, world)
        if d.exec():
            try:
                fc.edit_world(world, name=d.name.text(), **d.values())
            except (OSError, ValueError) as e:
                QMessageBox.critical(self, _tr("Edit"), err_text(e))
            self.fill(world)

    def open_chosen(self):
        world = self.chosen()
        if world is not None:
            world.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(world)))

    def delete_chosen(self):
        world = self.chosen()
        if world is None:
            return
        name = fc.settings(world)["name"]
        if QMessageBox.warning(self, _tr("Delete"), _tr("Delete the world “{}” for good? Everything built in it is lost.").format(name),
                               QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            fc.delete_world(world)
        except (OSError, ValueError) as e:
            QMessageBox.critical(self, _tr("Delete"), err_text(e))
        self.fill()


class FCWorldDialog(EscDialog):
    """A new world (everything) or an existing one (name, game mode, difficulty, commands)."""

    def __init__(self, parent, world=None):
        super().__init__(parent)
        self.world = world
        w = fc.settings(world) if world is not None else {**fc._DEFAULTS, "name": _tr("New world")}
        self.setWindowTitle(_tr("Edit") if world is not None else _tr("New world"))
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(w["name"])
        self.name.setMaxLength(64)
        self.mode = _combo(MODE_NAMES, w["gamemode"])
        self.difficulty = _combo(DIFFICULTY_NAMES, w["difficulty"])
        self.cheats = QCheckBox(_tr("Allow commands (you become an operator)"))
        self.cheats.setChecked(bool(w["cheats"]))
        form.addRow(_tr("Name"), self.name)
        form.addRow(_tr("Game mode"), self.mode)
        form.addRow(_tr("Difficulty"), self.difficulty)
        form.addRow("", self.cheats)
        self.hardcore = QCheckBox(_tr("Hardcore (one life, always hard)"))
        self.hardcore.setChecked(bool(w["hardcore"]))
        self.seed = QLineEdit(w["seed"])
        self.seed.setPlaceholderText(_tr("Empty = random"))
        self.seed.setMaxLength(64)
        self.kind = _combo(TYPE_NAMES, w["level_type"])
        self.structures = QCheckBox(_tr("Villages, temples and other structures"))
        self.structures.setChecked(bool(w["structures"]))
        if world is None:
            form.addRow("", self.hardcore)
            form.addRow(_tr("Seed"), self.seed)
            form.addRow(_tr("World type"), self.kind)
            form.addRow("", self.structures)
            self.hardcore.toggled.connect(self.sync_hardcore)
        else:
            note = QLabel(_tr("Seed, world type and structures are chosen when a world is made."))
            note.setWordWrap(True)
            note.setObjectName("muted")
            form.addRow("", note)
            self.mode.setEnabled(not w["hardcore"])
            self.difficulty.setEnabled(not w["hardcore"])
        lay.addLayout(form)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton(_tr("Save") if world is not None else _tr("Create"))
        ok.setDefault(True)
        ok.clicked.connect(self.check_and_accept)
        cancel = QPushButton(_tr("Cancel"))
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)

    def sync_hardcore(self, on):
        if on:
            self.difficulty.setCurrentIndex(self.difficulty.findData("hard"))
            self.mode.setCurrentIndex(self.mode.findData("survival"))
        self.difficulty.setEnabled(not on)
        self.mode.setEnabled(not on)

    def values(self):
        out = {"gamemode": self.mode.currentData(), "difficulty": self.difficulty.currentData(), "cheats": self.cheats.isChecked()}
        if self.world is None:
            out.update(hardcore=self.hardcore.isChecked(), seed=" ".join(self.seed.text().split()), level_type=self.kind.currentData(),
                       structures=self.structures.isChecked())
        return out

    def check_and_accept(self):
        if not self.name.text().strip():
            QMessageBox.warning(self, self.windowTitle(), _tr("Give the world a name."))
            return
        self.accept()
