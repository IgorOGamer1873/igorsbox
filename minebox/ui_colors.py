"""Datapack Editor: the colour tool (HEX for texts, number for leather armour, dye mixing and gradients)."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSlider, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from . import colors as K
from .i18n import _tr
from .ui import EscDialog


def swatch(n, size=22):
    pm = QPixmap(size, size)
    pm.fill(QColor(n))
    return QIcon(pm)


def palette(colors, pick, per_row=8):
    """A grid of named colour buttons."""
    box = QWidget()
    grid = QGridLayout(box)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setSpacing(4)
    for i, (name, n) in enumerate(colors.items()):
        b = QToolButton()
        b.setIcon(swatch(QColor(K.hexa(n))))
        b.setIconSize(QSize(22, 22))
        b.setToolTip(f"{name}  {K.hexa(n)}")
        b.setAccessibleName(name)
        b.clicked.connect(lambda _=False, name=name: pick(name))
        grid.addWidget(b, i // per_row, i % per_row)
    grid.setColumnStretch(per_row, 1)
    return box


class ColorDialog(EscDialog):
    """insert(text) puts the text in the open file (or copies it). fmt: pack format. start: first colour."""

    def __init__(self, parent, insert, fmt, start=None, is_json=False):
        super().__init__(parent)
        self.insert_text, self.fmt, self.is_json = insert, fmt, is_json
        self.value, self.busy, self.mixed = K.TEXT["gold"] if start is None else start, False, []
        self.rows = {}
        self.setWindowTitle(_tr("Colours"))
        self.setMinimumWidth(720)
        lay = QVBoxLayout(self)

        self.code = QLineEdit()
        self.code.setToolTip(_tr("Accepts #FF8800, 16746496, 255,136,0 or a name like gold"))
        self.code.textEdited.connect(self.typed)
        picker = QPushButton(_tr("Pick…"))
        picker.clicked.connect(self.pick)
        self.sample = QLabel(_tr("This is how a text looks"))
        self.sample.setAlignment(Qt.AlignCenter)
        self.sample.setMinimumHeight(44)
        self.block = QLabel()
        self.block.setFixedSize(90, 44)
        top = QHBoxLayout()
        top.addWidget(QLabel(_tr("Colour")))
        top.addWidget(self.code, 1)
        top.addWidget(picker)
        lay.addLayout(top)
        look = QHBoxLayout()
        look.addWidget(self.block)
        look.addWidget(self.sample, 1)
        lay.addLayout(look)

        tabs = QTabWidget()
        tabs.addTab(self.build_colour(), _tr("Colour"))
        tabs.addTab(self.build_dyes(), _tr("Dye mix (survival)"))
        tabs.addTab(self.build_gradient(), _tr("Gradient text"))
        lay.addWidget(tabs)

        self.piece = QComboBox()
        self.piece.addItems(K.PIECES if fmt >= 41 else K.PIECES[:-1])
        self.piece.setCurrentIndex(1)
        self.piece.currentIndexChanged.connect(self.refresh)
        form = QFormLayout()
        for key, label in (("hex", "HEX"), ("text", _tr("Text colour")), ("leather", _tr("Leather armour")), ("number", _tr("Number")),
                           ("item", _tr("Give command"))):
            box = self.out_row(key)
            if key == "item":
                box.insertWidget(0, self.piece)
            form.addRow(label, box)
        lay.addLayout(form)
        self.say = QLabel("")
        self.say.setObjectName("muted")
        self.say.setWordWrap(True)
        lay.addWidget(self.say)
        self.set_value(self.value)

    def out_row(self, key):
        edit = QLineEdit()
        edit.setReadOnly(True)
        self.rows[key] = edit
        box = QHBoxLayout()
        box.addWidget(edit, 1)
        for text, fn in ((_tr("Copy"), self.copy), (_tr("Insert"), self.put)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, fn=fn: fn(edit.text()))
            box.addWidget(b)
        return box

    # --- tabs
    def build_colour(self):
        page = QWidget()
        form = QFormLayout(page)
        self.sliders = []
        for label in (_tr("Red"), _tr("Green"), _tr("Blue")):
            s, n = QSlider(Qt.Horizontal), QLabel("0")
            s.setRange(0, 255)
            s.setAccessibleName(label)
            n.setMinimumWidth(30)
            s.valueChanged.connect(lambda v, n=n: n.setText(str(v)))
            s.valueChanged.connect(self.slid)
            box = QHBoxLayout()
            box.addWidget(s, 1)
            box.addWidget(n)
            form.addRow(label, box)
            self.sliders.append(s)
        form.addRow(_tr("Text colours"), palette(K.TEXT, lambda name: self.set_value(K.TEXT[name])))
        form.addRow(_tr("Dyes"), palette(K.DYES, lambda name: self.set_value(K.DYES[name])))
        return page

    def build_dyes(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        tip = QLabel(_tr("Click the dyes you would put in the crafting table with the leather (up to 8). Repeating one makes it stronger."))
        tip.setWordWrap(True)
        self.mix_label = QLabel("")
        self.mix_label.setWordWrap(True)
        self.near_label = QLabel("")
        self.near_label.setWordWrap(True)
        self.near_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        clear = QPushButton(_tr("Start over"))
        clear.setAutoDefault(False)
        clear.clicked.connect(self.clear_mix)
        row = QHBoxLayout()
        row.addWidget(self.mix_label, 1)
        row.addWidget(clear)
        for w in (tip, palette(K.DYES, self.add_dye)):
            lay.addWidget(w)
        lay.addLayout(row)
        lay.addWidget(self.near_label)
        lay.addStretch()
        return page

    def build_gradient(self):
        page = QWidget()
        form = QFormLayout(page)
        self.g_text, self.g_from, self.g_to = QLineEdit(_tr("Legendary Sword")), QLineEdit("#FF5555"), QLineEdit("#FFFF55")
        self.g_mid = QLineEdit()
        self.g_mid.setPlaceholderText(_tr("optional"))
        self.g_bold = QCheckBox(_tr("Bold"))
        for w in (self.g_text, self.g_from, self.g_mid, self.g_to):
            w.textChanged.connect(self.show_gradient)
        self.g_bold.toggled.connect(self.show_gradient)
        self.g_look = QLabel()
        self.g_look.setTextFormat(Qt.RichText)
        self.g_look.setStyleSheet("background:#1b1b1b; padding:8px; font-size:16px;")
        form.addRow(_tr("Text"), self.g_text)
        for label, w in ((_tr("From"), self.g_from), (_tr("Middle"), self.g_mid), (_tr("To"), self.g_to)):
            b = QPushButton(_tr("Use the colour above"))
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, w=w: w.setText(K.hexa(self.value)))
            box = QHBoxLayout()
            box.addWidget(w, 1)
            box.addWidget(b)
            form.addRow(label, box)
        form.addRow("", self.g_bold)
        form.addRow(_tr("Preview"), self.g_look)
        form.addRow(_tr("Result"), self.out_row("gradient"))
        self.g_out = self.rows["gradient"]
        self.show_gradient()
        return page

    # --- changes
    def set_value(self, n, keep_text=False):
        self.value, self.busy = n, True
        for s, v in zip(self.sliders, K.rgb(n)):
            s.setValue(v)
        self.busy = False
        if not keep_text:
            self.code.setText(K.hexa(n))
        self.refresh()

    def typed(self, text):
        n = K.read(text)
        self.say.setText("" if n is not None else _tr("Not a colour yet: use #FF8800, 16746496, 255,136,0 or a name like gold"))
        if n is not None:
            self.set_value(n, keep_text=True)

    def slid(self, *_):
        if not self.busy:
            self.set_value(K.number(*(s.value() for s in self.sliders)))

    def pick(self):
        c = QColorDialog.getColor(QColor(K.hexa(self.value)), self, _tr("Pick a colour"), QColorDialog.DontUseNativeDialog)
        if c.isValid():
            self.set_value(K.number(c.red(), c.green(), c.blue()))

    def add_dye(self, name):
        if len(self.mixed) < 8:
            self.mixed.append(name)
            self.set_value(K.mix([K.DYES[x] for x in self.mixed]))

    def clear_mix(self):
        self.mixed = []
        self.refresh()

    def refresh(self, *_):
        n, hx = self.value, K.hexa(self.value)
        self.sample.setStyleSheet(f"background:#1b1b1b; color:{hx}; font-size:17px; font-weight:bold;")
        self.block.setStyleSheet(f"background:{hx}; border:1px solid #555;")
        for key, text in (("hex", hx), ("text", K.text_field(n, self.fmt, self.is_json)), ("leather", K.leather_field(n, self.fmt, self.is_json)),
                          ("number", str(n)), ("item", f"give @s {K.leather_item(self.piece.currentText(), n, self.fmt)}")):
            self.rows[key].setText(text)
            self.rows[key].setCursorPosition(0)
        self.mix_label.setText(_tr("Your mix: {}").format(" + ".join(self.mixed)) if self.mixed else _tr("Your mix: nothing yet"))
        names, c, diff = K.recipe(n)
        how = _tr("exactly this colour") if not diff else _tr("very close") if diff < 25 else _tr("a bit different") if diff < 70 else _tr("the closest, but different")
        self.near_label.setText(_tr("To get the current colour with up to 4 dyes: {} → {} ({})").format(" + ".join(names), K.hexa(c), how))

    def show_gradient(self, *_):
        text = self.g_text.text()
        cs = [K.read(w.text()) for w in (self.g_from, self.g_mid, self.g_to) if w.text().strip()]
        if not text.strip() or None in cs or not cs:
            self.g_out.setText("")
            self.g_look.setText(_tr("Write a text and valid colours"))
            return
        self.g_out.setText(K.gradient(text, cs, self.g_bold.isChecked()))
        self.g_out.setCursorPosition(0)
        letters = iter(K.steps(cs, len([c for c in text if not c.isspace()])))
        esc = {"<": "&lt;", "&": "&amp;", ">": "&gt;"}
        self.g_look.setText("".join("&nbsp;" if c.isspace() else f"<span style='color:{K.hexa(next(letters))}'>{esc.get(c, c)}</span>" for c in text))

    # --- results
    def copy(self, text):
        QGuiApplication.clipboard().setText(text)
        self.say.setText(_tr("Copied: {}").format(text[:60]))

    def put(self, text):
        if text and self.insert_text(text):
            self.say.setText(_tr("Inserted: {}").format(text[:60]))
        elif text:
            self.copy(text)
