"""The Fusion window: install, update, play (with the account of Igor's Box) and remove Fusion."""
from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from .i18n import _tr
from . import accounts as accmod, dplive, fc, fusion, servers, tune
from .core import Cancelled
from .ui import ConsoleWindow, EscDialog, ModsDialog, err_text, hide_console, run_async
from .ui_extras import run_job
from .ui_look import more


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
                          "It plays with the account chosen in Igor's Box. “Play with mods (FC)” plays Fabric mods with it.").format(fusion.MC, fusion.MC))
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
        self.fc_btn = QPushButton(_tr("Play with mods (FC)"))
        self.fc_btn.setToolTip(_tr("FC {}: Fabric mods run in a hidden server in this computer, and Fusion joins it. Choose or create a world first.").format(fc.VERSION))
        self.fc_btn.clicked.connect(self.choose_world)
        self.fc_mods_btn = QPushButton(_tr("FC mods folder"))
        self.fc_mods_btn.setToolTip(_tr("Put Fabric mods for Minecraft {} here").format(fusion.MC))
        self.fc_mods_btn.clicked.connect(self.open_fc_mods)
        self.fc_get_btn = QPushButton(_tr("Download mods"))
        self.fc_get_btn.setToolTip(_tr("Fabric mods for Minecraft {} from Modrinth, into the FC mods folder").format(fusion.MC))
        self.fc_get_btn.clicked.connect(lambda: FCModsDialog(self).exec())
        row = QHBoxLayout()
        for b in (self.play_btn, self.fc_btn, self.fc_get_btn, self.update_btn):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(more(self.folder_btn, self.fc_mods_btn, None, self.remove_btn, parent=self))
        lay.addWidget(self.state)
        lay.addWidget(note)
        lay.addLayout(row)
        self.show_state()
        if not fusion.why_not():
            run_async(lambda: fusion.latest()[0], self.got_newest, lambda e: None)

    def show_state(self):
        why, have = fusion.why_not(), fusion.installed()
        running = self.win.fusion_running() or self.win.fc_running()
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
        self.fc_btn.setEnabled(not why and not running)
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

    def open_fc_mods(self):
        fc.mods_dir().mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(fc.mods_dir())))

    def take_away(self):
        if QMessageBox.question(self, _tr("Remove Fusion"), _tr("Take away the program of Fusion and its prepared files? Your worlds and settings stay in its folder.")) != QMessageBox.Yes:
            return
        fusion.remove()
        self.show_state()

    def choose_world(self):
        from .ui_fcworlds import FCWorldsDialog
        FCWorldsDialog(self, lambda world: self.play(mods=True, world=world)).exec()

    def play(self, mods=False, world=None):
        if mods and not fc.eula_ok():
            box = QMessageBox(QMessageBox.Question, _tr("Minecraft EULA"),
                              _tr("FC runs a Minecraft server in this computer, and a server needs you to agree to the Minecraft EULA:") + f"<br><a href='{servers.EULA_URL}'>{servers.EULA_URL}</a><br><br>" + _tr("Do you agree?"),
                              QMessageBox.Yes | QMessageBox.No, self)
            box.setTextFormat(Qt.RichText)
            if box.exec() != QMessageBox.Yes:
                return
            fc.accept_eula()
        acct = self.win.accounts.selected()
        if not acct:
            if not self.win.ask_account(launching=True):
                return
            acct = self.win.accounts.selected()
        settings, lines = self.win.settings, []

        def work(prog):
            if not fusion.installed() or (mods and not fc.fusion_ok()):
                fusion.install(prog)  # FC needs a newer Fusion: the update comes first
            if mods and not fc.fusion_ok():
                raise RuntimeError(_tr("FC needs Fusion {} or newer, and the newest one available is {}.").format(fc.FUSION_NEEDED, fusion.installed() or "?"))
            fusion.prepare(settings, prog, lines.append)
            java = fc.install(settings, prog) if mods else None
            if acct.kind == "msa":
                prog.status(_tr("Checking your account…"))
                accmod.ensure_fresh(acct, accmod.client_id(settings))
            return fusion.command(acct), java

        def ok(res):
            self.win.accounts.save()
            (cmd, stdin), java = res
            if java:
                self.start_server(java, cmd, stdin, lines, world)
            else:
                self.start(cmd, stdin, lines)
            self.show_state()

        def fail(e):
            self.show_state()
            if not isinstance(e, Cancelled):
                QMessageBox.critical(self, "Fusion", err_text(e))

        run_job(self, _tr("Preparing Fusion"), work, ok, fail)

    def start_server(self, java, cmd, stdin, lines, world=None):
        """The FC server first, with the chosen world; Fusion joins when it is ready; the server stops when Fusion closes."""
        port = fc.pick_port()
        fc.setup(port, world)
        if world is not None:
            fc.played(world)
        con = ConsoleWindow(_tr("FC server"), self.win.settings)
        for _jar, _mid, name, note, _used in fc.mods():
            con.add(f"[FC] {name}" + (f": {note}" if note else "") + "\n")
        proc = QProcess(self.win)
        proc.setWorkingDirectory(str(fc.server_dir()))
        hide_console(proc)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        state = {"ready": False, "tail": [], "buf": ""}

        def read():
            state["buf"] += bytes(proc.readAllStandardOutput()).decode(errors="replace")
            *whole, state["buf"] = state["buf"].split("\n")
            for line in whole:
                con.add(line + "\n")
                state["tail"] = (state["tail"] + [line])[-12:]
                joined = dplive.JOINED.match(line)
                if joined and joined.group(2) == "joined" and world is not None:
                    try:  # commands on or off, and a game mode changed in the list
                        for c in fc.on_join(world, joined.group(1)):
                            proc.write((c + "\n").encode())
                    except (OSError, ValueError) as e:
                        con.add("[FC] " + err_text(e) + "\n")
                if not state["ready"] and fc.is_ready(line):
                    state["ready"] = True
                    extra = []
                    try:
                        for folder in fc.make_content(lambda t: con.add(t + "\n")):
                            extra += ["--dev-mod", str(folder)]
                    except Exception as e:  # noqa: BLE001  (without them the mods' blocks are missing; the game says so when it joins)
                        con.add("[FC] " + err_text(e) + "\n")
                    self.start(cmd + extra + ["--server", f"127.0.0.1:{port}"], stdin, lines, on_end=stop, env_add={"FUSION_FC": "1"})

        def stop():
            if proc.state() != QProcess.NotRunning:
                con.add(_tr("[Igor's Box] Fusion closed: stopping the FC server…") + "\n")
                proc.write(b"stop\n")

        def finished(code, _s):
            self.win.fc_proc = None
            con.add(_tr("\n[Igor's Box] Server exited with code {}").format(code))
            if not state["ready"]:
                QMessageBox.critical(self.win, "FC", _tr("The FC server stopped before it was ready:") + "\n" + "\n".join(state["tail"][-8:]))
            if self.isVisible():
                self.show_state()

        proc.readyReadStandardOutput.connect(read)
        proc.finished.connect(finished)
        con.kill.clicked.connect(proc.kill)
        proc.start(java, fc.server_command(java, world=world)[1:])
        self.win.fc_proc = proc
        self.win.consoles.append((con, proc))
        if self.win.settings["show_console"]:
            con.show()
        self.win.statusBar().showMessage(_tr("Starting the FC server…"), 8000)

    def start(self, cmd, stdin, lines, on_end=None, env_add=None):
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
        for k, v in {**add, **(env_add or {})}.items():
            env.insert(k, v)
        proc.setProcessEnvironment(env)
        proc.readyReadStandardOutput.connect(lambda: con.add(bytes(proc.readAllStandardOutput()).decode(errors="replace")))

        def finished(code, _s):
            con.add(_tr("\n[Igor's Box] Game exited with code {}").format(code))
            self.win.fusion_proc = None
            if on_end:
                on_end()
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



class FCModsDialog(ModsDialog):
    """The download window of the instances, for FC: Fabric mods of 26.4.1 from Modrinth into the FC mods folder.
    Fabric API is left out of the dependencies: Igor's Box puts its own in the server."""
    FABRIC_API = "P7dR8mSH"

    def __init__(self, parent):
        from types import SimpleNamespace
        fc.mods_dir().mkdir(parents=True, exist_ok=True)
        place = SimpleNamespace(name="FC", mc=fusion.MC, loader="fabric", game_dir=fc.mods_dir())
        super().__init__(parent, place, "mod", ".")
        self.skip = (self.FABRIC_API,)
        self.setWindowTitle(_tr("Download mods for FC"))
        for combo, keep in ((self.site, "modrinth"), (self.type, "mod")):
            for i in reversed(range(combo.count())):
                if combo.itemData(i) != keep:
                    combo.removeItem(i)
            combo.hide()

    def show_hit(self, row):
        super().show_hit(row)
        if 0 <= row < len(self.hits) and self.hits[row].get("server_side") == "unsupported":
            self.detail.setText(self.detail.text() + "<p>⚠ " + _tr("This mod only runs in the game (the client), and FC does not run client mods: it would be left out.") + "</p>")
