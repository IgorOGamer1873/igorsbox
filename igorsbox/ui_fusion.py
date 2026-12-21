"""The Fusion tab of the launcher: Fusion instances (each with its worlds, settings and FC mods), and installing,
updating, playing (with the account of Igor's Box) and removing the program of Fusion."""
import time

from PySide6.QtCore import QProcess, QProcessEnvironment, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from .i18n import _tr
from . import accounts as accmod, dplive, fc, fusion, fusioninst, icons, javabridge, java as javamod, servers, tune, worldfiles
from .core import Cancelled
from .ui import ConsoleWindow, EscDialog, ModsDialog, err_text, hide_console, instance_icon, run_async
from .ui_extras import run_job
from .ui_look import EmptyHint, more


class FusionPage(QWidget):
    """Lives in the launcher, next to the Minecraft instances."""

    def __init__(self, win):
        super().__init__()
        from .ui_shell import empty_page
        self.win = win
        self.newest = ""
        self.started = None  # (instance, time) of the game that is open
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 0)
        top = QHBoxLayout()
        self.state = QLabel("")
        self.state.setWordWrap(True)
        self.state.setObjectName("muted")
        self.new_btn = QPushButton(_tr("New Fusion instance"))
        self.new_btn.setToolTip(_tr("A Fusion of its own: its worlds, settings and mods never mix with the others"))
        self.new_btn.clicked.connect(self.add_instance)
        self.update_btn = QPushButton(_tr("Update"))
        self.update_btn.clicked.connect(self.get_newest)
        self.remove_btn = QPushButton(_tr("Remove Fusion"))
        self.remove_btn.setToolTip(_tr("Takes away the program and its prepared files. Your worlds stay."))
        self.remove_btn.clicked.connect(self.take_away)
        top.addWidget(self.state, 1)
        top.addWidget(self.update_btn)
        top.addWidget(self.new_btn)
        top.addWidget(more(self.remove_btn, parent=self))
        lay.addLayout(top)
        note = QLabel(_tr("Fusion is Minecraft {} rewritten in Rust: it opens fast, and has fewer freezes. Zoom, an FPS counter, coordinates and keystrokes come with it. "
                          "The first time, Igor's Box downloads it and Minecraft {}, and prepares the game files (a few minutes, once). "
                          "It plays with the account chosen in Igor's Box. An instance with mods (FC) plays Fabric mods with it.").format(fusion.MC, fusion.MC))
        note.setWordWrap(True)
        note.setObjectName("muted")
        lay.addWidget(note)
        self.stack = QStackedWidget()
        self.empty = empty_page("rocket", _tr("Your first Fusion"), _tr("A Fusion instance has its own worlds, settings and Fabric mods (FC). Make one to play."),
                                ((_tr("New Fusion instance"), "plus", self.add_instance),))
        self.list = QListWidget()
        self.list.setObjectName("instances")
        self.list.setViewMode(QListView.IconMode)
        self.list.setResizeMode(QListView.Adjust)
        self.list.setMovement(QListView.Static)
        self.list.setWordWrap(True)
        self.list.setSpacing(6)
        self.list.setIconSize(QSize(64, 64))
        self.list.setGridSize(QSize(152, 126))
        self.list.itemDoubleClicked.connect(lambda _: self.play_current())
        self.panel = FusionPanel(self)
        self.list.currentItemChanged.connect(lambda *_: self.panel.show_for(self.current()))
        both = QWidget()
        bl = QHBoxLayout(both)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        bl.addWidget(self.list, 1)
        bl.addWidget(self.panel)
        self.stack.addWidget(self.empty)
        self.stack.addWidget(both)
        lay.addWidget(self.stack, 1)
        self.instances = []
        self.refresh()
        if not fusion.why_not():
            run_async(lambda: fusion.latest()[0], self.got_newest, lambda e: None)

    # --- instances
    def refresh(self, select=None):
        keep = select or (self.current().id if self.current() else None)
        self.instances = fusioninst.all_instances() if not fusion.why_not() else []
        self.list.clear()
        for inst in self.instances:
            sub = _tr("With mods (FC)") if inst.fc else _tr("No mods")
            it = QListWidgetItem(instance_icon("fusion"), f"{inst.name}\n{sub}")
            it.setData(Qt.UserRole, inst.id)
            it.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
            self.list.addItem(it)
            if inst.id == keep:
                self.list.setCurrentItem(it)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self.stack.setCurrentIndex(1 if self.instances else 0)
        self.panel.show_for(self.current())
        self.show_state()

    def current(self):
        it = self.list.currentItem()
        if it is None:
            return None
        return next((i for i in self.instances if i.id == it.data(Qt.UserRole)), None)

    def add_instance(self):
        d = FusionInstanceDialog(self)
        if d.exec():
            self.refresh(select=d.inst.id)

    def edit_instance(self):
        inst = self.current()
        if inst and FusionInstanceDialog(self, inst).exec():
            self.refresh()

    def delete_instance(self):
        inst = self.current()
        if not inst or self.busy():
            return
        if QMessageBox.warning(self, _tr("Delete"), _tr("Delete the Fusion instance “{}” with its worlds, settings and mods? This cannot be undone.").format(inst.name),
                               QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            fusioninst.delete(inst)
        except (OSError, ValueError) as e:
            QMessageBox.critical(self, _tr("Delete"), err_text(e))
        self.refresh()

    def open_folder(self):
        inst = self.current()
        if inst:
            inst.game_dir.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(inst.game_dir)))

    def open_fc_mods(self):
        inst = self.current()
        if inst:
            inst.fc_mods.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(inst.fc_mods)))

    def open_java_mods(self):
        inst = self.current()
        if inst:
            inst.java_dir.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(inst.java_dir)))

    def get_mods(self):
        inst = self.current()
        if inst:
            fc.select(inst)
            FCModsDialog(self).exec()

    def choose_world(self):
        from .ui_fcworlds import FCWorldsDialog
        inst = self.current()
        if inst:
            fc.select(inst)
            FCWorldsDialog(self, lambda world: self.play(mods=True, world=world, inst=inst)).exec()

    def play_current(self):
        inst = self.current()
        if not inst or self.busy():
            return
        if inst.fc:
            self.choose_world()
        else:
            self.play(inst=inst)

    def busy(self):
        return self.win.fusion_running() or self.win.fc_running()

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
            text = _tr("Fusion is not installed yet. “Play” downloads it.")
        self.state.setText(text)
        self.new_btn.setEnabled(not why)
        self.update_btn.setVisible(bool(have and self.newest and self.newest != have))
        self.update_btn.setEnabled(not running)
        self.remove_btn.setEnabled(bool(have) and not running)
        self.panel.show_for(self.current())

    def got_newest(self, version):
        self.newest = version
        self.show_state()

    def get_newest(self):
        run_job(self, _tr("Update Fusion"), fusion.install, lambda _v: self.show_state())

    def take_away(self):
        if QMessageBox.question(self, _tr("Remove Fusion"), _tr("Take away the program of Fusion and its prepared files? Your worlds and settings stay in its folder.")) != QMessageBox.Yes:
            return
        fusion.remove()
        self.show_state()

    def play(self, mods=False, world=None, inst=None):
        inst = inst or self.current()
        if inst is None or self.busy():
            return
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
        fc.select(inst)

        jmods = inst.java_mods != "off" and any(ok for *_x, ok in javabridge.mods(inst))

        def work(prog):
            if not fusion.installed() or (mods and not fc.fusion_ok()) or (jmods and not javabridge.fusion_ok()):
                fusion.install(prog)  # FC or the Java mods need a newer Fusion: the update comes first
            if mods and not fc.fusion_ok():
                raise RuntimeError(_tr("FC needs Fusion {} or newer, and the newest one available is {}.").format(fc.FUSION_NEEDED, fusion.installed() or "?"))
            fusion.prepare(settings, prog, lines.append)
            java = fc.install(settings, prog, boost=inst.boost) if mods else None
            java_env = {}
            if jmods:
                jvm = java or javamod.ensure_java(settings["java_path"], 25, prog, auto=bool(settings["auto_java"]))
                java_env = javabridge.env(inst, jvm, prog)
            dev = [a for folder in (javabridge.asset_mods(inst) if java_env else []) for a in ("--dev-mod", str(folder))]
            if acct.kind == "msa":
                prog.status(_tr("Checking your account…"))
                accmod.ensure_fresh(acct, accmod.client_id(settings))
            cmd, stdin = fusion.command(acct, inst.game_dir)
            return (cmd + dev, stdin), java, java_env

        def ok(res):
            self.win.accounts.save()
            (cmd, stdin), java, java_env = res
            fusioninst.played(inst)
            self.started = (inst, time.time())
            if java:
                self.start_server(java, cmd, stdin, lines, world, inst, java_env)
            else:
                self.start(cmd, stdin, lines, env_add=java_env)
            self.show_state()

        def fail(e):
            self.show_state()
            if not isinstance(e, Cancelled):
                QMessageBox.critical(self, "Fusion", err_text(e))

        run_job(self, _tr("Preparing Fusion"), work, ok, fail)

    def start_server(self, java, cmd, stdin, lines, world=None, inst=None, java_env=None):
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
                    self.start(cmd + extra + ["--server", f"127.0.0.1:{port}"], stdin, lines, on_end=stop, env_add={"FUSION_FC": "1", **(java_env or {})}, game_dir=inst.game_dir if inst else None)

        def stop():
            if proc.state() != QProcess.NotRunning:
                con.add(_tr("[Igor's Box] Fusion closed: stopping the FC server…") + "\n")
                proc.write(b"stop\n")

        def finished(code, _s):
            self.win.fc_proc = None
            con.add(_tr("\n[Igor's Box] Server exited with code {}").format(code))
            if not state["ready"]:
                QMessageBox.critical(self.win, "FC", _tr("The FC server stopped before it was ready:") + "\n" + "\n".join(state["tail"][-8:]))
            self.show_state()

        proc.readyReadStandardOutput.connect(read)
        proc.finished.connect(finished)
        con.kill.clicked.connect(proc.kill)
        proc.start(java, fc.server_command(java, inst.server_mem if inst else 3072, world=world)[1:])
        self.win.fc_proc = proc
        self.win.consoles.append((con, proc))
        if self.win.settings["show_console"]:
            con.show()
        self.win.statusBar().showMessage(_tr("Starting the FC server…"), 8000)

    def start(self, cmd, stdin, lines, on_end=None, env_add=None, game_dir=None):
        game_dir = game_dir or (self.started[0].game_dir if self.started else fusion.game())
        con = ConsoleWindow("Fusion", self.win.settings)
        for line in lines[-40:]:
            con.add(line + "\n")
        proc = QProcess(self.win)
        proc.setWorkingDirectory(str(game_dir))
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
            if self.started:
                inst, since = self.started
                self.started = None
                fusioninst.played(inst, time.time() - since)
                self.refresh()
            self.show_state()

        proc.finished.connect(finished)
        con.kill.clicked.connect(proc.kill)
        if stdin:
            proc.started.connect(lambda: (proc.write(stdin.encode()), proc.closeWriteChannel()))
        full = [*before, *cmd]
        con.add(_tr("[Igor's Box] ") + cmd[0] + _tr('  (game dir: {})').format(game_dir) + "\n")
        proc.start(full[0], full[1:])
        self.win.fusion_proc = proc
        self.win.consoles.append((con, proc))
        if self.win.settings["show_console"]:
            con.show()
        self.win.statusBar().showMessage(_tr('Launched {}').format("Fusion"), 5000)



