"""Tasks tab of the Server Manager: things that happen by themselves at a time or every so often."""
import time

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox,
                               QTimeEdit, QVBoxLayout, QWidget)

from . import serverextras, tasks
from .i18n import _tr
from .ui import EscDialog, TallRows
from .ui_look import EmptyHint, more, needs_selection


def when_text(at, now=None):
    """Next: today at 04:00"""
    if not at:
        return ""
    now = now or time.time()
    days = (time.mktime(time.localtime(at)[:3] + (12, 0, 0, 0, 0, -1)) - time.mktime(time.localtime(now)[:3] + (12, 0, 0, 0, 0, -1))) / 86400
    hm = time.strftime("%H:%M", time.localtime(at))
    n = round(days)
    return _tr("today at {}").format(hm) if n == 0 else _tr("tomorrow at {}").format(hm) if n == 1 else _tr("in {} days, at {}").format(n, hm)


class TaskDialog(EscDialog):
    def __init__(self, parent, task=None):
        super().__init__(parent)
        self.setWindowTitle(_tr("Edit task") if task else _tr("New task"))
        self.setMinimumWidth(500)
        t = dict(task) if task else tasks.new()
        self.task = t
        self.form = f = QFormLayout(self)
        f.setVerticalSpacing(10)
        self.what, self.text, self.mode = QComboBox(), QLineEdit(t["text"]), QComboBox()
        for key, name in (("restart", _tr("Restart the server")), ("backup", _tr("Back up the world")), ("say", _tr("Write something in the chat")), ("command", _tr("Run a command")),
                          ("start", _tr("Start the server")), ("stop", _tr("Stop the server"))):
            self.what.addItem(name, key)
        self.what.setCurrentIndex(max(0, self.what.findData(t["action"])))
        self.mode.addItem(_tr("At a time of the day"), "daily")
        self.mode.addItem(_tr("Every so often"), "every")
        self.mode.setCurrentIndex(max(0, self.mode.findData(t["mode"])))
        self.at = QTimeEdit(QTime.fromString(t["time"], "HH:mm"))
        self.at.setDisplayFormat("HH:mm")
        self.days = []
        self.day_row = QWidget()
        dl = QHBoxLayout(self.day_row)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(4)
        for n, name in enumerate((_tr("Mon"), _tr("Tue"), _tr("Wed"), _tr("Thu"), _tr("Fri"), _tr("Sat"), _tr("Sun"))):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setChecked(n in t["days"])
            self.days.append(b)
            dl.addWidget(b)
        self.every_row, self.every, self.unit = QWidget(), QSpinBox(), QComboBox()
        el = QHBoxLayout(self.every_row)
        el.setContentsMargins(0, 0, 0, 0)
        self.unit.addItem(_tr("minutes"), 1)
        self.unit.addItem(_tr("hours"), 60)
        hours = t["minutes"] % 60 == 0
        self.unit.setCurrentIndex(1 if hours else 0)
        self.every.setRange(1, 1440)
        self.every.setValue(t["minutes"] // 60 if hours else t["minutes"])
        el.addWidget(self.every)
        el.addWidget(self.unit)
        el.addStretch()
        self.warn = QCheckBox(_tr("Tell the players in the chat 5 minutes and 1 minute before"))
        self.warn.setChecked(bool(t["warn"]))
        self.note = QLabel("")
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        f.addRow(_tr("What"), self.what)
        f.addRow(_tr("Text"), self.text)
        f.addRow(_tr("When"), self.mode)
        f.addRow(_tr("Time of the day"), self.at)
        f.addRow(_tr("Days"), self.day_row)
        f.addRow(_tr("Every"), self.every_row)
        f.addRow("", self.warn)
        f.addRow("", self.note)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.what.currentIndexChanged.connect(lambda _i: self.sync())
        self.mode.currentIndexChanged.connect(lambda _i: self.sync())
        self.sync()

    def sync(self):
        a = self.what.currentData()
        if a == "start" and self.mode.currentData() == "every":
            self.mode.setCurrentIndex(0)
        self.mode.setEnabled(a != "start")
        daily, f = self.mode.currentData() == "daily", self.form
        f.setRowVisible(self.text, a in ("say", "command"))
        self.text.setPlaceholderText(_tr("e.g. Remember to drink water!") if a == "say" else _tr("e.g. weather clear"))
        f.setRowVisible(self.at, daily)
        f.setRowVisible(self.day_row, daily)
        f.setRowVisible(self.every_row, not daily)
        f.setRowVisible(self.warn, a in ("restart", "stop"))
        self.note.setText("" if daily else _tr("It counts from the moment the server is ready, and stops with it."))
        f.setRowVisible(self.note, not daily)
        self.adjustSize()

    def accept(self):
        self.task.update(action=self.what.currentData(), text=tasks.clean(self.text.text()), mode=self.mode.currentData(), time=self.at.time().toString("HH:mm"),
                         days=[n for n, b in enumerate(self.days) if b.isChecked()], minutes=self.every.value() * self.unit.currentData(), warn=self.warn.isChecked())
        bad = tasks.problem(self.task)
        if bad:
            return QMessageBox.warning(self, self.windowTitle(), bad)
        super().accept()


class TasksTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page, self.srv, self.tasks, self.filling = page, None, [], False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        self.list = QListWidget()
        self.list.setItemDelegate(TallRows(self.list))
        self.list.itemChanged.connect(self.ticked)
        self.list.itemDoubleClicked.connect(lambda _i: self.edit())
        bs = []
        for text, fn in ((_tr("New task"), self.add), (_tr("Edit"), self.edit), (_tr("Do it now"), self.run_now), (_tr("Delete"), self.delete)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            bs.append(b)
        bs[0].setDefault(True)
        row = QHBoxLayout()
        row.addWidget(bs[0])
        row.addWidget(bs[1])
        row.addStretch()
        row.addWidget(more(bs[2], None, bs[3]))
        needs_selection(self.list, *bs[1:])
        EmptyHint(self.list, "clock", _tr("No tasks"), _tr("Restart every night, save a backup every few hours, remind the players of something: Igor's Box does it by itself."))
        note = QLabel(_tr("Tasks only run while Igor's Box is open. What was missed is not done later."))
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addLayout(row)
        lay.addWidget(note)
        lay.addWidget(self.list, 1)

    def set_server(self, srv):
        self.srv = srv
        self.tasks = serverextras.load(srv.id)["tasks"] if srv else []
        self.fill()

    def showEvent(self, e):
        super().showEvent(e)
        self.fill()

    def fill(self):
        keep, self.filling = self.list.currentRow(), True
        self.list.clear()
        r = self.page.runner(self.srv) if self.srv else None
        since = r.ready_at if r and r.state == "running" else None
        for t in self.tasks:
            what, when = tasks.describe(t)
            nxt = when_text(tasks.next_time(t, time.time(), since))
            it = QListWidgetItem(what + "\n" + when + (("  ·  " + _tr("next: {}").format(nxt)) if nxt else ""))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if t.get("on") else Qt.Unchecked)
            self.list.addItem(it)
        self.list.setCurrentRow(min(keep, self.list.count() - 1))
        self.filling = False

    def store(self):
        serverextras.put(self.srv.id, "tasks", self.tasks)
        self.fill()

    def ticked(self, it):
        r = self.list.row(it)
        if not self.filling and 0 <= r < len(self.tasks):
            self.tasks[r]["on"] = it.checkState() == Qt.Checked
            self.store()

    def selected(self):
        r = self.list.currentRow()
        return r if 0 <= r < len(self.tasks) else None

    def add(self):
        if self.srv:
            d = TaskDialog(self)
            if d.exec():
                self.tasks.append(d.task)
                self.store()
                self.list.setCurrentRow(len(self.tasks) - 1)

    def edit(self):
        r = self.selected()
        if r is not None:
            d = TaskDialog(self, self.tasks[r])
            if d.exec():
                self.tasks[r] = d.task
                self.store()

    def run_now(self):
        r = self.selected()
        if r is not None:
            self.page.run_task(self.srv, self.tasks[r], asked=True)

    def delete(self):
        r = self.selected()
        if r is not None and QMessageBox.question(self, _tr("Delete task"), _tr("Delete “{}”?").format(tasks.describe(self.tasks[r])[0])) == QMessageBox.Yes:
            del self.tasks[r]
            self.store()
