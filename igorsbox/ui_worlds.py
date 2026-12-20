"""The Worlds page: every world of the instances and servers, with a search for items, a map and an editor."""
import re
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QHeaderView,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox,
                               QSplitter, QStackedWidget, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .i18n import _tr
from . import dpdocdata, feats, gamelang, icons, world as W, worldedit as E, worldfiles, worldfind as F
from .core import Cancelled
from .ui import EscDialog, err_text, run_async
from .ui_extras import run_job
from .ui_look import EmptyHint, needs_selection, tab_icons
from .ui_shell import empty_page
from .ui_worldmap import MapView

MODES = (_tr("Survival"), _tr("Creative"), _tr("Adventure"), _tr("Spectator"))
DIFF = {"peaceful": _tr("Peaceful"), "easy": _tr("Easy"), "normal": _tr("Normal"), "hard": _tr("Hard")}
WEATHER = {"clear": _tr("Clear sky"), "rain": _tr("Rain"), "thunder": _tr("Thunderstorm")}
TIMES = {"day": _tr("Day"), "noon": _tr("Noon"), "night": _tr("Night"), "midnight": _tr("Midnight")}
SLOTS = {100: _tr("Boots"), 101: _tr("Leggings"), 102: _tr("Chestplate"), 103: _tr("Helmet"), -106: _tr("Other hand")}


@dataclass
class Ref:
    path: Path
    name: str
    owner: str
    server: object = None
    played: float = 0.0
    version: str = ""
    mc: str = ""  # of the instance or server: worlds of 1.8 do not say it


def all_worlds(instances, servers):
    """Every world Igor's Box knows, the ones played last first. Slow: outside the window thread."""
    out = []
    for i in instances:
        saves = i.game_dir / "saves"
        for d in saves.iterdir() if saves.is_dir() else []:
            if (d / "level.dat").is_file():
                w = worldfiles.world_info(d)
                out.append(Ref(d, w.name, i.name, None, w.last_played, w.version, i.mc))
    for s in servers:
        d = s.world_dir()
        if (d / "level.dat").is_file():
            w = worldfiles.world_info(d)
            out.append(Ref(d, s.name, _tr("Server"), s, w.last_played, w.version or s.mc, s.mc))
    return sorted(out, key=lambda r: -r.played)


def pos_text(p):
    return f"{p.x} {p.y} {p.z}"


def tp_command(ref_version, p):
    """The command that takes you there."""
    if ref_version and ref_version < 1519:  # until 1.12 there is no way to say the dimension
        return f"/tp @p {pos_text(p)}"
    return f"/execute in {p.dim} run tp @s {pos_text(p)}"


def place_name(p):
    if p.kind == "player":
        return _tr("With {}").format(p.owner)
    if p.kind == "ender":
        return _tr("Ender chest of {}").format(p.owner)
    i = p.what if ":" in p.what else "minecraft:" + p.what if p.what else ""
    return gamelang.name(i) if i else _tr("(unknown)")


class FindTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page, self.scan, self.rows = page, None, []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        self.q = QLineEdit()
        self.q.setPlaceholderText(_tr("Name of an item, like diamond, or the name you gave it in an anvil"))
        self.q.setClearButtonEnabled(True)
        self.go = icons.put(QPushButton(_tr("Search")), "search", "on_accent")
        self.go.setDefault(True)
        row = QHBoxLayout()
        row.addWidget(self.q, 1)
        row.addWidget(self.go)
        lay.addLayout(row)
        self.sum = QLabel("")
        self.sum.setWordWrap(True)
        self.sum.setObjectName("muted")
        lay.addWidget(self.sum)
        self.tree = QTreeWidget()
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setStretchLastSection(False)
        EmptyHint(self.tree, "search", _tr("Find anything in this world"), _tr("Chests, barrels, shulker boxes inside chests, minecarts, mobs, players and ender chests. It only reads: nothing in the world changes. Leave the search empty to see everything there is."))
        lay.addWidget(self.tree, 1)
        self.b_map = icons.put(QPushButton(_tr("See on the map")), "map-pinned")
        self.b_tp = icons.put(QPushButton(_tr("Copy the /tp")), "copy")
        self.b_tp.setToolTip(_tr("A command that takes you there. Paste it in the chat of the game."))
        self.b_again = icons.put(QPushButton(_tr("Read the world again")), "refresh-cw")
        self.b_again.setEnabled(False)
        row = QHBoxLayout()
        for b in (self.b_map, self.b_tp):
            row.addWidget(b)
        row.addStretch()
        row.addWidget(self.b_again)
        lay.addLayout(row)
        self.later = QTimer(self)
        self.later.setSingleShot(True)
        self.later.setInterval(200)
        self.later.timeout.connect(self.filter_now)
        self.q.textChanged.connect(lambda _t: self.later.start() if self.scan else None)
        self.q.returnPressed.connect(self.search)
        self.go.clicked.connect(lambda: self.search())
        self.b_again.clicked.connect(lambda: self.search(again=True))
        self.b_map.clicked.connect(lambda: self.on_map())
        self.b_tp.clicked.connect(lambda: self.copy_tp())
        self.tree.itemDoubleClicked.connect(self.double)
        self.tree.itemSelectionChanged.connect(self.sync)
        self.sync()

    def new_world(self):
        self.scan, self.rows = None, []
        self.tree.clear()
        self.sum.setText("")
        self.b_again.setEnabled(False)
        self.sync()

    def search(self, again=False):
        ref, w = self.page.ref, self.page.world
        if not w:
            return
        if self.scan and not again:
            return self.filter_now()

        def work(prog):
            gamelang.load()
            return F.scan(w, prog, self.page.player_names())

        def ok(s):
            if ref is self.page.ref:
                self.scan = s
                self.b_again.setEnabled(True)
                self.filter_now()

        run_job(self, _tr("Looking for items"), work, ok, lambda e: None if isinstance(e, Cancelled) else self.sum.setText(err_text(e)))

    def filter_now(self):
        if not self.scan:
            return
        text = self.q.text().strip()
        self.tree.clear()
        self.rows = []
        if not text:
            self.show_all()
        else:
            self.show_places(F.search(self.scan, text, gamelang._names))
            if self.rows:
                feats.mark("finder")
        if self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        self.sync()

    def extras(self):
        s, out = self.scan, []
        if s.unopened:
            out.append(_tr("{} chest(s) of structures were never opened: Minecraft only decides what is inside when somebody opens them.").format(s.unopened))
        if s.damaged:
            out.append(_tr("{} chunk(s) could not be read.").format(s.damaged))
        return " ".join(out)

    def show_all(self):
        tot = sorted(self.scan.totals().items(), key=lambda kv: (-kv[1], kv[0]))
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels([_tr("Item"), _tr("Amount"), "Id"])
        for i, n in tot:
            it = QTreeWidgetItem([gamelang.name(i), f"{n:,}".replace(",", " "), i])
            it.setData(0, Qt.UserRole + 1, i)
            it.setToolTip(0, _tr("Double-click to see where they are"))
            self.tree.addTopLevelItem(it)
        self.fit_columns()
        self.sum.setText(" ".join((_tr("{} kinds of items in this world. Double-click one to see where it is.").format(len(tot)), self.extras())).strip())

    def show_places(self, found):
        self.rows = F.by_place(self.scan, found)
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels([_tr("Where"), _tr("Amount"), _tr("Position"), _tr("Dimension")])
        for p, n, fs in self.rows[:3000]:
            it = QTreeWidgetItem([place_name(p), str(n), pos_text(p), W.NAMES.get(p.dim, p.dim)])
            it.setData(0, Qt.UserRole, p)
            for f in fs[:200]:
                name = gamelang.name(f.id) + (f" “{f.name}”" if f.name else "")
                kid = QTreeWidgetItem([name + ("  ·  " + _tr("inside {}").format(" › ".join(gamelang.name(x) for x in f.inside)) if f.inside else ""), str(f.n), "", ""])
                kid.setData(0, Qt.UserRole, p)
                it.addChild(kid)
            self.tree.addTopLevelItem(it)
        self.fit_columns()
        total = sum(r[1] for r in self.rows)
        self.sum.setText(" ".join((_tr("{} found in {} place(s).").format(total, len(self.rows)) if self.rows else _tr("Nothing like that in this world."), self.extras())).strip())

    def fit_columns(self):
        h = self.tree.header()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        for c in range(1, self.tree.columnCount()):
            h.setSectionResizeMode(c, QHeaderView.ResizeToContents)

    def place(self):
        it = self.tree.currentItem()
        return it.data(0, Qt.UserRole) if it else None

    def sync(self):
        on = self.place() is not None
        self.b_map.setEnabled(on)
        self.b_tp.setEnabled(on)

    def double(self, it, _c):
        i = it.data(0, Qt.UserRole + 1)
        if i:
            self.q.setText(i.removeprefix("minecraft:"))
            self.filter_now()
        elif it.data(0, Qt.UserRole) and not it.childCount():
            self.on_map()

    def copy_tp(self):
        p = self.place()
        if p:
            QApplication.clipboard().setText(tp_command(self.page.world.version, p))
            self.page.say(_tr("Copied. Paste it in the chat of the game (it needs cheats)."))

    def on_map(self):
        p = self.place()
        if p:
            self.page.map.show_found([r[0] for r in self.rows], p)
            self.page.tabs.setCurrentWidget(self.page.map)


class MapTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page, self.found, self.shown = page, [], None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        self.dims = QComboBox()
        self.dims.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.view = MapView()
        self.where = QLabel("")
        self.where.setObjectName("muted")
        self.b_go = icons.put(QPushButton(_tr("Go to")), "map-pinned")
        self.b_go.clicked.connect(lambda: self.go_menu())
        self.b_in, self.b_out = QPushButton("+"), QPushButton("−")
        for b, up in ((self.b_in, True), (self.b_out, False)):
            b.setFixedWidth(34)
            b.setToolTip(_tr("Zoom in") if up else _tr("Zoom out"))
            b.setAccessibleName(b.toolTip())
            b.clicked.connect(lambda _=False, up=up: self.view.step_zoom(up))
        self.b_pick = icons.put(QPushButton(_tr("Choose chunks")), "layout-grid")
        self.b_pick.setCheckable(True)
        self.b_pick.setToolTip(_tr("Drag over the map to choose, and drag with the right button to leave out"))
        self.b_pick.toggled.connect(self.pick)
        self.b_del = icons.put(QPushButton(_tr("Delete the chosen…")), "trash-2")
        self.b_del.setToolTip(_tr("Minecraft makes them again, new, the next time somebody goes there"))
        self.b_del.clicked.connect(lambda: self.delete())
        self.b_del.hide()
        row = QHBoxLayout()
        for w in (self.dims, self.b_go, self.b_out, self.b_in):
            row.addWidget(w)
        row.addStretch()
        row.addWidget(self.b_del)
        row.addWidget(self.b_pick)
        lay.addLayout(row)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.view)
        self.stack.addWidget(empty_page("map", _tr("Nothing to draw yet"), _tr("The map only shows what was already explored. Enter this world in the game, walk a bit and come back."), ()))
        lay.addWidget(self.stack, 1)
        lay.addWidget(self.where)
        self.view.under_mouse.connect(self.where.setText)
        self.view.chosen.connect(self.count)
        self.dims.currentIndexChanged.connect(lambda _i: self.load_dim())

    def new_world(self):
        self.found, self.shown = [], None
        self.view.close_loader()
        self.dims.blockSignals(True)
        self.dims.clear()
        self.b_pick.setChecked(False)
        for d in self.page.world.dims() if self.page.world else []:
            self.dims.addItem(d.name, d)
        self.dims.blockSignals(False)
        if self.isVisible():
            self.load_dim()

    def showEvent(self, e):
        super().showEvent(e)
        if not self.shown:
            self.load_dim()

    def dim(self):
        return self.dims.currentData()

    def marks(self):
        d, w, out = self.dim(), self.page.world, []
        if not d or not w:
            return out
        for p in self.found:
            if p.dim == d.id:
                out.append((p.x, p.z, "", "found"))
        s = w.spawn()
        if s and s[0] == d.id:
            out.append((s[1], s[3], _tr("Spawn"), "spawn"))
        for p in self.page.people:
            at = W.player_pos(p.data)
            if at and at[0] == d.id:
                out.append((int(at[1] // 1), int(at[3] // 1), p.name, "player"))
        return out

    def load_dim(self, at=None):
        d, w = self.dim(), self.page.world
        self.shown = d
        self.where.setText(_tr("Drag to move, use the wheel to zoom."))
        self.b_pick.setChecked(False)
        files = d.regions() if d else {}
        self.stack.setCurrentIndex(0 if files else 1)
        for b in (self.b_go, self.b_in, self.b_out, self.b_pick):
            b.setEnabled(bool(files))
        if not files:
            return self.view.close_loader()
        feats.mark("map")
        marks = self.marks()
        if not at:
            near = next((m for k in ("player", "spawn") for m in marks if m[3] == k and (m[0] >> 9, m[1] >> 9) in files), None)
            at = near and near[:2]
        self.view.show_dim(d, marks, at)

    def show_found(self, places, p):
        self.found = places
        i = next((n for n in range(self.dims.count()) if self.dims.itemData(n).id == p.dim), -1)
        if i < 0:
            return
        self.dims.blockSignals(True)
        self.dims.setCurrentIndex(i)
        self.dims.blockSignals(False)
        self.view.zoom = max(self.view.zoom, 2)
        self.load_dim((p.x, p.z))

    def go_menu(self):
        m = QMenu(self)
        for x, z, text, kind in self.marks():
            if text:
                m.addAction(icons.icon({"spawn": "house", "player": "circle-user-round"}[kind], "text"), text).triggered.connect(lambda _=False, x=x, z=z: self.view.go_to(x, z))
        m.addSeparator()
        m.addAction(_tr("A position…")).triggered.connect(lambda: self.ask_place())
        m.exec(self.b_go.mapToGlobal(self.b_go.rect().bottomLeft()))

    def ask_place(self):
        text, ok = QInputDialog.getText(self, _tr("Go to"), _tr("X and Z, like 120 -340:"))
        nums = re.findall(r"-?\d+", text)
        if ok and len(nums) in (2, 3):
            self.view.go_to(int(nums[0]), int(nums[-1]))

    def pick(self, on):
        self.view.pick_chunks(on)
        self.b_del.setVisible(on)
        if on:
            self.where.setText(_tr("Drag over the map to choose, and drag with the right button to leave out"))

    def count(self, n):
        self.b_del.setEnabled(n > 0)
        self.b_del.setText(_tr("Delete {} chunk(s)…").format(n) if n else _tr("Delete the chosen…"))

    def delete(self):
        cells, d, page = set(self.view.marked), self.dim(), self.page
        if not cells:
            return
        here = [p.name for p in page.people if (at := W.player_pos(p.data)) and at[0] == d.id and (int(at[1] // 16), int(at[3] // 16)) in cells]
        text = _tr("Delete {} chunk(s) of {}? Everything built there disappears: blocks, chests and mobs. Minecraft makes the land again, as it was in the beginning, the next time somebody goes there.").format(len(cells), d.name)
        if here:
            text += "\n\n" + _tr("These players are standing there: {}. They may appear inside the ground.").format(", ".join(here))
        text += "\n\n" + _tr("A copy of these files is made first, and you can undo it in the Edit tab.")
        if QMessageBox.question(self, _tr("Delete chunks"), text) != QMessageBox.Yes:
            return
        at = (self.view.cx, self.view.cz)
        run_job(self, _tr("Delete chunks"), lambda prog: (prog.status(_tr("Copying and changing the files…")), E.delete_chunks(page.ref.path, d, cells, _tr("Deleted {} chunk(s) of {}").format(len(cells), d.name), prog))[1],
                lambda _r: (page.reload(keep=True), self.load_dim(at), page.say(_tr("Deleted. To get them back: Edit → Undo a change."))))


class BagTable(QTreeWidget):
    """What a player carries."""

    def __init__(self):
        super().__init__()
        self.setRootIsDecorated(False)
        self.setHeaderLabels([_tr("Item"), _tr("Amount"), _tr("Place")])
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2):
            self.header().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.setMinimumHeight(190)

    def fill(self, bag, ender):
        self.clear()
        order = sorted(bag, key=lambda s: (s >= 100 or s < 0, s))
        for s in order:
            i = bag[s]
            name, own = gamelang.name(str(i["id"])), F.given_name(i)
            where = _tr("Slot {}").format(s + 1) if ender else SLOTS.get(s) or (_tr("Hotbar {}").format(s + 1) if s < 9 else _tr("Bag {}").format(s - 8))
            it = QTreeWidgetItem([name + (f" “{own}”" if own else ""), str(E.count(i)), where])
            it.setData(0, Qt.UserRole, s)
            it.setToolTip(0, str(i["id"]))
            self.addTopLevelItem(it)


class EditTab(QWidget):
    """Changes wait here until Save, which shows the list of them first."""

    def __init__(self, page):
        super().__init__()
        self.page, self.s, self.todo, self.filling = page, None, {}, False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        self.warn = QLabel("")
        self.warn.setWordWrap(True)
        self.warn.setObjectName("warn")
        self.warn.hide()
        lay.addWidget(self.warn)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.NoFrame)
        lay.addWidget(self.area, 1)
        self.b_save = icons.put(QPushButton(_tr("Save…")), "save", "on_accent")
        self.b_save.setDefault(True)
        self.b_save.clicked.connect(lambda: self.save())
        self.b_drop = icons.put(QPushButton(_tr("Forget the changes")), "x")
        self.b_drop.clicked.connect(lambda: self.load())
        self.b_undo = icons.put(QPushButton(_tr("Undo a change…")), "undo-2")
        self.b_undo.clicked.connect(lambda: self.undo())
        self.state = QLabel("")
        self.state.setObjectName("muted")
        row = QHBoxLayout()
        row.addWidget(self.b_undo)
        row.addWidget(self.state, 1)
        row.addWidget(self.b_drop)
        row.addWidget(self.b_save)
        lay.addLayout(row)

    def new_world(self):
        self.s, self.todo = None, {}
        if self.isVisible():
            self.load()

    def showEvent(self, e):
        super().showEvent(e)
        if not self.s:
            self.load()
        else:
            self.check_open()

    def check_open(self):
        busy = bool(self.page.ref) and W.is_open(self.page.ref.path)
        self.warn.setText(_tr("This world is open in Minecraft now. You can look, but to save you have to close it there first."))
        self.warn.setVisible(busy)
        return busy

    def load(self):
        self.todo, self.s = {}, None
        old = self.area.takeWidget()
        if old:
            old.deleteLater()
        if not self.page.ref:
            return
        try:
            self.s = E.Session(self.page.ref.path, self.page.player_names())
        except (OSError, ValueError, KeyError) as e:
            lb = QLabel(_tr("This world could not be opened: {}").format(err_text(e)))
            lb.setWordWrap(True)
            self.area.setWidget(lb)
            return self.sync()
        self.filling = True
        box = QWidget()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 0, 10, 0)
        col.setSpacing(12)
        col.addWidget(self.world_box())
        if self.s.players:
            col.addWidget(self.player_box())
        col.addWidget(self.rules_box())
        col.addStretch()
        self.area.setWidget(box)
        self.filling = False
        self.check_open()
        self.sync()

    def note(self, key, text):
        """text: what will change, or None when it went back to how it was"""
        if self.filling:
            return
        if text is None:
            self.todo.pop(key, None)
        else:
            self.todo[key] = text
        self.sync()

    def sync(self):
        n = len(self.todo)
        self.state.setText(_tr("{} change(s) waiting").format(n) if n else "")
        self.b_save.setEnabled(n > 0)
        self.b_drop.setEnabled(n > 0)
        self.b_undo.setEnabled(bool(self.page.ref) and bool(E.copies(self.page.ref.path)))

    # --- the world
    def put(self, key, label, value, show=str):
        r = self.s.rules
        first = self.first.setdefault(key, r.get(key))
        r.put(key, value)
        now = r.get(key)
        self.note(key, None if now == first else f"{label}: {show(first)} → {show(now)}")

    def world_box(self):
        self.first, r, f = {}, self.s.rules, QFormLayout()
        g = QGroupBox(_tr("World"))
        g.setLayout(f)
        yes = lambda v: _tr("yes") if v else _tr("no")
        if self.page.ref.server:
            lb = QLabel(_tr("Name, mode and difficulty of a server are in Servers → Settings: the server writes them over what is here."))
            lb.setWordWrap(True)
            lb.setObjectName("muted")
            f.addRow(lb)
        else:
            self.w_name = QLineEdit(r.get("name"))
            self.w_name.setMaxLength(100)
            self.w_name.textEdited.connect(lambda t: self.put("name", _tr("Name"), t))
            f.addRow(_tr("Name"), self.w_name)
            self.w_mode = QComboBox()
            self.w_mode.addItems(MODES)
            self.w_mode.setCurrentIndex(r.get("mode"))
            self.w_mode.setToolTip(_tr("For who enters for the first time. The mode of who already played is in Player."))
            self.w_mode.currentIndexChanged.connect(lambda i: self.put("mode", _tr("Game mode"), i, lambda v: MODES[v]))
            f.addRow(_tr("Game mode"), self.w_mode)
            if r.get("difficulty"):
                self.w_diff = QComboBox()
                for k, t in DIFF.items():
                    self.w_diff.addItem(t, k)
                self.w_diff.setCurrentIndex(list(DIFF).index(r.get("difficulty")))
                self.w_diff.currentIndexChanged.connect(lambda _i: self.put("difficulty", _tr("Difficulty"), self.w_diff.currentData(), DIFF.get))
                f.addRow(_tr("Difficulty"), self.w_diff)
            self.w_cheats, self.w_hard = QCheckBox(_tr("Commands allowed (cheats)")), QCheckBox(_tr("Hardcore: one life only"))
            for w, k, t in ((self.w_cheats, "commands", _tr("Commands")), (self.w_hard, "hardcore", "Hardcore")):
                w.setChecked(r.get(k))
                w.toggled.connect(lambda on, k=k, t=t: self.put(k, t, on, yes))
                f.addRow("", w)
        if r.get("time") is not None:
            self.w_time = QSpinBox()
            self.w_time.setRange(0, 23999)
            self.w_time.setSingleStep(500)
            self.w_time.setValue(r.get("time"))
            self.w_time.valueChanged.connect(lambda v: self.put("time", _tr("Time of the day"), v))
            row = QHBoxLayout()
            row.addWidget(self.w_time)
            for k, t in TIMES.items():
                b = QPushButton(t)
                b.setAutoDefault(False)
                b.clicked.connect(lambda _=False, v=E.TIMES[k]: self.w_time.setValue(v))
                row.addWidget(b)
            row.addStretch()
            f.addRow(_tr("Time of the day"), row)
        if r.get("weather"):
            self.w_rain = QComboBox()
            for k, t in WEATHER.items():
                self.w_rain.addItem(t, k)
            self.w_rain.setCurrentIndex(list(WEATHER).index(r.get("weather")))
            self.w_rain.currentIndexChanged.connect(lambda _i: self.put("weather", _tr("Weather"), self.w_rain.currentData(), WEATHER.get))
            f.addRow(_tr("Weather"), self.w_rain)
        s = r.get("spawn")
        if s:
            self.w_spawn, row = [], QHBoxLayout()
            for n, v in zip("XYZ", s):
                b = QSpinBox()
                b.setRange(-29999984, 29999984)
                b.setPrefix(n + " ")
                b.setValue(v)
                b.valueChanged.connect(lambda _v: self.put("spawn", "Spawn", [q.value() for q in self.w_spawn], lambda p: " ".join(map(str, p))))
                self.w_spawn.append(b)
                row.addWidget(b)
            row.addStretch()
            f.addRow("Spawn", row)
        return g

    # --- game rules
    def rules_box(self):
        g, lay = QGroupBox(_tr("Game rules")), QVBoxLayout()
        g.setLayout(lay)
        self.r_find = QLineEdit()
        self.r_find.setPlaceholderText(_tr("Filter: inventory, fire, time…"))
        self.r_find.setClearButtonEnabled(True)
        lay.addWidget(self.r_find)
        self.r_rows = {}
        for k, v in sorted(self.s.rules.game_rules().items(), key=lambda kv: kv[0].lower()):
            short = k.removeprefix("minecraft:")
            doc = dpdocdata.GAMERULES.get(short, "")
            line = QWidget()
            h = QHBoxLayout(line)
            h.setContentsMargins(0, 2, 0, 2)
            if isinstance(v, bool):
                w = QCheckBox(short)
                w.setChecked(v)
                w.toggled.connect(lambda on, k=k, old=v: self.put_rule(k, on, old))
                h.addWidget(w)
            else:
                w = QSpinBox()
                w.setRange(-2 ** 31, 2 ** 31 - 1)
                w.setValue(v)
                w.setFixedWidth(130)
                w.valueChanged.connect(lambda n, k=k, old=v: self.put_rule(k, n, old))
                h.addWidget(QLabel(short))
                h.addWidget(w)
            info = QLabel(doc)
            info.setObjectName("muted")
            info.setWordWrap(True)
            h.addWidget(info, 1)
            w.setAccessibleName(short)
            lay.addWidget(line)
            self.r_rows[k] = (line, w, F.flat(short + " " + doc))
        if not self.r_rows:
            lay.addWidget(QLabel(_tr("This world has no game rules saved yet. Enter it once in the game.")))
        self.r_find.textChanged.connect(lambda t: [line.setVisible(all(x in hay for x in F.flat(t).split())) for line, _w, hay in self.r_rows.values()])
        return g

    def put_rule(self, k, v, old):
        self.s.rules.set_rule(k, v)
        show = lambda x: (_tr("on") if x else _tr("off")) if isinstance(x, bool) else str(x)
        self.note("rule:" + k, None if v == old else f"{k.removeprefix('minecraft:')}: {show(old)} → {show(v)}")

    # --- players
    def player_box(self):
        g, lay = QGroupBox(_tr("Player")), QVBoxLayout()
        g.setLayout(lay)
        self.p_who = QComboBox()
        for p in self.s.players:
            self.p_who.addItem(p.name, p.uuid)
        self.p_who.currentIndexChanged.connect(lambda _i: self.show_player())
        self.p_home = QPushButton(_tr("Take to the spawn"))
        row = QHBoxLayout()
        row.addWidget(self.p_who, 1)
        row.addWidget(self.p_home)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.p_nums = {}
        for k, t, hi in (("health", _tr("Health"), 1024), ("food", _tr("Food"), 20), ("level", _tr("XP level"), 1000000)):
            w = QDoubleSpinBox() if k == "health" else QSpinBox()
            w.setRange(0.5 if k == "health" else 0, hi)
            if k == "health":
                w.setDecimals(1)
                w.setToolTip(_tr("20 is the full life: 10 hearts"))
            w.valueChanged.connect(lambda v, k=k, t=t: self.put_player(k, t, v))
            self.p_nums[k] = w
            row.addWidget(QLabel(t))
            row.addWidget(w)
        self.p_mode = QComboBox()
        self.p_mode.addItems(MODES)
        self.p_mode.currentIndexChanged.connect(lambda i: self.put_player("mode", _tr("Game mode"), i, lambda v: MODES[v]))
        row.addWidget(self.p_mode)
        row.addStretch()
        lay.addLayout(row)
        row = QHBoxLayout()
        self.p_dim = QComboBox()
        self.p_dim.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        for d in self.page.world.dims():
            self.p_dim.addItem(d.name, d.id)
        row.addWidget(self.p_dim)
        self.p_pos = []
        for n in "XYZ":
            w = QDoubleSpinBox()
            w.setRange(-30000000, 30000000)
            w.setDecimals(1)
            w.setPrefix(n + " ")
            w.setFixedWidth(118)
            w.valueChanged.connect(lambda _v: self.put_pos())
            self.p_pos.append(w)
            row.addWidget(w)
        self.p_dim.currentIndexChanged.connect(lambda _i: self.put_pos())
        self.p_home.clicked.connect(lambda: self.to_spawn())
        row.addStretch()
        lay.addLayout(row)
        self.p_bag = QComboBox()
        self.p_bag.addItems([_tr("Inventory"), _tr("Ender chest")])
        self.p_bag.currentIndexChanged.connect(lambda _i: self.show_bag())
        self.bag = BagTable()
        EmptyHint(self.bag, "box", _tr("Empty"))
        self.p_count, self.p_take, self.p_add = QPushButton(_tr("Change the amount…")), QPushButton(_tr("Remove")), icons.put(QPushButton(_tr("Add an item…")), "plus")
        icons.put(self.p_count, "pencil")
        icons.put(self.p_take, "trash-2")
        for b, fn in ((self.p_count, self.change_count), (self.p_take, self.take_item), (self.p_add, self.add_item)):
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, fn=fn: fn())
        needs_selection(self.bag, self.p_count, self.p_take)
        self.bag.itemDoubleClicked.connect(lambda *_: self.change_count())
        row = QHBoxLayout()
        for w in (self.p_bag, self.p_count, self.p_take, self.p_add):
            row.addWidget(w)
        row.addStretch()
        lay.addLayout(row)
        lay.addWidget(self.bag)
        self.p_first = {}
        self.show_player()
        return g

    def who(self):
        return self.s.player(self.p_who.currentData())

    def show_player(self):
        was, self.filling = self.filling, True
        p, me = self.who(), self.p_who.currentData()
        first = self.p_first.setdefault(me, {k: p.get(k) for k in ("health", "food", "level", "mode", "pos")})
        for k, w in self.p_nums.items():
            w.setEnabled(p.get(k) is not None)
            w.setValue(p.get(k) or 0)
        self.p_mode.setEnabled(first["mode"] is not None)
        self.p_mode.setCurrentIndex(p.get("mode") or 0)
        at = p.get("pos")
        ride = "RootVehicle" in p.data
        for w in (*self.p_pos, self.p_dim, self.p_home):
            w.setEnabled(at is not None and not ride)
            w.setToolTip(_tr("This player is riding something. Get off it in the game first, or it would be left behind.") if ride else "")
        if at:
            i = self.p_dim.findData(at[0])
            if i < 0:  # a dimension of a mod or datapack that has no folder yet
                self.p_dim.addItem(at[0], at[0])
                i = self.p_dim.count() - 1
            self.p_dim.setCurrentIndex(i)
            for w, v in zip(self.p_pos, at[1:]):
                w.setValue(v)
        self.show_bag()
        self.filling = was

    def put_player(self, k, label, v, show=None):
        if self.filling:
            return
        show = show or (lambda x: f"{x:g}")
        p, me = self.who(), self.p_who.currentData()
        p.put(k, v)
        first = self.p_first[me][k]
        self.note(f"{me}:{k}", None if p.get(k) == first else f"{self.p_who.currentText()} · {label}: {show(first)} → {show(p.get(k))}")

    def put_pos(self):
        if self.filling:
            return
        me, at = self.p_who.currentData(), (self.p_dim.currentData(), *(w.value() for w in self.p_pos))
        first = self.p_first[me]["pos"]
        same = at[0] == first[0] and all(abs(a - b) < 0.06 for a, b in zip(at[1:], first[1:]))  # the boxes show one decimal
        try:
            self.who().put("pos", first if same else at)
        except ValueError as e:
            return self.page.say(str(e))
        text = lambda q: f"{W.NAMES.get(q[0], q[0])} " + " ".join(f"{v:.1f}".rstrip("0").rstrip(".") for v in q[1:])
        self.note(f"{me}:pos", None if same else f"{self.p_who.currentText()} · {_tr('Position')}: {text(first)} → {text(at)}")

    def to_spawn(self):
        s = self.s.rules.get("spawn")
        dim = (self.page.world.spawn() or ("minecraft:overworld",))[0]
        if not s:
            return
        was, self.filling = self.filling, True
        self.p_dim.setCurrentIndex(max(0, self.p_dim.findData(dim)))
        for w, v in zip(self.p_pos, (s[0] + 0.5, s[1], s[2] + 0.5)):
            w.setValue(v)
        self.filling = was
        self.put_pos()

    def ender(self):
        return self.p_bag.currentIndex() == 1

    def show_bag(self):
        self.bag.fill(self.who().bag(self.ender()), self.ender())

    def bag_note(self, slot, text):
        self.note(f"{self.p_who.currentData()}:{self.ender()}:{slot}", f"{self.p_who.currentText()} · {self.p_bag.currentText()}: {text}")
        self.show_bag()

    def slot(self):
        it = self.bag.currentItem()
        return None if it is None else it.data(0, Qt.UserRole)

    def most(self):
        return 99 if self.who().version >= E.COMPONENTS else 64

    def change_count(self):
        s = self.slot()
        if s is None:
            return
        i = self.who().bag(self.ender())[s]
        n, ok = QInputDialog.getInt(self, _tr("Change the amount"), _tr("How many {}?").format(gamelang.name(str(i["id"]))), E.count(i), 1, self.most())
        if ok and n != E.count(i):
            old = E.count(i)
            self.who().set_item(s, self.who().recount(i, n), self.ender())
            self.bag_note(s, f"{gamelang.name(str(i['id']))}: {old} → {n}")

    def take_item(self):
        s = self.slot()
        if s is not None:
            i = self.who().bag(self.ender())[s]
            self.who().set_item(s, None, self.ender())
            self.bag_note(s, _tr("without {} × {}").format(E.count(i), gamelang.name(str(i["id"]))))

    def add_item(self):
        s = self.who().free(self.ender())
        if s is None:
            return self.page.say(_tr("There is no free place."))
        d = AddItemDialog(self, self.most())
        if d.exec():
            try:
                i = self.who().new_item(d.item_id(), d.n.value())
            except ValueError as e:
                return QMessageBox.warning(self, _tr("Add an item"), str(e))
            self.who().set_item(s, i, self.ender())
            self.bag_note(s, _tr("new: {} × {}").format(d.n.value(), gamelang.name(str(i["id"]))))

    # --- writing
    def save(self):
        if not self.todo or not self.s:
            return
        if self.check_open():
            return QMessageBox.information(self, _tr("Save"), self.warn.text())
        rows = list(self.todo.values())
        if not ChangesDialog(self, rows).exec():
            return
        what = "; ".join(rows[:4]) + (" …" if len(rows) > 4 else "")
        s, page = self.s, self.page
        self.setEnabled(False)

        def end():
            self.setEnabled(True)
            page.reload(keep=True)
            self.load()

        run_async(lambda: s.save(what), lambda _r: (end(), feats.mark("editor"), page.say(_tr("Saved. If you change your mind: Undo a change."))),
                  lambda e: (self.setEnabled(True), QMessageBox.warning(self, _tr("Save"), _tr("Nothing was changed.") + "\n" + err_text(e))))

    def undo(self):
        d = UndoDialog(self, E.copies(self.page.ref.path), self.page.ref)
        if not d.exec() or not d.copy:
            return
        ref, page = self.page.ref, self.page
        run_job(self, _tr("Undo a change"), lambda prog: E.undo(ref.path, d.copy, prog), lambda _r: (feats.mark("undo"), page.reload(keep=True), self.load(), page.say(_tr("Undone."))))


class ChangesDialog(EscDialog):
    def __init__(self, parent, rows):
        super().__init__(parent)
        self.setWindowTitle(_tr("Save these changes?"))
        self.setMinimumWidth(520)
        lay = QVBoxLayout(self)
        self.list = QPlainTextEdit("\n".join(rows))
        self.list.setReadOnly(True)
        self.list.setMinimumHeight(min(320, 60 + 20 * len(rows)))
        lay.addWidget(self.list)
        bb = QDialogButtonBox()
        bb.addButton(_tr("Cancel"), QDialogButtonBox.RejectRole)
        ok = bb.addButton(_tr("Save"), QDialogButtonBox.AcceptRole)
        ok.setDefault(True)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class UndoDialog(EscDialog):
    def __init__(self, parent, copies, ref):
        super().__init__(parent)
        self.copies, self.copy, self.ref = copies, None, ref
        self.setWindowTitle(_tr("Undo a change"))
        self.resize(640, 380)
        lay = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        for c in copies:
            self.list.addItem(f"{worldfiles.ago(c.when)}  ·  {c.what}")
        lay.addWidget(self.list)
        lb = QLabel(_tr("The files go back to how they were before that change. What was played after it, in the same files, goes back too. The way it is now is copied first, so this can be undone as well."))
        lb.setWordWrap(True)
        lb.setObjectName("muted")
        lay.addWidget(lb)
        self.b = icons.put(QPushButton(_tr("Go back to before this")), "undo-2", "on_accent")
        self.b.setDefault(True)
        self.b.clicked.connect(lambda: self.choose())
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self.b)
        lay.addLayout(row)
        needs_selection(self.list, self.b)
        if copies:
            self.list.setCurrentRow(0)

    def choose(self):
        if self.list.currentRow() >= 0:
            self.copy = self.copies[self.list.currentRow()]
            self.accept()


class AddItemDialog(EscDialog):
    def __init__(self, parent, most):
        super().__init__(parent)
        self.setWindowTitle(_tr("Add an item"))
        self.setMinimumWidth(420)
        f = QFormLayout(self)
        from PySide6.QtWidgets import QCompleter
        self.ids = {}
        for i in sorted(gamelang._names):
            self.ids.setdefault(gamelang.name(i), i)
        self.q = QLineEdit()
        self.q.setPlaceholderText(_tr("Name or id, like diamond_sword"))
        c = QCompleter(sorted([*self.ids, *(i.removeprefix("minecraft:") for i in self.ids.values())]), self)
        c.setCaseSensitivity(Qt.CaseInsensitive)
        c.setFilterMode(Qt.MatchContains)
        self.q.setCompleter(c)
        self.n = QSpinBox()
        self.n.setRange(1, most)
        f.addRow(_tr("Item"), self.q)
        f.addRow(_tr("Amount"), self.n)
        lb = QLabel(_tr("Minecraft throws away items whose id does not exist in the version of the world."))
        lb.setWordWrap(True)
        lb.setObjectName("muted")
        f.addRow(lb)
        bb = QDialogButtonBox()
        bb.addButton(_tr("Cancel"), QDialogButtonBox.RejectRole)
        self.ok = bb.addButton(_tr("Add"), QDialogButtonBox.AcceptRole)
        self.ok.setDefault(True)
        self.ok.setEnabled(False)
        self.q.textChanged.connect(lambda t: self.ok.setEnabled(bool(t.strip())))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def item_id(self):
        t = self.q.text().strip()
        low = {k.lower(): v for k, v in self.ids.items()}
        return low.get(t.lower(), t.lower().replace(" ", "_"))


class WorldsPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.refs, self.ref, self.world, self.people, self.extra = win, [], None, None, [], []
        self.asked, self.want = 0, None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack)
        self.stack.addWidget(empty_page("globe", _tr("Your worlds show up here"), _tr("The ones from your instances and from your servers. Play one first, or open the folder of a world."), ((_tr("Open a folder…"), "folder-open", self.pick_folder),)))
        split = QSplitter()
        split.setHandleWidth(1)
        left = QFrame()
        left.setObjectName("subside")
        left.setFixedWidth(232)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(6, 10, 6, 8)
        t = QLabel(_tr("Your worlds").upper())
        t.setObjectName("group")
        ll.addWidget(t)
        self.list = QListWidget()
        self.list.setObjectName("navlist")
        self.list.setIconSize(QSize(18, 18))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        ll.addWidget(self.list, 1)
        b = icons.put(QPushButton(_tr("Open a folder…")), "folder-open")
        b.clicked.connect(lambda: self.pick_folder())
        ll.addWidget(b)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(14, 12, 14, 10)
        self.h_name, self.h_info = QLabel(""), QLabel("")
        self.h_name.setObjectName("title")
        self.h_info.setObjectName("muted")
        self.h_name.setTextFormat(Qt.PlainText)
        rl.addWidget(self.h_name)
        rl.addWidget(self.h_info)
        self.tabs = QTabWidget()
        self.find_tab, self.map, self.edit = FindTab(self), MapTab(self), EditTab(self)
        from .ui_nbt import NbtTab
        from .ui_progress import AdvancementsTab, StatsTab
        self.goals, self.stats = AdvancementsTab(self), StatsTab(self)
        self.nbt = NbtTab(self)
        for w, text in ((self.find_tab, _tr("Find items")), (self.map, _tr("Map")), (self.edit, _tr("Edit")), (self.goals, _tr("Advancements")), (self.stats, _tr("Statistics")), (self.nbt, _tr("NBT"))):
            self.tabs.addTab(w, text)
        tab_icons(self.tabs, "search", "map", "pencil", "trophy", "chart-column", "braces")
        rl.addWidget(self.tabs, 1)
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([232, 788])
        self.stack.addWidget(split)
        self.list.currentRowChanged.connect(self.choose)

    def say(self, text):
        self.win.statusBar().showMessage(text, 8000)

    def showEvent(self, e):
        super().showEvent(e)
        self.reload(keep=True)

    def player_names(self):
        out = {}
        for a in self.win.accounts.list:
            h = str(a.uuid).replace("-", "").lower()
            if len(h) == 32:
                out["-".join((h[:8], h[8:12], h[12:16], h[16:20], h[20:]))] = a.name
        return out

    def reload(self, keep=False, want=None):
        """Looks for the worlds again. want: folder to open when the list is ready"""
        self.asked += 1  # two searches can end out of order: only the last one counts, with the last folder asked for
        self.want = want or self.want
        run_async(all_worlds, lambda refs, n=self.asked: self.got_worlds(refs) if n == self.asked else None, None, list(self.win.instances), list(self.win.sv.servers))
        run_async(gamelang.load)

    def got_worlds(self, refs):
        want, self.want = self.want, None
        self.refs = refs + [x for x in self.extra if x.path not in [r.path for r in refs] and (x.path / "level.dat").is_file()]
        self.stack.setCurrentIndex(1 if self.refs else 0)
        now = want or (self.ref and self.ref.path)
        self.list.blockSignals(True)
        self.list.clear()
        for r in self.refs:
            it = QListWidgetItem(icons.icon("server" if r.server else "globe"), r.name + "\n" + " · ".join(x for x in (r.owner, r.version) if x))
            it.setToolTip(str(r.path))
            self.list.addItem(it)
        row = next((n for n, r in enumerate(self.refs) if now and r.path == Path(now)), 0 if self.refs else -1)
        self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        if row >= 0 and (not self.ref or self.refs[row].path != self.ref.path):
            self.choose(row)
        elif row >= 0:
            self.ref = self.refs[row]
            self.open_world()
        elif not self.refs:
            self.ref = self.world = None

    def open_world(self):
        """Reads the settings and the players again, without losing what the tabs show."""
        r = self.ref
        try:
            self.world = W.World(r.path)
            self.people = self.world.players(self.player_names())
            bad = ""
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.world, self.people, bad = None, [], _tr("This world could not be opened: {}").format(err_text(e))
        self.h_name.setText(r.name)
        self.h_info.setText(bad or " · ".join(x for x in (r.owner, r.version and "Minecraft " + r.version, worldfiles.ago(r.played), _tr("{} player(s)").format(len(self.people)) if self.people else "") if x))
        self.tabs.setEnabled(not bad)

    def choose(self, row):
        if not 0 <= row < len(self.refs):
            return
        if self.edit.todo and self.ref and self.refs[row].path != self.ref.path and QMessageBox.question(
                self, _tr("Edit"), _tr("There are changes not saved in “{}”. Leave them behind?").format(self.ref.name)) != QMessageBox.Yes:
            self.list.blockSignals(True)
            self.list.setCurrentRow(next((n for n, r in enumerate(self.refs) if r.path == self.ref.path), 0))
            self.list.blockSignals(False)
            return
        if self.ref and self.refs[row].path != self.ref.path and not self.nbt.sure():
            self.list.blockSignals(True)
            self.list.setCurrentRow(next((n for n, r in enumerate(self.refs) if r.path == self.ref.path), 0))
            self.list.blockSignals(False)
            return
        self.ref = self.refs[row]
        self.open_world()
        for t in (self.find_tab, self.map, self.edit, self.goals, self.stats, self.nbt):
            t.new_world()

    def open_path(self, path, tab=None):
        """Used by the other pages."""
        self.win.show_page(9)
        if tab is not None:
            self.tabs.setCurrentIndex(tab)
        self.reload(want=Path(path))

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, _tr("Folder of a world"), str(Path.home()))
        if not d:
            return
        d = Path(d)
        if not (d / "level.dat").is_file():
            return QMessageBox.information(self, _tr("Worlds"), _tr("This folder has no level.dat, so it is not a Minecraft world."))
        w = worldfiles.world_info(d)
        self.extra.append(Ref(d, w.name, d.parent.name, None, w.last_played, w.version))
        self.reload(want=d)
