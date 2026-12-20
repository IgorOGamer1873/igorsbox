"""Igor's Box Datapack Editor page (PySide6)."""
import html
import re
import shutil
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, Qt, QRect, QSize, QStringListModel, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QKeySequence, QPainter, QShortcut, QSyntaxHighlighter,
                           QTextCharFormat, QTextCursor, QTextDocument)
from PySide6.QtWidgets import (QApplication, QCheckBox, QCompleter, QComboBox, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
                               QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox, QSplitter, QStackedWidget,
                               QTabWidget, QTextBrowser, QTextEdit, QToolBar, QToolButton, QToolTip, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .i18n import _tr
from . import feats, cmdtree, completions, datapacks as dp, dphistory, icons, json_hints, paths, servers, sources, texttools as T
from .core import DEFAULTS
from .ui import EscDialog, TallRows, run_async, err_text
from .ui_shell import empty_page


# ---------- syntax highlighting ----------
def _fmt(color, italic=False):
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    f.setFontItalic(italic)
    return f


_NUM, _STR, _KEY, _LIT = _fmt("#f6c177"), _fmt("#a5d6a7"), _fmt("#7ec8e3"), _fmt("#c792ea")
JSON_RULES = [(re.compile(r"-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b"), 0, _NUM),
              (re.compile(r"\b(?:true|false|null)\b"), 0, _LIT),
              (re.compile(r'"(?:[^"\\]|\\.)*"'), 0, _STR),
              (re.compile(r'"(?:[^"\\]|\\.)*"(?=\s*:)'), 0, _KEY)]
FN_RULES = [(re.compile(r"[~^][-+]?\d*\.?\d*"), 0, _NUM),
            (re.compile(r"(?<![\w.:/])[-+]?\d+(?:\.\d+)?[bsdfL]?(?![\w:/])"), 0, _NUM),
            (re.compile(r"\b(?:run|as|at|if|unless|store|result|success|in|positioned|rotated|align|anchored|facing|on)\b"),
             0, _fmt("#82aaff")),
            (re.compile(r"#?[a-z0-9_.\-]+:[a-z0-9_./\-]+"), 0, _STR),
            (re.compile(r'"(?:[^"\\]|\\.)*"'), 0, _STR),
            (re.compile(r"@[aeprsn]\b"), 0, _fmt("#ff9e64")),
            (re.compile(r"\b\w+(?==)"), 0, _KEY),
            (re.compile(r"^\s*/?([a-z_]+)"), 1, _LIT),
            (re.compile(r"^\s*#.*$"), 0, _fmt("#6b7683", italic=True))]


class Highlighter(QSyntaxHighlighter):
    def __init__(self, doc, mode):
        super().__init__(doc)
        self.rules = JSON_RULES if mode == "json" else FN_RULES if mode == "function" else []

    def highlightBlock(self, text):
        for rx, group, fmt in self.rules:
            for m in rx.finditer(text):
                self.setFormat(m.start(group), m.end(group) - m.start(group), fmt)


# ---------- code editor with line numbers ----------
class _Gutter(QWidget):
    def __init__(self, ed):
        super().__init__(ed)
        self.ed = ed

    def sizeHint(self):
        return QSize(self.ed.gutter_width(), 0)

    def paintEvent(self, e):
        self.ed.paint_gutter(e)


LEVEL_COLORS = {"error": "#ff6b6b", "warn": "#f6c177", "info": "#7ec8e3"}
RANK = {"info": 1, "warn": 2, "error": 3}


EDITOR = {"font": 10, "tab": 2, "suggest": True, "lint": True, "autosave": False, "hover": True}  # set from Settings by the main window


def doc_html(doc):
    """The explanation of dpdocs as a small card."""
    e = html.escape
    out = f"<b style='font-size:large'>{e(doc.title)}</b> <span style='color:#8b95a5'>· {e(doc.what)}</span>"
    if doc.text:
        out += f"<p style='margin:6px 0 0 0'>{e(doc.text)}</p>"
    if doc.example:
        out += f"<p style='margin:8px 0 0 0'><span style='color:#8b95a5'>{e(_tr('Example:'))}</span><br><code style='color:#a5d6a7'>{e(doc.example)}</code></p>"
    if doc.opens:
        out += f"<p style='margin:8px 0 0 0; color:#8b95a5'>{e(_tr('F12 opens it. F2 renames it everywhere.'))}</p>"
    return out


class CodeEdit(QPlainTextEdit):
    hint_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.engine, self.sug, self.kind, self.json_kind = None, None, None, None  # kind: "function" | "json"
        self.diags, self.diag_lines = [], {}
        self.completer = QCompleter(self)
        self.completer.setWidget(self)
        self.completer.setCompletionMode(QCompleter.PopupCompletion)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive)
        self.completer.setMaxVisibleItems(10)
        self.model = QStringListModel([], self.completer)
        self.completer.setModel(self.model)
        self.completer.activated[str].connect(self.accept_completion)
        self.cursorPositionChanged.connect(self.refresh_hint)
        f = QFont("Consolas" if paths.IS_WIN else "monospace")
        f.setStyleHint(QFont.Monospace)
        f.setPointSize(EDITOR["font"])
        self.setFont(f)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * EDITOR["tab"])
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.gutter = _Gutter(self)
        self.blockCountChanged.connect(self.update_margin)
        self.updateRequest.connect(self.scroll_gutter)
        self.update_margin()

    def set_text_size(self, size):
        f = self.document().defaultFont()
        f.setPointSize(size)
        self.setFont(f)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * EDITOR["tab"])
        self.update_margin()

    # --- problems (underlines + coloured line numbers)
    def set_diagnostics(self, items):
        """items: [(line0, col_start, col_end, level, message)]"""
        self.diags, self.diag_lines, sels = items, {}, []
        doc = self.document()
        for ln, c0, c1, level, _msg in items:
            if RANK[level] > RANK.get(self.diag_lines.get(ln + 1), 0):
                self.diag_lines[ln + 1] = level
            blk = doc.findBlockByNumber(ln)
            if not blk.isValid():
                continue
            n = len(blk.text())
            start = min(c0, max(0, n - 1))
            cur = QTextCursor(blk)
            cur.setPosition(blk.position() + start)
            cur.setPosition(blk.position() + min(max(c1, start + 1), max(n, start + 1)), QTextCursor.KeepAnchor)
            fmt = QTextCharFormat()
            fmt.setUnderlineStyle(QTextCharFormat.WaveUnderline)
            fmt.setUnderlineColor(QColor(LEVEL_COLORS[level]))
            sel = QTextEdit.ExtraSelection()
            sel.cursor, sel.format = cur, fmt
            sels.append(sel)
        self.setExtraSelections(sels)
        self.gutter.update()

    def gutter_width(self):
        return 14 + self.fontMetrics().horizontalAdvance("9") * max(3, len(str(self.blockCount())))

    def update_margin(self, *_):
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def scroll_gutter(self, rect, dy):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_margin()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cr = self.contentsRect()
        self.gutter.setGeometry(cr.left(), cr.top(), self.gutter_width(), cr.height())

    def paint_gutter(self, event):
        p = QPainter(self.gutter)
        p.fillRect(event.rect(), self.palette().window().color())
        block = self.firstVisibleBlock()
        n = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        h = self.fontMetrics().height()
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                level = self.diag_lines.get(n + 1)
                p.setPen(QColor(LEVEL_COLORS[level] if level else "#6b7683"))
                p.drawText(0, top, self.gutter.width() - 6, h, Qt.AlignRight, str(n + 1))
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            n += 1

    # --- explanations
    def viewportEvent(self, e):
        if e.type() == QEvent.ToolTip:
            self.hover(e.pos(), e.globalPos())
            return True
        return super().viewportEvent(e)

    def spot(self, pos):
        """(line, column) of the character under the mouse, or None over an empty area."""
        c = self.cursorForPosition(pos)
        block, col = c.block(), c.positionInBlock()
        r = self.cursorRect(c)
        if pos.x() < r.left() and col > 0:  # cursorForPosition rounds to the nearest edge
            col -= 1
        if not r.top() - 2 <= pos.y() <= r.bottom() + 2 or col >= len(block.text()):
            return None
        return block.blockNumber(), col

    def explain(self, line, col):
        """HTML for a position: what is wrong there first, then what it is. "" when there is nothing to say."""
        parts = [f"<p style='margin:0 0 6px 0; color:{LEVEL_COLORS[lv]}'>{html.escape(msg)}</p>"
                 for ln, a, b, lv, msg in self.diags if ln == line and a <= col < max(b, a + 1)]
        self.doc_at = None
        if EDITOR["hover"] and self.engine:
            from . import dpdocs
            try:
                self.doc_at = dpdocs.at(self.engine, self.kind, self.json_kind, self.toPlainText(), line, col)
            except (OSError, ValueError, IndexError):
                pass  # the file is in the middle of an edit: an explanation is never worth an error window
            if self.doc_at:
                parts.append(doc_html(self.doc_at))
        return "".join(parts)

    def hover(self, pos, at):
        s = self.spot(pos)
        text = self.explain(*s) if s else ""
        if not text:
            return QToolTip.hideText()
        QToolTip.showText(at + QPoint(4, 12), f"<div style='max-width:460px'>{text}</div>", self.viewport(), self.word_rect(*s))

    def word_rect(self, line, col):
        """The tooltip stays while the mouse is inside this area."""
        d, block = self.doc_at, self.document().findBlockByNumber(line)
        a, b = (d.a, d.b) if d and d.a <= col <= d.b else (col, col + 1)
        ca, cb = QTextCursor(block), QTextCursor(block)
        ca.setPosition(block.position() + max(0, a))
        cb.setPosition(block.position() + min(len(block.text()), b))
        ra, rb = self.cursorRect(ca), self.cursorRect(cb)
        return QRect(ra.topLeft(), rb.bottomRight())

    def explain_here(self):
        """The same by the keyboard, for the word at the text cursor."""
        c = self.textCursor()
        line, col = c.blockNumber(), c.positionInBlock()
        text = self.explain(line, col) or (self.explain(line, col - 1) if col else "")
        if text:
            r = self.cursorRect()
            QToolTip.showText(self.viewport().mapToGlobal(r.bottomLeft()) + QPoint(0, 6), f"<div style='max-width:460px'>{text}</div>", self.viewport())
        return bool(text)

    # --- suggestions
    def current_line(self):
        c = self.textCursor()
        return c.block().text()[:c.positionInBlock()]

    def refresh_hint(self):
        if self.engine and self.kind == "function":
            self.hint_changed.emit(self.engine.suggest(self.current_line()).hint)

    def trigger(self, force=False):
        if not self.engine or self.kind not in ("function", "json") or not EDITOR["suggest"]:
            return
        line = self.current_line()
        if self.kind == "function":
            sug = self.engine.suggest(line)
        else:
            sug = self.engine.suggest_json(self.json_kind, self.toPlainText()[:self.textCursor().position()])
        self.sug = sug
        if sug.hint:
            self.hint_changed.emit(sug.hint)
        items, frag, pop = [t for t, _ in sug.items], line[sug.start:], self.completer.popup()
        if not items or (len(items) == 1 and items[0] == frag):
            pop.hide()
            return
        self.model.setStringList(items)
        self.completer.setCompletionPrefix("")
        pop.setCurrentIndex(self.completer.completionModel().index(0, 0))
        rect = self.cursorRect()
        rect.setWidth(pop.sizeHintForColumn(0) + pop.verticalScrollBar().sizeHint().width() + 24)
        self.completer.complete(rect)

    def accept_completion(self, text):
        sug = self.sug
        if not sug:
            return
        space = next((sp for t, sp in sug.items if t == text), False)
        c = self.textCursor()
        c.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, max(0, c.positionInBlock() - sug.start))
        c.insertText(text + (" " if space else ""))
        if sug.suffix:  # JSON: close the string (and finish the key) unless it is already there
            rest = c.block().text()[c.positionInBlock():]
            tail = sug.suffix[1:] if sug.suffix.startswith('"') else sug.suffix
            if rest.startswith('"'):
                c.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, 1)
            elif sug.suffix.startswith('"'):
                c.insertText('"')
            if tail and not c.block().text()[c.positionInBlock():].lstrip().startswith(tail.strip()[:1]):
                c.insertText(tail)
        self.setTextCursor(c)
        self.trigger()

    # --- line editing shortcuts
    def edit_lines(self, fn, up=0, down=0):
        c, doc = self.textCursor(), self.document()
        had_sel, col = c.hasSelection(), c.positionInBlock()
        a = doc.findBlock(c.selectionStart()).blockNumber()
        end_pos = c.selectionEnd()
        b = doc.findBlock(end_pos).blockNumber()
        if had_sel and b > a and end_pos == doc.findBlock(end_pos).position():
            b -= 1
        a0, b0 = a - up, b + down
        if a0 < 0 or b0 >= doc.blockCount():
            return
        lines = [doc.findBlockByNumber(i).text() for i in range(a0, b0 + 1)]
        new, (s0, s1) = fn(lines)
        first, last = doc.findBlockByNumber(a0), doc.findBlockByNumber(b0)
        cur = QTextCursor(doc)
        cur.setPosition(first.position())
        cur.setPosition(last.position() + len(last.text()), QTextCursor.KeepAnchor)
        cur.insertText("\n".join(new))
        sel = QTextCursor(doc)
        if not had_sel and s0 == s1:  # single line: keep the caret where it was
            blk = doc.findBlockByNumber(a0 + s0)
            delta = len(new[s0]) - len(lines[0]) if len(new) == len(lines) else 0
            sel.setPosition(blk.position() + max(0, min(col + delta, len(blk.text()))))
        else:
            sel.setPosition(doc.findBlockByNumber(a0 + s0).position())
            e = doc.findBlockByNumber(a0 + s1)
            sel.setPosition(e.position() + len(e.text()), QTextCursor.KeepAnchor)
        self.setTextCursor(sel)

    def delete_lines(self):
        c, doc = self.textCursor(), self.document()
        a, b = doc.findBlock(c.selectionStart()).blockNumber(), doc.findBlock(c.selectionEnd()).blockNumber()
        first, last = doc.findBlockByNumber(a), doc.findBlockByNumber(b)
        start, end = first.position(), last.position() + len(last.text())
        if last.next().isValid():
            end += 1
        elif start > 0:
            start -= 1
        cur = QTextCursor(doc)
        cur.setPosition(start)
        cur.setPosition(end, QTextCursor.KeepAnchor)
        cur.removeSelectedText()

    def keyPressEvent(self, e):
        if self.completer.popup().isVisible() and e.key() in (Qt.Key_Enter, Qt.Key_Return, Qt.Key_Escape,
                                                              Qt.Key_Tab, Qt.Key_Backtab):
            e.ignore()  # the completer handles these
            return
        k, m = e.key(), e.modifiers()
        ctrl, shift, alt = bool(m & Qt.ControlModifier), bool(m & Qt.ShiftModifier), bool(m & Qt.AltModifier)
        sel_lines = lambda L: (0, len(L) - 1)  # noqa: E731
        if k == Qt.Key_Space and ctrl:
            return self.trigger(force=True)
        if ctrl and k == Qt.Key_Slash and self.kind == "function":
            return self.edit_lines(lambda L: (T.toggle_comment(L), sel_lines(L)))
        if ctrl and not shift and k == Qt.Key_D:
            return self.edit_lines(T.duplicate)
        if ctrl and shift and k == Qt.Key_K:
            return self.delete_lines()
        if alt and k == Qt.Key_Up:
            return self.edit_lines(T.move_up, up=1)
        if alt and k == Qt.Key_Down:
            return self.edit_lines(T.move_down, down=1)
        if (ctrl and k == Qt.Key_BracketRight) or (k == Qt.Key_Tab and not m and
                                                    self.textCursor().hasSelection() and
                                                    self.textCursor().selectedText().count("\u2029")):
            return self.edit_lines(lambda L: (T.indent(L), sel_lines(L)))
        if (ctrl and k == Qt.Key_BracketLeft) or k == Qt.Key_Backtab:
            return self.edit_lines(lambda L: (T.outdent(L), sel_lines(L)))
        if k == Qt.Key_Tab and not m:
            self.insertPlainText(" " * EDITOR["tab"])
        elif k in (Qt.Key_Return, Qt.Key_Enter) and not m:
            line = self.textCursor().block().text()
            before = line[:self.textCursor().positionInBlock()].rstrip()
            indent = line[:len(line) - len(line.lstrip())] + ("  " if before.endswith(("{", "[")) else "")
            self.insertPlainText("\n" + indent)
        else:
            super().keyPressEvent(e)
        if self.engine and ((e.text() and e.text().isprintable()) or k in (Qt.Key_Backspace, Qt.Key_Delete)):
            self.trigger()


