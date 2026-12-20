"""Datapack Editor: rename a function, file, folder or namespace together with everything that mentions it."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout

from .i18n import _tr
from . import dprename as R
from .ui import EscDialog, err_text


class RenameDialog(EscDialog):
    def __init__(self, page, path):
        super().__init__(page)
        self.page, self.root, self.path, self.plan = page, page.root, path, None
        self.kind, self.ns, self.old, self.is_dir = R.describe(self.root, path)
        self.setWindowTitle(_tr("Rename {}").format(self.old if self.kind == "namespace" else f"{self.ns}:{self.old}" + ("/" if self.is_dir else "")))
        self.resize(760, 540)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(self.old)
        self.name.selectAll()
        form.addRow(_tr("New name"), self.name)
        lay.addLayout(form)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        lay.addWidget(self.msg)
        self.list = QTreeWidget()
        self.list.setHeaderLabels([_tr("Where it is used"), _tr("Line")])
        self.list.setRootIsDecorated(True)
        self.list.setColumnWidth(0, 330)
        lay.addWidget(self.list, 1)
        self.notes = QLabel("")
        self.notes.setObjectName("muted")
        self.notes.setWordWrap(True)
        lay.addWidget(self.notes)
        row = QHBoxLayout()
        row.addStretch()
        self.go = QPushButton(_tr("Rename everywhere"))
        self.go.setDefault(True)
        self.go.clicked.connect(self.do_it)
        close = QPushButton(_tr("Cancel"))
        close.setAutoDefault(False)
        close.clicked.connect(self.reject)
        row.addWidget(close)
        row.addWidget(self.go)
        lay.addLayout(row)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.look)
        self.name.textChanged.connect(lambda _t: self.waiting())
        self.look()

    def waiting(self):
        self.go.setEnabled(False)  # the list on the screen is of the name typed before
        self.timer.start()

    def look(self):
        """Show what would change, without changing anything."""
        self.plan = None
        self.list.clear()
        self.notes.setText("")
        new = self.name.text().strip()
        same = new == self.old
        try:
            # with the name still the same, show where it is used anyway
            self.plan = R.plan(self.root, self.path, new + "_" if same else new)
        except (ValueError, OSError) as e:
            self.go.setEnabled(False)
            return self.msg.setText(err_text(e))
        groups = {}
        for e in self.plan.edits:
            top = groups.get(e.file)
            if not top:
                top = groups[e.file] = QTreeWidgetItem([e.file, ""])
                self.list.addTopLevelItem(top)
                top.setExpanded(True)
            it = QTreeWidgetItem([e.shown, str(e.line) + (f"   ({e.why})" if e.why else "")])
            it.setToolTip(0, e.shown)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked if e.sure else Qt.Unchecked)
            it.setData(0, Qt.UserRole, self.plan.edits.index(e))
            top.addChild(it)
        unsure = sum(not e.sure for e in self.plan.edits)
        text = _tr("Used {} time(s), in {} file(s).").format(len(self.plan.edits), len(groups)) if self.plan.edits else _tr("Nothing else in this datapack mentions it: only its own name changes.")
        if unsure:
            text += " " + _tr("{} not marked: the place does not tell what it names. Mark them if they should change too.").format(unsure)
        self.msg.setText(text)
        self.notes.setText("\n".join(self.plan.notes[:6]))
        self.go.setEnabled(not same)

    def chosen(self):
        out = []
        for i in range(self.list.topLevelItemCount()):
            top = self.list.topLevelItem(i)
            out += [self.plan.edits[top.child(k).data(0, Qt.UserRole)] for k in range(top.childCount()) if top.child(k).checkState(0) == Qt.Checked]
        return out

    def do_it(self):
        if not self.plan or self.name.text().strip() == self.old:
            return
        plan = self.plan
        try:
            n, kept = R.apply(self.root, plan, self.chosen())
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, self.windowTitle(), err_text(e))
            self.page.moved(plan.moves)
            return self.reject()
        self.page.moved(plan.moves)
        self.page.after_save()
        self.page.say(_tr("Renamed, with {} place(s) updated. How it was before is in the History.").format(n), 9000)
        self.accept()
