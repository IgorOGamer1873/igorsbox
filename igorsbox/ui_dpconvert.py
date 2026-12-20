"""Datapack Editor: take the datapack to a newer Minecraft. The logic is in dpconvert.py; here are the choice of the version and the report."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from . import feats, cmdtree, completions, dpconvert as C
from .core import Cancelled
from .i18n import _tr
from .ui import EscDialog, err_text, run_async
from .ui_extras import run_job


def newer(fmt):
    """[(version, format)] of the releases after a format, newest first; one per format is enough."""
    out, seen = [], set()
    for v in cmdtree.fetch_versions():
        if v["type"] == "release" and v["format"] and v["format"] > fmt and v["format"] not in seen:
            seen.add(v["format"])
            out.append((v["id"], v["format"]))
    return sorted(out, key=lambda x: -x[1])


class ConvertDialog(EscDialog):
    def __init__(self, page):
        super().__init__(page)
        self.page, self.root, self.old, self.report = page, page.root, page.fmt(), None
        self.setWindowTitle(_tr("Convert to another version"))
        self.resize(820, 560)
        lay = QVBoxLayout(self)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        # what to do
        first = QWidget()
        fl = QVBoxLayout(first)
        fl.setContentsMargins(0, 0, 0, 0)
        info = QLabel(_tr("Commands, recipes, loot tables, advancements, conditions and item data are rewritten the way the new version wants. A new datapack is made and this one stays as it is."))
        info.setWordWrap(True)
        fl.addWidget(info)
        form = QFormLayout()
        self.mc = QComboBox()
        self.mc.currentIndexChanged.connect(lambda _i: self.new_name())
        form.addRow(_tr("To Minecraft"), self.mc)
        self.name = QLineEdit()
        form.addRow(_tr("Name of the new one"), self.name)
        # inside a world the two would be on at the same time
        self.parent_dir = self.root.parent if self.root.parent.name != "datapacks" else Path.home()
        self.where = QLabel(str(self.parent_dir))
        self.where.setObjectName("muted")
        self.where.setWordWrap(True)
        pick = QPushButton(_tr("Choose…"))
        pick.setAutoDefault(False)
        pick.clicked.connect(self.pick)
        row = QHBoxLayout()
        row.addWidget(self.where, 1)
        row.addWidget(pick)
        form.addRow(_tr("Saved in"), row)
        fl.addLayout(form)
        note = QLabel(_tr("It only goes to newer versions. World generation, enchantments and dialogs are copied without changes."))
        note.setObjectName("muted")
        note.setWordWrap(True)
        fl.addWidget(note)
        fl.addStretch()
        self.stack.addWidget(first)
        # what happened
        self.list = QTreeWidget()
        self.list.setHeaderHidden(True)
        self.list.setWordWrap(True)
        self.list.itemDoubleClicked.connect(self.open_item)
        self.stack.addWidget(self.list)
        self.msg = QLabel(_tr("Loading versions…"))
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)
        row = QHBoxLayout()
        row.addStretch()
        self.close_btn = QPushButton(_tr("Cancel"))
        self.close_btn.setAutoDefault(False)
        self.close_btn.clicked.connect(self.reject)
        self.go = QPushButton(_tr("Convert"))
        self.go.setDefault(True)
        self.go.setEnabled(False)
        self.go.clicked.connect(lambda: self.open_new() if self.report else self.start())
        row.addWidget(self.close_btn)
        row.addWidget(self.go)
        lay.addLayout(row)
        run_async(newer, self.got_versions, lambda e: self.msg.setText(err_text(e)), self.old)

    def got_versions(self, versions):
        for v, fmt in versions:
            self.mc.addItem(v, fmt)
        self.msg.setText("" if versions else _tr("This datapack already is of the newest version."))
        self.go.setEnabled(bool(versions))
        self.new_name()

    def new_name(self):
        self.name.setText(f"{self.root.name} {self.mc.currentText()}")

    def pick(self):
        d = QFileDialog.getExistingDirectory(self, _tr("Where to save the converted datapack"), str(self.parent_dir))
        if d:
            self.parent_dir = Path(d)
            self.where.setText(d)

    def start(self):
        name, fmt = self.name.text().strip(), self.mc.currentData()
        if not name or any(c in name for c in '/\\:*?"<>|') or name.startswith("."):
            return self.msg.setText(_tr("Type a simple name, without / or symbols."))
        if not self.page.save_all():
            return
        root, parent = self.root, self.parent_dir

        def work(prog):
            prog.status(_tr("Loading the data of the new version…"))
            eng = completions.Engine()
            try:
                eng.apply(cmdtree.fetch_bundle(fmt))
            except Exception:  # noqa: BLE001  (without internet it still converts, with a simpler check)
                eng = None
            return C.convert(root, parent, fmt, name, prog, eng)

        run_job(self, _tr("Converting…"), work, self.show_report, lambda e: self.msg.setText(_tr("Cancelled.") if isinstance(e, Cancelled) else err_text(e)))

    def branch(self, title, rows):
        if not rows:
            return
        top = QTreeWidgetItem([f"{title} ({len(rows)})"])
        self.list.addTopLevelItem(top)
        for text, rel, line in rows[:500]:
            it = QTreeWidgetItem([text])
            it.setData(0, Qt.UserRole, (rel, line))
            it.setToolTip(0, text)
            top.addChild(it)
        top.setExpanded(len(rows) <= 30)

    def show_report(self, rep):
        self.report = rep
        feats.mark("converter")
        self.list.clear()
        errors = [x for x in rep.left if x[0] == "error"]
        self.branch(_tr("Still wrong: fix these by hand"), [(f"{rel}: {msg}", rel, line_of(msg)) for _l, rel, msg in errors])
        self.branch(_tr("Look at these"), [(f"{rel}{f' : {line}' if line else ''}: {msg}", rel, line) for rel, line, msg in rep.notes])
        self.branch(_tr("Changed"), [(f"{rel}: " + ", ".join(f"{what} ({n})" for what, n in c.items()), rel, 0) for rel, c in sorted(rep.files.items())])
        self.stack.setCurrentIndex(1)
        text = _tr("{} change(s) in {} file(s).").format(rep.changes, len(rep.files)) + " "
        self.msg.setText(text + (_tr("{} thing(s) still need your hand. Double-click one to open it.").format(len(errors) + len(rep.notes)) if errors or rep.notes else
                                 _tr("Nothing left to fix by hand. Try it in the live test before using it in your world.")))
        self.go.setText(_tr("Open the new one"))
        self.close_btn.setText(_tr("Close"))

    def open_new(self, rel="", line=0):
        if self.page.root != self.report.out:
            self.page.open_pack(self.report.out)
        if self.page.root != self.report.out:
            return False  # the person gave up because of files without saving
        f = self.report.out / rel
        if rel and f.is_file():
            self.page.open_file(f)
            if line:
                self.page.goto(line)
        elif rel:
            QMessageBox.information(self, self.windowTitle(), _tr("This file is not in the new datapack."))
        if not rel:
            self.accept()
        return True

    def open_item(self, it):
        data = it.data(0, Qt.UserRole)
        if data:
            self.open_new(*data)


def line_of(msg):
    """The checker writes "line 12: …" in the language of the app."""
    head = msg.split(":")[0]
    digits = "".join(c for c in head if c.isdigit())
    return int(digits) if digits and len(head) < 24 else 0