class EditorTab(QWidget):
    def __init__(self, path, text, engine=None, json_kind=None):
        super().__init__()
        self.path, self.hint, self.diags = Path(path), "", []
        suffix = self.path.suffix
        self.mode = "json" if suffix in (".json", ".mcmeta") else "function" if suffix == ".mcfunction" else None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = CodeEdit()
        self.edit.setPlainText(text)
        self.edit.document().setModified(False)
        self.hl = Highlighter(self.edit.document(), self.mode)
        if self.mode == "function" or (self.mode == "json" and json_kind):
            self.edit.engine, self.edit.kind, self.edit.json_kind = engine, self.mode, json_kind
        lay.addWidget(self.edit)

    @property
    def modified(self):
        return self.edit.document().isModified()


# ---------- dialogs ----------
def _slug(s):
    return re.sub(r"[^a-z0-9_.\-]+", "_", s.lower()).strip("_")


class NewPackDialog(EscDialog):
    def __init__(self, parent, instances, start_dir):
        super().__init__(parent)
        self.setWindowTitle(_tr('New datapack'))
        self.setMinimumWidth(520)
        self.path, self.ns_touched = None, False
        form = QFormLayout(self)
        self.name = QLineEdit()
        self.name.setPlaceholderText("my_datapack")
        self.desc = QLineEdit(_tr("A Igor's Box datapack"))
        self.ns = QLineEdit()
        self.ns.setPlaceholderText(_tr('same as the name'))
        self.ns.textEdited.connect(lambda _: setattr(self, "ns_touched", True))
        self.name.textChanged.connect(lambda t: None if self.ns_touched else self.ns.setText(_slug(t)))
        self.mc = QComboBox()
        self.mc.setEditable(True)
        seen = []
        for v in [i.mc for i in instances] + dp.COMMON_VERSIONS:
            if v not in seen:
                seen.append(v)
                self.mc.addItem(v)
        self.fmt = QSpinBox()
        self.fmt.setRange(1, 999)
        self.note = QLabel("")
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        self.mc.currentTextChanged.connect(self.sync_fmt)
        self.loc = QLineEdit(str(start_dir))
        browse = QPushButton(_tr('Browse…'))
        browse.clicked.connect(lambda: self.loc.setText(QFileDialog.getExistingDirectory(self, _tr('Choose folder'), self.loc.text())
                                                         or self.loc.text()))
        lr = QHBoxLayout()
        lr.addWidget(self.loc, 1)
        lr.addWidget(browse)
        form.addRow(_tr('Name'), self.name)
        form.addRow(_tr('Description'), self.desc)
        form.addRow(_tr('Namespace'), self.ns)
        form.addRow(_tr('Minecraft version'), self.mc)
        form.addRow(_tr('Pack format'), self.fmt)
        form.addRow("", self.note)
        form.addRow(_tr('Location'), lr)
        self.loadtick = QCheckBox(_tr('Add load && tick (recommended)'))
        self.loadtick.setChecked(True)
        form.addRow("", self.loadtick)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.sync_fmt(self.mc.currentText())
        run_async(sources.minecraft_versions, self.add_releases)
        run_async(cmdtree.fetch_versions, lambda _v: self.sync_fmt(self.mc.currentText()))

    def add_releases(self, versions):
        have = {self.mc.itemText(i) for i in range(self.mc.count())}
        for v in versions:
            if v["type"] == "release" and v["id"] not in have:
                self.mc.addItem(v["id"])

    def sync_fmt(self, text):
        f = dp.format_for_mc(text.strip())
        if f:
            self.fmt.setValue(f)
            self.note.setText(_tr('Pack format {} for Minecraft {}.').format(f, text.strip()))
        else:
            self.note.setText(_tr('Unknown version: set the pack format yourself (see “Pack format” on the Minecraft Wiki).'))

    def accept(self):
        ns = self.ns.text().strip() or _slug(self.name.text())
        try:
            self.path = dp.create_pack(self.loc.text().strip(), self.name.text(), self.desc.text(), self.fmt.value(), ns)
            if self.loadtick.isChecked():
                dp.create_load_tick(self.path, ns, self.fmt.value())
        except (ValueError, OSError) as e:
            return QMessageBox.warning(self, _tr('New datapack'), err_text(e))
        super().accept()


