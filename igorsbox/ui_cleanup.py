"""The Cleanup window: what takes space, removed only when ticked."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QMessageBox, QTreeWidget, QTreeWidgetItem, QVBoxLayout

from .i18n import _tr
from . import cleanup
from .ui import EscDialog, err_text, run_async
from .ui_extras import buttons, run_job
from .ui_instance import human_size


class CleanupDialog(EscDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.items = win, {}
        self.setWindowTitle(_tr("Cleanup"))
        self.resize(760, 580)
        lay = QVBoxLayout(self)
        top = QLabel(_tr("Tick what you want to remove. Nothing else is touched: your worlds, mods, instances and settings are not in this list."))
        top.setWordWrap(True)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([_tr("What"), _tr("Size"), _tr("Details")])
        self.tree.setColumnWidth(0, 360)
        self.tree.setColumnWidth(1, 90)
        self.tree.itemChanged.connect(self.count)
        self.total = QLabel("")
        lay.addWidget(top)
        lay.addWidget(self.tree, 1)
        lay.addWidget(self.total)
        row = buttons((_tr("Look again"), self.look), (_tr("Remove what is ticked…"), self.clean))
        self.go = row.itemAt(1).widget()
        lay.addLayout(row)
        self.look()

    def look(self):
        self.go.setEnabled(False)
        self.total.setText(_tr("Measuring…"))
        run_async(cleanup.scan, self.fill, lambda e: self.total.setText(err_text(e)), self.win.settings)

    def fill(self, found):
        self.items = {i.key: i for i in found}
        groups = (("versions", _tr("Minecraft versions without an instance")), ("shared", _tr("Files of unused versions")), ("java", _tr("Java")),
                  ("cache", _tr("Temporary files")), ("logs", _tr("Old logs")), ("backups", _tr("Old backups")))
        self.tree.blockSignals(True)
        self.tree.clear()
        for key, title in groups:
            mine = [i for i in found if i.group == key]
            if not mine:
                continue
            note = _tr("downloaded again if needed") if all(i.again for i in mine) else _tr("cannot be recovered")
            head = QTreeWidgetItem([title, human_size(sum(i.size for i in mine)), note])
            head.setFlags(head.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
            self.tree.addTopLevelItem(head)
            for i in mine:
                it = QTreeWidgetItem([i.title, human_size(i.size), i.detail])
                it.setToolTip(0, i.title)
                it.setToolTip(2, i.detail)
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(0, Qt.Unchecked)
                it.setData(0, Qt.UserRole, i.key)
                head.addChild(it)
            head.setExpanded(len(mine) < 12)
        self.tree.blockSignals(False)
        self.count()

    def chosen(self):
        out = []
        for a in range(self.tree.topLevelItemCount()):
            head = self.tree.topLevelItem(a)
            out += [head.child(b).data(0, Qt.UserRole) for b in range(head.childCount()) if head.child(b).checkState(0) == Qt.Checked]
        return [k for k in out if k in self.items]

    def count(self, *_):
        ks = self.chosen()
        self.go.setEnabled(bool(ks))
        self.total.setText(_tr("Ticked: {}").format(human_size(sum(self.items[k].size for k in ks))) + "   ·   " +
                           _tr("In the list: {}").format(human_size(sum(i.size for i in self.items.values()))) if self.items else _tr("Nothing to clean."))

    def clean(self):
        ks = self.chosen()
        if not ks:
            return
        if self.win.busy_with_games():
            return QMessageBox.information(self, _tr("Cleanup"), _tr("Close the running games and servers first."))
        lost = [self.items[k] for k in ks if not self.items[k].again]
        text = _tr("Remove {} item(s), {}?").format(len(ks), human_size(sum(self.items[k].size for k in ks)))
        if lost:
            text += "\n\n" + _tr("These cannot be recovered:") + "\n" + "\n".join(f"• {i.title} ({i.detail})" for i in lost[:10]) + ("\n…" if len(lost) > 10 else "")
        if QMessageBox.question(self, _tr("Cleanup"), text) != QMessageBox.Yes:
            return

        def ok(res):
            freed, problems = res
            if problems:
                QMessageBox.warning(self, _tr("Cleanup"), _tr("Some files could not be removed:") + "\n" + "\n".join(problems[:15]))
            self.win.statusBar().showMessage(_tr("Cleaned: {} freed.").format(human_size(freed)), 8000)
            self.look()

        run_job(self, _tr("Cleanup"), lambda prog: cleanup.clean(self.win.settings, ks, prog), ok, lambda e: (self.look(), None))
