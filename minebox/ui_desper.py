"""Desper page: task manager + "awaken" suggestions."""
from PySide6.QtCore import QItemSelectionModel, QPointF, QTimer, Qt
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QProgressBar, QPushButton, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from .i18n import _tr
from . import desper, theme
from .ui_look import EmptyHint, dress_buttons, more, popup, tab_icons
from .ui import run_async

COLS = ("Name", "PID", "CPU", "Memory", "Threads", "Kind", "User", "State")
SORTS = (("cpu", "CPU"), ("ram", "Memory"), ("name", "Name"), ("pid", "PID"))


def eye_pixmap(size=40, accent="#e5383b"):
    """The Desper logo: an open eye."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    w = size / 40.0
    c = QColor(accent)
    p.setPen(QPen(c, 2.6 * w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    from PySide6.QtGui import QPainterPath
    path = QPainterPath()
    path.moveTo(3 * w, 20 * w)
    path.quadTo(20 * w, 4 * w, 37 * w, 20 * w)
    path.quadTo(20 * w, 36 * w, 3 * w, 20 * w)
    p.drawPath(path)
    p.setBrush(c)
    p.setPen(Qt.NoPen)
    p.drawEllipse(QPointF(20 * w, 20 * w), 7 * w, 7 * w)
    p.setBrush(QColor("#ffffff"))
    p.drawEllipse(QPointF(22.5 * w, 17.5 * w), 2.2 * w, 2.2 * w)
    p.end()
    return pm


class NumItem(QTableWidgetItem):
    pass


class DesperPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.sampler = desper.Sampler() if desper.AVAILABLE else None
        self.procs, self.stats, self.sort_key, self.busy = [], desper.Stats(), "cpu", False
        self.shown = []  # procs in table order
        self.sugg = []
        self.logo = QLabel()
        self.logo.setPixmap(eye_pixmap(36, theme.ACCENTS["red"]))
        title = QLabel(_tr('Desper'))
        title.setObjectName("title")
        sub = QLabel(_tr('See what is slowing this PC down, and close it.'))
        sub.setObjectName("muted")
        head = QHBoxLayout()
        head.addWidget(self.logo)
        tcol = QVBoxLayout()
        tcol.setSpacing(0)
        tcol.addWidget(title)
        tcol.addWidget(sub)
        head.addLayout(tcol)
        head.addStretch(1)

        self.cpu_bar, self.mem_bar = QProgressBar(), QProgressBar()
        for b in (self.cpu_bar, self.mem_bar):
            b.setRange(0, 100)
            b.setTextVisible(True)
            b.setFixedWidth(220)
        self.cpu_bar.setFormat(_tr('CPU %p%'))
        self.mem_bar.setFormat(_tr('Memory %p%'))
        self.sys_info = QLabel("")
        self.sys_info.setObjectName("muted")
        self.sys_info.setWordWrap(True)
        bars = QHBoxLayout()
        bars.addWidget(self.cpu_bar)
        bars.addWidget(self.mem_bar)
        bars.addWidget(self.sys_info, 1)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.build_procs_tab(), _tr('Open programs'))
        self.tabs.addTab(self.build_awaken_tab(), _tr('Make the PC lighter'))
        tab_icons(self.tabs, "list", "sparkles")
        self.tabs.currentChanged.connect(self.tab_changed)

        self.note = QLabel("")
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.addLayout(head)
        lay.addLayout(bars)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self.note)

        dress_buttons(self)
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.refresh_data)
        sc = QShortcut(QKeySequence("Ctrl+Home"), self)
        sc.setContext(Qt.WidgetWithChildrenShortcut)
        sc.activated.connect(self.go_top)
        if not desper.AVAILABLE:
            self.tabs.setEnabled(False)
            self.note.setText(_tr("Desper needs the psutil package. Arch: sudo pacman -S python-psutil · Other: pip install psutil"))

    # ----- tabs -----
    def build_procs_tab(self):
        w = QWidget()
        self.search = QLineEdit()
        self.search.setPlaceholderText(_tr('Search by name, PID or command…'))
        self.search.textChanged.connect(self.fill_table)
        self.only_mine = QCheckBox(_tr('Only my processes'))
        self.only_mine.setChecked(True)
        self.only_mine.toggled.connect(self.fill_table)
        self.paused = QCheckBox(_tr('Pause updates'))
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        self.sort_btns = {}
        top.addWidget(QLabel(_tr('Sort by:')))
        for key, label in SORTS:
            b = QPushButton(_tr(label))
            b.setCheckable(True)
            b.setChecked(key == self.sort_key)
            b.clicked.connect(lambda _=False, k=key: self.set_sort(k))
            self.sort_btns[key] = b
            if key in ("cpu", "ram"):  # the headers of the table sort by the others
                top.addWidget(b)
            else:
                b.setParent(w)
                b.hide()
        b_top = QPushButton(_tr('Go to top'))
        b_top.setToolTip(_tr('Ctrl+Home'))
        b_top.clicked.connect(self.go_top)
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels([_tr(c) for c in COLS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.sectionClicked.connect(self.header_clicked)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.context_menu)
        self.table.itemSelectionChanged.connect(self.update_buttons)
        self.b_end = QPushButton(_tr('End process'))
        self.b_end.clicked.connect(lambda: self.end_selected(False))
        self.b_force = QPushButton(_tr('Force end'))
        self.b_force.clicked.connect(lambda: self.end_selected(True))
        self.b_pause = QPushButton(_tr('Pause'))
        self.b_pause.clicked.connect(lambda: self.pause_selected(False))
        self.b_resume = QPushButton(_tr('Resume'))
        self.b_resume.clicked.connect(lambda: self.pause_selected(True))
        self.b_copy = QPushButton(_tr('Copy command'))
        self.b_copy.clicked.connect(self.copy_cmd)
        bar = QHBoxLayout()
        bar.addWidget(self.b_end)
        bar.addWidget(self.only_mine)
        bar.addWidget(self.paused)
        bar.addStretch(1)
        bar.addWidget(more(self.b_force, self.b_pause, self.b_resume, None, self.b_copy, b_top))
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.addLayout(top)
        lay.addWidget(self.table, 1)
        lay.addLayout(bar)
        self.update_buttons()
        return w

    def build_awaken_tab(self):
        w = QWidget()
        info = QLabel(_tr("Looks for programs of yours that are eating memory or CPU for nothing. Nothing is closed until you tick it and confirm. The system, your desktop, games and Igor's Box are never listed."))
        info.setWordWrap(True)
        info.setObjectName("muted")
        self.sugg_list = QListWidget()
        self.sugg_list.itemChanged.connect(self.sugg_changed)
        self.sugg_status = QLabel("")
        self.sugg_status.setObjectName("muted")
        self.sugg_status.setWordWrap(True)
        b_scan = QPushButton(_tr('Scan again'))
        b_scan.clicked.connect(self.scan)
        b_all = QPushButton(_tr('Select all'))
        b_all.clicked.connect(lambda: self.tick_all(True))
        b_none = QPushButton(_tr('Select none'))
        b_none.clicked.connect(lambda: self.tick_all(False))
        self.b_wake = QPushButton(_tr('End selected'))
        self.b_wake.clicked.connect(self.end_suggested)
        self.b_wake.setEnabled(False)
        bar = QHBoxLayout()
        for b in (self.b_wake, b_all, b_none):
            bar.addWidget(b)
        bar.addStretch(1)
        bar.addWidget(b_scan)
        EmptyHint(self.sugg_list, "circle-check", _tr("Nothing to close"), _tr("No program of yours is wasting memory or CPU now."))
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.addWidget(info)
        lay.addWidget(self.sugg_list, 1)
        lay.addWidget(self.sugg_status)
        lay.addLayout(bar)
        return w

    # ----- life cycle -----
    def on_show(self):
        if not desper.AVAILABLE:
            return
        self.refresh_data()
        self.timer.start()

    def on_hide(self):
        self.timer.stop()

    def tab_changed(self, i):
        if i == 1:
            self.scan()

    def refresh_data(self):
        if self.busy or not self.sampler or self.paused.isChecked():
            return
        self.busy = True
        run_async(self.sampler.snapshot, self.apply_data, self.sample_failed)

    def sample_failed(self, e):
        self.busy = False
        self.note.setText(str(e))

    def apply_data(self, res):
        self.busy = False
        self.procs, self.stats = res
        self.show_stats()
        self.fill_table()

    def show_stats(self):
        s = self.stats
        self.cpu_bar.setValue(int(s.cpu))
        self.mem_bar.setValue(int(s.mem_percent))
        parts = [_tr("Memory {} of {}").format(desper.fmt_bytes(s.mem_used), desper.fmt_bytes(s.mem_total))]
        if s.swap_total:
            parts.append(_tr("Swap {} of {}").format(desper.fmt_bytes(s.swap_used), desper.fmt_bytes(s.swap_total)))
        if any(s.load):
            parts.append(_tr("Load {:.2f} {:.2f} {:.2f}").format(*s.load))
        parts.append(_tr("Network ↓ {}/s ↑ {}/s").format(desper.fmt_bytes(s.net_down), desper.fmt_bytes(s.net_up)))
        parts.append(_tr("Disk read {}/s write {}/s").format(desper.fmt_bytes(s.disk_read), desper.fmt_bytes(s.disk_write)))
        if s.temp:
            parts.append(_tr("Hottest sensor {:.0f} °C").format(s.temp))
        parts.append(_tr("{} processes").format(s.procs))
        parts.append(_tr("Up {}").format(desper.fmt_uptime(s.uptime)))
        self.sys_info.setText(" · ".join(parts[:1] + parts[-2:]))
        for x in (self.sys_info, self.cpu_bar, self.mem_bar):
            x.setToolTip("\n".join(parts))

    # ----- table -----
    def set_sort(self, key):
        self.sort_key = key
        for k, b in self.sort_btns.items():
            b.setChecked(k == key)
        self.fill_table()
        self.go_top()

    def header_clicked(self, col):
        key = {0: "name", 1: "pid", 2: "cpu", 3: "ram"}.get(col)
        if key:
            self.set_sort(key)

    def go_top(self):
        self.table.scrollToTop()
        if self.table.rowCount():
            self.table.selectRow(0)

    def fill_table(self):
        q = self.search.text().strip().lower()
        rows = [p for p in self.procs if (not self.only_mine.isChecked() or p.mine)
                and (not q or q in p.name.lower() or q in str(p.pid) or q in p.cmd.lower())]
        rows = desper.sort_procs(rows, self.sort_key)
        keep = {self.shown[r.row()].pid for r in self.table.selectionModel().selectedRows() if r.row() < len(self.shown)}
        scroll = self.table.verticalScrollBar().value()
        self.shown = rows
        self.table.setUpdatesEnabled(False)
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for r, p in enumerate(rows):
            vals = (p.name, str(p.pid), f"{p.cpu:.1f}%", desper.fmt_bytes(p.rss), str(p.threads),
                    _tr(p.kind) if p.kind else "", p.user, p.status)
            for c, v in enumerate(vals):
                it = self.table.item(r, c)
                if it is None:
                    it = QTableWidgetItem()
                    self.table.setItem(r, c, it)
                it.setText(v)
                it.setToolTip(p.cmd)
                if c in (1, 2, 3, 4):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if p.pid in keep:
                idx = self.table.model().index(r, 0)
                self.table.selectionModel().select(idx, QItemSelectionModel.Select | QItemSelectionModel.Rows)
        self.table.blockSignals(False)
        self.table.setUpdatesEnabled(True)
        self.table.verticalScrollBar().setValue(scroll)
        self.update_buttons()

    def selected(self):
        return [self.shown[r.row()] for r in self.table.selectionModel().selectedRows() if r.row() < len(self.shown)]

    def update_buttons(self):
        sel = self.selected()
        ok = bool(sel) and all(not desper.check_end(p) for p in sel)
        for b in (self.b_end, self.b_force, self.b_pause, self.b_resume):
            b.setEnabled(ok)
        self.b_copy.setEnabled(len(sel) == 1)

    def context_menu(self, pos):
        sel = self.selected()
        if not sel:
            return
        m = QMenu(self)
        m.addAction(_tr('End process'), lambda: self.end_selected(False))
        m.addAction(_tr('Force end'), lambda: self.end_selected(True))
        m.addAction(_tr('End with its children'), lambda: self.end_selected(False, True))
        m.addSeparator()
        m.addAction(_tr('Pause'), lambda: self.pause_selected(False))
        m.addAction(_tr('Resume'), lambda: self.pause_selected(True))
        pm = m.addMenu(_tr('Priority'))
        pm.addAction(_tr('Low'), lambda: self.priority_selected("low"))
        pm.addAction(_tr('Normal'), lambda: self.priority_selected("normal"))
        pm.addAction(_tr('High'), lambda: self.priority_selected("high"))
        m.addSeparator()
        m.addAction(_tr('Copy command'), self.copy_cmd)
        popup(m, self.table.viewport().mapToGlobal(pos))

    def copy_cmd(self):
        sel = self.selected()
        if sel:
            QGuiApplication.clipboard().setText(sel[0].cmd)
            self.note.setText(_tr('Copied to clipboard'))

    # ----- actions -----
    def confirm_end(self, sel, force, tree):
        names = ", ".join(f"{p.name} ({p.pid})" for p in sel[:6]) + (" …" if len(sel) > 6 else "")
        crit = [p for p in sel if p.critical]
        text = (_tr("Force end {}?\nIt is closed immediately and unsaved work is lost.") if force
                else _tr("End {}?\nThe program is asked to close; unsaved work may be lost.")).format(names)
        if tree:
            text += "\n" + _tr("Its child processes are ended too.")
        if crit:
            text += "\n\n" + _tr("WARNING: {} looks important to your desktop or system. Ending it can log you out or freeze the session.").format(
                ", ".join(p.name for p in crit[:4]))
        box = QMessageBox.question(self, _tr('Desper'), text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return box == QMessageBox.Yes

    def end_selected(self, force, tree=False):
        sel = self.selected()
        if not sel or not self.confirm_end(sel, force, tree):
            return
        self.run_end(sel, force, tree)

    def run_end(self, sel, force=False, tree=False):
        errs = []
        for p in sel:
            ok, msg = desper.end(p, force, tree)
            if not ok:
                errs.append(f"{p.name} ({p.pid}): {msg}")
        self.note.setText("\n".join(errs) if errs else _tr("Done: {} process(es) ended.").format(len(sel)))
        self.refresh_data()
        return errs

    def pause_selected(self, resume):
        errs = [f"{p.name}: {m}" for p in self.selected() for ok, m in [desper.pause(p, resume)] if not ok]
        self.note.setText("\n".join(errs))
        self.refresh_data()

    def priority_selected(self, level):
        errs = [f"{p.name}: {m}" for p in self.selected() for ok, m in [desper.set_priority(p, level)] if not ok]
        self.note.setText("\n".join(errs))

    # ----- awaken -----
    def scan(self):
        if not self.sampler:
            return
        if not self.procs:
            run_async(self.sampler.snapshot, self.finish_scan_first, self.sample_failed)
            return
        self.show_suggestions()

    def finish_scan_first(self, res):
        self.procs, self.stats = res
        self.show_suggestions()

    def show_suggestions(self):
        self.sugg = desper.suggestions(self.procs, self.sampler)
        self.sugg_list.blockSignals(True)
        self.sugg_list.clear()
        for s in self.sugg:
            it = QListWidgetItem(f"{s.proc.name} (PID {s.proc.pid}) — {s.reason}")
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked)
            it.setToolTip(s.proc.cmd)
            self.sugg_list.addItem(it)
        self.sugg_list.blockSignals(False)
        pct = self.stats.mem_percent
        if not self.sugg:
            self.sugg_status.setText(_tr("Nothing to wake up right now. Memory is at {:.0f}%.").format(pct))
        else:
            self.sugg_status.setText(_tr("{} suggestion(s). Memory is at {:.0f}%.").format(len(self.sugg), pct))
        self.sugg_changed()

    def ticked(self):
        return [self.sugg[i] for i in range(self.sugg_list.count()) if self.sugg_list.item(i).checkState() == Qt.Checked]

    def tick_all(self, on):
        for i in range(self.sugg_list.count()):
            self.sugg_list.item(i).setCheckState(Qt.Checked if on else Qt.Unchecked)

    def sugg_changed(self, _item=None):
        self.b_wake.setEnabled(bool(self.ticked()))

    def end_suggested(self):
        chosen = self.ticked()
        if not chosen:
            return
        total = sum(s.saves for s in chosen)
        names = "\n".join(f"• {s.proc.name} ({s.proc.pid})" for s in chosen[:12]) + ("\n…" if len(chosen) > 12 else "")
        text = _tr("End these {} program(s)?\n\n{}\n\nUp to {} of memory comes back. Unsaved work in them is lost.").format(
            len(chosen), names, desper.fmt_bytes(total))
        if QMessageBox.question(self, _tr('Desper'), text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        errs = self.run_end([s.proc for s in chosen])
        if errs:
            QMessageBox.warning(self, _tr('Desper'), "\n".join(errs))
        QTimer.singleShot(1200, self.scan_after_end)

    def scan_after_end(self):
        self.procs = []
        self.scan()
