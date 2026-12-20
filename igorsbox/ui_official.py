"""Bring profiles and worlds from the folder of the official launcher."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout

from . import icons, official, sources
from .i18n import _tr
from .ui import EscDialog, run_async
from .ui_extras import run_job

WORDS = {"saves": _tr("worlds"), "mods": _tr("mods"), "config": _tr("settings of the mods"), "resourcepacks": _tr("resource packs"), "shaderpacks": _tr("shader packs"), "screenshots": _tr("screenshots")}


class OfficialDialog(EscDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.rows, self.root = win, [], official.default_folder()
        self.setWindowTitle(_tr("Bring from the official launcher"))
        self.resize(720, 500)
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.where = QLabel("")
        self.where.setObjectName("muted")
        self.where.setWordWrap(True)
        b = icons.put(QPushButton(_tr("Another folder…")), "folder-open")
        b.setAutoDefault(False)
        b.clicked.connect(lambda: self.pick())
        row.addWidget(self.where, 1)
        row.addWidget(b)
        lay.addLayout(row)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels([_tr("Name"), _tr("Version"), _tr("What it has")])
        self.tree.setColumnWidth(0, 220)
        self.tree.setColumnWidth(1, 150)
        self.tree.itemChanged.connect(lambda *_: self.sync())
        lay.addWidget(self.tree, 1)
        self.what = {}
        row = QHBoxLayout()
        row.addWidget(QLabel(_tr("Copy:")))
        for k, t in WORDS.items():
            c = QCheckBox(t)
            c.setChecked(k != "screenshots")
            self.what[k] = c
            row.addWidget(c)
        row.addStretch()
        lay.addLayout(row)
        row = QHBoxLayout()
        self.go = icons.put(QPushButton(_tr("Bring")), "download", "on_accent")
        self.go.setDefault(True)
        self.go.clicked.connect(lambda: self.bring())
        row.addStretch()
        row.addWidget(self.go)
        lay.addLayout(row)
        self.load()

    def pick(self):
        d = QFileDialog.getExistingDirectory(self, _tr("Choose the .minecraft folder"), str(self.root if self.root.exists() else Path.home()))
        if d:
            self.root = Path(d)
            self.load()

    def load(self):
        self.where.setText(_tr("Looking in {}…").format(self.root))
        self.go.setEnabled(False)
        run_async(official.look, self.got, lambda e: self.where.setText(str(e)), self.root)

    def got(self, rows):
        self.rows = rows
        self.where.setText(_tr("From {}. Everything is copied: nothing there is changed.").format(self.root) if rows else _tr("Nothing was found in {}. If your .minecraft is somewhere else, choose the folder.").format(self.root))
        self.tree.clear()
        for f in rows:
            it = QTreeWidgetItem([f.name, f"{sources.LOADERS.get(f.loader, f.loader)} {f.mc}", ", ".join(f"{WORDS[k]}: {n}" for k, n in f.has.items()) or _tr("nothing yet")])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Unchecked)
            self.tree.addTopLevelItem(it)
        if rows:
            self.tree.topLevelItem(0).setCheckState(0, Qt.Checked)
        self.sync()

    def chosen(self):
        return [f for n, f in enumerate(self.rows) if self.tree.topLevelItem(n).checkState(0) == Qt.Checked]

    def sync(self):
        self.go.setEnabled(bool(self.rows) and self.tree.topLevelItemCount() == len(self.rows) and bool(self.chosen()))

    def bring(self):
        todo, what = self.chosen(), [k for k, c in self.what.items() if c.isChecked()]

        def ok(made):
            self.win.refresh()
            self.win.select(made[-1].id)
            self.win.home.refresh()
            QMessageBox.information(self, self.windowTitle(), _tr("Ready: {}.").format(", ".join(i.name for i in made)))
            self.accept()

        run_job(self, self.windowTitle(), lambda prog: [official.bring(f, what, prog) for f in todo], ok)