def file_context(root, folder):
    """Folder selected in the tree -> (namespace, kind, sub-folder inside that registry folder)."""
    try:
        parts = Path(folder).relative_to(root).parts
    except ValueError:
        return None, None, ""
    if len(parts) < 2 or parts[0] != "data":
        return None, None, ""
    ns, rest, best = parts[1], parts[2:], (0, None, "")
    for key, _label, plural, single, _ext in dp.KINDS:
        for name in (plural, single):
            seg = tuple(name.split("/"))
            if rest[:len(seg)] == seg and len(seg) > best[0]:
                best = (len(seg), key, "/".join(rest[len(seg):]))
    return ns, best[1], best[2]


class NewFileDialog(EscDialog):
    """New file. Opened from a folder in the tree it creates the file inside that folder."""

    def __init__(self, parent, root, fmt, ctx_dir=None, preset=None):
        super().__init__(parent)
        self.root, self.fmt, self.created = Path(root), fmt, []
        self.ctx_dir = Path(ctx_dir) if ctx_dir else self.root
        ns_hint, self.kind_hint, self.sub = file_context(self.root, self.ctx_dir)
        self.setWindowTitle(_tr('New file'))
        self.setMinimumWidth(520)
        form = QFormLayout(self)
        self.kind = QComboBox()
        for key, label in dp.kind_choices():
            self.kind.addItem(label, key)
        self.kind.addItem(_tr('Any file (full name, e.g. notes.txt)'), "custom")
        want = preset or self.kind_hint
        if want:
            self.kind.setCurrentIndex(max(0, self.kind.findData(want)))
        self.ns = QComboBox()
        self.ns.setEditable(True)
        names = dp.namespaces(self.root)
        self.ns.addItems(names or [ns_hint or "example"])
        if ns_hint in names:
            self.ns.setCurrentText(ns_hint)
        self.name = QLineEdit()
        self.name.setPlaceholderText(_tr('my_thing   or   folder/my_thing'))
        self.preview = QLabel("")  # must exist before fill_prefix() -> update_preview() uses it
        self.preview.setObjectName("muted")
        self.preview.setWordWrap(True)
        self.prefill = ""
        self.fill_prefix()
        self.kind.currentIndexChanged.connect(self.fill_prefix)
        self.ns.currentTextChanged.connect(self.update_preview)
        self.name.textChanged.connect(self.update_preview)
        form.addRow(_tr('Type'), self.kind)
        form.addRow(_tr('Namespace'), self.ns)
        form.addRow(_tr('Name'), self.name)
        form.addRow("", self.preview)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)
        self.update_preview()
        self.name.setFocus()

    def fill_prefix(self, *_):
        """Start the name with the selected folder so the file lands inside it."""
        want = f"{self.sub}/" if self.sub and self.kind.currentData() == self.kind_hint else ""
        if self.name.text() in ("", self.prefill):
            self.name.setText(want)
        self.prefill = want
        self.update_preview()

    def update_preview(self, *_):
        k = self.kind.currentData()
        self.name.setEnabled(k != "load_tick")
        self.ns.setEnabled(k != "custom")
        if k == "load_tick":
            self.preview.setText(_tr('Creates load/tick functions and registers them in the minecraft:load and minecraft:tick function tags (namespace: the one picked above).'))
        elif k == "custom":
            self.preview.setText(_tr('Creates {} (next to the selected folder).').format(self.rel_custom(self.name.text() or 'name.ext')))
        else:
            self.preview.setText(dp.rel_path(k, self.ns.currentText() or "ns", self.name.text() or "name", self.fmt))

    def rel_custom(self, name):
        try:
            return (self.ctx_dir / name).relative_to(self.root).as_posix()
        except ValueError:
            return name

    def accept(self):
        k, ns, name = self.kind.currentData(), self.ns.currentText().strip(), self.name.text().strip()
        try:
            if k == "load_tick":
                self.created = dp.create_load_tick(self.root, ns, self.fmt)
                if not self.created:
                    return QMessageBox.information(self, _tr('New file'), _tr('Load & tick are already set up.'))
            elif k == "custom":
                if not name or name.endswith("/") or name.startswith("/") or ".." in Path(name).parts \
                        or not re.match(r"^[A-Za-z0-9_.\-/ ]+$", name):
                    return QMessageBox.warning(self, _tr('New file'), _tr('Type a file name like notes.txt or sub/folder/file.mcfunction.'))
                dest = self.ctx_dir / name
                if dest.exists():
                    return QMessageBox.warning(self, _tr('New file'), _tr('{} already exists.').format(self.rel_custom(name)))
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text("{}\n" if dest.suffix == ".json" else "", encoding="utf-8")
                self.created = [dest]
            else:
                if not name or name.endswith("/"):
                    return QMessageBox.warning(self, _tr('New file'), _tr('Type a file name after the folder.'))
                self.created = [dp.create_file(self.root, k, ns, name, self.fmt)]
        except (ValueError, OSError) as e:
            return QMessageBox.warning(self, _tr('New file'), err_text(e))
        super().accept()


class WorldPicker(EscDialog):
    def __init__(self, parent, instances, pick_pack=False, server_list=()):
        super().__init__(parent)
        self.pick_pack, self.chosen = pick_pack, None
        self.setWindowTitle(_tr('Choose a datapack') if pick_pack else _tr('Choose a world'))
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        self.inst, self.world, self.packs = QComboBox(), QComboBox(), QListWidget()
        for i in instances:
            self.inst.addItem(i.name, i)
        for sv in server_list:
            self.inst.addItem(_tr('Server: {}').format(sv.name), sv)
        form = QFormLayout()
        form.addRow(_tr('Instance / server'), self.inst)
        form.addRow(_tr('World'), self.world)
        lay.addLayout(form)
        if pick_pack:
            lay.addWidget(self.packs)
        self.hint = QLabel("")
        self.hint.setObjectName("muted")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.inst.currentIndexChanged.connect(self.fill_worlds)
        self.world.currentIndexChanged.connect(self.fill_packs)
        self.fill_worlds()

    def fill_worlds(self, *_):
        self.world.clear()
        inst = self.inst.currentData()
        if isinstance(inst, servers.Server):
            w = inst.world_dir()
            self.world.addItem(w.name + ("" if w.exists() else _tr(' (created on first start)')), w)
        else:
            for w in dp.worlds(inst.game_dir) if inst else []:
                self.world.addItem(w.name, w)
        self.hint.setText("" if self.world.count() else
                          _tr('No worlds found. Launch the game once and create a world, then try again.'))
        self.fill_packs()

    def fill_packs(self, *_):
        self.packs.clear()
        w = self.world.currentData()
        for p in dp.world_packs(w) if w else []:
            it = QListWidgetItem(p.name)
            it.setData(Qt.UserRole, str(p))
            self.packs.addItem(it)
        if self.pick_pack and w and not self.packs.count():
            self.hint.setText(_tr("This world has no datapack folders (zipped datapacks can't be edited)."))
        if self.packs.count():
            self.packs.setCurrentRow(0)

    def accept(self):
        if self.pick_pack:
            it = self.packs.currentItem()
            if not it:
                return
            self.chosen = Path(it.data(Qt.UserRole))
        else:
            if not self.world.currentData():
                return
            self.chosen = Path(self.world.currentData())
        super().accept()