class FusionPanel(QScrollArea):
    """Next to the list: everything about the selected Fusion instance, like the panel of the Minecraft instances."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setFixedWidth(270)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QFrame()
        body.setObjectName("side")
        self.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(8)
        self.pic, self.title, self.sub = QLabel(), QLabel(""), QLabel("")
        self.title.setObjectName("title")
        self.sub.setObjectName("muted")
        for lb in (self.pic, self.title, self.sub):
            lb.setAlignment(Qt.AlignHCenter)
            lb.setWordWrap(lb is not self.pic)
            lay.addWidget(lb)
        self.b_play = icons.put(QPushButton(_tr("Play")), "play", "on_accent")
        self.b_play.setObjectName("big")
        self.b_play.setDefault(True)
        self.b_play.clicked.connect(page.play_current)
        lay.addSpacing(4)
        lay.addWidget(self.b_play)
        lay.addSpacing(6)
        self.links = {}
        for key, text, icon, fn, tip in (
                ("worlds", _tr("Worlds (FC)"), "globe", page.choose_world, _tr("Choose, create or change the worlds played with mods")),
                ("get", _tr("Download mods"), "download", page.get_mods, _tr("Fabric mods for Minecraft {} from Modrinth, into the FC mods folder").format(fusion.MC)),
                ("mods", _tr("FC mods folder"), "puzzle", page.open_fc_mods, _tr("Put Fabric mods for Minecraft {} here").format(fusion.MC)),
                ("java", _tr("Java mods folder"), "braces", page.open_java_mods, _tr("Put Fabric client mods for Minecraft {} here (HUD, tooltips)").format(fusion.MC)),
                ("folder", _tr("Open folder"), "folder-open", page.open_folder, _tr("Worlds, screenshots and settings of Fusion")),
                ("edit", _tr("Edit"), "pencil", page.edit_instance, _tr("Name, mods (FC) and the memory of the FC server")),
                ("delete", _tr("Delete"), "trash-2", page.delete_instance, "")):
            b = icons.put(QPushButton(text), icon)
            b.setObjectName("navitem")
            if tip:
                b.setToolTip(tip)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            self.links[key] = b
            lay.addWidget(b)
        lay.addStretch()

    def show_for(self, inst):
        self.setVisible(inst is not None)
        if inst is None:
            return
        self.pic.setPixmap(instance_icon("fusion").pixmap(64, 64))
        self.title.setText(inst.name)
        lines = [f"Fusion {fusion.MC}" + (" · " + _tr("with mods (FC)") if inst.fc else "")]
        if inst.fc and inst.boost:
            lines.append(_tr("FC server optimized"))
        why = []
        if inst.java_mods != "off":
            jm = javabridge.mods(inst)
            n = sum(1 for *_x, ok in jm if ok)
            lines.append((_tr("Java mods translated ahead: {}") if inst.java_mods == "ahead" else _tr("Java mods in real time: {}")).format(n))
            left = [(name, note) for _j, _m, name, note, ok in jm if not ok]
            if left:
                lines.append(_tr("Java mods left out: {}").format(", ".join(name for name, _n in left)))
                why = [f"{name}: {note}" for name, note in left]
        if inst.last_played:
            lines.append(_tr("Played {}").format(worldfiles.ago(inst.last_played)))
        if inst.play_seconds >= 60:
            lines.append(_tr("{}h {}m in total").format(inst.play_seconds // 3600, inst.play_seconds // 60 % 60))
        self.sub.setText("\n".join(lines))
        self.sub.setToolTip("\n".join(why))
        for key in ("worlds", "get", "mods"):
            self.links[key].setVisible(inst.fc)
        self.links["java"].setVisible(inst.java_mods != "off")
        busy, why = self.page.busy(), fusion.why_not()
        self.b_play.setEnabled(not busy and not why)
        self.b_play.setText(_tr("Fusion is open") if busy else _tr("Play with mods") if inst.fc else _tr("Play"))
        self.links["delete"].setEnabled(not busy)


class FusionInstanceDialog(EscDialog):
    """New Fusion instance, or the settings of one."""

    def __init__(self, parent, inst=None):
        super().__init__(parent)
        self.inst = inst
        self.setWindowTitle(_tr("Edit Fusion instance") if inst else _tr("New Fusion instance"))
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(inst.name if inst else _tr("My Fusion"))
        self.name.setMaxLength(64)
        self.fc_box = QCheckBox(_tr("Play with Fabric mods (FC)"))
        self.fc_box.setChecked(inst.fc if inst else False)
        self.fc_box.setToolTip(_tr("FC {}: Fabric mods run in a hidden server in this computer, and Fusion joins it.").format(fc.VERSION))
        self.mem = QSpinBox()
        self.mem.setRange(1024, 32768)
        self.mem.setSingleStep(512)
        self.mem.setSuffix(" MB")
        self.mem.setValue(inst.server_mem if inst else 3072)
        self.mem.setToolTip(_tr("Memory of the hidden server that runs the mods"))
        form.addRow(_tr("Name"), self.name)
        form.addRow("", self.fc_box)
        self.boost = QCheckBox(_tr("Optimize the FC server"))
        self.boost.setChecked(inst.boost if inst else False)
        self.boost.setToolTip(_tr("Lithium, FerriteCore and ScalableLux in the hidden server, apart from your mods: new land appears faster. "
                                  "While you explore, Fusion has more to draw, so the FPS can drop a little."))
        form.addRow(_tr("Server memory (FC)"), self.mem)
        form.addRow("", self.boost)
        self.java = QComboBox()
        for mode, text, tip in (
                ("off", _tr("Off"), ""),
                ("ahead", _tr("Translate them ahead"),
                 _tr("Before the game starts the mods are translated into a module Fusion runs itself: less memory, a wait the first time. Needs clang.")),
                ("live", _tr("In real time (Java)"),
                 _tr("A Java machine runs the mods while you play: nothing to translate and full Java, about 110 MB more memory."))):
            self.java.addItem(text, mode)
            self.java.setItemData(self.java.count() - 1, tip, Qt.ToolTipRole)
        self.java.setCurrentIndex(max(0, self.java.findData(getattr(inst, "java_mods", "off"))))
        self.java.setToolTip(_tr("Fabric client mods (HUD, tooltips) in this instance's Java mods folder, run with Fusion. For now only a few kinds of mod work."))
        form.addRow(_tr("Java mods (client)"), self.java)
        lay.addLayout(form)
        if not javabridge.fusion_ok():
            need = QLabel(_tr("Java mods need Fusion {} or newer.").format(javabridge.JAVA_NEEDED))
            need.setWordWrap(True)
            need.setObjectName("muted")
            lay.addWidget(need)
        for w in (self.mem, self.boost):
            self.fc_box.toggled.connect(w.setEnabled)
            w.setEnabled(self.fc_box.isChecked())
        note = QLabel(_tr("Each instance has its own worlds, settings and mods. The program of Fusion is shared, so it is downloaded only once."))
        note.setWordWrap(True)
        note.setObjectName("muted")
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(_tr("Save") if inst else _tr("Create"))
        bb.accepted.connect(self.save_inst)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def save_inst(self):
        try:
            if self.inst:
                fusioninst.edit(self.inst, name=self.name.text(), fc=self.fc_box.isChecked(), server_mem=self.mem.value(), boost=self.boost.isChecked(),
                                java_mods=self.java.currentData())
            else:
                self.inst = fusioninst.create(self.name.text(), fc=self.fc_box.isChecked(), server_mem=self.mem.value(), boost=self.boost.isChecked())
                fusioninst.edit(self.inst, java_mods=self.java.currentData())
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, self.windowTitle(), err_text(e))
            return
        self.accept()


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
