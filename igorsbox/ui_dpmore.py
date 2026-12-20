"""The forms of the 3.2.0 creators: enchantment, villager trades, dialog, structure and biome. The logic is in dpmore.py."""
from pathlib import Path

from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QCheckBox, QColorDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from .i18n import _tr
from . import cmdtree, dpmore as M
from .ui import err_text, run_async
from .ui_dpcreators import COLORS, STAR, Creator, RowTable, combo, id_edit, num


def again():
    """New registries are only read when the world opens; the live test already does it by itself."""
    return _tr("To see it, leave the world and enter again (the live test does this by itself).")


class HexEdit(QLineEdit):
    """A #RRGGBB with a little square that opens the colour picker. Empty = leave as it is."""

    def __init__(self, hint=""):
        super().__init__()
        self.setPlaceholderText(hint or _tr("as it is"))
        self.swatch = self.addAction(QIcon(), QLineEdit.TrailingPosition)
        self.swatch.setToolTip(_tr("Pick a colour"))
        self.swatch.triggered.connect(self.pick)
        self.textChanged.connect(lambda _t: self.paint_swatch())
        self.paint_swatch()

    def color(self):
        t = "#" + self.text().strip().lstrip("#")
        return QColor(t) if len(t) == 7 and QColor(t).isValid() else None

    def paint_swatch(self):
        pm = QPixmap(16, 16)
        pm.fill(self.color() or QColor("#808080"))
        self.swatch.setIcon(QIcon(pm))

    def pick(self):
        c = QColorDialog.getColor(self.color() or QColor("#78a7ff"), self, _tr("Pick a colour"), QColorDialog.DontUseNativeDialog)
        if c.isValid():
            self.setText(c.name())


class EnchantmentCreator(Creator):
    TITLE = _tr("New enchantment")

    def build_form(self):
        self.label = self.add(_tr("Name"), QLineEdit())
        self.label.setPlaceholderText(_tr("e.g. Frost"))
        self.label.textChanged.connect(self.name_changed)
        self.color = self.add(_tr("Name colour"), combo({"": _tr("Like the other enchantments"), **COLORS}))
        self.goes = self.add(_tr("Goes on"), combo(M.ITEMS))
        self.levels = self.add(_tr("Highest level"), num(1, 255, 3))
        self.rarity = self.add(_tr("How often it shows up"), combo(M.RARITY, "5"))
        self.table_on = self.add("", QCheckBox(_tr("Can come in the enchanting table")))
        self.table_on.setChecked(True)
        self.trade_on = self.add("", QCheckBox(_tr("Can come in chests and from librarians")))
        words = list(self.effects) + list(self.page.engine.project.ids["function"])
        self.does = RowTable([("kind", _tr("What it does"), lambda: combo(M.EFFECTS)), ("power", _tr("Power"), lambda: num(0.1, 1000.0, 2.0)),
                              ("value", _tr("Effect or function"), lambda: id_edit(words, "", _tr("when needed")))], self.touch, 190)
        self.does.table.setColumnWidth(1, 90)
        self.does.table.setColumnWidth(2, 170)
        self.form.addRow(self.does)
        self.note(_tr("Power is for level I, and each level adds the same amount again. “Effect or function” is only used by “Puts an effect” and “Runs a function”. "
                      "For effects, power is the time in seconds and the level of the effect goes up with the level of the enchantment."))
        self.does.add_row(kind="damage")

    def make(self):
        M.need(self.version, M.ENCHANT_FILES, _tr("Enchantments"), "1.21")
        ns, fid = self.ident()
        e = {"id": fid, "name": self.label.text(), "color": self.color.currentData(), "items": self.goes.currentData(), "levels": self.levels.value(),
             "rarity": self.rarity.currentData(), "effects": self.does.rows()}
        return M.enchantment_files(e, ns, self.version, self.root, self.table_on.isChecked(), self.trade_on.isChecked())

    def usage(self):
        return _tr("For the book: /function {}").format(f"{self.ns.currentText()}:book/{self.fid.text()}") + " " + again()


