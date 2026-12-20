"""Datapack Editor: the live test. A small bar under the files shows the test world while it is on."""
import html

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QInputDialog, QLabel, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QVBoxLayout)

from .i18n import _tr
from . import dplive, dptest, icons
from .core import Cancelled
from .ui import EscDialog, err_text, run_async, ui_call
from .ui_extras import run_job

DOT = {"ready": "#3fb950", "starting": "#f6c177", "reloading": "#f6c177", "failed": "#ff6b6b", "stopped": "#8b95a5"}


def open_above(menu, button):
    """The bar is at the bottom of the window, so its menus open upwards."""
    menu.exec(button.mapToGlobal(QPoint(0, -menu.sizeHint().height())))


class LiveDialog(EscDialog):
    """Chooses the version and starts it."""

    def __init__(self, page):
        super().__init__(page)
        self.page, self.ready = page, None
        self.setWindowTitle(_tr("Live test"))
        self.setMinimumWidth(560)
        st = page.win.settings
        lay = QVBoxLayout(self)
        info = QLabel(_tr("Each time you save, the datapack goes to the test world and reloads by itself, and the errors of Minecraft show up in the editor. You can also enter the world and see it working.\n\nNothing here touches your worlds, and only this PC can enter. The test world stays saved for the next time."))
        info.setWordWrap(True)
        lay.addWidget(info)
        f = QFormLayout()
        self.mc = QComboBox()
        f.addRow(_tr("Minecraft version"), self.mc)
        self.eula = QCheckBox(_tr("I agree to the Minecraft EULA"))
        self.eula.setChecked(bool(st["test_eula"]))
        link = QLabel("<a href='https://aka.ms/MinecraftEULA'>" + _tr("Read the Minecraft EULA") + "</a>")
        link.setOpenExternalLinks(True)
        er = QHBoxLayout()
        er.addWidget(self.eula)
        er.addWidget(link)
        er.addStretch()
        f.addRow("", er)
        lay.addLayout(f)
        self.msg = QLabel(_tr("Loading versions…"))
        self.msg.setWordWrap(True)
        self.msg.setObjectName("muted")
        lay.addWidget(self.msg)
        self.go = QPushButton(_tr("Turn on"))
        self.go.setDefault(True)
        self.go.setEnabled(False)
        self.go.clicked.connect(self.start)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self.go)
        lay.addLayout(row)
        run_async(dptest.versions_for, self.got_versions, lambda e: self.msg.setText(err_text(e)), page.fmt())

    def got_versions(self, res):
        same, _other = res
        self.mc.addItems(same)
        last = self.page.win.settings["live_mc"].get(str(self.page.fmt()))
        if last in same:
            self.mc.setCurrentText(last)
        self.msg.setText(_tr("It uses up to 1.5 GB of memory while it is on. The first time, the server of that version is downloaded (around 50 MB).") if same else
                         _tr("No release of Minecraft uses pack format {}, so the live test cannot run this datapack.").format(self.page.fmt()))
        self.go.setEnabled(bool(same))

    def start(self):
        if not self.eula.isChecked():
            return self.msg.setText(_tr("To run a Minecraft server you must agree to the Minecraft EULA."))
        if not self.page.save_all():
            return
        st, mc = self.page.win.settings, self.mc.currentText()
        st["test_eula"] = True
        st["live_mc"] = {**st["live_mc"], str(self.page.fmt()): mc}
        st.save()

        def got(res):
            self.ready = (mc, *res)
            self.accept()

        run_job(self, _tr("Preparing Minecraft {}").format(mc), lambda prog: dptest.prepare(mc, st["java_path"], prog, bool(st["auto_java"])), got,
                lambda e: self.msg.setText(_tr("Cancelled.") if isinstance(e, Cancelled) else err_text(e)))


