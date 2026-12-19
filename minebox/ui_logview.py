"""Log viewer widget (levels, filters, search, copy, upload) used by the console and the instance window."""
import html
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QGuiApplication, QTextCursor
from PySide6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QTextEdit, QVBoxLayout, QWidget)

from .i18n import _tr
from .ui_look import more
from . import gamelog, paths
from .ui import run_async, err_text

GROUPS = ((_tr("Debug"), {"TRACE", "DEBUG"}), (_tr("Info"), {"INFO"}), (_tr("Warn"), {"WARN"}), (_tr("Error"), {"ERROR", "FATAL"}))
MAX_LINES = 40000


def _esc(ln):
    return html.escape(ln.replace("\t", "    ")).replace(" ", "&nbsp;")


class LogView(QWidget):
    """Coloured log with level filters. Feed it with set_text() or append_text()."""

    def __init__(self, settings=None, title="log"):
        super().__init__()
        self.settings, self.title = settings, title
        self.items, self.last_level = [], "INFO"
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        # widgets first (methods below use them)
        self.view = QTextEdit()
        self.view.setReadOnly(True)
        self.view.setLineWrapMode(QTextEdit.WidgetWidth)
        f = QFont("Consolas" if paths.IS_WIN else "monospace")
        f.setStyleHint(QFont.Monospace)
        f.setPointSize(9)
        self.view.setFont(f)
        self.search = QLineEdit()
        self.search.setPlaceholderText(_tr('Search in log…'))
        self.search.setClearButtonEnabled(True)
        self.checks = {}
        row = QHBoxLayout()
        for name, lvls in GROUPS:
            cb = QCheckBox(name)
            cb.setChecked(True)
            cb.toggled.connect(self.redraw)
            self.checks[name] = cb
            row.addWidget(cb)
        self.wrap = QCheckBox(_tr('Wrap'))
        self.wrap.setChecked(True)
        self.wrap.toggled.connect(self.set_wrap)
        self.follow = QCheckBox(_tr('Follow'))
        self.follow.setChecked(True)
        self.count = QLabel("")
        self.count.setObjectName("muted")
        btn_copy = QPushButton(_tr('Copy'))
        btn_copy.clicked.connect(self.copy_all)
        btn_save = QPushButton(_tr('Save…'))
        btn_save.clicked.connect(self.save_file)
        self.btn_up = QPushButton(_tr('Upload…'))
        self.btn_up.setToolTip(_tr('Upload to mclo.gs to share (asks first)'))
        self.btn_up.clicked.connect(self.upload)
        btn_clear = QPushButton(_tr('Clear'))
        btn_clear.clicked.connect(self.clear_all)
        row.addWidget(self.search, 1)
        low = QHBoxLayout()
        low.addWidget(self.count, 1)
        for b in (btn_copy, btn_save, self.btn_up, btn_clear):
            b.setAutoDefault(False)
        for w in (self.wrap, self.follow, btn_copy, more(btn_save, self.btn_up, None, btn_clear)):
            low.addWidget(w)
        lay.addLayout(row)
        lay.addWidget(self.view, 1)
        lay.addLayout(low)
        self.search.textChanged.connect(self.redraw)

    # --- data in
    def levels(self):
        out = set()
        for name, lvls in GROUPS:
            if self.checks[name].isChecked():
                out |= lvls
        return out

    def set_text(self, text):
        self.items, self.last_level = [], "INFO"
        self.items = gamelog.classify(text.splitlines())
        if self.items:
            self.last_level = self.items[-1][0]
        self.redraw()

    def append_text(self, text):
        new = []
        for ln in text.splitlines():
            lv = gamelog.level_of(ln)
            if lv:
                self.last_level = lv
            elif ln.startswith(("\tat ", "    at ", "Caused by:")) and self.last_level not in ("WARN", "ERROR", "FATAL"):
                self.last_level = "ERROR"
            new.append((lv or self.last_level, ln))
        self.items += new
        if len(self.items) > MAX_LINES:
            del self.items[:len(self.items) - MAX_LINES]
        lv, needle = self.levels(), self.search.text()
        bar = self.view.verticalScrollBar()
        stick = self.follow.isChecked() or bar.value() >= bar.maximum() - 4
        cur = self.view.textCursor()
        cur.movePosition(QTextCursor.End)
        for level, ln in new:
            if gamelog.keep(level, ln, lv, needle):
                color = gamelog.COLORS.get(level, "#d6dbe3")
                cur.insertHtml(f'<span style="color:{color}">{_esc(ln)}</span><br>')
        if stick:
            bar.setValue(bar.maximum())
        self.update_count()

    def clear_all(self):
        self.items = []
        self.redraw()

    # --- view
    def shown(self):
        lv, needle = self.levels(), self.search.text()
        return [(l, t) for l, t in self.items if gamelog.keep(l, t, lv, needle)]

    def redraw(self, *_):
        sh = self.shown()
        parts = []
        for level, ln in sh:
            color = gamelog.COLORS.get(level, "#d6dbe3")
            parts.append(f'<span style="color:{color}">{_esc(ln)}</span>')
        self.view.setHtml('<div style="font-family:monospace">' + "<br>".join(parts) + "</div>")
        bar = self.view.verticalScrollBar()
        if self.follow.isChecked():
            bar.setValue(bar.maximum())
        self.update_count(len(sh))

    def update_count(self, n=None):
        n = len(self.shown()) if n is None else n
        self.count.setText(_tr('{} of {} lines').format(n, len(self.items)))

    def set_wrap(self, on):
        self.view.setLineWrapMode(QTextEdit.WidgetWidth if on else QTextEdit.NoWrap)

    # --- actions
    def plain(self):
        return "\n".join(t for _, t in self.shown())

    def copy_all(self):
        QGuiApplication.clipboard().setText(self.plain())
        self.count.setText(_tr('Copied to clipboard'))

    def save_file(self):
        p = QFileDialog.getSaveFileName(self, _tr('Save log'), str(Path.home() / f"{self.title}.log"), _tr('Log (*.log *.txt)'))[0]
        if p:
            Path(p).write_text(self.plain(), encoding="utf-8")

    def upload(self):
        if self.settings is not None and not self.settings["allow_log_upload"]:
            return QMessageBox.information(self, _tr('Upload log'), _tr('Log upload is turned off in Settings → Privacy.'))
        text = "\n".join(t for _, t in self.items)
        if not text.strip():
            return
        ok = QMessageBox.question(
            self, _tr('Upload log to mclo.gs?'),
            _tr('This sends the whole log to the public site mclo.gs so you can share a link. Logs can contain your username and file paths (mclo.gs hides IP addresses). Continue?')) == QMessageBox.Yes
        if not ok:
            return
        self.btn_up.setEnabled(False)

        def done_(url):
            self.btn_up.setEnabled(True)
            QGuiApplication.clipboard().setText(url)
            QMessageBox.information(self, _tr('Uploaded'), _tr('Link copied to the clipboard:\n{}').format(url))

        def failed(e):
            self.btn_up.setEnabled(True)
            QMessageBox.warning(self, _tr('Upload failed'), err_text(e))

        run_async(gamelog.share, done_, failed, text)