class TradeCreator(Creator):
    TITLE = _tr("New villager trades")

    def build_form(self):
        own = {"own": _tr("A villager of mine, with only these trades")}
        everyone = {"all": _tr("Every villager of a profession")}
        self.where = self.add(_tr("Who sells"), combo({**own, **everyone} if self.version >= M.TRADE_FILES else own))
        self.where.currentIndexChanged.connect(lambda _i: self.show_rows())
        self.label = self.add(_tr("Name"), QLineEdit())
        self.label.setPlaceholderText(_tr("e.g. Merchant"))
        self.label.textChanged.connect(self.name_changed)
        self.prof = self.add(_tr("Profession"), combo(M.PROFESSIONS))
        self.level = self.add(_tr("From which level"), num(1, 5, 1))
        self.still = self.add("", QCheckBox(_tr("Stays still in its place")))
        self.still.setChecked(True)
        words = self.drop_words()

        def item(hint):
            return lambda: id_edit(words, "", hint)

        self.deals = RowTable([("want", _tr("Asks"), item("emerald")), ("want_n", _tr("Qty"), lambda: num(1, 99, 1)), ("want2", _tr("And also"), item(_tr("optional"))), ("want2_n", _tr("Qty"), lambda: num(1, 99, 1)),
                               ("give", _tr("Gives"), item("diamond")), ("give_n", _tr("Qty"), lambda: num(1, 99, 1)), ("uses", _tr("Uses"), lambda: num(1, 9999, 12)), ("xp", _tr("XP"), lambda: num(0, 100, 2))], self.touch, 220)
        t = self.deals.table
        for c in (0, 2, 4):
            t.horizontalHeader().setSectionResizeMode(c, t.horizontalHeader().ResizeMode.Stretch)
        for c in (1, 3, 5, 6, 7):
            t.setColumnWidth(c, 66)
        self.form.addRow(self.deals)
        self.note(_tr("Items made with “New item” show up with a ★."))
        self.hint = QLabel("")
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        self.form.addRow("", self.hint)
        self.resize(1180, 700)
        self.deals.add_row(want="emerald")
        self.show_rows()

    def show_rows(self):
        mine = self.where.currentData() == "own"
        self.form.setRowVisible(self.level, not mine)
        self.form.setRowVisible(self.still, mine)
        self.hint.setText(_tr("The villager is invulnerable and does not disappear.") if mine else
                          _tr("These trades join the ones of the game: each new villager draws some of them. Villagers that already have trades keep theirs."))

    def make(self):
        ns, fid = self.ident()
        return M.trade_files({"id": fid, "where": self.where.currentData(), "profession": self.prof.currentData(), "level": self.level.value(), "name": self.label.text(),
                              "still": self.still.isChecked(), "trades": self.deals.rows()}, ns, self.version, self.root, STAR)

    def usage(self):
        if self.where.currentData() == "all":
            return again()
        return _tr("In the game: /function {}").format(f"{self.ns.currentText()}:merchant/{self.fid.text()}")