class LiveBar(QFrame):
    """What the test world is doing, with the buttons that matter. Hidden while it is off."""

    def __init__(self, page):
        super().__init__()
        self.page, self.live, self.problems, self.state, self.answer = page, None, [], "stopped", ""
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 10, 8)
        self.text = QLabel("")
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.RichText)
        self.b_list = icons.put(QPushButton(_tr("See errors")), "list-checks")
        self.b_enter = icons.put(QPushButton(_tr("Enter the world")), "play")
        self.b_run = icons.put(QPushButton(_tr("Run this function")), "terminal")
        self.b_more = icons.put(QPushButton(_tr("More")), "ellipsis")
        self.b_off = icons.put(QPushButton(_tr("Turn off")), "power")
        lay.addWidget(self.text)
        row = QHBoxLayout()
        lay.addLayout(row)
        for b, fn in ((self.b_list, self.show_problems), (self.b_enter, self.enter), (self.b_run, self.run_function), (self.b_more, self.more_menu), (self.b_off, self.stop)):
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            row.addWidget(b)
        row.insertStretch(row.count() - 1)
        self.later = QTimer(self)  # with automatic saving each pause in the typing is a save
        self.later.setSingleShot(True)
        self.later.setInterval(700)
        self.later.timeout.connect(lambda: self.live and self.live.sync())
        self.hide()

    # --- on and off
    def toggle(self):
        if self.live:
            return self.stop()
        d = LiveDialog(self.page)
        if d.exec() and d.ready:
            self.begin(*d.ready)

    def begin(self, mc, java, jar):
        self.stop()
        live = dplive.Live(self.page.root, mc, java, jar, lambda kind, data: ui_call(lambda: self.event_of(live, kind, data)))
        self.live, self.problems, self.answer = live, [], ""
        self.show()
        self.page.act_live.setText(_tr("Turn off the live test"))
        live.start()

    def stop(self):
        live, self.live = self.live, None
        self.later.stop()
        self.problems, self.state = [], "stopped"
        self.hide()
        if live:
            self.page.act_live.setText(_tr("Live test"))
            live.on = lambda *_: None
            run_async(live.close)
            self.page.check_current()

    def saved(self):
        if self.live:
            self.later.start()

    # --- what it says
    def event_of(self, live, kind, data):
        if live is not self.live:
            return
        if kind == "state":
            self.state = data
            if data in ("starting", "reloading"):
                self.answer = ""
        elif kind == "problems":
            self.problems = data
            self.page.check_current()
        elif kind == "answer":
            fn, lines = data
            self.answer = f"▶ {fn}: " + (" · ".join(lines[:4]) or _tr("ran, and Minecraft said nothing"))
        self.refresh()

    def refresh(self):
        live = self.live
        if not live:
            return
        errs = sum(p.level == "error" for p in self.problems)
        said = {"starting": _tr("Opening the test world…") if not live.restarted else _tr("This change is only read when the world opens: opening it again…"),
                "reloading": _tr("Reloading…"), "stopped": _tr("Off"),
                "failed": _tr("Minecraft did not open the world because of these errors. Fix them and save: it tries again by itself.")}.get(self.state, "")
        if self.state == "ready":
            said = _tr("{} error(s) in Minecraft").format(errs) if errs else _tr("Loaded without errors") + f" ({live.took:.1f} s)"
            if live.players:
                said += " · " + _tr("Playing: {}").format(", ".join(sorted(live.players)))
        color = "#ff6b6b" if errs else DOT.get(self.state, "#8b95a5")
        text = f"<span style='color:{color}'>●</span> <b>Minecraft {live.mc}</b> · {html.escape(said)}"
        if self.answer:
            text += f"<br><span style='color:#8b95a5'>{html.escape(self.answer[:300])}</span>"
        self.text.setText(text)
        on = self.state == "ready"
        self.b_list.setVisible(bool(self.problems))
        self.b_enter.setEnabled(on)
        self.b_run.setEnabled(on)

    def diags(self, path, lines):
        """The errors of Minecraft for one file, in the form of the editor. lines: the text of the file, to underline the whole line."""
        if not self.live:
            return []
        try:
            rel = path.relative_to(self.live.pack).as_posix()
        except ValueError:
            return []
        out = []
        for p in self.problems:
            if p.file == rel:
                n = min(max(0, p.line - 1), max(0, len(lines) - 1))
                text = lines[n] if lines else ""
                out.append((n, len(text) - len(text.lstrip()), max(1, len(text)), "warn" if p.level == "warn" else "error", "Minecraft: " + p.message.split("\n")[-1][:400]))
        return out

    # --- buttons
    def show_problems(self):
        from .ui_datapacks import ProblemsDialog
        rows = [(p.level, p.file or _tr("(unknown file)"), (_tr("line {}: {}").format(p.line, p.message) if p.line else p.message)) for p in self.problems]

        def go(rel):
            f = self.page.root / rel
            if f.is_file():
                self.page.open_file(f)
                line = next((p.line for p in self.problems if p.file == rel and p.line), 0)
                if line:
                    self.page.goto(line)

        ProblemsDialog(self.page, rows, go).exec()

    def enter(self):
        """Play with an instance of the same version, or show the address."""
        live, win = self.live, self.page.win
        menu = QMenu(self)
        for i in [i for i in win.instances if i.mc == live.mc]:
            menu.addAction(icons.icon("play", "text"), _tr("Play with {}").format(i.name)).triggered.connect(lambda _=False, i=i: win.launch(i, server=live.address))
        if not menu.actions():
            menu.addAction(_tr("You have no instance of Minecraft {}").format(live.mc)).setEnabled(False)
        menu.addSeparator()
        menu.addAction(icons.icon("copy", "text"), _tr("Copy the address ({})").format(live.address)).triggered.connect(lambda: self.copy(live.address))
        open_above(menu, self.b_enter)

    def copy(self, text):
        QApplication.clipboard().setText(text)
        self.page.say(_tr("Copied. In the game: Multiplayer → Direct Connection."))

    def run_function(self):
        tab = self.page.tabs.currentWidget()
        fid = self.page.function_id(getattr(tab, "path", None))
        if not fid:
            return self.page.say(_tr("Open a function (.mcfunction) first."))
        if not self.page.save_all():
            return
        args = ""
        if any(x.lstrip().startswith("$") for x in tab.edit.toPlainText().split("\n")):
            args, ok = QInputDialog.getText(self, _tr("Run this function"), _tr("This function has $( ) and needs values, like {name:\"Igor\",amount:3}"), text="{}")
            if not ok:
                return
        self.later.stop()
        self.live.sync()
        self.live.run(fid, args.strip())

    def more_menu(self):
        menu = QMenu(self)
        menu.addAction(icons.icon("scroll-text", "text"), _tr("See the full log")).triggered.connect(self.show_log)
        menu.addAction(icons.icon("rotate-ccw", "text"), _tr("Start over with a new world…")).triggered.connect(self.fresh)
        open_above(menu, self.b_more)

    def show_log(self):
        d = EscDialog(self.page)
        d.setWindowTitle(_tr("Log of the live test"))
        d.resize(860, 520)
        v = QPlainTextEdit("\n".join(self.live.log))
        v.setReadOnly(True)
        v.setLineWrapMode(QPlainTextEdit.NoWrap)
        v.moveCursor(v.textCursor().MoveOperation.End)
        QVBoxLayout(d).addWidget(v)
        d.exec()

    def fresh(self):
        if QMessageBox.question(self, _tr("Live test"), _tr("Delete the test world and make a new one? What you built in it is lost. The datapack does not change.")) == QMessageBox.Yes:
            self.live.new_world()
