"""The Fusion window: install, update, play (with the account of Igor's Box) and remove Fusion."""
from PySide6.QtCore import QProcess, QProcessEnvironment, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from .i18n import _tr
from . import accounts as accmod, fusion, tune
from .core import Cancelled
from .ui import ConsoleWindow, EscDialog, err_text, hide_console, run_async
from .ui_extras import run_job


class FusionDialog(EscDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Fusion")
        self.setMinimumWidth(560)
        self.newest = ""
        lay = QVBoxLayout(self)
        self.state = QLabel("")
        self.state.setWordWrap(True)
        note = QLabel(_tr("Fusion is Minecraft {} rewritten in Rust: it opens fast, and has fewer freezes. Zoom, an FPS counter, coordinates and keystrokes come with it. "
                          "The first time, Igor's Box downloads it and Minecraft {}, and prepares the game files (a few minutes, once). "
                          "It plays with the account chosen in Igor's Box. Fabric mods do not run on it yet.").format(fusion.MC, fusion.MC))
        note.setWordWrap(True)
        note.setObjectName("muted")
        self.play_btn = QPushButton(_tr("Play Fusion"))
        self.play_btn.setDefault(True)
        self.play_btn.clicked.connect(self.play)
        self.update_btn = QPushButton(_tr("Update"))
        self.update_btn.clicked.connect(self.get_newest)
        self.folder_btn = QPushButton(_tr("Open folder"))
        self.folder_btn.setToolTip(_tr("Worlds, screenshots and settings of Fusion"))
        self.folder_btn.clicked.connect(self.open_folder)
        self.remove_btn = QPushButton(_tr("Remove Fusion"))
        self.remove_btn.setToolTip(_tr("Takes away the program and its prepared files. Your worlds stay."))
        self.remove_btn.clicked.connect(self.take_away)
        row = QHBoxLayout()
        for b in (self.play_btn, self.update_btn, self.folder_btn):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.remove_btn)
        lay.addWidget(self.state)
        lay.addWidget(note)
        lay.addLayout(row)
        self.show_state()
        if not fusion.why_not():
            run_async(lambda: fusion.latest()[0], self.got_newest, lambda e: None)

    def show_state(self):
        why, have = fusion.why_not(), fusion.installed()
        running = self.win.fusion_running()
        if why:
            text = why
        elif running:
            text = _tr("Fusion {} is open.").format(have)
        elif have:
            text = _tr("Fusion {} is installed.").format(have)
            if self.newest and self.newest != have:
                text += " " + _tr("Version {} is out.").format(self.newest)
        else:
            text = _tr("Fusion is not installed yet. “Play Fusion” downloads it.")
        self.state.setText(text)
        self.play_btn.setEnabled(not why and not running)
        self.update_btn.setVisible(bool(have and self.newest and self.newest != have))
        self.update_btn.setEnabled(not running)
        self.remove_btn.setEnabled(bool(have) and not running)
        self.folder_btn.setEnabled(fusion.game().exists())

    def got_newest(self, version):
        self.newest = version
        self.show_state()

    def get_newest(self):
        run_job(self, _tr("Update Fusion"), fusion.install, lambda _v: self.show_state())

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(fusion.game())))

    def take_away(self):
        if QMessageBox.question(self, _tr("Remove Fusion"), _tr("Take away the program of Fusion and its prepared files? Your worlds and settings stay in its folder.")) != QMessageBox.Yes:
            return
        fusion.remove()
        self.show_state()

    def play(self):
        acct = self.win.accounts.selected()
        if not acct:
            if not self.win.ask_account(launching=True):
                return
            acct = self.win.accounts.selected()
        settings, lines = self.win.settings, []

        def work(prog):
            if not fusion.installed():
                fusion.install(prog)
            fusion.prepare(settings, prog, lines.append)
            if acct.kind == "msa":
                prog.status(_tr("Checking your account…"))
                accmod.ensure_fresh(acct, accmod.client_id(settings))
            return fusion.command(acct)

        def ok(res):
            self.win.accounts.save()
            self.start(*res, lines)
            self.show_state()

        def fail(e):
            self.show_state()
            if not isinstance(e, Cancelled):
                QMessageBox.critical(self, "Fusion", err_text(e))

        run_job(self, _tr("Preparing Fusion"), work, ok, fail)

    def start(self, cmd, stdin, lines):
        con = ConsoleWindow("Fusion", self.win.settings)
        for line in lines[-40:]:
            con.add(line + "\n")
        proc = QProcess(self.win)
        proc.setWorkingDirectory(str(fusion.game()))
        hide_console(proc)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        before, add = [], {}
        try:
            before, add = tune.wrap(self.win.settings["pc_tune"] or {}, cmd[0])
        except Exception as e:  # noqa: BLE001  (a game that opens slower is better than one that does not open)
            con.add("[Igor's Box] " + err_text(e) + "\n")
        for k, v in add.items():
            env.insert(k, v)
        proc.setProcessEnvironment(env)
        proc.readyReadStandardOutput.connect(lambda: con.add(bytes(proc.readAllStandardOutput()).decode(errors="replace")))

        def finished(code, _s):
            con.add(_tr("\n[Igor's Box] Game exited with code {}").format(code))
            self.win.fusion_proc = None
            self.win.statusBar().showMessage(_tr('{} closed (code {})').format("Fusion", code), 8000)
            if self.isVisible():
                self.show_state()

        proc.finished.connect(finished)
        con.kill.clicked.connect(proc.kill)
        if stdin:
            proc.started.connect(lambda: (proc.write(stdin.encode()), proc.closeWriteChannel()))
        full = [*before, *cmd]
        con.add(_tr("[Igor's Box] ") + cmd[0] + _tr('  (game dir: {})').format(fusion.game()) + "\n")
        proc.start(full[0], full[1:])
        self.win.fusion_proc = proc
        self.win.consoles.append((con, proc))
        if self.win.settings["show_console"]:
            con.show()
        self.win.statusBar().showMessage(_tr('Launched {}').format("Fusion"), 5000)

