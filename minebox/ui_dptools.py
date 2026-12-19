"""2.8.0 windows of the Datapack Editor: history (versions) and map (who calls whom)."""
import html
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QSpinBox, QSplitter, QTabWidget,
                               QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .i18n import _tr
from . import dphistory as H, dpmap
from .ui import EscDialog, err_text
from .ui_extras import buttons

MARK = {"added": "+", "removed": "−", "changed": "≠"}
COLOR = {"+": "#3fb950", "-": "#ff6b6b", "@": "#8b95a5"}


def when(t):
    return time.strftime("%d/%m/%Y %H:%M", time.localtime(t))


class HistoryDialog(EscDialog):
    def __init__(self, page):
        super().__init__(page)
        self.page, self.root, self.shown = page, page.root, []
        self.setWindowTitle(_tr("History — {}").format(self.root.name))
        self.resize(980, 600)
        lay = QVBoxLayout(self)
        s = page.win.settings
        self.auto = QCheckBox(_tr("Save versions by itself when I save files, at most one every"))
        self.auto.setChecked(bool(s["dp_history_auto"]))
        self.every = QSpinBox()
        self.every.setRange(1, 240)
        self.every.setSuffix(" min")
        self.every.setValue(int(s["dp_history_minutes"]))
        self.auto.toggled.connect(self.prefs)
        self.every.valueChanged.connect(self.prefs)
        top = QHBoxLayout()
        top.addWidget(self.auto)
        top.addWidget(self.every)
        top.addStretch()
        lay.addLayout(top)
        self.vers = QListWidget()
        self.vers.setSelectionMode(QListWidget.ExtendedSelection)
        self.vers.itemSelectionChanged.connect(self.pick_version)
        mid = QWidget()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(0, 0, 0, 0)
        self.what = QLabel("")
        self.what.setWordWrap(True)
        self.what.setObjectName("muted")
        self.changes = QListWidget()
        self.changes.currentRowChanged.connect(self.show_diff)
        ml.addWidget(self.what)
        ml.addWidget(self.changes, 1)
        self.view = QTextBrowser()
        self.view.setLineWrapMode(QTextBrowser.NoWrap)
        sp = QSplitter()
        for w in (self.vers, mid, self.view):
            sp.addWidget(w)
        sp.setSizes([270, 260, 450])
        lay.addWidget(sp, 1)
        self.msg = QLabel(_tr("Pick one version to see what changed from it until now, or two to compare them."))
        self.msg.setWordWrap(True)
        self.msg.setObjectName("muted")
        lay.addWidget(self.msg)
        lay.addLayout(buttons((_tr("Save a version now…"), self.make), (_tr("Go back to this version…"), self.go_back), (_tr("Bring back only this file…"), self.one_file),
                              (_tr("Delete"), self.drop)))
        self.fill()

    def prefs(self, *_):
        s = self.page.win.settings
        s["dp_history_auto"], s["dp_history_minutes"] = self.auto.isChecked(), self.every.value()
        s.save()
        if self.auto.isChecked() and not self.all:
            self.page.history_auto(0)
            self.fill()

    def fill(self, keep=None):
        self.all = H.versions(self.root)
        self.vers.clear()
        kinds = {"manual": _tr("by hand"), "auto": _tr("automatic"), "before": _tr("safety copy")}
        for v in self.all:
            it = QListWidgetItem(f"{when(v.time)}  ·  {kinds.get(v.kind, v.kind)}" + (f"\n{v.note}" if v.note else ""))
            it.setData(Qt.UserRole, v.id)
            self.vers.addItem(it)
            if v.id == keep:
                it.setSelected(True)
        if not self.all:
            self.msg.setText(_tr("No versions yet. Save one now, or turn on the automatic ones above."))
        if not keep:
            self.pick_version()

    def picked(self):
        ids = {i.data(Qt.UserRole) for i in self.vers.selectedItems()}
        return [v for v in self.all if v.id in ids]

    def pick_version(self):
        self.changes.clear()
        self.view.clear()
        p, self.shown = self.picked(), []
        if not p or len(p) > 2:
            return self.what.setText("")
        try:
            if len(p) == 2:  # newest first in the list
                self.old, self.new = p[1].files, p[0].files
                self.what.setText(_tr("From {} to {}:").format(when(p[1].time), when(p[0].time)))
            else:
                self.old, self.new = p[0].files, None
                self.what.setText(_tr("From {} until now:").format(when(p[0].time)))
            self.shown = H.compare(self.old, self.new if self.new is not None else H.current(self.root))
        except OSError as e:
            return self.what.setText(err_text(e))
        for st, n in self.shown:
            self.changes.addItem(f"{MARK[st]}  {n}")
        if not self.shown:
            self.what.setText(_tr("Nothing changed."))
        elif self.changes.count():
            self.changes.setCurrentRow(0)

    def show_diff(self, row):
        if not 0 <= row < len(self.shown):
            return self.view.clear()
        n = self.shown[row][1]
        try:
            d = H.diff(H.content(self.root, self.old, n), H.content(self.root, self.new, n), n)
        except OSError as e:
            return self.view.setPlainText(err_text(e))
        if d is None:
            return self.view.setPlainText(_tr("This file is not text, so the lines cannot be compared."))
        out = []
        for sign, text in d[:4000]:
            t = html.escape((_tr("line") + " " + text) if sign == "@" else f"{sign} {text}")
            out.append(f"<span style='color:{COLOR[sign]}'>{t}</span>" if sign in COLOR else t)
        self.view.setHtml("<pre>" + "\n".join(out) + "</pre>" if out else _tr("Only line endings changed."))

    def make(self):
        if not self.page.save_all():
            return
        note, ok = QInputDialog.getText(self, _tr("Save a version"), _tr("Note (optional), for example: before the boss"))
        if not ok:
            return
        try:
            v = H.save(self.root, "manual", note.strip())
        except OSError as e:
            return QMessageBox.warning(self, _tr("History"), err_text(e))
        self.fill()
        self.msg.setText(_tr("Version saved.") if v else _tr("Nothing changed since the last version."))

    def one(self):
        p = self.picked()
        if len(p) == 1:
            return p[0]
        self.msg.setText(_tr("Pick one version first."))

    def _restore(self, v, names):
        if not self.page.save_all():  # unsaved text goes into the safety copy too
            return
        try:
            H.restore(self.root, v, names)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, _tr("History"), err_text(e))
        self.page.reload_tree()
        self.page.reload_open_tabs()
        for t in self.page.tabs_list():  # files that this version did not have
            if not t.path.exists():
                self.page.close_tab(self.page.tabs.indexOf(t), ask=False)
        self.fill()
        self.msg.setText(_tr("Done. How it was before is the newest version in the list."))

    def go_back(self):
        v = self.one()
        if v and QMessageBox.question(self, _tr("History"), _tr("Put the whole datapack back to how it was on {}?\n\nHow it is now is saved as a version first.").format(when(v.time))) == QMessageBox.Yes:
            self._restore(v, None)

    def one_file(self):
        v, r = self.one(), self.changes.currentRow()
        if v and 0 <= r < len(self.shown):
            self._restore(v, [self.shown[r][1]])

    def drop(self):
        p = self.picked()
        if p and QMessageBox.question(self, _tr("Delete"), _tr("Delete {} version(s) from the history? The datapack itself does not change.").format(len(p))) == QMessageBox.Yes:
            H.delete(self.root, [v.id for v in p])
            self.fill()


