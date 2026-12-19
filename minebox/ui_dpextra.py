"""Datapack Editor extras: project-wide search/replace and a tellraw generator."""
import json
import re
from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout)

from .i18n import _tr
from .ui import EscDialog

TEXT_EXT = {".mcfunction", ".json", ".mcmeta", ".txt", ".md", ".nbt.json"}


def search_project(root, needle, case=False, regex=False, limit=500):
    """[(path, line_number, line_text)] for every match in text files below root."""
    out = []
    try:
        pat = re.compile(needle if regex else re.escape(needle), 0 if case else re.I)
    except re.error as e:
        raise ValueError(_tr('Bad regular expression: {}').format(e))
    for f in sorted(Path(root).rglob("*")):
        if not f.is_file() or f.suffix.lower() not in TEXT_EXT or ".git" in f.parts:
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if pat.search(line):
                out.append((f, n, line.strip()))
                if len(out) >= limit:
                    return out
    return out


def replace_project(root, needle, repl, case=False, regex=False):
    """Replace in all text files. Returns {path: count}."""
    pat = re.compile(needle if regex else re.escape(needle), 0 if case else re.I)
    done = {}
    for f in sorted(Path(root).rglob("*")):
        if not f.is_file() or f.suffix.lower() not in TEXT_EXT or ".git" in f.parts:
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        new, n = pat.subn((lambda m: repl) if not regex else repl, text)
        if n:
            f.write_text(new, encoding="utf-8")
            done[f] = n
    return done


def tellraw_json(text, color="white", bold=False, italic=False, underlined=False, click_cmd="", hover="", fmt=48):
    new = fmt >= 71  # 1.21.5 renamed the events; the old names are silently ignored
    d = {"text": text, "color": color}
    for k, v in (("bold", bold), ("italic", italic), ("underlined", underlined)):
        if v:
            d[k] = True
    if click_cmd:
        d["click_event" if new else "clickEvent"] = {"action": "run_command", "command" if new else "value": click_cmd}
    if hover:
        d["hover_event" if new else "hoverEvent"] = {"action": "show_text", "value" if new else "contents": hover}
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


COLORS = ["white", "gray", "dark_gray", "black", "red", "dark_red", "gold", "yellow", "green", "dark_green", "aqua",
          "dark_aqua", "blue", "dark_blue", "light_purple", "dark_purple"]


class QuickOpenDialog(EscDialog):
    """Type part of a path, Enter opens. Every word must appear somewhere in it."""

    def __init__(self, parent, root):
        super().__init__(parent)
        self.root, self.chosen = Path(root), None
        self.setWindowTitle(_tr('Open a file'))
        self.resize(560, 420)
        self.files = sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*")
                            if p.is_file() and not any(x.startswith(".git") for x in p.relative_to(self.root).parts))
        lay = QVBoxLayout(self)
        self.q = QLineEdit()
        self.q.setPlaceholderText(_tr('Part of the name, like boss summon'))
        self.q.textChanged.connect(self.narrow)
        self.q.returnPressed.connect(self.take)
        self.q.installEventFilter(self)
        self.list = QListWidget()
        self.list.itemActivated.connect(lambda _i: self.take())
        lay.addWidget(self.q)
        lay.addWidget(self.list, 1)
        self.narrow()

    def narrow(self, *_):
        words = self.q.text().lower().split()
        hits = [f for f in self.files if all(w in f.lower() for w in words)]
        if words:  # matches in the file name come first, then short paths
            hits.sort(key=lambda f: (words[-1] not in f.rsplit("/", 1)[-1].lower(), len(f)))
        self.list.clear()
        self.list.addItems(hits[:300])
        self.list.setCurrentRow(0)

    def eventFilter(self, obj, e):
        if obj is self.q and e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Down, Qt.Key_Up) and self.list.count():
            self.list.setCurrentRow((self.list.currentRow() + (1 if e.key() == Qt.Key_Down else -1)) % self.list.count())
            return True
        return super().eventFilter(obj, e)

    def take(self):
        it = self.list.currentItem()
        if it and not self.chosen:
            self.chosen = self.root / it.text()
            self.accept()


