"""Calculators page: Nether, anvil order, experience, circles and spheres, stacks."""
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit, QSlider,
                               QSpinBox, QSplitter, QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from .ui_look import dress_buttons, head, tab_icons
from .i18n import _tr
from . import calc

ENCH_NAMES = {
    "aqua_affinity": _tr("Aqua Affinity"), "bane_of_arthropods": _tr("Bane of Arthropods"), "binding_curse": _tr("Curse of Binding"),
    "blast_protection": _tr("Blast Protection"), "breach": _tr("Breach"), "channeling": _tr("Channeling"), "density": _tr("Density"),
    "depth_strider": _tr("Depth Strider"), "efficiency": _tr("Efficiency"), "feather_falling": _tr("Feather Falling"), "fire_aspect": _tr("Fire Aspect"),
    "fire_protection": _tr("Fire Protection"), "flame": _tr("Flame"), "fortune": _tr("Fortune"), "frost_walker": _tr("Frost Walker"), "impaling": _tr("Impaling"),
    "infinity": _tr("Infinity"), "knockback": _tr("Knockback"), "looting": _tr("Looting"), "loyalty": _tr("Loyalty"), "luck_of_the_sea": _tr("Luck of the Sea"),
    "lunge": _tr("Lunge"), "lure": _tr("Lure"), "mending": _tr("Mending"), "multishot": _tr("Multishot"), "piercing": _tr("Piercing"), "power": _tr("Power (bow)"),
    "projectile_protection": _tr("Projectile Protection"), "protection": _tr("Protection"), "punch": _tr("Punch"), "quick_charge": _tr("Quick Charge"),
    "respiration": _tr("Respiration"), "riptide": _tr("Riptide"), "sharpness": _tr("Sharpness"), "silk_touch": _tr("Silk Touch"), "smite": _tr("Smite"),
    "soul_speed": _tr("Soul Speed"), "sweeping_edge": _tr("Sweeping Edge"), "swift_sneak": _tr("Swift Sneak"), "thorns": _tr("Thorns"),
    "unbreaking": _tr("Unbreaking"), "vanishing_curse": _tr("Curse of Vanishing"), "wind_burst": _tr("Wind Burst")}
ITEM_NAMES = {
    "sword": _tr("Sword"), "pickaxe": _tr("Pickaxe"), "axe": _tr("Axe"), "shovel": _tr("Shovel"), "hoe": _tr("Hoe"), "helmet": _tr("Helmet"),
    "chestplate": _tr("Chestplate"), "leggings": _tr("Leggings"), "boots": _tr("Boots"), "bow": _tr("Bow"), "crossbow": _tr("Crossbow"), "trident": _tr("Trident"),
    "mace": _tr("Mace"), "spear": _tr("Spear"), "fishing_rod": _tr("Fishing Rod"), "elytra": _tr("Elytra"), "shears": _tr("Shears"), "shield": _tr("Shield"),
    "flint_and_steel": _tr("Flint and Steel"), "brush": _tr("Brush"), "carrot_on_a_stick": _tr("Carrot on a Stick")}
ROMAN = ["", "I", "II", "III", "IV", "V"]


def spin(lo, hi, val=0):
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setValue(val)
    s.setGroupSeparatorShown(hi > 9999)
    return s


def note(text=""):
    lb = QLabel(text)
    lb.setWordWrap(True)
    lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lb


def hint(text):
    lb = note(text)
    lb.setObjectName("muted")
    return lb


def column(*widgets):
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(16, 16, 16, 16)
    for x in widgets:
        lay.addLayout(x) if hasattr(x, "addRow") or hasattr(x, "addStretch") or isinstance(x, QGridLayout) else lay.addWidget(x)
    return w, lay


class NetherTab(QWidget):
    LIMIT = 30_000_000

    def __init__(self):
        super().__init__()
        self.ox, self.oz, self.nx, self.nz = (spin(-self.LIMIT, self.LIMIT) for _ in range(4))
        g = QGridLayout()
        for r, (title, a, b) in enumerate(((_tr("Overworld"), self.ox, self.oz), (_tr("Nether"), self.nx, self.nz))):
            g.addWidget(QLabel(f"<b>{title}</b>"), r, 0)
            for c, (name, w) in enumerate((("X", a), ("Z", b))):
                g.addWidget(QLabel(name), r, 1 + c * 2)
                g.addWidget(w, r, 2 + c * 2)
        g.setColumnStretch(5, 1)
        w, lay = column(g, hint(_tr("Type on either line and the other one follows. One block in the Nether is 8 in the Overworld; Y stays the same.")),
                        hint(_tr("For two portals to link, build the second one at these coordinates. The game looks for a portal up to 128 blocks away in the Overworld and 16 in the Nether, and picks the closest one.")))
        lay.addStretch()
        out = QVBoxLayout(self)
        out.setContentsMargins(0, 0, 0, 0)
        out.addWidget(w)
        for s in (self.ox, self.oz):
            s.valueChanged.connect(lambda _v: self.follow(calc.to_nether(self.ox.value(), self.oz.value()), self.nx, self.nz))
        for s in (self.nx, self.nz):
            s.valueChanged.connect(lambda _v: self.follow(calc.to_overworld(self.nx.value(), self.nz.value()), self.ox, self.oz))

    @staticmethod
    def follow(values, *spins):
        for v, s in zip(values, spins):
            s.blockSignals(True)
            s.setValue(v)
            s.blockSignals(False)