class MapDialog(EscDialog):
    """Text tree of who calls whom."""

    def __init__(self, page):
        super().__init__(page)
        self.page, self.root = page, page.root
        self.setWindowTitle(_tr("Datapack map — {}").format(self.root.name))
        self.resize(760, 600)
        lay = QVBoxLayout(self)
        self.head = QLabel("")
        self.head.setWordWrap(True)
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText(_tr("Show who calls a function: type part of its name…"))
        self.find_edit.setClearButtonEnabled(True)
        self.find_edit.textChanged.connect(self.lookup)
        self.tabs = QTabWidget()
        self.tree, self.lost, self.gone = QTreeWidget(), QTreeWidget(), QTreeWidget()
        for t, name in ((self.tree, _tr("Who calls whom")), (self.lost, _tr("Not used")), (self.gone, _tr("Missing"))):
            t.setHeaderHidden(True)
            t.itemDoubleClicked.connect(self.open_row)
            self.tabs.addTab(t, name)
        self.tree.itemExpanded.connect(self.grow)
        self.foot = QLabel(_tr("Double-click opens the file on the line of the call."))
        self.foot.setWordWrap(True)
        self.foot.setObjectName("muted")
        for w in (self.head, self.find_edit):
            lay.addWidget(w)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self.foot)
        lay.addLayout(buttons((_tr("Update"), self.build)))
        self.build()

    def build(self):
        self.page.save_all()
        self.map = m = dpmap.build(self.root)
        self.head.setText(_tr("{} functions, {} never called, {} calls to functions that do not exist.").format(len(m.functions), len(m.unused), len(m.missing)))
        self.tabs.setTabText(1, _tr("Not used") + f" ({len(m.unused)})")
        self.tabs.setTabText(2, _tr("Missing") + f" ({len(m.missing)})")
        self.lost.clear()
        note = QTreeWidgetItem([_tr("Nothing in this datapack calls these. You may still run them by hand, in a command block or from another datapack.")])
        self.lost.addTopLevelItem(note)
        for i in m.unused:
            self.lost.addTopLevelItem(self.row(i, m.functions[i], 0))
        self.gone.clear()
        for c in m.missing:
            self.gone.addTopLevelItem(self.row(f"{c.target}    ←  {c.file}:{c.line}", c.file, c.line))
        self.lookup()

    def row(self, text, file="", line=0):
        it = QTreeWidgetItem([text])
        it.setToolTip(0, text)
        it.setData(0, Qt.UserRole, (file, line))
        return it

    def place(self, name):
        return self.map.functions.get(name) or self.map.tags.get(name) or ""

    def lookup(self, *_):
        m, t = self.map, self.find_edit.text().strip().lower()
        self.tree.clear()
        if t:
            hits = [n for n in (*m.functions, *m.tags) if t in n.lower()][:200]
            for n in hits:
                top = self.row(n, self.place(n))
                self.tree.addTopLevelItem(top)
                for c in m.used_by.get(n, []):
                    top.addChild(self.row(_tr("called by {}").format(c.target) + (f"  ({_tr('line')} {c.line})" if c.line else ""), c.file, c.line))
                if not top.childCount():
                    top.addChild(self.row(_tr("nobody calls it")))
                if len(hits) <= 20:
                    top.setExpanded(True)
            return self.tabs.setCurrentIndex(0)
        for label, calls in m.starts:
            nice = {"#minecraft:load": _tr("When the datapack loads (load)"), "#minecraft:tick": _tr("Every tick (tick)")}.get(label, label)
            top = self.row(nice, calls[0].file if calls else "", 0)
            self.tree.addTopLevelItem(top)
            self.kids(top, [x for c in calls for x in m.calls.get(c.target, [])] if label.startswith("#") else calls, ())
            top.setExpanded(True)
        if not m.starts:
            self.tree.addTopLevelItem(self.row(_tr("Nothing starts by itself: there is no load, no tick, and no advancement that runs a function.")))

    def kids(self, parent, calls, above):
        names = {**self.map.functions, **self.map.tags}
        seen = {}
        for c in calls:
            for t in dpmap.matches(c.target, names) or [None]:
                key = t or c.target
                if key in seen:
                    seen[key] += 1
                    continue
                seen[key] = 1
                if t is None:
                    own = any(x.target == c.target for x in self.map.missing)
                    parent.addChild(self.row(f"{c.target}  — " + (_tr("does not exist") if own else _tr("from outside this datapack, or chosen while running")), c.file, c.line))
                    continue
                loop = t in above
                it = self.row(t + ("  ↻ " + _tr("calls itself again") if loop else ""), c.file if c.line else names[t], c.line)
                it.setData(0, Qt.UserRole + 1, (t, (*above, t)))
                parent.addChild(it)
                if not loop and self.map.calls.get(t):
                    it.addChild(QTreeWidgetItem([""]))  # filled when it is opened

    def grow(self, it):
        info = it.data(0, Qt.UserRole + 1)
        if info and it.childCount() == 1 and not it.child(0).text(0):
            it.takeChild(0)
            self.kids(it, self.map.calls.get(info[0], []), tuple(info[1]))

    def open_row(self, it, _col=0):
        f, line = it.data(0, Qt.UserRole) or ("", 0)
        if f and (self.root / f).is_file() and self.page.root == self.root:
            self.page.open_file(self.root / f)
            if line:
                self.page.goto(line)
