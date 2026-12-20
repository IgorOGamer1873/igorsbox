"""NBT tab of the Worlds page: every value of a file of the world, in a tree."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from . import icons, nbtedit as N, world as W
from .i18n import _tr
from .ui import EscDialog, err_text
from .ui_look import popup

STEP = 500


class AddDialog(EscDialog):
    def __init__(self, parent, box):
        super().__init__(parent)
        self.box, self.made = box, None
        self.setWindowTitle(_tr("Add a value"))
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.name, self.type, self.value = QLineEdit(), QComboBox(), QLineEdit()
        for k in N.TYPES:
            self.type.addItem(N.TITLES[k], k)
        self.type.currentIndexChanged.connect(lambda _i: self.value.setEnabled(self.type.currentData() not in ("group", "list")))
        self.named = isinstance(box, dict)
        if self.named:
            f.addRow(_tr("Name"), self.name)
        elif len(box):
            self.type.setCurrentIndex(self.type.findData(N.kind(box[0])))
            self.type.setEnabled(False)
        f.addRow(_tr("Type"), self.type)
        f.addRow(_tr("Value"), self.value)
        lay.addLayout(f)
        self.bad = QLabel("")
        self.bad.setWordWrap(True)
        lay.addWidget(self.bad)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(_tr("Add"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def accept(self):
        try:
            name = self.name.text().strip()
            if self.named and (not name or name in self.box):
                raise ValueError(_tr("It needs a name that is not there yet."))
            self.made = name, N.parse(self.type.currentData(), self.value.text())
        except ValueError as e:
            return self.bad.setText(str(e))
        super().accept()


class LongDialog(EscDialog):
    def __init__(self, parent, title, text):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(560, 320)
        lay = QVBoxLayout(self)
        self.edit = QPlainTextEdit(text)
        lay.addWidget(self.edit, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class NbtTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page, self.file, self.filling, self.shown = page, None, False, None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        row = QHBoxLayout()
        self.which = QComboBox()
        self.which.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.which.setMinimumContentsLength(30)
        self.which.activated.connect(lambda _i: self.open_(self.which.currentData(), True))
        self.q = QLineEdit()
        self.q.setPlaceholderText(_tr("Find: name or value (Enter for the next one)"))
        self.q.setClearButtonEnabled(True)
        self.q.returnPressed.connect(self.find_next)
        other = icons.put(QPushButton(_tr("Another file…")), "folder-open")
        other.clicked.connect(lambda: self.pick())
        row.addWidget(self.which, 1)
        row.addWidget(self.q, 1)
        row.addWidget(other)
        lay.addLayout(row)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([_tr("Name"), _tr("Value"), _tr("Type")])
        self.tree.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tree.setColumnWidth(0, 260)
        self.tree.setEditTriggers(QTreeWidget.NoEditTriggers)
        self.tree.itemExpanded.connect(self.grow)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self.change(it))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.menu)
        self.tree.currentItemChanged.connect(lambda *_: self.sync())
        lay.addWidget(self.tree, 1)
        low, last = QHBoxLayout(), QHBoxLayout()
        self.b_save = icons.put(QPushButton(_tr("Save")), "save", "on_accent")
        self.b_save.setDefault(True)
        self.b_edit, self.b_add = icons.put(QPushButton(_tr("Change the value")), "pencil"), icons.put(QPushButton(_tr("Add a value")), "plus")
        self.b_name, self.b_drop, self.b_undo = icons.put(QPushButton(_tr("Rename")), "pencil"), icons.put(QPushButton(_tr("Delete")), "trash-2"), icons.put(QPushButton(_tr("Undo")), "undo-2")
        for b, fn in ((self.b_save, self.save), (self.b_edit, self.change), (self.b_add, self.add), (self.b_name, self.rename), (self.b_drop, self.drop), (self.b_undo, self.undo)):
            b.clicked.connect(lambda _=False, fn=fn: fn())
            b.setAutoDefault(b is self.b_save)
            (last if b in (self.b_save, self.b_undo) else low).addWidget(b)
        low.addStretch()
        lay.addLayout(low)
        self.note = QLabel("")
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        last.addWidget(self.note, 1)
        lay.addLayout(last)
        self.sync()

    # ---------- files ----------
    def new_world(self):
        self.shown = None
        self.file = None
        self.tree.clear()
        self.which.clear()
        if self.isVisible():
            self.load()
        self.sync()

    def showEvent(self, e):
        super().showEvent(e)
        self.load()

    def load(self):
        w = self.page.world
        if not w or self.shown == str(w.path):
            return
        self.shown = str(w.path)
        names = self.page.player_names()
        self.which.clear()
        for title, f in N.files_of(w.path):
            self.which.addItem(f"{names[f.stem]}  ·  {title}" if f.stem in names else title, str(f))
        if self.which.count():
            self.open_(self.which.itemData(0))

    def pick(self):
        f, _ = QFileDialog.getOpenFileName(self, _tr("Open an NBT file"), str(self.page.world.path if self.page.world else Path.home()), _tr("NBT files (*.dat *.nbt *.dat_old *.schem *.litematic)") + ";;" + _tr("All files") + " (*)")
        if f:
            self.open_(f)

    def sure(self):
        return not (self.file and self.file.changed()) or QMessageBox.question(self, _tr("NBT"), _tr("There are changes that were not saved. Leave them behind?")) == QMessageBox.Yes

    def open_(self, path, from_list=False):
        if not path:
            return
        if not self.sure():
            if self.file:
                self.which.setCurrentIndex(self.which.findData(str(self.file.path)))
            return
        try:
            self.file = N.File(path)
        except (OSError, ValueError) as e:
            return QMessageBox.warning(self, _tr("NBT"), _tr("This file can't be opened here: {}").format(err_text(e)))
        if not from_list:
            i = self.which.findData(str(path))
            if i < 0:
                self.which.addItem(Path(path).name, str(path))
                i = self.which.count() - 1
            self.which.setCurrentIndex(i)
        self.fill()

    # ---------- the tree ----------
    def item(self, box, key, v):
        it = QTreeWidgetItem([str(key), N.text(v), N.TITLES[N.kind(v)]])
        it.setData(0, Qt.UserRole, (box, key))
        if isinstance(v, (dict, list)) and len(v):
            it.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        return it

    def value_of(self, it):
        ref = it.data(0, Qt.UserRole) if it else None
        return self.file.root if ref is None else ref[0][ref[1]]

    def fill(self):
        self.tree.clear()
        top = QTreeWidgetItem([self.file.path.name, N.text(self.file.root), N.TITLES["group"]])
        top.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        self.tree.addTopLevelItem(top)
        top.setExpanded(True)
        if top.childCount() == 1:
            top.child(0).setExpanded(True)
        self.sync()

    def grow(self, it, upto=STEP):
        if it.childCount() or it.data(1, Qt.UserRole) == "more":
            return
        box = self.value_of(it)
        rows = N.items(box)
        it.addChildren([self.item(box, k, v) for k, v in rows[:upto]])
        if len(rows) > upto:
            m = QTreeWidgetItem([_tr("{} more… (double-click)").format(len(rows) - upto), "", ""])
            m.setData(1, Qt.UserRole, "more")
            it.addChild(m)

    def again(self, it, open_=True):
        """Reads one group again after it changed."""
        it.takeChildren()
        it.setText(1, N.text(self.value_of(it)))
        it.setExpanded(False)
        if open_:
            it.setExpanded(True)
        self.sync()

    def find_next(self):
        """Walks through the values, not the tree, so nothing has to be open."""
        t = self.q.text().strip().lower()
        if not t or not self.file:
            return
        cur, path = self.tree.currentItem(), []
        while cur and cur.parent():
            path.insert(0, cur.data(0, Qt.UserRole)[1] if cur.data(0, Qt.UserRole) else 0)
            cur = cur.parent()
        hits = []

        def walk(v, at, depth=0):
            for k, x in N.items(v):
                if t in str(k).lower() or not isinstance(x, (dict, list)) and N.editable(x) and t in N.text(x).lower():
                    hits.append([*at, k])
                    if len(hits) > 20000:
                        return
                if isinstance(x, (dict, list)) and depth < 60:
                    walk(x, [*at, k], depth + 1)

        walk(self.file.root, [])
        if not hits:
            return self.note.setText(_tr("Nothing found."))
        n = (hits.index(path) + 1) % len(hits) if path in hits else 0
        it = self.tree.topLevelItem(0)
        for k in hits[n]:
            box = self.value_of(it)
            at = [x for x, _v in N.items(box)].index(k)
            if at >= it.childCount() or it.childCount() and it.child(it.childCount() - 1).data(1, Qt.UserRole) == "more" and at >= it.childCount() - 1:
                it.takeChildren()
                self.grow(it, at + STEP)
            it.setExpanded(True)
            it = it.child(at)
        self.tree.setCurrentItem(it)
        self.tree.scrollToItem(it)
        self.note.setText(_tr("{} of {}").format(n + 1, len(hits)))

    def sync(self):
        it = self.tree.currentItem()
        ref = it.data(0, Qt.UserRole) if it else None
        v = self.value_of(it) if it and self.file and it.data(1, Qt.UserRole) != "more" else None
        self.b_edit.setEnabled(bool(ref) and N.editable(v))
        self.b_drop.setEnabled(bool(ref))
        self.b_name.setEnabled(bool(ref) and isinstance(ref[0], dict))
        self.b_add.setEnabled(isinstance(v, (dict, list)) or bool(ref))
        ch = bool(self.file and self.file.changed())
        self.b_save.setEnabled(ch)
        self.b_undo.setEnabled(bool(self.file and self.file.steps))
        if self.file:
            self.note.setText((_tr("There are changes that were not saved.") + " " if ch else "") + (_tr("For who knows what each value does. A copy is kept, and “Undo a change” on the Edit tab puts it back.") if self.file.world else _tr("A copy of the old file is kept next to it.")))

    def menu(self, pos):
        it = self.tree.itemAt(pos)
        if not it:
            return
        self.tree.setCurrentItem(it)
        m = QMenu(self)
        for b, fn in ((self.b_edit, self.change), (self.b_add, self.add), (self.b_name, self.rename), (self.b_drop, self.drop)):
            if b.isEnabled():
                m.addAction(b.icon(), b.text()).triggered.connect(lambda _=False, fn=fn: fn())
        popup(m, self.tree.viewport().mapToGlobal(pos))

    # ---------- changing ----------
    def change(self, it=None):
        it = it or self.tree.currentItem()
        if it and it.data(1, Qt.UserRole) == "more":
            p = it.parent()
            n = p.childCount() - 1 + STEP * 4
            p.takeChildren()
            return self.grow(p, n)
        ref = it.data(0, Qt.UserRole) if it else None
        if not ref:
            return
        box, key = ref
        v = box[key]
        if not N.editable(v):
            return
        k, now = N.kind(v), N.text(v)
        while True:
            if k == "text" and ("\n" in now or len(now) > 60) or k in ("bytes", "ints", "longs"):
                d = LongDialog(self, str(key), now)
                new, ok = (d.edit.toPlainText(), True) if d.exec() else ("", False)
            else:
                new, ok = QInputDialog.getText(self, _tr("Change the value"), f"{key}  ({N.TITLES[k]})", text=now)
            if not ok or new == N.text(v):
                return
            try:
                made = N.parse(k, new)
                break
            except ValueError as e:
                QMessageBox.warning(self, _tr("Change the value"), str(e))
                now = new
        self.file.put(box, key, made)
        it.setText(1, N.text(made))
        self.sync()

    def add(self):
        it = self.tree.currentItem()
        v = self.value_of(it)
        if not isinstance(v, (dict, list)):
            it = it.parent()
            v = self.value_of(it)
        d = AddDialog(self, v)
        if d.exec():
            self.file.add(v, *d.made)
            self.again(it)

    def rename(self):
        it = self.tree.currentItem()
        box, key = it.data(0, Qt.UserRole)
        new, ok = QInputDialog.getText(self, _tr("Rename"), _tr("New name:"), text=str(key))
        if ok and new.strip() and new.strip() != key:
            try:
                self.file.rename(box, key, new.strip())
            except ValueError as e:
                return QMessageBox.warning(self, _tr("Rename"), str(e))
            self.again(it.parent())

    def drop(self):
        it = self.tree.currentItem()
        box, key = it.data(0, Qt.UserRole)
        up = it.parent()
        self.file.drop(box, key)
        self.again(up)

    def undo(self):
        if self.file:
            self.file.undo()
            self.fill()

    def save(self):
        if not self.file or not self.file.changed():
            return
        try:
            self.file.save()
        except W.Busy as e:
            return QMessageBox.warning(self, _tr("NBT"), err_text(e))
        except (OSError, ValueError) as e:
            return QMessageBox.critical(self, _tr("NBT"), err_text(e))
        self.sync()
        self.note.setText(_tr("Saved.") + " " + self.note.text())