class AnvilTab(QWidget):
    def __init__(self):
        super().__init__()
        self.item = QComboBox()
        for k in calc.ITEMS:
            self.item.addItem(ITEM_NAMES[k], k)
        self.prior = spin(0, 10)
        self.prior.setToolTip(_tr("How many times the item was already changed in an anvil. New or straight from the enchanting table: 0."))
        f = QFormLayout()
        f.addRow(_tr("Item"), self.item)
        f.addRow(_tr("Times in an anvil"), self.prior)
        self.list = QListWidget()
        self.levels = {}
        left, ll = column(f, hint(_tr("Tick the enchantments. Each one is a separate book.")), self.list)
        ll.setContentsMargins(0, 0, 8, 0)
        self.out = QTextBrowser()
        sp = QSplitter()
        sp.addWidget(left)
        sp.addWidget(self.out)
        sp.setSizes([330, 430])
        lay = QVBoxLayout(self)
        lay.addWidget(sp)
        self.item.currentIndexChanged.connect(self.fill)
        self.prior.valueChanged.connect(self.work)
        self.list.itemChanged.connect(self.work)
        self.fill()

    def fill(self, *_):
        self.list.blockSignals(True)
        self.list.clear()
        self.levels = {}
        for e in sorted(calc.ITEMS[self.item.currentData()].split(), key=lambda e: ENCH_NAMES[e]):
            it = QListWidgetItem()
            it.setData(Qt.UserRole, e)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked)
            it.setText(ENCH_NAMES[e])
            self.list.addItem(it)
            top = calc.ENCH[e][0]
            if top > 1:
                box = QComboBox()
                for n in range(top, 0, -1):
                    box.addItem(ROMAN[n], n)
                box.currentIndexChanged.connect(self.work)
                holder = QWidget()
                holder.setStyleSheet("background: transparent;")
                h = QHBoxLayout(holder)
                h.setContentsMargins(0, 1, 4, 1)
                h.addStretch()
                h.addWidget(box)
                it.setSizeHint(holder.sizeHint())
                self.list.setItemWidget(it, holder)
                self.levels[e] = box
        self.list.blockSignals(False)
        self.work()

    def books(self):
        out = []
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.checkState() == Qt.Checked:
                e = it.data(Qt.UserRole)
                out.append((e, self.levels[e].currentData() if e in self.levels else 1))
        return out

    def work(self, *_):
        bs = self.books()
        if not bs:
            return self.out.setHtml("<p>" + _tr("Tick the enchantments you want and the cheapest order shows up here.") + "</p>")
        clash = calc.conflicts([b[0] for b in bs])
        if clash:
            return self.out.setHtml("<p>" + _tr("These do not go together in survival: {}.").format("; ".join(f"<b>{ENCH_NAMES[a]}</b> + <b>{ENCH_NAMES[b]}</b>" for a, b in clash)) + "</p>")
        if len(bs) > calc.MAX_BOOKS:
            return self.out.setHtml("<p>" + _tr("Up to {} books at a time.").format(calc.MAX_BOOKS) + "</p>")
        r, item = calc.anvil(bs, self.prior.value()), self.item.currentText()
        name = [f"{ENCH_NAMES[e]} {ROMAN[n] if calc.ENCH[e][0] > 1 else ''}".strip() for e, n in bs]

        def label(side):
            inside = [name[i] for i in side if i >= 0]
            if -1 in side:
                return f"<b>{item}</b>" + (f" ({', '.join(inside)})" if inside else "")
            return _tr("book of {}").format(" + ".join(inside))

        out = ["<ol>"]
        for a, b, cost in r["steps"]:
            out.append("<li>" + _tr("First slot: {}. Second slot: {}. <b>{} levels</b>").format(label(a), label(b), cost) + "<br></li>")
        out.append("</ol><p>" + _tr("Total: <b>{} levels</b>, the most expensive step asks for {}.").format(r["total"], max(s[2] for s in r["steps"])) + "</p>")
        if not r["ok"]:
            out.insert(0, "<p><b>" + _tr("Too expensive!") + "</b> " + _tr("No order keeps every step below 40 levels, so this only works in Creative. Use fewer enchantments or an item that was in the anvil fewer times.") + "</p>")
        out.append("<p>" + _tr("Renaming costs 1 level more. Counted for an item without other enchantments and the Java Edition rules (data of 26.4).") + "</p>")
        self.out.setHtml("".join(out))