class ProblemsDialog(EscDialog):
    def __init__(self, parent, problems, open_cb):
        super().__init__(parent)
        self.setWindowTitle(_tr('Datapack problems'))
        self.resize(640, 360)
        lay = QVBoxLayout(self)
        n = {lv: sum(1 for p in problems if p[0] == lv) for lv in ("error", "warn", "info")}
        lay.addWidget(QLabel(_tr('{} error(s), {} warning(s), {} note(s). Double-click to open a file.').format(n['error'], n['warn'], n['info'])))
        lst = QListWidget()
        lst.setItemDelegate(TallRows(lst))
        for level, rel, msg in problems:
            it = QListWidgetItem(f"{ {'error': '✖', 'warn': '⚠'}.get(level, 'ℹ') }  {rel}\n      {msg}")
            it.setData(Qt.UserRole, rel)
            lst.addItem(it)
        lst.itemDoubleClicked.connect(lambda it: open_cb(it.data(Qt.UserRole)))
        lay.addWidget(lst, 1)


SHORTCUTS = [
    (_tr("Files and datapack"), [
        ("Ctrl+N", _tr("New file (inside the selected folder)")), ("Ctrl+Shift+N", _tr("New function (.mcfunction) in the selected folder")),
        ("Ctrl+Alt+N", _tr("New folder")), ("Ctrl+O", _tr("Open a datapack folder")), ("Ctrl+Shift+O", _tr("Open a datapack from a world")),
        ("Ctrl+S", _tr("Save")), ("Ctrl+Shift+S", _tr("Save all")), ("Ctrl+W", _tr("Close tab")),
        ("Ctrl+PgDown / Ctrl+PgUp", _tr("Next / previous tab")), ("F2", _tr("Rename the file, folder or id under the cursor, and everything that uses it")),
        ("Delete", _tr("Delete the selected file or folder (file tree)"))]),
    (_tr("Datapack tools"), [
        ("Ctrl+Shift+L", _tr("Add load & tick, using the datapack's namespace")), ("F5", _tr("Validate the whole datapack")),
        ("F6", _tr("Test in a temporary Minecraft server")),
        ("Shift+F6", _tr("Live test: every save goes to a test world, and the errors show up in the editor")),
        ("Ctrl+Alt+C", _tr("Colours: HEX for texts, number for leather armour")),
        ("Ctrl+Shift+F", _tr("Format JSON")), ("Ctrl+Shift+I", _tr("Install into a world")), ("Ctrl+Shift+E", _tr("Export as .zip")),
        ("Ctrl+Alt+H", _tr("History: saved versions, compare and go back")), ("Ctrl+Alt+M", _tr("Map: who calls whom")),
        ("Ctrl+Shift+D", _tr("New datapack")), ("Ctrl+Shift+R", _tr("Show the datapack's folder")),
        ("Ctrl+Alt+V", _tr("Convert the datapack to a newer Minecraft")),
        ("Alt+1 … Alt+0", _tr("Create: recipe, loot table, advancement, item, boss, enchantment, trades, dialog, structure, biome")),
        ("F1", _tr("Show this help"))]),
    (_tr("Move around"), [
        ("Ctrl+P", _tr("Open a file by typing part of its name")), ("F12", _tr("Open the function, loot table or recipe under the cursor")),
        (_tr("Mouse on a word / Ctrl+I"), _tr("Explain the command, component, function or JSON key")),
        ("F8 / Shift+F8", _tr("Next / previous problem in the file")), ("Ctrl+Shift+T", _tr("Reopen the last closed tab")),
        ("Ctrl++ / Ctrl+- / Ctrl+0", _tr("Bigger / smaller / default text"))]),
    (_tr("Editor"), [
        ("Ctrl+Space", _tr("Show suggestions")), ("Tab or Enter", _tr("Accept the highlighted suggestion")), ("Esc", _tr("Close suggestions")),
        ("Ctrl+/", _tr("Comment or uncomment lines in functions")), ("Ctrl+D", _tr("Duplicate line")), ("Ctrl+Shift+K", _tr("Delete line")),
        ("Alt+Up / Alt+Down", _tr("Move line up / down")), ("Tab / Shift+Tab", _tr("Indent / outdent (also Ctrl+] and Ctrl+[)")),
        ("Ctrl+F", _tr("Find")), ("Ctrl+H", _tr("Find and replace")), ("F3 / Shift+F3", _tr("Next / previous match")),
        ("Ctrl+G", _tr("Go to line")), ("Ctrl+Z / Ctrl+Y", _tr("Undo / redo"))]),
]
TIPS = [
    _tr("Underlines: red = error, yellow = warning, blue = note. Put the cursor on the line to read the message at the bottom."),
    _tr("Commands are checked against the official command tree of the datapack's Minecraft version (downloaded and cached, "
    "so new versions work by themselves)."),
    _tr("Selectors, item components, block states, NBT, text colours and JSON files are checked too, with the rules of the datapack's version."),
    _tr("With the cursor on a colour (#FF8800 or dyed_color=…), Ctrl+Alt+C opens it and Insert replaces it."),
    _tr("To create a function inside a folder, right-click the folder in the file tree and choose New file here, "
    "or type a name like utils/my_function."),
    _tr("JSON files (advancements, recipes, loot tables, tags) also get suggestions: type a quote or press Ctrl+Space."),
]