class DialogCreator(Creator):
    TITLE = _tr("New dialog")

    def build_form(self):
        self.label = self.add(_tr("Title"), QLineEdit())
        self.label.setPlaceholderText(_tr("e.g. Welcome!"))
        self.label.textChanged.connect(self.name_changed)
        self.lines = QPlainTextEdit()
        self.lines.setMaximumHeight(110)
        self.add(_tr("Text (one paragraph per line)"), self.lines)
        self.columns = self.add(_tr("Buttons per row"), num(1, 4, 1))
        words = list(self.page.engine.project.ids["function"])
        self.buttons = RowTable([("label", _tr("Button"), QLineEdit), ("kind", _tr("What it does"), lambda: combo(M.BUTTONS)),
                                 ("value", _tr("Function, site or text"), lambda: id_edit(words, "", _tr("when needed")))], self.touch, 200)
        self.buttons.table.setColumnWidth(1, 160)
        self.buttons.table.setColumnWidth(2, 210)
        self.form.addRow(self.buttons)
        self.pause = self.add("", QCheckBox(_tr("Also show it in the pause menu (Esc)")))
        self.note(_tr("The buttons work for everybody, not only for operators. “Buttons per row” counts from three buttons on."))
        self.buttons.add_row(label="OK", kind="close")

    def make(self):
        M.need(self.version, M.DIALOGS, _tr("Dialogs"), "1.21.6")
        ns, fid = self.ident()
        return M.dialog_files({"id": fid, "title": self.label.text(), "lines": self.lines.toPlainText().splitlines(), "columns": self.columns.value(), "buttons": self.buttons.rows()},
                              ns, self.version, self.root, self.pause.isChecked())

    def usage(self):
        return _tr("In the game: /function {}").format(f"{self.ns.currentText()}:dialog/{self.fid.text()}/open") + " " + again()


class StructureCreator(Creator):
    TITLE = _tr("New structure")

    def build_form(self):
        self.blobs = []
        self.note(_tr("Build something in the game, save it with a structure block and choose the .nbt file here (it stays in the folder of the world, in “generated”). With more than one, a different one appears each time."))
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setMaximumHeight(90)
        pick, drop = QPushButton(_tr("Choose files…")), QPushButton(_tr("Remove"))
        for b, fn in ((pick, self.pick), (drop, self.drop)):
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, fn=fn: fn())
        row = QHBoxLayout()
        row.addWidget(pick)
        row.addWidget(drop)
        row.addStretch()
        bl.addWidget(self.list)
        bl.addLayout(row)
        self.form.addRow(_tr("What I built"), box)
        biomes = {f"{i}": _tr("Biome {}").format(i) for i in self.page.engine.project.ids["biome"]}
        self.place = self.add(_tr("Where"), combo({**M.PLACES, **biomes}))
        self.often = self.add(_tr("How often"), combo(M.HOW_OFTEN, "40"))
        self.under = self.add("", QCheckBox(_tr("Underground")))
        self.low = self.add(_tr("Lowest height"), num(-64, 300, -30))
        self.high = self.add(_tr("Highest height"), num(-64, 300, 20))
        self.air = self.add("", QCheckBox(_tr("The empty part of my build also digs the ground")))
        self.under.toggled.connect(self.dig)
        self.note(_tr("It appears in land that nobody visited yet. Worlds with new structures may show the notice about experimental settings."))
        self.dig(False)

    def dig(self, under):
        for w in (self.low, self.high):
            self.form.setRowVisible(w, under)
        self.air.setChecked(under)

    def pick(self):
        files, _f = QFileDialog.getOpenFileNames(self, _tr("Choose files…"), "", _tr("Structures (*.nbt)"))
        self.add_files(files)

    def add_files(self, files):
        for f in files:
            try:
                size, version, blob = M.read_structure(f)
            except (OSError, ValueError) as e:
                self.msg.setText(err_text(e))
                return
            if max(size) > 48 * 2:
                self.msg.setText(_tr("{} is too big.").format(Path(f).name))
                return
            self.blobs.append(blob)
            self.list.addItem(f"{Path(f).name}   {size[0]} × {size[1]} × {size[2]}")
            self.name_changed(Path(f).stem)

    def drop(self):
        i = self.list.currentRow()
        if i >= 0:
            self.list.takeItem(i)
            self.blobs.pop(i)
            self.touch()

    def make(self):
        if not self.blobs:
            raise ValueError(_tr("Choose the .nbt file that the structure block saved."))
        ns, fid = self.ident()
        return M.structure_files({"id": fid, "biomes": [self.place.currentData()], "spacing": self.often.currentData(), "under": self.under.isChecked(), "low": self.low.value(),
                                  "high": self.high.value(), "air": self.air.isChecked()}, ns, self.version, self.blobs)

    def usage(self):
        return _tr("To find it: /locate structure {}").format(f"{self.ns.currentText()}:{self.fid.text()}") + " " + again()


