"""Datapack creators with forms (recipe, loot, advancement, item, boss) and the one-click test."""
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QCompleter, QDoubleSpinBox, QFormLayout, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox,
                               QSplitter, QTableWidget, QTabWidget, QVBoxLayout, QWidget)

from .i18n import _tr
from . import feats, datapacks as dp, dpbuild as B, dptest
from .core import Cancelled
from .ui import EscDialog, TallRows, err_text, run_async
from .ui_extras import run_job

COLORS = {"white": _tr("White"), "red": _tr("Red"), "gold": _tr("Gold"), "yellow": _tr("Yellow"), "green": _tr("Green"), "aqua": _tr("Aqua"),
          "blue": _tr("Blue"), "light_purple": _tr("Pink"), "dark_purple": _tr("Purple"), "dark_red": _tr("Dark red"), "gray": _tr("Gray")}
BARS = {"red": _tr("Red"), "purple": _tr("Purple"), "blue": _tr("Blue"), "green": _tr("Green"), "yellow": _tr("Yellow"), "pink": _tr("Pink"), "white": _tr("White")}
STAR = "★ "  # marks a custom item of this datapack (its loot table)


def combo(table, value=None):
    c = QComboBox()
    for k, v in table.items():
        c.addItem(v, k)
    if value is not None:
        c.setCurrentIndex(max(0, c.findData(value)))
    return c


def num(lo, hi, val, step=1, suffix="", special=None):
    n = QDoubleSpinBox() if isinstance(val, float) else QSpinBox()
    n.setRange(lo, hi)
    n.setSingleStep(step)
    if suffix:
        n.setSuffix(suffix)
    if special:
        n.setSpecialValueText(special)
    n.setValue(val)
    return n


def id_edit(words, value="", hint=""):
    e = QLineEdit(value)
    e.setPlaceholderText(hint)
    c = QCompleter([w.removeprefix("minecraft:") for w in words], e)
    c.setFilterMode(Qt.MatchContains)
    c.setCaseSensitivity(Qt.CaseInsensitive)
    e.setCompleter(c)
    return e


def value_of(w):
    if isinstance(w, QComboBox):
        return w.currentData()
    if isinstance(w, (QSpinBox, QDoubleSpinBox)):
        return w.value()
    if isinstance(w, QCheckBox):
        return w.isChecked()
    return w.text().strip()


class RowTable(QWidget):
    """Editable rows. columns: [(key, title, factory)]; on_change is called after every edit."""

    def __init__(self, columns, on_change, height=150):
        super().__init__()
        self.columns, self.on_change = columns, on_change
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels([c[1] for c in columns])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setMinimumHeight(height)
        add, rem = QPushButton(_tr("Add row")), QPushButton(_tr("Remove row"))
        for b in (add, rem):
            b.setAutoDefault(False)
        add.clicked.connect(lambda: self.add_row())
        rem.clicked.connect(lambda: self.remove_row())
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(rem)
        row.addStretch()
        lay.addWidget(self.table)
        lay.addLayout(row)

    def add_row(self, **values):
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, (key, _title, factory) in enumerate(self.columns):
            w = factory()
            if key in values:
                v = values[key]
                if isinstance(w, QComboBox):
                    w.setCurrentIndex(max(0, w.findData(v)))
                elif isinstance(w, QLineEdit):
                    w.setText(str(v))
                else:
                    w.setValue(v)
            watch(w, self.on_change)
            self.table.setCellWidget(r, c, w)
        self.on_change()

    def remove_row(self):
        r = self.table.currentRow()
        self.table.removeRow(r if r >= 0 else self.table.rowCount() - 1)
        self.on_change()

    def rows(self):
        return [{k: value_of(self.table.cellWidget(r, c)) for c, (k, _t, _f) in enumerate(self.columns)} for r in range(self.table.rowCount())]