class XpTab(QWidget):
    def __init__(self):
        super().__init__()
        self.a, self.b, self.p = spin(0, 20000), spin(0, 20000, 30), spin(0, 2_000_000_000, 1395)
        row = QHBoxLayout()
        for w in (QLabel(_tr("From level")), self.a, QLabel(_tr("to level")), self.b):
            row.addWidget(w)
        row.addStretch()
        self.o1, self.o2 = note(), note()
        row2 = QHBoxLayout()
        for w in (QLabel(_tr("Points")), self.p):
            row2.addWidget(w)
        row2.addStretch()
        w, lay = column(QLabel("<b>" + _tr("Levels to points") + "</b>"), row, self.o1, QLabel("<b>" + _tr("Points to level") + "</b>"), row2, self.o2,
                        hint(_tr("The higher the level, the more points each one costs: spending 30 levels from level 30 is much cheaper than from level 60.")))
        lay.addStretch()
        out = QVBoxLayout(self)
        out.setContentsMargins(0, 0, 0, 0)
        out.addWidget(w)
        for s in (self.a, self.b, self.p):
            s.valueChanged.connect(self.work)
        self.work()

    def work(self, *_):
        need = calc.xp_at(self.b.value()) - calc.xp_at(self.a.value())
        self.o1.setText(_tr("{} points: about {} bottles o' enchanting, or {} common monsters (5 points each).").format(f"{need:n}", f"{-(-need // 7):n}", f"{-(-need // 5):n}") if need > 0 else
                        _tr("{} points left over.").format(f"{-need:n}"))
        lv, rest = calc.level_at(self.p.value())
        self.o2.setText(_tr("Level {} and {} points. {} more to the next one.").format(lv, rest, calc.xp_at(lv + 1) - self.p.value()))