class BiomeCreator(Creator):
    TITLE = _tr("New biome")

    def build_form(self):
        self.bases, self.waiting = {}, ""
        self.label = self.add(_tr("Name"), QLineEdit())
        self.label.setPlaceholderText(_tr("e.g. Red forest"))
        self.label.textChanged.connect(self.name_changed)
        self.base = self.add(_tr("Starts from"), combo({b: b.replace("_", " ").capitalize() for b in M.BIOME_BASES}))
        self.hexes = {k: self.add(t, HexEdit()) for k, t in (("sky", _tr("Sky colour")), ("fog", _tr("Fog colour")), ("water", _tr("Water colour")), ("grass", _tr("Grass colour")), ("foliage", _tr("Leaves colour")))}
        self.weather = self.add(_tr("Weather"), combo({"": _tr("As it is"), "rain": _tr("Rain"), "snow": _tr("Snow"), "dry": _tr("Never rains")}))
        mobs = list(self.mobs)
        self.spawn = RowTable([("mob", _tr("Mob"), lambda: id_edit(mobs, "", "panda")), ("group", _tr("Kind"), lambda: combo(M.GROUPS, "creature")), ("weight", _tr("Weight"), lambda: num(1, 1000, 20)),
                               ("min", _tr("Min"), lambda: num(1, 16, 1)), ("max", _tr("Max"), lambda: num(1, 16, 3))], self.touch, 150)
        for c, w in ((1, 140), (2, 80), (3, 60), (4, 60)):
            self.spawn.table.setColumnWidth(c, w)
        self.form.addRow(QLabel(_tr("Mobs that appear")))
        self.form.addRow(self.spawn)
        self.only = self.add("", QCheckBox(_tr("Only the mobs of this list")))
        self.world = self.add("", QCheckBox(_tr("Also make a world that is only this biome")))
        self.world.setChecked(True)
        self.gen = self.add(_tr("Land of that world"), combo(M.GENERATORS))
        self.world.toggled.connect(lambda on: self.form.setRowVisible(self.gen, on))
        self.note(_tr("The trees, ores and caves are the ones of the biome it starts from. Worlds with new biomes may show the notice about experimental settings."))

    def got(self, name, base):
        self.bases[name] = base
        self.waiting = ""
        self.touch()

    def failed(self, e):
        self.waiting = ""
        self.msg.setText(_tr("Could not download the biome of the game: {}").format(err_text(e)))

    def make(self):
        ns, fid = self.ident()
        name = self.base.currentData()
        if name not in self.bases:
            if self.waiting != name:
                self.waiting, fmt = name, self.version
                run_async(lambda: M.biome_base(cmdtree.resolve_version(fmt), name), lambda b: self.got(name, b), self.failed)
            raise ValueError(_tr("Downloading the biome of the game…"))
        wet = self.weather.currentData()
        b = {"id": fid, **{k: e.text() for k, e in self.hexes.items()}, "temperature": {"rain": 0.8, "snow": 0.0, "dry": 2.0}.get(wet), "rain": None if not wet else wet != "dry",
             "only_mine": self.only.isChecked(), "mobs": self.spawn.rows(), "world": self.world.isChecked(), "generator": self.gen.currentData()}
        return M.biome_files(b, self.bases[name], ns, self.version)

    def usage(self):
        what = "go" if self.world.isChecked() else "paint"
        return _tr("In the game: /function {}").format(f"{self.ns.currentText()}:{what}/{self.fid.text()}") + " " + again()


MORE = (EnchantmentCreator, TradeCreator, DialogCreator, StructureCreator, BiomeCreator)