def watch(w, fn):
    if isinstance(w, QComboBox):
        w.currentIndexChanged.connect(lambda _v: fn())
    elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
        w.valueChanged.connect(lambda _v: fn())
    elif isinstance(w, QCheckBox):
        w.toggled.connect(lambda _v: fn())
    elif isinstance(w, QPlainTextEdit):
        w.textChanged.connect(lambda: fn())
    elif isinstance(w, QLineEdit):
        w.textChanged.connect(lambda _v: fn())


class Creator(EscDialog):
    """Base window: a form on the left, the generated files on the right. Subclasses fill the form and implement make()."""
    TITLE, NAME_HINT = "", ""

    def __init__(self, page):
        super().__init__(page)
        self.page, self.root, self.version = page, page.root, page.fmt()
        self.files, self.load_ids, self.tick_ids, self.auto_id = {}, [], [], True
        reg = page.engine.registry
        self.items, self.mobs = reg.ids("item"), reg.ids("entity_type")
        self.effects, self.enchants = reg.ids("mob_effect"), reg.ids("enchantment")
        self.setWindowTitle(self.TITLE)
        self.resize(1080, 700)
        lay = QVBoxLayout(self)
        split = QSplitter()
        holder = QWidget()
        self.form = QFormLayout(holder)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(holder)
        right = QWidget()
        rl = QVBoxLayout(right)
        self.which = QComboBox()
        self.which.currentIndexChanged.connect(lambda _i: self.show_file())
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setLineWrapMode(QPlainTextEdit.NoWrap)
        rl.addWidget(QLabel(_tr("Files that will be created")))
        rl.addWidget(self.which)
        rl.addWidget(self.preview, 1)
        split.addWidget(area)
        split.addWidget(right)
        split.setSizes([640, 440])
        lay.addWidget(split, 1)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        self.save_btn = QPushButton(_tr("Create in the datapack"))
        self.save_btn.setDefault(True)
        self.save_btn.setMinimumWidth(self.save_btn.fontMetrics().horizontalAdvance(self.save_btn.text()) + 64)
        self.save_btn.clicked.connect(self.save_files)
        close = QPushButton(_tr("Close"))
        close.setAutoDefault(False)
        close.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.msg, 1)
        row.addWidget(self.save_btn)
        row.addWidget(close)
        lay.addLayout(row)
        self.ns = QComboBox()
        self.ns.setEditable(True)
        names = [n for n in dp.namespaces(self.root) if n != "minecraft"]
        own = dp.detect_namespace(self.root)
        self.ns.addItems(([own] if own else []) + [n for n in names if n != own] or [B.slug(self.root.name) or "pack"])
        self.fid = QLineEdit()
        self.fid.textEdited.connect(self.id_typed)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.rebuild)
        self.build_form()
        self.form.insertRow(0, _tr("Namespace"), self.ns)
        self.form.insertRow(1, _tr("File name (id)"), self.fid)
        self.ns.currentTextChanged.connect(lambda _t: self.touch())
        self.rebuild()

    def touch(self):
        self.timer.start()

    def id_typed(self, text):
        self.auto_id = not text
        self.touch()

    def name_changed(self, text):
        if self.auto_id:
            self.fid.setText(B.slug(text))
        self.touch()

    def add(self, label, w):
        watch(w, self.touch)
        self.form.addRow(label, w)
        return w

    def note(self, text):
        lb = QLabel(text)
        lb.setObjectName("muted")
        lb.setWordWrap(True)
        self.form.addRow("", lb)

    def custom_items(self):
        """Items made by the item creator in this datapack: their loot tables."""
        out = []
        for n in dp.namespaces(self.root):
            base = self.root / "data" / n / dp.folder("loot_table", self.version) / "items"
            out += [f"{STAR}{n}:items/{f.stem}" for f in sorted(base.glob("*.json"))] if base.is_dir() else []
        return out

    def drop_words(self):
        return self.custom_items() + list(self.items)

    @staticmethod
    def drop_rows(rows):
        out = []
        for r in rows:
            name = r.pop("item")
            if name:
                out.append({**r, **({"table": name[len(STAR):]} if name.startswith(STAR) else {"item": name})})
        return out

    def drop_columns(self, weight=False):
        words = self.drop_words()
        cols = [("item", _tr("Item"), lambda: id_edit(words, "", "diamond")), ("min", _tr("Min"), lambda: num(1, 64, 1)), ("max", _tr("Max"), lambda: num(1, 64, 1)),
                ("chance", _tr("Chance"), lambda: num(0.1, 100.0, 100.0, 5, " %"))]
        return cols + ([("weight", _tr("Weight"), lambda: num(1, 1000, 1))] if weight else [])

    def ident(self):
        ns, fid = self.ns.currentText().strip(), self.fid.text().strip()
        if not fid:
            raise ValueError(_tr("Give it a name."))
        dp.check_names(ns, fid)
        return ns, fid

    def one(self, kind, obj):
        ns, fid = self.ident()
        return {dp.rel_path(kind, ns, fid, self.version): B.dump(obj)}, [], []

    def rebuild(self):
        keep = self.which.currentText()
        try:
            self.files, self.load_ids, self.tick_ids = self.make()
            self.msg.setText("")
        except ValueError as e:
            self.files = {}
            self.msg.setText(str(e))
        self.save_btn.setEnabled(bool(self.files))
        self.which.blockSignals(True)
        self.which.clear()
        self.which.addItems(list(self.files))
        self.which.setCurrentIndex(max(0, self.which.findText(keep)))
        self.which.blockSignals(False)
        self.show_file()

    def show_file(self):
        t = self.files.get(self.which.currentText(), "")
        self.preview.setPlainText(_tr("(a file of the game, {} KB)").format(max(1, len(t) // 1024)) if isinstance(t, bytes) else t)

    def save_files(self):
        self.rebuild()
        if not self.files or not self.page.save_all():
            return
        old = B.existing(self.root, self.files)
        if old and QMessageBox.question(self, self.TITLE, _tr("These files already exist and will be replaced:\n\n{}\n\nReplace them?").format("\n".join(old[:12]) + ("\n…" if len(old) > 12 else ""))) != QMessageBox.Yes:
            return
        try:
            B.write(self.root, self.version, self.files, self.load_ids, self.tick_ids)
        except (OSError, ValueError) as e:
            return QMessageBox.warning(self, self.TITLE, err_text(e))
        self.page.reload_open_tabs()
        self.page.reload_tree()
        self.page.engine.set_root(self.root)
        self.page.open_file(self.root / next(r for r, t in self.files.items() if not isinstance(t, bytes)))
        self.page.after_save()
        self.msg.setText(_tr("Created {} file(s).").format(len(self.files)) + " " + self.usage())

    def usage(self):
        return _tr("Use the Test button to check it in a real Minecraft server.")


class RecipeCreator(Creator):
    TITLE = _tr("New recipe")

    def build_form(self):
        self.kind = self.add(_tr("Where"), combo(B.RECIPES))
        self.kind.currentIndexChanged.connect(lambda _i: self.show_cells())
        grid = QWidget()
        g = QGridLayout(grid)
        g.setContentsMargins(0, 0, 0, 0)
        self.cells = []
        for i in range(9):
            c = id_edit(self.items)
            watch(c, self.touch)
            self.cells.append(c)
            g.addWidget(c, i // 3, i % 3)
        self.form.addRow(_tr("Ingredients"), grid)
        self.note(_tr("Leave empty slots empty. A # means any item of a group: #planks is any wood plank."))
        self.out = self.add(_tr("Result"), id_edit(self.items))
        self.out.textChanged.connect(self.name_changed)
        self.count = self.add(_tr("Amount"), num(1, 64, 1))
        self.xp = self.add(_tr("Experience"), num(0.0, 100.0, 0.0, 0.1))
        self.secs = self.add(_tr("Time"), num(0, 600, 0, 1, " s", _tr("Default")))
        self.show_cells()

    def show_cells(self):
        k = self.kind.currentData()
        cook = k in B.COOK_TIME
        for i, c in enumerate(self.cells):
            c.setVisible(k in ("shaped", "shapeless") or i == 0)
        for w, on in ((self.count, not cook), (self.xp, cook), (self.secs, cook)):
            self.form.setRowVisible(w, on)

    def make(self):
        k = self.kind.currentData()
        cells = [c.text() for c in self.cells]
        return self.one("recipe", B.recipe(k, cells if k in ("shaped", "shapeless") else cells[:1], self.out.text(), self.count.value(), self.version,
                                           self.xp.value(), self.secs.value() * 20))


class LootCreator(Creator):
    TITLE = _tr("New loot table")

    def build_form(self):
        self.kind = self.add(_tr("Used for"), combo(B.LOOT_TYPES, "entity"))
        self.mode = self.add(_tr("How it draws"), combo({"each": _tr("Each item has its own chance"), "one": _tr("Draws items by weight")}))
        self.rolls = self.add(_tr("Draws"), num(1, 100, 1))
        self.killed = self.add("", QCheckBox(_tr("Only when a player killed it")))
        self.rows = RowTable(self.drop_columns(True), self.touch, 220)
        self.form.addRow(_tr("Items"), self.rows)
        self.rows.add_row(item="diamond")
        self.fid.setText("loot")
        self.note(_tr("With weights, an item of weight 3 comes out three times as often as one of weight 1. To replace the drops of a normal mob, use the namespace minecraft and the name entities/zombie."))

    def make(self):
        each = self.mode.currentData() == "each"
        self.form.setRowVisible(self.rolls, not each)
        self.form.setRowVisible(self.killed, self.kind.currentData() == "entity")
        self.rows.table.setColumnHidden(3, not each)
        self.rows.table.setColumnHidden(4, each)
        return self.one("loot_table", B.loot_table(self.drop_rows(self.rows.rows()), self.version, self.kind.currentData(), each, self.rolls.value(), self.killed.isChecked()))


class AdvancementCreator(Creator):
    TITLE = _tr("New advancement")

    def build_form(self):
        self.head = self.add(_tr("Title"), QLineEdit())
        self.head.textChanged.connect(self.name_changed)
        self.desc = self.add(_tr("Description"), QLineEdit())
        self.icon = self.add(_tr("Icon"), id_edit(self.items, "diamond"))
        self.frame = self.add(_tr("Frame"), combo({"task": _tr("Normal"), "goal": _tr("Goal (rounded)"), "challenge": _tr("Challenge (purple, with sound)")}))
        self.trig = self.add(_tr("Given when"), combo(B.TRIGGERS))
        self.target = self.add(_tr("Item or mob"), QLineEdit("diamond"))
        self.trig.currentIndexChanged.connect(lambda _i: self.new_target())
        proj = getattr(self.page.engine, "project", None)
        self.parent_adv = self.add(_tr("Comes after"), id_edit(proj.ids["advancement"] if proj else [], "", _tr("empty = starts its own tab")))
        self.hidden = self.add("", QCheckBox(_tr("Hidden until it is earned")))
        self.chat = self.add("", QCheckBox(_tr("Announce in chat")))
        self.chat.setChecked(True)
        self.xp = self.add(_tr("Experience reward"), num(0, 100000, 0))
        self.fn = self.add(_tr("Run function"), id_edit(proj.ids["function"] if proj else [], "", _tr("optional")))
        self.new_target()

    def new_target(self):
        t = self.trig.currentData()
        self.form.setRowVisible(self.target, t in ("have_item", "kill", "eat"))
        c = QCompleter([w.removeprefix("minecraft:") for w in (self.mobs if t == "kill" else self.items)], self.target)
        c.setFilterMode(Qt.MatchContains)
        self.target.setCompleter(c)

    def make(self):
        return self.one("advancement", B.advancement(self.head.text(), self.desc.text(), self.icon.text(), self.trig.currentData(), self.target.text(), self.version,
                                                     self.frame.currentData(), self.parent_adv.text(), self.hidden.isChecked(), self.chat.isChecked(), self.xp.value(), self.fn.text()))


class ItemCreator(Creator):
    TITLE = _tr("New item")

    def build_form(self):
        self.label = self.add(_tr("Name"), QLineEdit())
        self.label.textChanged.connect(self.name_changed)
        self.base = self.add(_tr("Made from"), id_edit(self.items, "diamond_sword"))
        self.color = self.add(_tr("Name colour"), combo(COLORS, "gold"))
        self.bold = self.add("", QCheckBox(_tr("Bold name")))
        self.lore = QPlainTextEdit()
        self.lore.setMaximumHeight(80)
        self.add(_tr("Description lines"), self.lore)
        self.damage = self.add(_tr("Attack damage"), num(0.0, 2048.0, 0.0, 1, "", _tr("Default")))
        self.speed = self.add(_tr("Attacks per second"), num(0.0, 20.0, 0.0, 0.1, "", _tr("Default")))
        self.solid = self.add("", QCheckBox(_tr("Never breaks")))
        self.glint = self.add("", QCheckBox(_tr("Enchanted shine")))
        self.ench = RowTable([("id", _tr("Enchantment"), lambda: id_edit(self.enchants, "", "sharpness")), ("level", _tr("Level"), lambda: num(1, 255, 1))], self.touch, 120)
        self.form.addRow(_tr("Enchantments"), self.ench)
        self.held = RowTable([("id", _tr("Effect"), lambda: id_edit(self.effects, "", "speed")), ("level", _tr("Level"), lambda: num(1, 10, 1))], self.touch, 120)
        self.form.addRow(_tr("Effects while held"), self.held)
        self.note(_tr("Setting only the damage or only the speed removes the other bonus of the original weapon, so set both for weapons."))

    def make(self):
        B.need_components(self.version)
        if not self.label.text().strip():
            raise ValueError(_tr("Give it a name."))
        ns, fid = self.ident()
        spec = {"id": fid, "name": self.label.text().strip(), "base": self.base.text(), "color": self.color.currentData(), "bold": self.bold.isChecked(),
                "lore": self.lore.toPlainText().splitlines(), "damage": self.damage.value(), "speed": self.speed.value(), "unbreakable": self.solid.isChecked(),
                "glint": self.glint.isChecked(), "enchants": {r["id"]: r["level"] for r in self.ench.rows() if r["id"]}, "held": [(r["id"], r["level"]) for r in self.held.rows()]}
        return B.item_files(spec, ns, self.version)

    def usage(self):
        return _tr("In the game: /function {}").format(f"{self.ns.currentText()}:give/{self.fid.text()}")


class BossCreator(Creator):
    TITLE = _tr("New boss")

    def build_form(self):
        self.label = self.add(_tr("Name"), QLineEdit())
        self.label.textChanged.connect(self.name_changed)
        self.mob = self.add(_tr("Based on"), id_edit(self.mobs, "zombie"))
        self.color = self.add(_tr("Name colour"), combo(COLORS, "red"))
        self.bar = self.add(_tr("Health bar colour"), combo(BARS))
        self.health = self.add(_tr("Health"), num(1, 1024, 200, 10))
        self.damage = self.add(_tr("Attack damage"), num(0.0, 2048.0, 10.0, 1, "", _tr("Default")))
        self.armor = self.add(_tr("Armor"), num(0.0, 30.0, 0.0, 1, "", _tr("Default")))
        self.speed = self.add(_tr("Speed"), num(0.0, 2.0, 0.0, 0.05, "", _tr("Default")))
        self.size = self.add(_tr("Size"), num(0.1, 16.0, 1.5, 0.1, "×"))
        self.weapon = self.add(_tr("Weapon"), id_edit(self.items, "", _tr("optional")))
        self.helmet = self.add(_tr("Helmet"), id_edit(self.items, "", _tr("optional (also protects undead from the sun)")))
        self.range = self.add(_tr("Attack range"), num(8, 128, 32, 4, _tr(" blocks")))
        self.speech = self.add(_tr("Message when it appears"), QLineEdit())
        words = list(self.mobs) + list(self.effects)
        self.attacks = RowTable([("kind", _tr("Attack"), lambda: combo(B.ATTACKS)), ("every", _tr("Every"), lambda: num(1, 600, 10, 1, " s")),
                                 ("power", _tr("Power"), lambda: num(1, 100, 3)), ("value", _tr("Mob or effect"), lambda: id_edit(words, "", _tr("default")))], self.touch, 170)
        for c, width in ((1, 80), (2, 70), (3, 120)):
            self.attacks.table.setColumnWidth(c, width)
        self.form.addRow(_tr("Attacks"), self.attacks)
        self.note(_tr("Power is the number of bolts or helpers, the damage of the shockwave, the strength of the effect or the health it heals. “Mob or effect” is used by Summon helpers and Bad effect."))
        self.drops = RowTable(self.drop_columns(), self.touch, 150)
        self.form.addRow(_tr("Drops"), self.drops)
        self.note(_tr("Items made with “New item” show up in the drops with a ★."))
        self.attacks.add_row(kind="lightning")

    def make(self):
        B.need_components(self.version)
        if not self.label.text().strip():
            raise ValueError(_tr("Give it a name."))
        ns, fid = self.ident()
        return B.boss_files({"id": fid, "name": self.label.text().strip(), "color": self.color.currentData(), "entity": self.mob.text(), "health": self.health.value(),
                             "damage": self.damage.value(), "armor": self.armor.value(), "speed": self.speed.value(), "scale": self.size.value(), "weapon": self.weapon.text(),
                             "helmet": self.helmet.text(), "bar": self.bar.currentData(), "range": self.range.value(), "announce": self.speech.text(),
                             "attacks": self.attacks.rows(), "drops": self.drop_rows(self.drops.rows())}, ns, self.version)

    def usage(self):
        return _tr("In the game: /function {}").format(f"{self.ns.currentText()}:boss/{self.fid.text()}/summon")


CREATORS = (RecipeCreator, LootCreator, AdvancementCreator, ItemCreator, BossCreator)


# ---------- test ----------
class TestDialog(EscDialog):
    def __init__(self, page):
        super().__init__(page)
        self.page, self.root, self.result = page, page.root, None
        self.setWindowTitle(_tr("Test datapack"))
        self.resize(760, 600)
        st = page.win.settings
        lay = QVBoxLayout(self)
        info = QLabel(_tr("Starts a real Minecraft server only for this, in a new empty world, with your datapack inside. Then it shows what Minecraft complained about. The world is deleted at the end and nobody can join it from outside."))
        info.setWordWrap(True)
        info.setObjectName("muted")
        f = QFormLayout()
        self.mc = QComboBox()
        f.addRow(_tr("Minecraft version"), self.mc)
        self.eula = QCheckBox(_tr("I agree to the Minecraft EULA"))
        self.eula.setChecked(bool(st["test_eula"]))
        link = QLabel("<a href='https://aka.ms/MinecraftEULA'>" + _tr("Read the Minecraft EULA") + "</a>")
        link.setOpenExternalLinks(True)
        er = QHBoxLayout()
        er.addWidget(self.eula)
        er.addWidget(link)
        er.addStretch()
        f.addRow("", er)
        self.tabs = QTabWidget()
        self.fns = QListWidget()
        for i in dptest.function_ids(self.root, page.fmt()):
            it = QListWidgetItem(i)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked)
            self.fns.addItem(it)
        fw = QWidget()
        fl = QVBoxLayout(fw)
        note = QLabel(_tr("load and tick run by themselves. Tick other functions to run them once. There is no player in the test, so parts that look for players do nothing."))
        note.setWordWrap(True)
        fl.addWidget(note)
        fl.addWidget(self.fns, 1)
        self.problems = QListWidget()
        self.problems.setWordWrap(True)
        self.problems.setItemDelegate(TallRows(self.problems))
        self.problems.itemDoubleClicked.connect(self.open_problem)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.tabs.addTab(fw, _tr("Functions to run"))
        self.tabs.addTab(self.problems, _tr("Result"))
        self.tabs.addTab(self.log, _tr("Full log"))
        self.msg = QLabel(_tr("Loading versions…"))
        self.msg.setWordWrap(True)
        self.go = QPushButton(_tr("Run the test"))
        self.go.setDefault(True)
        self.go.setEnabled(False)
        self.go.clicked.connect(self.start_test)
        clean = QPushButton(_tr("Delete downloaded test servers"))
        clean.setAutoDefault(False)
        clean.clicked.connect(self.clean_up)
        row = QHBoxLayout()
        row.addWidget(self.go)
        row.addStretch()
        row.addWidget(clean)
        lay.addWidget(info)
        lay.addLayout(f)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self.msg)
        lay.addLayout(row)
        run_async(dptest.versions_for, self.got_versions, lambda e: self.msg.setText(err_text(e)), page.fmt())

    def got_versions(self, res):
        same, other = res
        self.mc.addItems(same)
        if same and other:
            self.mc.insertSeparator(self.mc.count())
        for v in other:
            self.mc.addItem(_tr("{} (other pack format)").format(v), v)
        self.msg.setText(_tr("The first time, the server of that version is downloaded (around 50 MB).") if same else
                         _tr("No release uses pack format {}. Pick a version close to it.").format(self.page.fmt()))
        self.go.setEnabled(self.mc.count() > 0)

    def start_test(self):
        if not self.eula.isChecked():
            return self.msg.setText(_tr("To run a Minecraft server you must agree to the Minecraft EULA."))
        if not self.page.save_all():
            return
        st, mc = self.page.win.settings, self.mc.currentData() or self.mc.currentText()
        st["test_eula"] = True
        st.save()
        fns = [self.fns.item(i).text() for i in range(self.fns.count()) if self.fns.item(i).checkState() == Qt.Checked]

        def work(prog):
            java, jar = dptest.prepare(mc, st["java_path"], prog, bool(st["auto_java"]))
            return dptest.run(self.root, mc, java, jar, prog, fns, eula=True)

        def fail(e):
            self.msg.setText(_tr("Cancelled.") if isinstance(e, Cancelled) else err_text(e))

        run_job(self, _tr("Testing in Minecraft {}").format(mc), work, self.show_result, fail)

    def show_result(self, res):
        self.result = res
        self.problems.clear()
        for p in res.problems:
            where = p.file + (f" : {p.line}" if p.line else "") if p.file else _tr("(unknown file)")
            it = QListWidgetItem(f"{'✖' if p.level == 'error' else '⚠'}  {where}\n{p.message}")
            it.setData(Qt.UserRole, (p.file, p.line))
            self.problems.addItem(it)
        for fn, answers in res.outputs:
            text = "\n".join(a for a in answers if "Running function" not in a)
            self.problems.addItem(QListWidgetItem(f"▶  {fn}\n{text or _tr('ran, and Minecraft said nothing')}"))
        self.log.setPlainText(res.log)
        self.log.moveCursor(self.log.textCursor().MoveOperation.End)
        errs = sum(p.level == "error" for p in res.problems)
        if res.blocked:
            self.msg.setText(_tr("✖ These files keep the world from opening in Minecraft {}. Fix them and test again: the functions were not checked yet.").format(res.mc))
        elif errs:
            self.msg.setText(_tr("✖ {} error(s). Double-click one to open the file.").format(errs))
        elif res.problems:
            self.msg.setText(_tr("⚠ It loaded, with {} warning(s).").format(len(res.problems)))
        else:
            self.msg.setText(_tr("✔ Minecraft {} loaded everything without errors.").format(res.mc))
            feats.mark("test_ok")
        self.tabs.setCurrentIndex(1)

    def open_problem(self, it):
        rel, line = it.data(Qt.UserRole) or ("", 0)
        f = self.root / rel if rel else None
        if f and Path(f).is_file():
            self.page.open_file(f)
            if line:
                self.page.goto(line)

    def clean_up(self):
        dptest.clear_cache()
        self.msg.setText(_tr("Deleted. They are downloaded again when needed."))
