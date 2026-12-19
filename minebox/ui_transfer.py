"""Transfer dialog: copy worlds, mods, packs and settings between instances and servers."""
from PySide6.QtWidgets import (QComboBox, QFormLayout, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPushButton, QVBoxLayout)

from .i18n import _tr
from . import servers, transfer
from .instances import list_instances
from .ui import EscDialog, err_text, run_async


class TransferDialog(EscDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle(_tr('Transfer between versions and servers'))
        self.resize(640, 520)
        self.eps = transfer.endpoints(list_instances(), servers.list_servers())
        lay = QVBoxLayout(self)
        intro = QLabel(_tr('Copy worlds, mods, resource packs, shaders or settings from one instance or server to another. The original is never changed.'))
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        form = QFormLayout()
        self.src, self.dst, self.cat = QComboBox(), QComboBox(), QComboBox()
        for e in self.eps:
            self.src.addItem(e.label)
            self.dst.addItem(e.label)
        for k, v in transfer.CATEGORIES.items():
            self.cat.addItem(_tr(v), k)
        self.items = QListWidget()
        self.items.setSelectionMode(QListWidget.ExtendedSelection)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setObjectName("muted")
        self.go = QPushButton(_tr('Copy selected →'))
        self.go.setDefault(True)
        self.go.clicked.connect(self.run_copy)
        form.addRow(_tr('From'), self.src)
        form.addRow(_tr('What'), self.cat)
        form.addRow(_tr('To'), self.dst)
        lay.addWidget(intro)
        lay.addLayout(form)
        lay.addWidget(self.items, 1)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        row.addWidget(self.go)
        lay.addLayout(row)
        for w in (self.src, self.cat):
            w.currentIndexChanged.connect(self.reload)
        self.dst.currentIndexChanged.connect(self.check_pair)
        if len(self.eps) > 1:
            self.dst.setCurrentIndex(1)
        if not self.eps:
            self.status.setText(_tr('Create an instance or a server first.'))
            self.go.setEnabled(False)
        from .ui_look import EmptyHint
        EmptyHint(self.items, "arrow-left-right", _tr("Nothing of this kind here."), _tr("Choose another thing in “What”, or another place in “From”."))
        self.reload()

    def ep(self, combo):
        i = combo.currentIndex()
        return self.eps[i] if 0 <= i < len(self.eps) else None

    def reload(self, *_):
        self.items.clear()
        s, cat = self.ep(self.src), self.cat.currentData()
        if not s:
            return
        self.cur = transfer.list_items(s, cat) if s.supports(cat) else []
        for it in self.cur:
            self.items.addItem(it.label + (f"   [{it.version}]" if it.version else ""))
        self.check_pair()
        if not self.cur and s.supports(cat):
            self.status.setText(_tr('Nothing of this kind here.'))

    def check_pair(self, *_):
        s, d, cat = self.ep(self.src), self.ep(self.dst), self.cat.currentData()
        if not s or not d:
            return
        if not s.supports(cat):
            self.status.setText(_tr('Servers can only hold worlds and mods. Pick another category or source.'))
        elif not d.supports(cat):
            self.status.setText(_tr('Servers can only receive worlds and mods. Pick another category or destination.'))
        elif s.obj is d.obj:
            self.status.setText(_tr('Source and destination are the same.'))
        else:
            self.status.setText("")

    def run_copy(self):
        s, d, cat = self.ep(self.src), self.ep(self.dst), self.cat.currentData()
        rows = [self.items.row(i) for i in self.items.selectedItems()]
        if not (s and d and rows):
            return self.status.setText(_tr('Select what to copy first.'))
        if s.obj is d.obj or not s.supports(cat) or not d.supports(cat):
            return self.check_pair()
        if d.kind == "server":
            r = self.win.sv.runner(d.obj)
            if r and r.running():
                return QMessageBox.information(self, _tr('Transfer'), _tr('Stop the destination server first.'))
        picked = [self.cur[r] for r in rows]
        if cat == "worlds":
            if d.kind == "server" and len(picked) > 1:
                return QMessageBox.information(self, _tr('Transfer'), _tr('A server has one world: pick a single world.'))
            warns = {transfer.version_warning(p.version, d.mc) for p in picked} - {""}
            extra = "\n\n" + "\n".join(warns) if warns else ""
            if d.kind == "server":
                extra += _tr("\n\nThe server's current world is kept aside, not deleted.")
            if QMessageBox.question(self, _tr('Copy world'), _tr('Copy {} world(s) to {}?{}').format(len(picked), d.obj.name, extra)) != QMessageBox.Yes:
                return
        self.go.setEnabled(False)
        self.status.setText(_tr('Copying…'))

        def work():
            done, notes = [], []
            for p in picked:
                path, n = transfer.copy_item(s, p, d, cat)
                done.append(path)
                notes += n
            return done, notes

        def ok(res):
            self.go.setEnabled(True)
            done, notes = res
            msg = _tr('Copied {} item(s) to {}.').format(len(done), d.obj.name)
            if notes:
                msg += "\n\n" + "\n".join("• " + n for n in dict.fromkeys(notes))
            QMessageBox.information(self, _tr('Transfer'), msg)
            self.status.setText(_tr('Copied {} item(s).').format(len(done)))
            self.win.refresh()

        def fail(e):
            self.go.setEnabled(True)
            self.status.setText("")
            QMessageBox.warning(self, _tr('Transfer failed'), err_text(e))

        run_async(work, ok, fail)