class SearchDialog(EscDialog):
    """Search (and optionally replace) in every file of the datapack."""

    def __init__(self, page):
        super().__init__(page)
        self.page, self.hits = page, []
        self.setWindowTitle(_tr('Search in datapack'))
        self.resize(720, 520)
        lay = QVBoxLayout(self)
        self.q = QLineEdit()
        self.q.setPlaceholderText(_tr('Find…'))
        self.q.returnPressed.connect(self.run)
        self.r = QLineEdit()
        self.r.setPlaceholderText(_tr('Replace with… (optional)'))
        self.case = QCheckBox(_tr('Match case'))
        self.rx = QCheckBox(_tr('Regular expression'))
        go = QPushButton(_tr('Search'))
        go.setDefault(True)
        go.clicked.connect(self.run)
        rep = QPushButton(_tr('Replace all…'))
        rep.clicked.connect(self.replace)
        row = QHBoxLayout()
        for w in (self.case, self.rx, go, rep):
            row.addWidget(w)
        self.list = QListWidget()
        self.list.itemActivated.connect(self.open_hit)
        self.list.itemDoubleClicked.connect(self.open_hit)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        for w in (self.q, self.r):
            lay.addWidget(w)
        lay.addLayout(row)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.status)
        self.q.setFocus()

    def run(self):
        if not self.page.root or not self.q.text():
            return
        try:
            self.hits = search_project(self.page.root, self.q.text(), self.case.isChecked(), self.rx.isChecked())
        except ValueError as e:
            return self.status.setText(str(e))
        self.list.clear()
        for f, n, line in self.hits:
            self.list.addItem(f"{f.relative_to(self.page.root).as_posix()}:{n}   {line[:120]}")
        self.status.setText(_tr('{} match(es)').format(len(self.hits)) + (_tr(' (showing the first 500)') if len(self.hits) >= 500 else ""))

    def open_hit(self, *_):
        r = self.list.currentRow()
        if 0 <= r < len(self.hits):
            f, n, _l = self.hits[r]
            self.page.open_file(f)
            self.page.goto(n)

    def replace(self):
        if not self.page.root or not self.q.text():
            return
        if QMessageBox.question(self, _tr('Replace all'), _tr("Replace “{}” with “{}” in every file of this datapack? Unsaved editor changes are saved first. This can't be undone.").format(self.q.text(), self.r.text())) != QMessageBox.Yes:
            return
        if not self.page.save_all():
            return
        try:
            done = replace_project(self.page.root, self.q.text(), self.r.text(), self.case.isChecked(), self.rx.isChecked())
        except re.error as e:
            return self.status.setText(_tr('Bad regular expression: {}').format(e))
        self.page.reload_open_tabs()
        self.status.setText(_tr('Replaced {} match(es) in {} file(s).').format(sum(done.values()), len(done)))
        self.run()


class TellrawDialog(EscDialog):
    """Builds a tellraw / title command with colours, styles, click and hover."""

    def __init__(self, parent, insert, fmt=48):
        super().__init__(parent)
        self.insert, self.fmt = insert, fmt
        self.setWindowTitle(_tr('Tellraw generator'))
        self.setMinimumWidth(560)
        form = QFormLayout(self)
        self.target = QLineEdit("@a")
        self.cmd = QComboBox()
        self.cmd.addItems(["tellraw", _tr('title (title)'), _tr('title (actionbar)')])
        self.text = QLineEdit(_tr('Hello world'))
        self.color = QComboBox()
        self.color.addItems(COLORS)
        self.color.setEditable(True)
        self.color.setToolTip(_tr("Choose a name or type a HEX colour like #FF8800"))
        self.bold, self.italic, self.under = QCheckBox(_tr('Bold')), QCheckBox(_tr('Italic')), QCheckBox(_tr('Underlined'))
        self.click = QLineEdit()
        self.click.setPlaceholderText(_tr('Command to run on click, e.g. /function demo:menu (optional)'))
        self.hover = QLineEdit()
        self.hover.setPlaceholderText(_tr('Hover text (optional)'))
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setMaximumHeight(80)
        row = QHBoxLayout()
        for w in (self.bold, self.italic, self.under):
            row.addWidget(w)
        form.addRow(_tr('Target'), self.target)
        form.addRow(_tr('Command'), self.cmd)
        form.addRow(_tr('Text'), self.text)
        form.addRow(_tr('Colour'), self.color)
        form.addRow("", row)
        form.addRow(_tr('Click runs'), self.click)
        form.addRow(_tr('Hover shows'), self.hover)
        form.addRow(_tr('Result'), self.out)
        btns = QHBoxLayout()
        ins = QPushButton(_tr('Insert into editor'))
        ins.setDefault(True)
        ins.clicked.connect(self.do_insert)
        cp = QPushButton(_tr('Copy'))
        cp.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.out.toPlainText()))
        btns.addStretch()
        btns.addWidget(cp)
        btns.addWidget(ins)
        form.addRow(btns)
        for w in (self.target, self.text, self.click, self.hover):
            w.textChanged.connect(self.update_out)
        self.cmd.currentIndexChanged.connect(self.update_out)
        self.color.currentTextChanged.connect(self.update_out)
        for w in (self.bold, self.italic, self.under):
            w.toggled.connect(self.update_out)
        self.update_out()

    def build(self):
        js = tellraw_json(self.text.text(), self.color.currentText().strip() or "white", self.bold.isChecked(), self.italic.isChecked(),
                          self.under.isChecked(), self.click.text().strip(), self.hover.text().strip(), self.fmt)
        i, tgt = self.cmd.currentIndex(), self.target.text().strip() or "@a"
        if i == 0:
            return f"tellraw {tgt} {js}"
        return f"title {tgt} {'title' if i == 1 else 'actionbar'} {js}"

    def update_out(self, *_):
        self.out.setPlainText(self.build())

    def do_insert(self):
        self.insert(self.build())
        self.accept()