class BlockGrid(QWidget):
    """Draws rows of blocks, with a thicker line every 5."""

    def __init__(self):
        super().__init__()
        self.rows = []
        self.setMinimumSize(260, 260)

    def put(self, rows):
        self.rows = rows
        self.update()

    def paintEvent(self, _e):
        if not self.rows:
            return
        p, h, w = QPainter(self), len(self.rows), len(self.rows[0])
        s = max(1, min((self.width() - 2) // w, (self.height() - 2) // h))
        o = QPoint((self.width() - s * w) // 2, (self.height() - s * h) // 2)
        on, line, mid = self.palette().highlight().color(), QColor(128, 128, 128, 70), QColor(128, 128, 128, 40)
        for y, row in enumerate(self.rows):
            for x, v in enumerate(row):
                if v:
                    p.fillRect(o.x() + x * s, o.y() + y * s, s, s, QColor("#e5383b") if on.alpha() == 0 else on)
                elif (x in (w // 2, (w - 1) // 2)) or (y in (h // 2, (h - 1) // 2)):
                    p.fillRect(o.x() + x * s, o.y() + y * s, s, s, mid)
        if s >= 4:
            for x in range(w + 1):
                p.fillRect(o.x() + x * s, o.y(), 2 if x % 5 == 0 else 1, s * h, line)
            for y in range(h + 1):
                p.fillRect(o.x(), o.y() + y * s, s * w, 2 if y % 5 == 0 else 1, line)


class ShapeTab(QWidget):
    def __init__(self):
        super().__init__()
        self.kind = QComboBox()
        for k, t in (("circle", _tr("Circle")), ("ellipse", _tr("Oval")), ("sphere", _tr("Sphere")), ("dome", _tr("Dome"))):
            self.kind.addItem(t, k)
        self.w, self.h = spin(1, 200, 15), spin(1, 200, 9)
        self.full = QCheckBox(_tr("Filled"))
        self.layer = QSlider(Qt.Horizontal)
        self.layer_name = QLabel("")
        top = QHBoxLayout()
        self.h_label = QLabel(_tr("Length"))
        for x in (self.kind, QLabel(_tr("Diameter")), self.w, self.h_label, self.h, self.full):
            top.addWidget(x)
        top.addStretch()
        self.grid = BlockGrid()
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        sp = QSplitter()
        sp.addWidget(self.grid)
        sp.addWidget(self.text)
        sp.setSizes([420, 320])
        self.sum = note()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.addLayout(top)
        lay.addWidget(self.layer_name)
        lay.addWidget(self.layer)
        lay.addWidget(sp, 1)
        lay.addWidget(self.sum)
        for s in (self.w.valueChanged, self.h.valueChanged, self.kind.currentIndexChanged, self.full.toggled):
            s.connect(self.resize_shape)
        self.layer.valueChanged.connect(self.work)
        self.resize_shape()

    def resize_shape(self, *_):
        k, d = self.kind.currentData(), self.w.value()
        for x in (self.h, self.h_label):
            x.setVisible(k == "ellipse")
        solid = k in ("sphere", "dome")
        self.w.setMaximum(100 if solid else 200)
        d = self.w.value()
        self.layer.setVisible(solid)
        self.layer_name.setVisible(solid)
        self.first = d // 2 if k == "dome" else 0
        self.layer.blockSignals(True)
        self.layer.setRange(1, d - self.first)
        self.layer.blockSignals(False)
        self.total = sum(sum(map(sum, calc.sphere(d, y, self.full.isChecked()))) for y in range(self.first, d)) if solid and d <= 60 else None
        self.work()

    def work(self, *_):
        k, d, full = self.kind.currentData(), self.w.value(), self.full.isChecked()
        if k in ("sphere", "dome"):
            n = self.layer.value()
            rows = calc.sphere(d, self.first + n - 1, full)
            self.layer_name.setText(_tr("Layer {} of {} (1 is the bottom one)").format(n, self.layer.maximum()))
        else:
            rows = calc.ellipse(d, self.h.value() if k == "ellipse" else d, full)
        self.grid.put(rows)
        out = []
        for i, r in enumerate(rows, 1):
            parts, at = [], 0
            for start, size in calc.runs(r):
                if start > at:
                    parts.append(_tr("skip {}").format(start - at))
                parts.append(_tr("place {}").format(size))
                at = start + size
            out.append(_tr("Row {}: {}").format(i, ", ".join(parts) or _tr("empty")))
        self.text.setPlainText("\n".join(out))
        here = sum(map(sum, rows))
        s = calc.stacks(here)
        t = _tr("{} blocks here ({} stacks and {}).").format(here, s["stacks"], s["rest"])
        if k in ("sphere", "dome") and self.total is not None:
            s = calc.stacks(self.total)
            t += " " + _tr("Whole shape: {} blocks ({} stacks and {}).").format(self.total, s["stacks"], s["rest"])
        self.sum.setText(t)


class StackTab(QWidget):
    def __init__(self):
        super().__init__()
        self.n, self.size = spin(0, 2_000_000_000, 1728), QComboBox()
        for s in (64, 16, 1):
            self.size.addItem(str(s), s)
        f = QFormLayout()
        f.addRow(_tr("Items"), self.n)
        f.addRow(_tr("One stack holds"), self.size)
        self.out = note()
        self.parts = [spin(0, 1_000_000) for _ in range(5)]
        g = QFormLayout()
        for t, s in zip((_tr("Chests full of shulker boxes"), _tr("Shulker boxes"), _tr("Chests"), _tr("Stacks"), _tr("Loose items")), self.parts):
            g.addRow(t, s)
        self.back = note()
        w, lay = column(QLabel("<b>" + _tr("From items to chests") + "</b>"), f, self.out, QLabel("<b>" + _tr("From chests to items") + "</b>"), g, self.back,
                        hint(_tr("A double chest counts as 2 chests.")))
        lay.addStretch()
        out = QVBoxLayout(self)
        out.setContentsMargins(0, 0, 0, 0)
        out.addWidget(w)
        for s in (self.n, *self.parts):
            s.valueChanged.connect(self.work)
        self.size.currentIndexChanged.connect(self.work)
        self.work()

    def work(self, *_):
        size = self.size.currentData()
        s = calc.stacks(self.n.value(), size)
        self.out.setText(_tr("{} stacks and {} items, {} slots.\nFills {} chest(s), or {} double chest(s), or {} shulker box(es).").format(s["stacks"], s["rest"], s["slots"], s["chest"], s["double"], s["shulker"]))
        full, box, chest, st, one = (p.value() for p in self.parts)
        self.back.setText(_tr("{} items").format(f"{(full * 27 * 27 + box * 27 + chest * 27 + st) * size + one:n}"))


class CalcPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 8)
        self.tabs = QTabWidget()
        self.nether, self.anvil, self.xp, self.shape, self.stack = NetherTab(), AnvilTab(), XpTab(), ShapeTab(), StackTab()
        for w, t in ((self.nether, _tr("Nether")), (self.anvil, _tr("Anvil order")), (self.xp, _tr("Experience")), (self.shape, _tr("Circles and spheres")), (self.stack, _tr("Stacks and chests"))):
            self.tabs.addTab(w, t)
        tab_icons(self.tabs, "door-open", "hammer", "star", "circle", "box")
        lay.setContentsMargins(18, 14, 18, 12)
        lay.addWidget(head("calculator", _tr("Calculators"), _tr("The maths of Minecraft, done while you type.")))
        lay.addWidget(self.tabs, 1)
        dress_buttons(self)