class HelpDialog(EscDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(_tr('Datapack Editor help'))
        self.resize(640, 640)
        lay = QVBoxLayout(self)
        page = QTextBrowser()
        out = [_tr('<h2>Keyboard shortcuts</h2>')]
        for group, rows in SHORTCUTS:
            out.append(f"<h4>{html.escape(group)}</h4><table cellspacing='6'>")
            out += [f"<tr><td><b style='color:#e5383b'>{html.escape(k)}</b></td><td>{html.escape(t)}</td></tr>" for k, t in rows]
            out.append("</table>")
        out.append("<h2>Tips</h2><ul>" + "".join(f"<li>{html.escape(t)}</li>" for t in TIPS) + "</ul>")
        page.setHtml("".join(out))
        lay.addWidget(page)


class FindBar(QWidget):
    """Find / replace bar under the editor tabs (Ctrl+F, Ctrl+H)."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        self.find_edit, self.repl_edit = QLineEdit(), QLineEdit()
        self.find_edit.setPlaceholderText(_tr('Find'))
        self.repl_edit.setPlaceholderText(_tr('Replace with'))
        self.find_edit.returnPressed.connect(lambda: self.search(False))
        self.case = QCheckBox("Aa")
        self.case.setToolTip(_tr('Match case'))
        self.info = QLabel("")
        self.info.setObjectName("muted")
        buttons = [("▲", lambda: self.search(True)), ("▼", lambda: self.search(False)), (_tr("Replace"), self.replace_one),
                   (_tr("All"), self.replace_all), ("✕", self.close_bar)]
        made = {}
        for text, fn in buttons:
            made[text] = QPushButton(text)
            made[text].clicked.connect(lambda _=False, fn=fn: fn())
            if text in ("▲", "▼", "✕"):
                made[text].setFixedWidth(34)
        for w, stretch in ((self.find_edit, 2), (made["▲"], 0), (made["▼"], 0), (self.case, 0), (self.repl_edit, 2),
                           (made[_tr("Replace")], 0), (made[_tr("All")], 0), (self.info, 0), (made["✕"], 0)):
            lay.addWidget(w, stretch)
        QShortcut(QKeySequence(Qt.Key_Escape), self).activated.connect(self.close_bar)
        self.hide()

    def editor(self):
        tab = self.page.tabs.currentWidget()
        return tab.edit if isinstance(tab, EditorTab) else None

    def show_bar(self, replace=False):
        ed = self.editor()
        if not ed:
            return
        sel = ed.textCursor().selectedText()
        if sel and "\u2029" not in sel:
            self.find_edit.setText(sel)
        self.show()
        (self.repl_edit if replace else self.find_edit).setFocus()
        self.find_edit.selectAll() if not replace else None

    def close_bar(self):
        self.hide()
        ed = self.editor()
        if ed:
            ed.setFocus()

    def opts(self, backward=False):
        f = QTextDocument.FindCaseSensitively if self.case.isChecked() else None
        if backward:
            f = QTextDocument.FindBackward if f is None else (f | QTextDocument.FindBackward)
        return f

    def search(self, backward=False):
        ed, text = self.editor(), self.find_edit.text()
        if not ed or not text:
            return False
        f = self.opts(backward)
        run = (lambda: ed.find(text, f)) if f is not None else (lambda: ed.find(text))
        ok = run()
        if not ok:  # wrap around
            c = ed.textCursor()
            c.movePosition(QTextCursor.End if backward else QTextCursor.Start)
            ed.setTextCursor(c)
            ok = run()
        self.info.setText("" if ok else _tr('Not found'))
        return ok

    def replace_one(self):
        ed, text = self.editor(), self.find_edit.text()
        if not ed or not text:
            return
        c, sel = ed.textCursor(), ed.textCursor().selectedText()
        if c.hasSelection() and (sel == text if self.case.isChecked() else sel.lower() == text.lower()):
            c.insertText(self.repl_edit.text())
        self.search(False)

    def replace_all(self):
        ed, text = self.editor(), self.find_edit.text()
        if not ed or not text:
            return
        doc, f, n, pos = ed.document(), self.opts(False), 0, 0
        group = QTextCursor(doc)
        group.beginEditBlock()
        while True:
            r = doc.find(text, pos, f) if f is not None else doc.find(text, pos)
            if r.isNull():
                break
            r.insertText(self.repl_edit.text())
            pos, n = r.position(), n + 1
        group.endEditBlock()
        self.info.setText(_tr('{} replaced').format(n))


# ---------- the page ----------
class DatapackPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.root, self.open_tabs = win, None, {}
        self.engine = completions.Engine()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.tb = QToolBar()
        self.tb.setMovable(False)
        self.tb.setIconSize(QSize(22, 22))
        self.tb.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.tb.setStyleSheet("QToolButton { padding: 5px 5px; }")  # many buttons: keeps Tools visible at the default width
        self.search_actions, in_menu, self.closed_files = [], None, []

        def act(text, icon, fn, keys=None, tip=None):
            a = icons.put((in_menu or self.tb).addAction(text), icon)
            self.search_actions.append(a)
            self.addAction(a)  # the shortcut works in the whole page, not only with the focus in the toolbar or menu
            a.triggered.connect(lambda _=False: fn())
            tip = tip or text
            a.setToolTip(f"{tip} ({keys})" if keys and keys not in tip else tip)
            if keys:
                a.setShortcut(QKeySequence(keys))
                a.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            return a

        def menu_button(text, icon, tip):
            """A button of the bar that opens a menu: several actions in the space of one."""
            b = QToolButton()
            b.setText(text)
            icons.put(b, icon)
            b.setIconSize(QSize(22, 22))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setPopupMode(QToolButton.InstantPopup)
            b.setToolTip(tip)
            m = QMenu(self)
            b.setMenu(m)
            self.tb.addWidget(b)
            return m

        in_menu = menu_button(_tr('Datapack'), "braces", _tr('New datapack, or open one'))
        act(_tr('New Datapack'), "plus", self.new_pack, "Ctrl+Shift+D")
        act(_tr('Open Folder'), "folder-open", self.open_dialog)
        act(_tr('Open from World'), "globe", self.open_from_world, tip=_tr('Open a datapack folder from one of your worlds') + " (Ctrl+Shift+O)")
        in_menu = None
        self.tb.addSeparator()
        act(_tr('Save'), "save", self.save, "Ctrl+S")
        act(_tr('New File'), "file-plus", lambda: self.new_file(), "Ctrl+N")
        act(_tr('New Folder'), "folder-plus", lambda: self.new_folder(), tip=_tr('New Folder') + " (Ctrl+Alt+N)")
        act(_tr('Validate'), "circle-check", self.validate, "F5")
        in_menu = menu_button(_tr('Test'), "play", _tr('See what the real Minecraft says about this datapack'))
        act(_tr('Test once'), "play", self.open_test, "F6", _tr('Run this datapack in a temporary Minecraft server and see the errors (F6)'))
        self.act_live = act(_tr('Live test'), "activity", lambda: self.live_bar.toggle(), "Shift+F6", _tr('Every save goes to a test world and the errors show up here (Shift+F6)'))
        in_menu = None
        from .ui_dpcreators import CREATORS
        from .ui_dpmore import MORE
        from .ui_look import HEADS
        make, menu = QToolButton(), QMenu(self)
        make.setText(_tr('Create'))
        icons.put(make, "wand-sparkles")
        make.setIconSize(QSize(22, 22))
        make.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        make.setPopupMode(QToolButton.InstantPopup)
        make.setToolTip(_tr('Recipes, loot, advancements, items and bosses with forms, without writing JSON'))
        for n, cls in enumerate(CREATORS + MORE, 1):
            a = icons.put(menu.addAction(cls.TITLE + "…"), HEADS[cls.__name__][0])
            a.triggered.connect(lambda _=False, cls=cls: self.open_creator(cls))
            a.setShortcut(QKeySequence(f"Alt+{n % 10}"))
            a.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            self.addAction(a)
        make.setMenu(menu)
        self.tb.addWidget(make)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.tb.addWidget(spacer)
        act(_tr('Install to World'), "download", self.install, "Ctrl+Shift+I", _tr('Copy this datapack into one of your worlds'))
        tools, tmenu = QToolButton(), QMenu(self)
        tools.setText(_tr('Tools'))
        icons.put(tools, "wrench")
        tools.setIconSize(QSize(22, 22))
        tools.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        tools.setPopupMode(QToolButton.InstantPopup)
        in_menu = tmenu
        act(_tr('Export .zip'), "file-archive", self.export_zip, "Ctrl+Shift+E")
        act(_tr('Search'), "search", self.open_search, "Ctrl+Alt+F", _tr('Search and replace in the whole datapack (Ctrl+Alt+F)'))
        act(_tr('Tellraw'), "type", self.open_tellraw, "Ctrl+Alt+T", _tr('Tellraw / title generator (Ctrl+Alt+T)'))
        act(_tr('Colours'), "paintbrush", self.open_colors, "Ctrl+Alt+C", _tr('Colours for texts (HEX) and leather armour (Ctrl+Alt+C)'))
        act(_tr('Format JSON'), "align-left", self.format_json, "Ctrl+Shift+F")
        act(_tr('Load / Tick'), "refresh-cw", self.add_load_tick, "Ctrl+Shift+L",
            _tr("Add load.json and tick.json using this datapack's namespace"))
        act(_tr('History'), "history", self.open_history, "Ctrl+Alt+H", _tr('Saved versions of this datapack: compare and go back (Ctrl+Alt+H)'))
        act(_tr('Datapack map'), "map", self.open_map, "Ctrl+Alt+M", _tr('Who calls whom, what nobody uses and what is missing (Ctrl+Alt+M)'))
        act(_tr('Rename the namespace'), "pencil", self.rename_namespace, None, _tr('Change the namespace and everything that uses it'))
        act(_tr('Convert to another version'), "arrow-right-left", self.open_convert, "Ctrl+Alt+V", _tr('Take this datapack to a newer Minecraft (Ctrl+Alt+V)'))
        act(_tr('Show Folder'), "folder", self.show_folder, "Ctrl+Shift+R")
        act(_tr('Help'), "circle-question-mark", self.show_help, "F1", _tr('Keyboard shortcuts and tips (F1)'))
        in_menu = None
        tools.setMenu(tmenu)
        self.tb.addWidget(tools)

        def shortcut(keys, fn, widget=None):
            sc = QShortcut(QKeySequence(keys), widget or self)
            sc.setContext(Qt.WidgetShortcut if widget else Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)

        self.shortcut = shortcut
        for keys, fn in (("Ctrl+Shift+S", self.save_all), ("Ctrl+Shift+N", self.new_function),
                         ("Ctrl+Alt+N", lambda: self.new_folder()), ("Ctrl+O", self.open_dialog),
                         ("Ctrl+Shift+O", self.open_from_world), ("Ctrl+W", self.close_current),
                         ("Ctrl+PgDown", lambda: self.step_tab(1)), ("Ctrl+PgUp", lambda: self.step_tab(-1)),
                         ("Ctrl+F", lambda: self.findbar.show_bar()), ("Ctrl+H", lambda: self.findbar.show_bar(True)),
                         ("F3", lambda: self.findbar.search(False)), ("Shift+F3", lambda: self.findbar.search(True)),
                         ("Ctrl+G", self.goto_line), ("Ctrl+P", self.quick_open), ("Ctrl+Shift+T", self.reopen_closed),
                         ("F12", self.go_to_definition), ("Ctrl+I", self.explain), ("F8", lambda: self.step_problem(1)), ("Shift+F8", lambda: self.step_problem(-1)),
                         ("Ctrl++", lambda: self.zoom_text(1)), ("Ctrl+=", lambda: self.zoom_text(1)), ("Ctrl+-", lambda: self.zoom_text(-1)),
                         ("Ctrl+0", lambda: self.zoom_text(0))):
            shortcut(keys, fn)
        lay.addWidget(self.tb)

        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        empty = empty_page("braces", _tr('Datapack Editor'), _tr("A datapack changes the game with commands: new recipes, new loot, bosses and minigames, without any mod. The editor suggests the commands while you type and points out the mistakes."),
                           ((_tr('New datapack'), "plus", self.new_pack), (_tr('Open folder'), "folder-open", self.open_dialog), (_tr('Open from a world'), "globe", self.open_from_world)))
        self.recent = icons.put(QPushButton(""), "history")
        self.recent.clicked.connect(lambda: self.open_pack(self.win.settings["last_pack"]))
        empty.layout().addWidget(self.recent, 0, Qt.AlignHCenter)
        self.stack.addWidget(empty)
        # editor
        split = QSplitter()
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(8, 8, 4, 8)
        self.pack_label = QLabel("")
        self.reg_label = QLabel("")
        self.reg_label.setObjectName("muted")
        self.reg_label.setWordWrap(True)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self.open_item(it))
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.tree_menu)
        self.shortcut("F2", lambda: self.rename(), self.tree)
        self.shortcut("Delete", self.delete, self.tree)
        ll.addWidget(self.pack_label)
        ll.addWidget(self.reg_label)
        ll.addWidget(self.tree, 1)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(4, 8, 8, 8)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(lambda _i: self.check_current())
        f2 = QShortcut(QKeySequence("F2"), self.tabs)
        f2.setContext(Qt.WidgetWithChildrenShortcut)
        f2.activated.connect(self.rename_here)
        self.problem = QLabel("")
        self.findbar = FindBar(self)
        rl.addWidget(self.tabs, 1)
        rl.addWidget(self.findbar)
        rl.addWidget(self.problem)
        from .ui_dplive import LiveBar
        self.live_bar = LiveBar(self)
        rl.addWidget(self.live_bar)
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([280, 760])
        self.stack.addWidget(split)
        self.tb.setVisible(False)  # nothing in it helps before a datapack is open
        self.stack.currentChanged.connect(lambda i: self.tb.setVisible(i == 1))
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(400)
        self.timer.timeout.connect(self.check_current)

    # --- helpers
    def say(self, text, ms=5000):
        self.win.statusBar().showMessage(text, ms)

    def fmt(self):
        return dp.read_format(self.root) or 48

    def tabs_list(self):
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def has_unsaved(self):
        return any(t.modified for t in self.tabs_list())

    def confirm_close(self):
        if not self.has_unsaved():
            return True
        r = QMessageBox.question(self, _tr('Unsaved changes'), _tr('Save your datapack changes first?'),
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            return self.save_all()
        return True

    def on_show(self):
        last = self.win.settings["last_pack"]
        ok = bool(last) and Path(last).is_dir()
        self.recent.setVisible(ok and self.root is None)
        if ok:
            self.recent.setText(_tr('Reopen {}').format(Path(last).name))

    # --- open / close packs
    def close_pack(self):
        if not self.confirm_close():
            return False
        self.history_auto(0)
        self.live_bar.stop()
        while self.tabs.count():
            self.tabs.removeTab(0)
        self.open_tabs.clear()
        self.root = None
        self.stack.setCurrentIndex(0)
        self.on_show()
        return True

    def open_pack(self, path):
        path = Path(path)
        if not path.is_dir():
            return QMessageBox.warning(self, _tr('Datapack'), _tr('{} is not a folder.').format(path))
        if not (path / "pack.mcmeta").exists():
            if QMessageBox.question(self, _tr('Datapack'), _tr('This folder has no pack.mcmeta. Create one so Minecraft recognizes it?')) != QMessageBox.Yes:
                return
            fmt, ok = QInputDialog.getInt(self, "pack.mcmeta", _tr('Pack format number:'), 48, 1, 999)
            if not ok:
                return
            (path / "pack.mcmeta").write_text(
                '{\n  "pack": {\n    "pack_format": %d,\n    "description": "%s"\n  }\n}\n' % (fmt, path.name),
                encoding="utf-8")
        if not self.close_pack():
            return
        self.root = path
        self.pack_label.setText(f"<b>{path.name}</b>   <span style='color:#7d8794'>format {self.fmt()}</span>")
        self.stack.setCurrentIndex(1)
        self.engine.set_root(path)
        self.load_registry()
        self.reload_tree(first=True)
        self.open_file(path / "pack.mcmeta")
        feats.mark("first_datapack")
        self.win.settings["last_pack"] = str(path)
        self.win.settings.save()
        self.history_auto(0)  # how it was before today's changes
        if dp.namespaces(path) and not dp.has_load_tick(path, self.fmt()):
            self.say(_tr('Tip: this datapack has no load/tick yet. Press Ctrl+Shift+L to add them.'), 9000)

    def open_dialog(self):
        start = self.win.settings["last_pack"] or str(paths.DATA / "datapacks")
        d = QFileDialog.getExistingDirectory(self, _tr('Open datapack folder'), start)
        if d:
            self.open_pack(d)

    def open_from_world(self):
        if not (self.win.instances or self.win.servers):
            return QMessageBox.information(self, _tr('Datapack'), _tr('Create an instance in the Launcher or a server in the Server Manager first.'))
        d = WorldPicker(self, self.win.instances, True, self.win.servers)
        if d.exec() and d.chosen:
            self.open_pack(d.chosen)

    def new_pack(self):
        start = paths.DATA / "datapacks"
        start.mkdir(parents=True, exist_ok=True)
        d = NewPackDialog(self, list(self.win.instances) + list(self.win.servers), start)
        if d.exec() and d.path:
            self.open_pack(d.path)

    # --- tree
    def reload_tree(self, first=False):
        self.engine.project.refresh()
        keep = set() if first else self.expanded()
        self.tree.clear()
        if not self.root:
            return
        top = self.make_item(self.root, True)
        self.tree.addTopLevelItem(top)
        self.fill(top, self.root, 0, keep, first)
        top.setExpanded(True)

    def expanded(self):
        out = set()

        def walk(it):
            if it.isExpanded():
                out.add(it.data(0, Qt.UserRole))
            for i in range(it.childCount()):
                walk(it.child(i))

        for i in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(i))
        return out

    def make_item(self, p, folder):
        it = QTreeWidgetItem([p.name])
        it.setIcon(0, icons.icon("folder" if folder else "file-text", "muted", 18))
        it.setData(0, Qt.UserRole, str(p))
        return it

    def fill(self, parent, path, depth, keep, first):
        for p in sorted(path.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            if p.name.startswith(".git"):
                continue
            it = self.make_item(p, p.is_dir())
            parent.addChild(it)
            if p.is_dir():
                self.fill(it, p, depth + 1, keep, first)
                it.setExpanded(depth < 3 if first else str(p) in keep)

    def item_path(self, it):
        return Path(it.data(0, Qt.UserRole)) if it else None

    def selected_path(self):
        return self.item_path(self.tree.currentItem())

    def target_dir(self):
        p = self.selected_path() or self.root
        return p if p.is_dir() else p.parent

    def tree_menu(self, pos):
        it = self.tree.itemAt(pos)
        if it:
            self.tree.setCurrentItem(it)
        m = QMenu(self)
        m.addAction(_tr('New file here…')).triggered.connect(lambda: self.new_file())
        m.addAction(_tr('New folder…')).triggered.connect(lambda: self.new_folder())
        p = self.item_path(it)
        if p and p != self.root:
            m.addSeparator()
            m.addAction(_tr('Rename…')).triggered.connect(lambda: self.rename())
            m.addAction(_tr('Delete')).triggered.connect(self.delete)
        from .ui_look import popup
        popup(m, self.tree.mapToGlobal(pos))

    # --- files and tabs
    def open_item(self, it):
        p = self.item_path(it)
        if p and p.is_file():
            self.open_file(p)

    def open_file(self, path):
        path = Path(path)
        if path in self.open_tabs:
            return self.tabs.setCurrentWidget(self.open_tabs[path])
        try:
            data = path.read_bytes()
        except OSError as e:
            return QMessageBox.warning(self, _tr('Open file'), err_text(e))
        if len(data) > 2_000_000 or b"\x00" in data[:4096]:
            return QMessageBox.information(self, _tr('Open file'), _tr("{} is a binary or very large file, so it can't be edited here.").format(path.name))
        tab = EditorTab(path, data.decode("utf-8", errors="replace"), self.engine,
                        json_hints.kind_for(path.relative_to(self.root).as_posix()))
        tab.edit.cursorPositionChanged.connect(lambda tb=tab: self.refresh_status(tb))
        tab.edit.hint_changed.connect(lambda t, tb=tab: self.on_hint(tb, t))
        self.open_tabs[path] = tab
        idx = self.tabs.addTab(tab, path.name)
        self.tabs.setTabToolTip(idx, path.relative_to(self.root).as_posix())
        self.tabs.setCurrentIndex(idx)
        tab.edit.document().modificationChanged.connect(lambda _m, t=tab: self.refresh_title(t))
        tab.edit.textChanged.connect(self.timer.start)
        self.check_current()

    def refresh_title(self, tab):
        i = self.tabs.indexOf(tab)
        if i >= 0:
            self.tabs.setTabText(i, tab.path.name + ("  ●" if tab.modified else ""))

    def write_tab(self, tab):
        try:
            tab.path.write_text(tab.edit.toPlainText(), encoding="utf-8")
        except OSError as e:
            QMessageBox.warning(self, _tr('Save'), err_text(e))
            return False
        tab.edit.document().setModified(False)
        self.engine.project.refresh()
        return True

    def save(self):
        tab = self.tabs.currentWidget()
        if tab and self.write_tab(tab):
            self.after_save()
            self.say(_tr('Saved {}').format(tab.path.name))

    def save_all(self):
        ok = all(self.write_tab(t) for t in self.tabs_list() if t.modified)
        if ok:
            self.after_save()
            self.say(_tr('Saved all files'))
        return ok

    def after_save(self):
        self.history_auto()
        self.live_bar.saved()

    def function_id(self, path):
        """The id of a .mcfunction file of this datapack, or ""."""
        from . import dprename
        info = dprename.describe(self.root, path) if path and self.root else None
        return f"{info[1]}:{info[2]}" if info and info[0] == "function" and not info[3] else ""

    def close_tab(self, i, ask=True):
        tab = self.tabs.widget(i)
        if ask and tab.modified:
            r = QMessageBox.question(self, _tr('Unsaved changes'), _tr('Save changes to {}?').format(tab.path.name),
                                     QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if r == QMessageBox.Cancel or (r == QMessageBox.Save and not self.write_tab(tab)):
                return False
        self.open_tabs.pop(tab.path, None)
        self.closed_files = [p for p in self.closed_files if p != tab.path][-19:] + [tab.path]
        self.tabs.removeTab(i)
        return True

    def close_tabs_under(self, path):
        for t in self.tabs_list():
            if t.path == path or path in t.path.parents:
                if not self.close_tab(self.tabs.indexOf(t)):
                    return False
        return True

    def check_current(self):
        tab = self.tabs.currentWidget()
        if not isinstance(tab, EditorTab):
            return self.problem.setText("")
        if EDITOR["autosave"] and tab.modified and self.write_tab(tab):
            self.after_save()
        text = tab.edit.toPlainText()
        if tab.mode == "json":
            err = dp.json_error(text)
            tab.diags = [(err[0] - 1, err[1] - 1, err[1], "error", _tr('JSON: {}').format(err[2]))] if err else []
            if not err and EDITOR["lint"]:
                tab.diags = self.engine.lint_json(tab.edit.json_kind, text)
        elif tab.mode == "function" and EDITOR["lint"]:
            tab.diags = self.engine.lint(text)
        else:
            tab.diags = []
        tab.diags = tab.diags + self.live_bar.diags(tab.path, text.split("\n"))
        tab.edit.set_diagnostics(tab.diags)
        self.refresh_status(tab)

    def refresh_status(self, tab):
        if not isinstance(tab, EditorTab) or self.tabs.currentWidget() is not tab:
            return
        icons = {"error": ("✖", "#ff6b6b"), "warn": ("⚠", "#f6c177"), "info": ("ℹ", "#7ec8e3")}
        parts = []
        if tab.diags:
            for lv, label in (("error", _tr('{} error(s)')), ("warn", _tr('{} warning(s)')), ("info", _tr('{} note(s)'))):
                n = sum(1 for d in tab.diags if d[3] == lv)
                if n:
                    parts.append(f"<span style='color:{icons[lv][1]}'>{icons[lv][0]} {_tr(label).format(n)}</span>")
        elif tab.mode in ("json", "function"):
            parts.append(_tr('<span>✔ No problems found</span>'))
        here = [d for d in tab.diags if d[0] == tab.edit.textCursor().blockNumber()]
        if here:
            sym, color = icons[here[0][3]]
            parts.append(f"<span style='color:{color}'>{sym} {html.escape(here[0][4])}</span>")
        elif tab.hint:
            parts.append(f"<span style='color:#7d8794'>{html.escape(tab.hint)}</span>")
        self.problem.setText("   ·   ".join(parts))

    def on_hint(self, tab, text):
        tab.hint = text
        self.refresh_status(tab)

    def update_reg_label(self, text=None):
        self.reg_label.setText(text or self.engine.status_text())

    def load_registry(self):
        """Command tree + registries of the pack's Minecraft version: cache first, then the latest online."""
        fmt = self.fmt()
        cached = cmdtree.load_cached(fmt)
        if cached:
            self.engine.apply(cached, _tr(' (saved copy)'))
        else:
            local = completions.load_local(fmt)
            if local:
                self.engine.registry = local
        self.update_reg_label(self.engine.status_text() + _tr('  (checking for updates…)'))

        def ok(bundle):
            self.engine.apply(bundle, "")
            self.update_reg_label()
            self.check_current()

        def fail(_e):
            if self.engine.registry.loaded:
                return self.update_reg_label()
            self.update_reg_label(_tr('Suggestions: built-in list (downloading Minecraft data…)'))

            def got(r):
                self.engine.registry = r
                self.update_reg_label()

            run_async(completions.fetch_registry, got,
                      lambda e: self.update_reg_label(_tr('Suggestions: built-in list (offline: {})').format(err_text(e)[:60])), fmt)

        run_async(cmdtree.fetch_bundle, ok, fail, fmt)

    def show_help(self):
        HelpDialog(self).exec()

    def close_current(self):
        i = self.tabs.currentIndex()
        if i >= 0 and self.close_tab(i):
            self.focus_editor()

    def focus_editor(self):
        """Keep the focus inside the page, or its shortcuts stop working."""
        tab = self.tabs.currentWidget()
        (tab.edit if isinstance(tab, EditorTab) else self.tree).setFocus()

    def step_tab(self, delta):
        n = self.tabs.count()
        if n:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + delta) % n)

    def goto(self, n):
        tab = self.tabs.currentWidget()
        if isinstance(tab, EditorTab):
            c = QTextCursor(tab.edit.document().findBlockByNumber(max(0, n - 1)))
            tab.edit.setTextCursor(c)
            tab.edit.centerCursor()
            tab.edit.setFocus()

    # --- jumps
    def quick_open(self):
        if not self.root:
            return self.say(_tr('Open a datapack first.'))
        from .ui_dpextra import QuickOpenDialog
        d = QuickOpenDialog(self, self.root)
        if d.exec() and d.chosen:
            self.open_file(d.chosen)
            self.focus_editor()

    def reopen_closed(self):
        while self.closed_files:
            p = self.closed_files.pop()
            if p.is_file() and self.root and self.root in p.parents and p not in self.open_tabs:
                self.open_file(p)
                return self.focus_editor()
        self.say(_tr('There is no closed tab to reopen.'))

    @staticmethod
    def id_at(line, col):
        return next((m for m in re.finditer(r"#?[a-z0-9_.\-]+:[a-z0-9_./\-]+", line) if m.start() <= col <= m.end()), None)

    def files_at(self, line, col):
        """Files of the datapack for the id at a column of a line."""
        m = self.id_at(line, col)
        return dp.find_id(self.root, m.group(0), line[:m.start()]) if m else []

    def go_to_definition(self):
        """Open the function, loot table, recipe… whose id is under the cursor."""
        tab = self.tabs.currentWidget()
        if not isinstance(tab, EditorTab) or not self.root:
            return
        c = tab.edit.textCursor()
        line, col = c.block().text(), c.positionInBlock()
        m = self.id_at(line, col)
        if not m:
            return self.say(_tr('Put the cursor on an id like my_pack:my_function.'))
        hits = self.files_at(line, col)
        if not hits:
            return self.say(_tr('“{}” does not exist in this datapack.').format(m.group(0)))
        self.open_file(hits[0])
        self.focus_editor()

    def explain(self):
        tab = self.tabs.currentWidget()
        if isinstance(tab, EditorTab) and not tab.edit.explain_here():
            self.say(_tr("Nothing to explain here. Put the cursor on a command, a component or a function."))

    def step_problem(self, delta):
        tab = self.tabs.currentWidget()
        if not isinstance(tab, EditorTab):
            return
        self.check_current()
        if not tab.diags:
            return self.say(_tr('No problems in this file.'))
        c = tab.edit.textCursor()
        here, spots = (c.blockNumber(), c.positionInBlock()), sorted({(d[0], d[1]) for d in tab.diags})
        if delta > 0:
            ln, col = next((s for s in spots if s > here), spots[0])
        else:
            ln, col = next((s for s in reversed(spots) if s < here), spots[-1])
        block = tab.edit.document().findBlockByNumber(ln)
        c.setPosition(block.position() + min(max(0, col), len(block.text())))
        tab.edit.setTextCursor(c)
        tab.edit.centerCursor()
        tab.edit.setFocus()
        self.refresh_status(tab)

    def zoom_text(self, delta):
        """Text size of every editor tab, kept in Settings. 0 = the default size."""
        size = max(7, min(28, int(self.win.settings["editor_font_size"]) + delta)) if delta else DEFAULTS["editor_font_size"]
        self.win.settings["editor_font_size"] = size
        self.win.settings.save()
        EDITOR["font"] = size
        for t in self.tabs_list():
            if isinstance(t, EditorTab):
                t.edit.set_text_size(size)
        self.say(_tr('Text size: {}').format(size))

    # --- history and map
    def history_auto(self, minutes=None):
        """A version by itself, only when the person turned that on."""
        if self.root and self.win.settings["dp_history_auto"]:
            try:
                dphistory.auto(self.root, int(self.win.settings["dp_history_minutes"]) if minutes is None else minutes)
            except OSError as e:
                self.say(_tr('The history could not save a version: {}').format(err_text(e)))

    def open_history(self):
        if not self.root:
            return self.say(_tr('Open a datapack first.'))
        from .ui_dptools import HistoryDialog
        HistoryDialog(self).exec()

    def open_map(self):
        if not self.root:
            return self.say(_tr('Open a datapack first.'))
        from .ui_dptools import MapDialog
        self.map_window = MapDialog(self)
        self.map_window.show()

    def open_search(self):
        if not self.root:
            return self.say(_tr('Open a datapack first.'))
        from .ui_dpextra import SearchDialog
        SearchDialog(self).show()

    def reload_open_tabs(self):
        """After a project-wide replace: reload tabs from disk (they were saved first, so nothing is lost)."""
        for path, tab in list(self.open_tabs.items()):
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if text != tab.edit.toPlainText():
                tab.edit.setPlainText(text)
                tab.edit.document().setModified(False)

    def open_creator(self, cls):
        if not self.root:
            return self.say(_tr('Open or create a datapack first.'))
        self.creator = cls(self)
        self.creator.show()

    def open_convert(self):
        if not self.root:
            return self.say(_tr('Open or create a datapack first.'))
        from .ui_dpconvert import ConvertDialog
        self.converter = ConvertDialog(self)
        self.converter.show()

    def open_test(self):
        if not self.root:
            return self.say(_tr('Open or create a datapack first.'))
        from .ui_dpcreators import TestDialog
        self.tester = TestDialog(self)
        self.tester.show()

    def open_tellraw(self):
        tab = self.tabs.currentWidget()
        from .ui_dpextra import TellrawDialog

        def insert(cmd):
            if isinstance(tab, EditorTab) and tab.mode == "function":
                tab.edit.insertPlainText(cmd + "\n")
            else:
                QApplication.clipboard().setText(cmd)
                self.say(_tr('Open a .mcfunction file to insert directly. The command was copied instead.'))

        TellrawDialog(self, insert, self.fmt()).show()

    def open_colors(self):
        """Colour tool; with the cursor on a colour it starts from it and Insert replaces it."""
        from . import colors
        from .ui_colors import ColorDialog
        tab, start = self.tabs.currentWidget(), None
        if isinstance(tab, EditorTab):
            c = tab.edit.textCursor()
            hit = colors.at(c.block().text(), c.positionInBlock())
            if c.hasSelection():
                start = colors.read(c.selectedText())
            elif hit:
                start = hit[2]
                c.setPosition(c.block().position() + hit[0])
                c.setPosition(c.block().position() + hit[1], QTextCursor.KeepAnchor)
                tab.edit.setTextCursor(c)

        def insert(text):
            now = self.tabs.currentWidget()
            if not isinstance(now, EditorTab):
                return False
            now.edit.insertPlainText(text)
            return True

        ColorDialog(self, insert, self.fmt(), start, isinstance(tab, EditorTab) and tab.mode == "json").show()

    def goto_line(self):
        tab = self.tabs.currentWidget()
        if not isinstance(tab, EditorTab):
            return
        cur = tab.edit.textCursor().blockNumber() + 1
        n, ok = QInputDialog.getInt(self, _tr('Go to line'), _tr('Line number:'), cur, 1, max(1, tab.edit.blockCount()))
        if ok:
            c = QTextCursor(tab.edit.document().findBlockByNumber(n - 1))
            tab.edit.setTextCursor(c)
            tab.edit.centerCursor()
            tab.edit.setFocus()

    def add_load_tick(self):
        if not self.root:
            return self.say(_tr('Open or create a datapack first.'))
        fmt, ns = self.fmt(), dp.detect_namespace(self.root)
        if ns is None:  # several namespaces: ask which one is the datapack's own
            names = [n for n in dp.namespaces(self.root) if n != "minecraft"]
            ns, ok = QInputDialog.getItem(self, _tr('Add load & tick'), _tr('Namespace for load and tick:'), names, 0, False)
            if not ok:
                return
        made = dp.create_load_tick(self.root, ns, fmt)
        if not made:
            return self.say(_tr('load and tick are already set up.'))
        self.reload_tree()
        self.open_file(self.root / "data" / ns / dp.folder("function", fmt) / "load.mcfunction")
        self.say(_tr('Created load and tick for the namespace “{}”.').format(ns))

    def format_json(self):
        tab = self.tabs.currentWidget()
        if not isinstance(tab, EditorTab) or tab.mode != "json":
            return self.say(_tr('Open a .json or .mcmeta file to format it.'))
        try:
            text = dp.pretty(tab.edit.toPlainText())
        except ValueError:
            return self.say(_tr('Fix the JSON errors first, then format.'))
        cur = tab.edit.textCursor()
        cur.select(cur.SelectionType.Document)
        cur.insertText(text)

    # --- create / rename / delete
    def new_file(self, preset=None):
        if not self.root:
            return self.say(_tr('Open or create a datapack first.'))
        d = NewFileDialog(self, self.root, self.fmt(), self.target_dir(), preset)
        if d.exec() and d.created:
            self.reload_tree()
            self.open_file(d.created[0])
            self.live_bar.saved()

    def new_function(self):
        self.new_file("function")

    def new_folder(self):
        if not self.root:
            return self.say(_tr('Open or create a datapack first.'))
        name, ok = QInputDialog.getText(self, _tr('New folder'), _tr('Folder name:'))
        name = name.strip()
        if not ok or not name:
            return
        if not re.match(r"^[a-z0-9_.\-]+(/[a-z0-9_.\-]+)*$", name):
            return QMessageBox.warning(self, _tr('New folder'), _tr('Use lowercase letters, numbers, _ - . and / only.'))
        (self.target_dir() / name).mkdir(parents=True, exist_ok=True)
        self.reload_tree()

    def rename(self, path=None):
        """A function or another datapack file: renames it and whatever mentions it. Other files: only the name."""
        from . import dprename
        p = Path(path) if path else self.selected_path()
        if not p or not self.root or p == self.root or not p.exists():
            return
        if dprename.describe(self.root, p):
            if self.save_all():
                from .ui_dprename import RenameDialog
                RenameDialog(self, p).exec()
            return
        name, ok = QInputDialog.getText(self, _tr('Rename'), _tr('New name:'), QLineEdit.Normal, p.name)
        name = name.strip()
        if not ok or not name or name == p.name:
            return
        if "/" in name or (p.parent / name).exists():
            return QMessageBox.warning(self, _tr('Rename'), _tr('That name is invalid or already exists.'))
        if not self.close_tabs_under(p):
            return
        p.rename(p.parent / name)
        self.reload_tree()

    def rename_here(self):
        """F2 in the text: the id under the cursor, or else the open file."""
        tab = self.tabs.currentWidget()
        if isinstance(tab, EditorTab) and self.root:
            c = tab.edit.textCursor()
            hits = self.files_at(c.block().text(), c.positionInBlock())
            self.rename(hits[0] if hits else tab.path)

    def rename_namespace(self):
        if not self.root:
            return self.say(_tr('Open a datapack first.'))
        names = [n for n in dp.namespaces(self.root) if n != "minecraft"]
        if not names:
            return self.say(_tr('This datapack has no namespace of its own yet.'))
        ns = names[0]
        if len(names) > 1:
            ns, ok = QInputDialog.getItem(self, _tr('Rename the namespace'), _tr('Which one?'), names, 0, False)
            if not ok:
                return
        self.rename(self.root / "data" / ns)

    def moved(self, moves):
        """After files changed place: the open tabs follow them. moves: [(old relative path, new relative path)]"""
        here = self.tabs.currentWidget()
        current, again = getattr(here, "path", None), []
        for t in self.tabs_list():
            for old, new in moves:
                o = self.root / old
                if t.path == o or o in t.path.parents:
                    dest = self.root / new / t.path.relative_to(o) if t.path != o else self.root / new
                    again.append(dest)
                    current = dest if t.path == current else current
                    self.close_tab(self.tabs.indexOf(t), ask=False)
                    break
        self.closed_files = [p for p in self.closed_files if p.exists()]
        self.engine.set_root(self.root)
        self.reload_tree()
        self.reload_open_tabs()
        for p in again:
            if p.is_file():
                self.open_file(p)
        if current in self.open_tabs:
            self.tabs.setCurrentWidget(self.open_tabs[current])
        self.check_current()

    def delete(self):
        p = self.selected_path()
        if not p or p == self.root:
            return
        if p.name == "pack.mcmeta" and p.parent == self.root:
            return QMessageBox.warning(self, _tr('Delete'), _tr("pack.mcmeta is required, so it can't be deleted."))
        if QMessageBox.question(self, _tr('Delete'), _tr('Delete “{}”? This cannot be undone.').format(p.name)) != QMessageBox.Yes:
            return
        if not self.close_tabs_under(p):
            return
        shutil.rmtree(p) if p.is_dir() else p.unlink()
        self.reload_tree()
        self.live_bar.saved()

    # --- pack tools
    def validate(self):
        if not self.root:
            return self.say(_tr('Open or create a datapack first.'))
        self.save_all()
        problems = dp.validate(self.root, self.engine)
        if not problems:
            return QMessageBox.information(self, _tr('Validate'), _tr('No problems found.'))

        def open_rel(rel):
            f = self.root / rel
            if f.is_file():
                self.open_file(f)

        ProblemsDialog(self, problems, open_rel).exec()

    def install(self):
        if not self.root:
            return self.say(_tr('Open or create a datapack first.'))
        if not (self.win.instances or self.win.servers):
            return QMessageBox.information(self, _tr('Install'), _tr('Create an instance in the Launcher or a server in the Server Manager first.'))
        d = WorldPicker(self, self.win.instances, False, self.win.servers)
        if not d.exec() or not d.chosen:
            return
        if not self.save_all():
            return
        dest = d.chosen / "datapacks" / self.root.name
        if dest.exists() and QMessageBox.question(self, _tr('Install'), _tr('“{}” is already in this world. Replace it?').format(self.root.name)) != QMessageBox.Yes:
            return
        try:
            dp.install(self.root, d.chosen)
        except OSError as e:
            return QMessageBox.warning(self, _tr('Install'), err_text(e))
        if any(sv.world_dir() == d.chosen for sv in self.win.servers):
            self.win.sv.after_install(d.chosen)  # offers /reload when that server is running
        else:
            self.say(_tr('Installed into {}. In the game run /reload (or reopen the world).').format(d.chosen.name), 9000)

    def export_zip(self):
        if not self.root or not self.save_all():
            return
        f = QFileDialog.getSaveFileName(self, _tr('Export datapack'), str(Path.home() / f"{self.root.name}.zip"), _tr('Zip files (*.zip)'))[0]
        if f:
            extra = None
            if not (self.root / "pack.png").exists() and QMessageBox.question(
                    self, _tr('Pack icon'), _tr("This datapack has no pack.png icon. Add the Igor's Box icon to the exported zip?\n(Your folder is not changed.)")) == QMessageBox.Yes:
                from PySide6.QtCore import QBuffer, QByteArray, QIODevice
                from .ui import instance_icon
                buf = QBuffer()
                buf.open(QIODevice.WriteOnly)
                instance_icon("").pixmap(64, 64).save(buf, "PNG")
                extra = {"pack.png": bytes(buf.data())}
            dp.export_zip(self.root, f if f.endswith(".zip") else f + ".zip", extra)
            self.say(_tr('Exported to {}').format(f))

    def show_folder(self):
        if self.root:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.root)))
