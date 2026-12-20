"""Igor's Box Server Manager page (PySide6)."""
import re
import shutil
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, QObject, QProcess, QSize, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import (QFrame, QGroupBox, QApplication, QCheckBox, QComboBox, QDialogButtonBox, QFileDialog, QFormLayout, QInputDialog,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox, QSplitter, QStackedWidget, QStyle,
                               QMenu, QTabWidget, QToolBar, QToolButton, QVBoxLayout, QWidget)

from . import boost, datapacks as dpmod, icons, java as javamod, papermode, paths, playit, serverextras, servers, sources, tasks as taskmod
from .i18n import _tr
from .core import Cancelled, Progress
from .ui import EscDialog, ProgressDialog, TallRows, hide_console, run_async, ui_call, err_text
from . import ui_discord, ui_invite, ui_serverpack
from .lag import Meter
from .ui_extras import DiaryTab, run_job
from .ui_look import EmptyHint, dress_buttons, more, needs_selection, side_nav
from .ui_lag import LagTab
from .ui_playit import Hub, PlayitTab
from .ui_shell import empty_page, fill_menu, scrolled, tool
from .ui_logview import LogView
from .ui_servers_extra import BackupsTab, PlayersTab, ModsHolder, track_players
from .ui_tasks import TasksTab

SAVED = re.compile(r"^(?:\[[^\]]*\]\s*)+:\s+(?:System chat: )?Saved the (?:game|world)\s*$")
STATE_ICON = {"stopped": "○", "starting": "◐", "running": "●", "stopping": "◑"}
GAMEMODES = ["survival", "creative", "adventure", "spectator"]
DIFFICULTIES = ["peaceful", "easy", "normal", "hard"]


class ServerRunner(QObject):
    """One server process: keeps its log and state, even while another server is shown."""
    output = Signal(str)
    changed = Signal()
    crashed = Signal()
    stopped_ok = Signal()
    ready = Signal()
    people = Signal(str, str)

    def __init__(self, srv):
        super().__init__()
        self.srv, self.state, self.log, self.proc = srv, "stopped", [], None
        self.online, self.user_stop, self.crash_times, self.rest = set(), False, [], b""
        self.meter, self.ready_at, self.restarting, self.saved = Meter(), None, False, threading.Event()

    def running(self):
        return self.proc is not None and self.state in ("starting", "running", "stopping")

    def ask(self, text):
        """A question of Igor's Box itself: neither it nor the answer shows up in the console."""
        if self.state == "running" and text:
            self.proc.write((text + "\n").encode())

    def add(self, line):
        if self.meter.feed(line):
            return
        if SAVED.search(line):
            self.saved.set()
        self.log.append(line)
        del self.log[:-5000]
        who = track_players(self, line)
        if self.state == "starting" and "Done (" in line:
            self.state, self.ready_at = "running", time.time()
            self.changed.emit()
            self.ready.emit()
        self.output.emit(line)
        if who:
            self.people.emit(*who)

    def launch(self, cmd):
        self.proc = QProcess(self)
        self.proc.setWorkingDirectory(str(self.srv.dir))
        hide_console(self.proc)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.read_output)
        self.proc.finished.connect(self.process_finished)
        self.proc.errorOccurred.connect(self.process_error)
        self.state, self.user_stop, self.ready_at = "starting", False, None
        self.online.clear()
        self.meter.reset()
        self.rest = b""
        self.add("[Igor's Box] " + " ".join(cmd))
        self.proc.start(cmd[0], cmd[1:])
        self.changed.emit()

    def read_output(self, last=False):
        """Whole lines only: the output comes in pieces, and half a line would not be recognised."""
        *lines, self.rest = (self.rest + bytes(self.proc.readAllStandardOutput())).split(b"\n")
        if last and self.rest:
            lines, self.rest = lines + [self.rest], b""
        for line in lines:
            self.add(line.decode(errors="replace").rstrip("\r"))

    def process_finished(self, code=0, _status=None):
        self.read_output(last=True)
        was_user = self.user_stop or self.state == "stopping"
        self.state, self.ready_at = "stopped", None
        self.online.clear()
        self.saved.set()  # nobody has to wait for it anymore
        self.add(_tr("[Igor's Box] Server stopped (exit code {})").format(code))
        self.changed.emit()
        if was_user or code == 0:
            self.stopped_ok.emit()
        else:
            self.crashed.emit()

    def process_error(self, err):
        if err == QProcess.FailedToStart:
            self.state = "stopped"
            self.add(_tr("[Igor's Box] The server could not be started (is Java installed?)"))
            self.changed.emit()

    def send_command(self, text):
        if self.running() and text.strip():
            if text.strip().lstrip("/").split()[0] in ("tick", "time"):
                self.meter.waiting = False  # this answer is for the person
            self.proc.write((text.strip() + "\n").encode())
            self.add("> " + text.strip())

    def request_stop(self):
        if self.running() and self.state != "stopping":
            self.user_stop = True
            self.state = "stopping"
            self.send_command("stop")
            QTimer.singleShot(30000, self.force_kill_if_stuck)
            self.changed.emit()

    def force_kill_if_stuck(self):
        if self.state == "stopping":
            self.force_kill()

    def force_kill(self):
        self.user_stop = True
        if self.proc is not None:
            self.proc.kill()


class NewServerDialog(EscDialog):
    def __init__(self, parent, used_ports):
        super().__init__(parent)
        self.setWindowTitle(_tr('New server'))
        self.setMinimumWidth(80 + 540)
        self.used, self.data, self.versions, self.supported = set(used_ports), None, [], None
        self.form = QFormLayout(self)
        self.form.setVerticalSpacing(10)
        self.name = QLineEdit(_tr('My server'))
        self.kind = QComboBox()
        for k, label in servers.KINDS.items():
            self.kind.addItem(label, k)
        self.mc = QComboBox()
        self.loader = QComboBox()
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        st = getattr(parent, "win", None) and parent.win.settings
        base = int(st["server_port"]) if st else 25565
        self.port.setValue(next((p for p in range(base, base + 100) if p not in self.used and servers.port_free(p)), base))
        self.ram = QSpinBox()
        self.ram.setRange(512, 65536)
        self.ram.setSingleStep(512)
        self.ram.setSuffix(" MB")
        self.ram.setValue(int(st["server_ram"]) if st else 2048)
        self.eula = QCheckBox(_tr('I agree to the Minecraft EULA'))
        link = QLabel(_tr("<a href='{}'>Read the Minecraft EULA</a>").format(servers.EULA_URL))
        link.setOpenExternalLinks(True)
        self.status = QLabel(_tr('Loading versions…'))
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.about = QLabel("")
        self.about.setObjectName("muted")
        self.about.setWordWrap(True)
        self.net = QCheckBox(_tr("Friends on the internet can join (playit.gg)"))
        self.more = icons.put(QPushButton(_tr("More options")), "chevron-right", "muted")
        self.more.setFlat(True)
        self.more.setCheckable(True)
        self.more.setAutoDefault(False)
        self.more.toggled.connect(self.show_more)
        self.form.addRow(_tr('Name'), self.name)
        self.form.addRow(_tr('Type'), self.kind)
        self.form.addRow("", self.about)
        self.form.addRow(_tr('Minecraft version'), self.mc)
        self.form.addRow("", self.net)
        self.form.addRow("", self.eula)
        self.form.addRow("", link)
        self.form.addRow("", self.more)
        self.more.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.form.addRow(_tr('Loader version'), self.loader)
        self.form.addRow(_tr('Port'), self.port)
        self.form.addRow(_tr('Memory'), self.ram)
        self.form.addRow("", self.status)
        self.show_more(False)
        self.describe()
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(_tr("Create"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.form.addRow(bb)
        self.kind.currentIndexChanged.connect(self.on_kind)
        self.mc.currentIndexChanged.connect(self.on_mc)
        run_async(sources.minecraft_versions, self.got_versions, self.show_error)

    def show_error(self, e):
        self.status.setText(_tr('Error: {}').format(err_text(e)))

    def got_versions(self, versions):
        self.versions = [v["id"] for v in versions if v["type"] == "release"]
        self.status.clear()
        self.on_kind()

    def show_more(self, on):
        icons.put(self.more, "chevron-down" if on else "chevron-right", "muted")
        for w in (self.port, self.ram):
            self.form.setRowVisible(w, on)
        self.form.setRowVisible(self.loader, on and self.needs_loader())
        self.adjustSize()

    def needs_loader(self):
        return self.kind.currentData() in ("fabric", "forge", "neoforge", "legacy-fabric")

    def describe(self):
        k = self.kind.currentData()
        self.about.setText({"vanilla": _tr("The game as it is. Good for playing with a few friends."), "paper": _tr("Faster, and accepts plugins. Friends join with the normal game."),
                            "fabric": _tr("With Fabric mods. Friends need the same mods."), "forge": _tr("With Forge mods. Friends need the same mods."),
                            "neoforge": _tr("With NeoForge mods. Friends need the same mods.")}.get(k, _tr("With mods of old versions. Friends need the same mods.")))

    def on_kind(self, *_):
        k = self.kind.currentData()
        self.loader.clear()
        self.form.setRowVisible(self.loader, self.more.isChecked() and self.needs_loader())
        self.describe()
        self.supported = None
        if k == "paper":
            self.status.setText(_tr('Loading Paper versions…'))
            run_async(servers.paper_versions, lambda vs, k=k: self.set_supported(k, set(vs)), self.show_error)
        elif self.needs_loader():
            self.status.setText(_tr('Loading {} versions…').format(servers.KINDS[k]))
            run_async(sources.supported_mc, lambda sup, k=k: self.set_supported(k, sup), self.show_error, k)
        else:
            self.fill_mc()

    def set_supported(self, kind, sup):
        if self.kind.currentData() == kind:
            self.supported = sup
            self.fill_mc()

    def fill_mc(self):
        keep = self.mc.currentText()
        self.mc.blockSignals(True)
        self.mc.clear()
        for v in self.versions:
            if self.supported is None or v in self.supported:
                self.mc.addItem(v)
        idx = self.mc.findText(keep)
        self.mc.setCurrentIndex(idx if idx >= 0 else 0)
        self.mc.blockSignals(False)
        self.on_mc()

    def on_mc(self, *_):
        k, mc = self.kind.currentData(), self.mc.currentText()
        if not self.needs_loader() or not mc:
            return
        self.loader.clear()
        self.loader.addItem(_tr('Loading…'), "")

        def got(vs, k=k, mc=mc):
            if self.kind.currentData() != k or self.mc.currentText() != mc:
                return
            self.loader.clear()
            for v in vs:
                self.loader.addItem(v["label"] + ("" if v["stable"] else "  (unstable)"), v["id"])
            self.loader.setCurrentIndex(next((i for i, v in enumerate(vs) if v["stable"]), 0))

        run_async(sources.loader_versions, got, self.show_error, k, mc)

    def accept(self):
        k, mc, name = self.kind.currentData(), self.mc.currentText(), self.name.text().strip()
        lv = self.loader.currentData() if self.needs_loader() else ""
        if not name or not mc:
            return QMessageBox.warning(self, _tr('New server'), _tr('Give the server a name and pick a Minecraft version.'))
        if self.needs_loader() and not lv:
            return QMessageBox.warning(self, _tr('New server'), _tr('Pick a loader version.'))
        if self.port.value() in self.used:
            return QMessageBox.warning(self, _tr('New server'), _tr("Another Igor's Box server already uses that port."))
        self.data = {"name": name, "kind": k, "mc": mc, "loader_version": lv or "", "port": self.port.value(),
                     "max_mem": self.ram.value(), "eula": self.eula.isChecked(), "share": self.net.isChecked()}
        super().accept()


class ServerPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.servers, self.runners, self.restart_ids = win, [], {}, set()
        self.busy = set()  # servers whose files are being changed right now
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.saving, self.after_backup, self.quiet_ids, self.looked = set(), {}, set(), time.time()
        self.hub = Hub(win)
        self.herald = ui_discord.Herald(self)
        self.hub.changed.connect(self.herald.address_news)
        self.tb = QToolBar()
        self.tb.setMovable(False)
        self.tb.setIconSize(QSize(22, 22))
        self.tb.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.acts = {}

        def act(key, text, icon, fn, keys=None, tip=None, bar=False):
            a = icons.put(self.tb.addAction(text) if bar else QAction(text, self), icon)
            a.triggered.connect(lambda _=False: fn())
            self.addAction(a)  # the shortcut works in the whole page, not only with the focus in the toolbar
            a.setToolTip((tip or text) + (f" ({keys})" if keys else ""))
            if keys:
                a.setShortcut(keys)
                a.setShortcutContext(Qt.WidgetWithChildrenShortcut)
            self.acts[key] = a

        act("new", _tr('New Server'), "plus", self.new_server, "Ctrl+N", _tr("Make a server that runs on this PC"), bar=True)
        self.tb.addWidget(tool(_tr("Import"), "download", ((_tr('Server folder…'), "folder-open", self.import_server), (_tr('New server from a .mrpack…'), "package", lambda: ui_serverpack.import_pack(self))), self))
        act("start", _tr('Start'), "play", self.start_server, "F5")
        act("stop", _tr('Stop'), "square", self.stop_server, "Shift+F5")
        act("restart", _tr('Restart'), "refresh-cw", self.restart_server)
        act("folder", _tr('Open Folder'), "folder-open", self.open_folder)
        lay.addWidget(self.tb)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)
        self.stack.addWidget(empty_page("server", _tr("Play with your friends"), _tr("A server is a world that many people can play at the same time. It runs on this PC, and Igor's Box downloads and sets up everything."),
                                        ((_tr("New Server"), "plus", self.new_server), (_tr("Bring a server I already have"), "folder-open", self.import_server)),
                                        (_tr("Create the server and press Start."), _tr("In the playit tab, get an address that works on the internet."), _tr("Send the address to your friends."))))
        # servers + details
        split = QSplitter()
        self.list = QListWidget()
        self.list.setObjectName("instances")
        self.list.setItemDelegate(TallRows(self.list))
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(14, 12, 14, 10)
        rl.setSpacing(8)
        rl.addLayout(self.build_head())
        self.tabs = QTabWidget()
        self.lag, self.tasks = LagTab(self), TasksTab(self)
        self.playit, self.players, self.mods_holder, self.backups, self.diary = PlayitTab(self), PlayersTab(self), ModsHolder(self), BackupsTab(self), DiaryTab(self.win, self.diary_source)
        pages = ((self.build_console(), _tr('Console'), "terminal"), (self.playit, "playit", "globe"), (self.players, _tr('Players'), "users"), (scrolled(self.lag), _tr("Performance"), "activity"), (scrolled(self.build_settings()), _tr('Settings'), "settings"),
                 (self.mods_holder, _tr('Mods / Plugins'), "puzzle"), (scrolled(self.build_datapacks()), _tr('Datapacks'), "braces"), (self.backups, _tr('Backups'), "archive"), (self.tasks, _tr("Tasks"), "clock"), (self.diary, _tr('Diary'), "book-open"), (self.build_info(), _tr('Info'), "info"))
        for w, text, _icon in pages:
            self.tabs.addTab(w, text)
        self.nav = side_nav(self.tabs, [p[2] for p in pages], 200)
        self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rl.addWidget(self.tabs, 1)
        left = QFrame()
        left.setObjectName("subside")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(6, 10, 6, 8)
        ll.setSpacing(4)
        l1, self.nav_title = QLabel(_tr("Your servers").upper()), QLabel("")
        for lb in (l1, self.nav_title):
            lb.setObjectName("group")
        ll.addWidget(l1)
        ll.addWidget(self.list, 10)
        ll.addSpacing(6)
        ll.addWidget(self.nav_title)
        ll.addWidget(self.nav)
        ll.addStretch(1)
        split.addWidget(left)
        split.addWidget(right)
        left.setFixedWidth(212)
        self.list.setMinimumHeight(60)
        self.nav.setFixedHeight(self.nav.sizeHintForRow(0) * self.nav.count() + 12)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setHandleWidth(1)
        split.setSizes([212, 808])
        self.stack.addWidget(split)
        dress_buttons(self)
        self.list.currentRowChanged.connect(lambda _r: self.on_select())
        self.perf = QTimer(self)
        self.perf.setInterval(3000)
        self.perf.timeout.connect(lambda: self.show_state(self.current()) if self.current() else None)
        self.perf.start()
        self.clock = QTimer(self)
        self.clock.setInterval(5000)
        self.clock.timeout.connect(self.tick)
        self.clock.start()
        self.refresh()

    def open_world_tools(self, tab=None):
        srv = self.current()
        if srv and (srv.world_dir() / "level.dat").is_file():
            self.win.worlds.open_path(srv.world_dir(), tab)
        elif srv:
            QMessageBox.information(self, _tr("Worlds"), _tr("The world is made the first time the server starts."))

    def build_head(self):
        """Name, state, the address to give to people, and the main buttons."""
        box = QVBoxLayout()
        box.setSpacing(4)
        top = QHBoxLayout()
        self.h_name, self.h_state = QLabel(""), QLabel("")
        self.h_name.setObjectName("title")
        self.h_state.setObjectName("pill")
        self.b_start = icons.put(QPushButton(_tr("Start")), "play", "on_accent")
        self.b_start.setDefault(True)
        self.b_start.clicked.connect(lambda: self.stop_server() if self.is_up() else self.start_server())
        self.b_restart = icons.put(QPushButton(_tr("Restart")), "refresh-cw")
        self.b_restart.clicked.connect(lambda: self.restart_server())
        self.b_invite = icons.put(QPushButton(_tr("Invite")), "user-plus")
        self.b_invite.setToolTip(_tr("A code or a file with everything your friends need to join"))
        self.b_invite.clicked.connect(lambda: ui_invite.invite(self))
        more = icons.put(QPushButton(_tr("More")), "ellipsis")
        more.setMenu(fill_menu(QMenu(self), (
            (_tr('Open Folder'), "folder-open", self.open_folder), (_tr("World: items, map and editing"), "map-pinned", lambda: self.open_world_tools()), (_tr("Ranking of the players"), "trophy", lambda: self.open_world_tools(4)), (_tr("Discord notices…"), "message-circle", lambda: ui_discord.open_dialog(self)), None,
            (_tr("Performance mods…"), "gauge", lambda: self.more_fast()),
            (_tr('Change the Minecraft version…'), "layers", lambda: ui_serverpack.change_version(self)), (_tr('Go back to a previous version…'), "rotate-ccw", lambda: ui_serverpack.revert_version(self)), None,
            (_tr('Delete'), "trash-2", self.delete_server))))
        for w in (self.h_name, self.h_state):
            top.addWidget(w)
        top.addStretch()
        for w in (self.b_start, self.b_restart, self.b_invite, more):
            top.addWidget(w)
        low = QHBoxLayout()
        self.h_addr = QLabel("")
        self.h_addr.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.b_addr = icons.put(QPushButton(""), "copy")
        self.b_addr.clicked.connect(self.head_address)
        low.addWidget(self.h_addr)
        low.addWidget(self.b_addr)
        low.addStretch()
        box.addLayout(top)
        box.addLayout(low)
        self.hub.changed.connect(self.show_address)
        return box

    def is_up(self):
        srv = self.current()
        return bool(srv and self.state_of(srv) != "stopped")

    def show_address(self):
        srv = self.current()
        if not srv:
            return
        a = self.hub.address(srv.id) if playit.shared(srv.id) else ""
        if a:
            self.h_addr.setText(_tr("Address for your friends: <b>{}</b>").format(a))
        else:
            self.h_addr.setText(_tr("On this network: <b>{}</b>").format(self.addresses(srv)[1]))
        self.b_addr.setText(_tr("Copy") if a else _tr("Let friends join from the internet"))
        icons.put(self.b_addr, "copy" if a else "globe")

    def head_address(self):
        srv = self.current()
        if srv and playit.shared(srv.id) and self.hub.address(srv.id):
            self.playit.copy(self.hub.address(srv.id))
        elif srv:
            self.open_playit()

    def open_playit(self):
        if not self.servers:
            return self.say(_tr("Create a server first."))
        self.tabs.setCurrentWidget(self.playit)

    def open_lag(self):
        self.nav.setCurrentRow(3)

    def open_discord(self):
        if not self.servers:
            return self.say(_tr("Create a server first."))
        ui_discord.open_dialog(self)

    def diary_source(self):
        srv = self.current()
        w = srv.world_dir() if srv else None
        return ([(w.name, w, w.name)] if w and w.is_dir() else []), ([srv.dir] if srv else []), None

    # ---------- tabs ----------
    def build_console(self):
        w = QWidget()
        l = QVBoxLayout(w)
        self.console = LogView(self.win.settings, "server")
        row = QHBoxLayout()
        self.cmd = QLineEdit()
        self.cmd.setPlaceholderText(_tr('Type a server command (for example: say hello) and press Enter'))
        self.cmd.returnPressed.connect(self.send_command)
        self.state_label = QLabel("")
        self.kill_btn = QPushButton(_tr('Force stop'))
        self.kill_btn.clicked.connect(lambda: self.force_stop())
        self.kill_btn.setToolTip(_tr("Only for a server that does not answer. What was not saved yet is lost."))
        send = icons.put(QPushButton(_tr("Send")), "arrow-right")
        send.clicked.connect(lambda: self.send_command())
        row.addWidget(self.cmd, 1)
        row.addWidget(send)
        self.state_label.setObjectName("muted")
        low = QHBoxLayout()
        low.addWidget(self.state_label, 1)
        low.addWidget(self.kill_btn)
        l.setContentsMargins(0, 4, 0, 0)
        l.addWidget(self.console, 1)
        l.addLayout(row)
        l.addLayout(low)
        return w

    def build_settings(self):
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 6, 0)
        self.f_name, self.f_motd, self.f_level, self.f_java = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        self.f_java.setPlaceholderText(_tr('Automatic'))
        self.f_min, self.f_max, self.f_port, self.f_players, self.f_view = (QSpinBox() for _ in range(5))
        for sp, lo, hi, step in ((self.f_min, 256, 65536, 256), (self.f_max, 512, 65536, 256), (self.f_port, 1024, 65535, 1),
                                 (self.f_players, 1, 1000, 1), (self.f_view, 2, 32, 1)):
            sp.setRange(lo, hi)
            sp.setSingleStep(step)
        self.f_min.setSuffix(" MB")
        self.f_max.setSuffix(" MB")
        self.f_mode, self.f_diff = QComboBox(), QComboBox()
        for box, values, names in ((self.f_mode, GAMEMODES, (_tr("Survival"), _tr("Creative"), _tr("Adventure"), _tr("Spectator"))), (self.f_diff, DIFFICULTIES, (_tr("Peaceful"), _tr("Easy"), _tr("Normal"), _tr("Hard")))):
            for v, n in zip(values, names):
                box.addItem(n, v)
        self.f_motd.setPlaceholderText(_tr("The sentence under the name in the list of servers"))
        self.f_online, self.f_pvp, self.f_white = QCheckBox(_tr('Online mode (only real accounts)')), QCheckBox(_tr("Players can hurt each other (PvP)")), QCheckBox(_tr("Only who is on the list (whitelist)"))
        self.f_tuned, self.f_vanilla = QCheckBox(_tr("Java settings for servers")), QCheckBox(_tr("Like vanilla (duplicators, big farms)"))
        self.f_tuned.setToolTip(_tr("Fewer freezes. Needs at least 2048 MB of memory for the server."))
        self.f_vanilla.setToolTip(_tr("Paper turns off things that many machines depend on: TNT and carpet duplicators, big farms, breaking bedrock. This gives them back, and the server gets a little heavier. Your settings of Paper are copied first."))
        self.b_fast = icons.put(QPushButton(_tr("Performance mods…")), "gauge")
        self.b_fast.clicked.connect(lambda: self.fast_mods())
        self.save_btn = QPushButton(_tr('Save settings'))
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(lambda: self.save_settings())
        for title, rows in ((_tr("The server"), ((_tr('Name'), self.f_name), (_tr('Message of the day'), self.f_motd), (_tr('Max players'), self.f_players))),
                            (_tr("The game"), ((_tr('Game mode'), self.f_mode), (_tr('Difficulty'), self.f_diff), ("", self.f_pvp))),
                            (_tr("Who can join"), (("", self.f_online), ("", self.f_white))),
                            (_tr("Memory and advanced"), ((_tr('Min memory'), self.f_min), (_tr('Max memory'), self.f_max), (_tr('View distance'), self.f_view), (_tr('Port'), self.f_port),
                                                          (_tr('World folder name'), self.f_level), (_tr('Java path'), self.f_java), ("", self.f_tuned), ("", self.f_vanilla), ("", self.b_fast)))):
            g = QGroupBox(title)
            f = QFormLayout(g)
            for label, wd in rows:
                f.addRow(label, wd)
            outer.addWidget(g)
        outer.addWidget(self.save_btn, 0, Qt.AlignLeft)
        g = QGroupBox(_tr("Discord notices (optional)"))
        gl = QHBoxLayout(g)
        self.dc_label = QLabel("")
        self.dc_label.setObjectName("muted")
        self.dc_label.setWordWrap(True)
        b = icons.put(QPushButton(_tr("Set up…")), "message-circle")
        b.clicked.connect(lambda: ui_discord.open_dialog(self))
        gl.addWidget(self.dc_label, 1)
        gl.addWidget(b)
        outer.addWidget(g)
        outer.addStretch()
        return w

    def build_datapacks(self):
        w = QWidget()
        l = QVBoxLayout(w)
        self.dp_label = QLabel("")
        self.dp_label.setObjectName("muted")
        self.dp_label.setWordWrap(True)
        self.dp_list = QListWidget()
        bs = []
        for text, fn in ((_tr('Install from Datapack Editor'), self.dp_install_current), (_tr('Add .zip…'), self.dp_add_zip), (_tr('Remove'), self.dp_remove),
                         (_tr('Run /reload'), self.dp_reload), (_tr('Open folder'), self.dp_open)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            bs.append(b)
        row = QHBoxLayout()
        bs[0].setDefault(True)
        for b in bs[:2]:
            row.addWidget(b)
        row.addStretch()
        row.addWidget(more(bs[2], None, *bs[3:]))
        needs_selection(self.dp_list, bs[2])
        EmptyHint(self.dp_list, "braces", _tr("No datapacks in this server"), _tr("Bring the one that is open in the editor, or a .zip from the internet."))
        l.addLayout(row)
        l.addWidget(self.dp_label)
        l.addWidget(self.dp_list, 1)
        return w

    def build_info(self):
        w = QWidget()
        l = QVBoxLayout(w)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        self.info.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row = QHBoxLayout()
        b1, b2 = QPushButton(_tr('Copy address for this computer')), QPushButton(_tr('Copy address for my network'))
        b1.clicked.connect(lambda: self.copy_address(False))
        b2.clicked.connect(lambda: self.copy_address(True))
        row.addWidget(b1)
        row.addWidget(b2)
        row.addStretch()
        l.addWidget(self.info)
        l.addLayout(row)
        l.addStretch()
        return w

    # ---------- state ----------
    def say(self, text, ms=6000):
        self.win.statusBar().showMessage(text, ms)

    def current(self):
        r = self.list.currentRow()
        return self.servers[r] if 0 <= r < len(self.servers) else None

    def runner(self, srv):
        return self.runners.get(srv.id)

    def state_of(self, srv):
        r = self.runner(srv)
        return r.state if r else "stopped"

    def item_text(self, srv):
        return _tr('{}  {}\n{} {}  ·  port {}').format(STATE_ICON[self.state_of(srv)], srv.name, servers.KINDS[srv.kind], srv.mc, srv.port)

    def refresh(self, select=None):
        keep = select or (self.current().id if self.current() else None)
        self.servers = servers.list_servers()
        self.win.servers[:] = self.servers
        self.list.blockSignals(True)
        self.list.clear()
        for s in self.servers:
            self.list.addItem(QListWidgetItem(self.item_text(s)))
        self.list.blockSignals(False)
        if self.servers:
            self.list.setMaximumHeight(self.list.sizeHintForRow(0) * len(self.servers) + 10)
        self.list.setCurrentRow(next((i for i, s in enumerate(self.servers) if s.id == keep), 0 if self.servers else -1))
        self.stack.setCurrentIndex(1 if self.servers else 0)
        self.on_select()

    def update_items(self):
        for i, s in enumerate(self.servers):
            it = self.list.item(i)
            if it:
                it.setText(self.item_text(s))

    def on_show(self):
        self.refresh()

    def on_select(self):
        srv = self.current()
        self.console.clear_all()
        if not srv:
            return
        r = self.runner(srv)
        if r:
            self.console.set_text("\n".join(r.log))
        self.show_state(srv)
        self.load_settings(srv)
        self.fill_info(srv)
        self.dp_refresh()
        self.backups.set_server(srv)
        self.players.set_server(srv)
        self.mods_holder.set_server(srv)
        self.playit.set_server(srv)
        self.lag.set_server(srv)
        self.tasks.set_server(srv)
        self.show_discord()
        if self.diary.isVisible():
            self.diary.reload()

    def show_state(self, srv):
        names = {"stopped": _tr('Stopped'), "starting": _tr('Starting…'), "running": _tr('Running'), "stopping": _tr('Stopping…')}
        txt = f"{STATE_ICON[self.state_of(srv)]} {names[self.state_of(srv)]}"
        r = self.runner(srv)
        if r and r.running() and r.proc is not None:
            mb = servers.rss_mb(r.proc.processId())
            if mb:
                txt += _tr('   ·   memory in use: {} MB').format(mb)
            if r.online:
                txt += _tr('   ·   players: {}').format(len(r.online))
        self.state_label.setText(txt)
        state, up = self.state_of(srv), self.state_of(srv) != "stopped"
        self.h_name.setText(srv.name if len(srv.name) <= 24 else srv.name[:23] + "…")
        self.h_name.setToolTip(srv.name)
        self.nav_title.setText(srv.name.upper()[:22])
        self.h_state.setText(names[state])
        self.h_state.setProperty("state", {"running": "on", "stopped": ""}.get(state, "wait"))
        self.h_state.style().unpolish(self.h_state)
        self.h_state.style().polish(self.h_state)
        icons.put(self.b_start, "square" if up else "play", "on_accent")
        self.b_start.setText(_tr("Stop") if up else _tr("Start"))
        self.b_start.setEnabled(state != "stopping")
        self.b_restart.setVisible(up)
        for k, on in (("start", not up), ("stop", up), ("restart", up)):
            self.acts[k].setVisible(on)
        self.show_address()

    def on_output(self, sid, line):
        cur = self.current()
        if cur and cur.id == sid:
            self.console.append_text(line)

    def on_state(self):
        self.update_items()
        for sid, r in self.runners.items():
            if not r.running():
                self.hub.server_stopped(sid)
        self.playit.sync()
        cur = self.current()
        if cur:
            self.show_state(cur)
            if self.state_of(cur) == "running":
                self.say(_tr('{} is ready: localhost:{}').format(cur.name, cur.port))
        for sid in list(self.restart_ids):
            r = self.runners.get(sid)
            srv = next((s for s in self.servers if s.id == sid), None)
            if r and srv and not r.running():
                self.restart_ids.discard(sid)
                quiet = sid in self.quiet_ids
                self.quiet_ids.discard(sid)
                self.begin_start(srv, quiet)

    # ---------- by itself: tasks, notices, measuring ----------
    def show_discord(self):
        srv = self.current()
        if srv:
            self.dc_label.setText(_tr("On: your channel gets the notices of this server.") if serverextras.load(srv.id)["discord"].get("active") else _tr("A message in your Discord channel when the server turns on, stops or somebody joins."))

    def tick(self):
        now, before = time.time(), self.looked
        self.looked = now
        for srv in list(self.servers):
            r = self.runner(srv)
            if r and r.state == "running":
                r.meter.sample(servers.rss_mb(r.proc.processId()), len(r.online), now)
            for t, lead in taskmod.due(serverextras.load(srv.id)["tasks"], before, now, r.ready_at if r and r.state == "running" else None):
                if lead:
                    self.warn_players(srv, t, lead)
                else:
                    self.run_task(srv, t)
        self.measure()
        self.lag.show_now()

    def measure(self):
        """Ask the server how fast it is, only while somebody is looking."""
        srv = self.current()
        r = srv and self.runner(srv)
        if r and r.state == "running" and self.lag.isVisible():
            r.ask(r.meter.question())

    def warn_players(self, srv, t, lead):
        r = self.runner(srv)
        if r and r.state == "running" and r.online:
            text = _tr("The server restarts in {} minute(s).") if t["action"] == "restart" else _tr("The server turns off in {} minute(s).")
            r.send_command("say " + text.format(lead // 60))

    def run_task(self, srv, t, asked=False):
        """What the person scheduled. Never opens a window: nobody may be at the PC."""
        r, a = self.runner(srv), t["action"]
        up = bool(r and r.state == "running")
        if srv.id in self.busy:
            return self.say(_tr('Wait: the version of {} is being changed.').format(srv.name))
        if a == "backup":
            return self.backup_now(srv, lambda p, _problem: self.herald.tell(srv, "backup") if p else None)
        if a == "start":
            return None if r and r.running() else self.begin_start(srv, quiet=True)
        if not up:
            return self.say(_tr('{} is not running.').format(srv.name)) if asked else None
        if a in ("restart", "stop") and srv.id in self.saving:  # the world must be copied before
            self.after_backup[srv.id] = t
            return None
        r.add("[Igor's Box] " + _tr("Task: {}").format(taskmod.describe(t)[0]))
        if a == "restart":
            self.quiet_ids.add(srv.id)
            self.restart(srv, r)
        elif a == "stop":
            r.request_stop()
        else:
            text = taskmod.clean(t["text"])
            r.send_command("say " + text if a == "say" else text.lstrip("/"))
        return None

    def backup_now(self, srv, done=None):
        """Copy the world, also with the server on. done(zip or None, problem). False = one is already being made."""
        if srv.id in self.saving:
            return False
        self.saving.add(srv.id)
        keep, r = self.win.settings["server_backup_keep"], self.runner(srv)
        r = r if r and r.state == "running" else None
        if r:  # write everything to the disk and stop writing while it is copied
            r.saved.clear()
            r.send_command("save-off")
            r.send_command("save-all flush")

        def work():
            if r:
                r.saved.wait(45)
            return servers.backup(srv, keep)

        def finish(zip_path, problem):
            self.saving.discard(srv.id)
            if r and r.state == "running":
                r.send_command("save-on")
            if self.backups.srv and self.backups.srv.id == srv.id:
                self.backups.reload()
            if done:
                done(zip_path, problem)
            elif problem:
                self.say(_tr('Backup failed: ') + problem, 12000)
            t = self.after_backup.pop(srv.id, None)
            if t:
                self.run_task(srv, t)

        run_async(work, lambda p: finish(p, ""), lambda e: finish(None, err_text(e)))
        return True

    # ---------- create / start / stop ----------
    def new_server(self):
        d = NewServerDialog(self, [s.port for s in self.servers])
        if not (d.exec() and d.data):
            return
        data = d.data
        srv = servers.create(data["name"], data["kind"], data["mc"], data["loader_version"], data["port"], data["max_mem"])
        cancel = threading.Event()
        dlg = ProgressDialog(self, _tr('Creating {}').format(srv.name), cancel)

        def work():
            prog = Progress(lambda t, f: ui_call(lambda: dlg.update_(t, f)), cancel)
            servers.install(srv, self.win.settings["java_path"], prog)
            if data["eula"]:
                servers.accept_eula(srv)
            return srv

        def ok(_):
            dlg.accept()
            self.refresh(select=srv.id)
            self.say(_tr('Server “{}” is ready. Press Start.').format(srv.name), 9000)
            if data["share"]:
                self.tabs.setCurrentWidget(self.playit)
                if self.hub.connected():
                    self.hub.share(srv, True, False)
                else:
                    self.playit.connect_now()

        def fail(e):
            dlg.accept()
            srv.delete()
            if not isinstance(e, Cancelled):
                QMessageBox.critical(self, _tr('Could not create the server'), err_text(e))

        run_async(work, ok, fail)
        dlg.exec()

    def start_server(self):
        srv = self.current()
        if srv:
            self.begin_start(srv)

    def begin_start(self, srv, quiet=False):
        """quiet = nobody asked now (a task, a restart after a crash): say what is wrong in the console instead of opening windows."""
        r = self.runner(srv)
        if quiet:
            return self.quiet_start(srv)
        if srv.id in self.busy:
            return self.say(_tr('Wait: the version of {} is being changed.').format(srv.name))
        if r and r.running():
            return self.say(_tr('{} is already running.').format(srv.name))
        if servers.fix_launch(srv):
            self.say(_tr('{} now starts through Forge. Before this version it started without the mods.').format(srv.name), 12000)
        if not srv.eula_ok():
            ask = QMessageBox.question(self, _tr('Minecraft EULA'), _tr('To run a server you must agree to the Minecraft EULA:\n{}\n\nDo you agree?').format(servers.EULA_URL))
            if ask != QMessageBox.Yes:
                return
            servers.accept_eula(srv)
        if not servers.port_free(srv.port):
            return QMessageBox.warning(self, _tr('Port in use'), _tr('Port {} is already used by another program. Change the port in Settings.').format(srv.port))
        cancel = threading.Event()
        dlg = ProgressDialog(self, _tr('Starting {}').format(srv.name), cancel)

        def work():
            prog = Progress(lambda t, f: ui_call(lambda: dlg.update_(t, f)), cancel)
            return javamod.ensure_java(srv.java_path or self.win.settings["java_path"], srv.java_major, prog, auto=bool(self.win.settings["auto_java"]))

        def ok(java):
            dlg.accept()
            self.launch_server(srv, java)

        def fail(e):
            dlg.accept()
            if not isinstance(e, Cancelled):
                QMessageBox.critical(self, _tr('Could not start the server'), err_text(e))

        run_async(work, ok, fail)
        dlg.exec()

    def quiet_start(self, srv):
        r = self.get_runner(srv)

        def no(text):
            r.add("[Igor's Box] " + text)
            self.say(f"{srv.name}: {text}", 12000)
        if srv.id in self.busy or r.running():
            return
        servers.fix_launch(srv)
        if not srv.eula_ok():
            return no(_tr("Not started: the Minecraft EULA was not accepted yet. Press Start once to read it."))
        if not servers.port_free(srv.port):
            return no(_tr('Port {} is already used by another program. Change the port in Settings.').format(srv.port))
        st = self.win.settings
        run_async(lambda: javamod.ensure_java(srv.java_path or st["java_path"], srv.java_major, Progress(), auto=bool(st["auto_java"])),
                  lambda java: self.launch_server(srv, java, True) if not r.running() and srv.id not in self.busy else None, lambda e: no(err_text(e)))

    def launch_server(self, srv, java, quiet=False):
        r = self.get_runner(srv)
        r.srv = srv
        r.add("")
        r.launch(srv.command(java))
        self.hub.server_started(srv)
        if not quiet:
            self.tabs.setCurrentIndex(0)

    def get_runner(self, srv):
        r = self.runner(srv)
        if r is None:
            r = self.runners[srv.id] = ServerRunner(srv)
            r.output.connect(lambda line, sid=srv.id: self.on_output(sid, line))
            r.changed.connect(self.on_state)
            r.crashed.connect(lambda sid=srv.id: self.on_crash(sid))
            r.stopped_ok.connect(lambda sid=srv.id: self.on_clean_stop(sid))
            r.ready.connect(lambda sid=srv.id: self.tell(sid, "on"))
            r.people.connect(lambda kind, who, sid=srv.id: self.tell(sid, kind, who))
        return r

    def tell(self, sid, kind, who=""):
        srv = next((s for s in self.servers if s.id == sid), None)
        if srv:
            self.herald.tell(srv, kind, who)

    def restart(self, srv, r):
        self.restart_ids.add(srv.id)
        r.restarting = True
        self.herald.tell(srv, "restart")
        r.request_stop()

    def stop_server(self):
        srv = self.current()
        r = srv and self.runner(srv)
        if r and r.running():
            r.request_stop()
        elif srv:
            self.say(_tr('{} is not running.').format(srv.name))

    def restart_server(self):
        srv = self.current()
        r = srv and self.runner(srv)
        if r and r.running():
            self.restart(srv, r)
        elif srv:
            self.begin_start(srv)

    def force_stop(self):
        srv = self.current()
        r = srv and self.runner(srv)
        if r and r.running():
            r.force_kill()

    def send_command(self):
        srv = self.current()
        r = srv and self.runner(srv)
        text = self.cmd.text()
        if not srv or not text.strip():
            return
        if r and r.running():
            r.send_command(text)
            self.cmd.clear()
        else:
            self.say(_tr('Start the server first.'))

    def delete_server(self):
        srv = self.current()
        if not srv:
            return
        r = self.runner(srv)
        if srv.id in self.busy or srv.id in self.saving or (r and r.running()):
            return QMessageBox.information(self, _tr('Delete server'), _tr('Stop the server first.'))
        if QMessageBox.question(self, _tr('Delete server'), _tr('Delete “{}” with its world and all files? This cannot be undone.').format(srv.name) + (
                "\n\n" + _tr("Its playit address is deleted too.") if playit.links().get(srv.id, {}).get("tunnel") else "")) == QMessageBox.Yes:
            self.runners.pop(srv.id, None)
            serverextras.drop(srv.id)
            tid = playit.drop_server(srv.id)
            if tid and self.hub.connected():  # the address led to a server that no longer exists
                run_async(lambda: playit.delete(tid), lambda _r: self.hub.load(), lambda _e: self.hub.load())
            srv.delete()
            self.refresh()

    def open_folder(self):
        srv = self.current()
        if srv:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(srv.dir)))

    def import_server(self):
        d = QFileDialog.getExistingDirectory(self, _tr('Choose the folder of your existing server'))
        if not d:
            return
        name, ok = QInputDialog.getText(self, _tr('Import server'), _tr('Name:'), text=Path(d).name)
        if not ok or not name.strip():
            return
        kinds = list(servers.KINDS.values())
        kind_label, ok = QInputDialog.getItem(self, _tr('Import server'), _tr('Which server software is it?'), kinds, 0, False)
        if not ok:
            return
        mc, ok = QInputDialog.getText(self, _tr('Import server'), _tr('Minecraft version (for example 1.21.4):'))
        if not ok or not mc.strip():
            return
        kind = next(k for k, v in servers.KINDS.items() if v == kind_label)
        self.say(_tr('Copying server…'), 60000)

        def work():
            return servers.import_existing(d, name.strip(), kind, mc.strip(), self.win.settings["server_port"],
                                           self.win.settings["server_ram"])

        run_async(work, lambda srv: (self.refresh(srv.id), self.say(_tr('Imported {} (copied; the original is untouched).').format(srv.name))),
                  lambda e: QMessageBox.warning(self, _tr('Import server'), err_text(e)))

    def on_crash(self, sid):
        srv = next((s for s in self.servers if s.id == sid), None)
        r = self.runners.get(sid)
        if not srv or not r:
            return
        if not self.win.settings["server_auto_restart"]:
            return self.herald.tell(srv, "crash")
        now = time.time()
        r.crash_times = [t for t in r.crash_times if now - t < 600] + [now]
        self.herald.tell(srv, "crash" if len(r.crash_times) > 3 else "again")
        if len(r.crash_times) > 3:
            r.add(_tr("[Igor's Box] The server crashed 3 times in 10 minutes. Auto-restart gave up."))
            return
        r.add(_tr("[Igor's Box] The server stopped unexpectedly. Restarting in 5 seconds…"))
        QTimer.singleShot(5000, lambda: self.begin_start(srv, quiet=True) if not r.running() else None)

    def on_clean_stop(self, sid):
        srv, r = next((s for s in self.servers if s.id == sid), None), self.runners.get(sid)
        if srv and r and not r.restarting:
            self.herald.tell(srv, "off")
        if r:
            r.restarting = False
        if srv and self.win.settings["server_backup_on_stop"] and srv.world_dir().is_dir():
            keep = self.win.settings["server_backup_keep"]
            run_async(servers.backup, lambda _: self.backups.reload() if self.backups.srv and self.backups.srv.id == sid else None,
                      None, srv, keep)

    def confirm_close(self):
        """Called when Igor's Box is closing: running servers must be stopped properly (so the world is saved)."""
        if self.busy:
            QMessageBox.information(self, _tr('Server Manager'), _tr('Wait: the version of a server is being changed.'))
            return False
        live = [r for r in self.runners.values() if r.running()]
        if not live:
            self.hub.shut_down()
            return True
        n = len(live)
        if QMessageBox.question(self, _tr('Servers running'), (_tr("{} server is still running. Stop it and quit?") if n == 1 else _tr("{} servers are still running. Stop them and quit?")).format(n)) != QMessageBox.Yes:
            return False
        self.clock.stop()
        self.restart_ids.clear()
        for r in live:
            r.restarting = False
            r.request_stop()
        for r in live:
            if not r.proc.waitForFinished(30000):
                r.force_kill()
        self.herald.sender.flush()
        self.hub.shut_down()
        return True

    # ---------- settings / info ----------
    def load_settings(self, srv):
        p = srv.props()
        self.f_name.setText(srv.name)
        self.f_motd.setText(p.get("motd", ""))
        self.f_level.setText(p.get("level-name", "world"))
        self.f_java.setText(srv.java_path)
        self.f_port.setValue(int(p.get("server-port", srv.port) or srv.port))
        self.f_min.setValue(srv.min_mem)
        self.f_max.setValue(srv.max_mem)
        self.f_players.setValue(int(p.get("max-players", 20) or 20))
        self.f_view.setValue(int(p.get("view-distance", 10) or 10))
        self.f_mode.setCurrentIndex(max(0, self.f_mode.findData(p.get("gamemode", "survival"))))
        self.f_diff.setCurrentIndex(max(0, self.f_diff.findData(p.get("difficulty", "easy"))))
        self.f_online.setChecked(p.get("online-mode", "true") == "true")
        self.f_pvp.setChecked(p.get("pvp", "true") == "true")
        self.f_white.setChecked(p.get("white-list", "false") == "true")
        self.f_tuned.setChecked(srv.tuned)
        self.f_vanilla.setVisible(srv.kind == "paper")
        self.f_vanilla.setChecked(papermode.is_on(srv.dir))
        self.b_fast.setVisible(srv.kind in boost.LOADERS)

    def save_settings(self):
        srv = self.current()
        if not srv:
            return
        b = lambda c: "true" if c.isChecked() else "false"  # noqa: E731
        servers.write_props(srv.dir / "server.properties", {
            "motd": self.f_motd.text(), "server-port": self.f_port.value(), "max-players": self.f_players.value(),
            "view-distance": self.f_view.value(), "gamemode": self.f_mode.currentData(),
            "difficulty": self.f_diff.currentData(), "online-mode": b(self.f_online), "pvp": b(self.f_pvp),
            "white-list": b(self.f_white), "level-name": self.f_level.text().strip() or "world"})
        srv.name = self.f_name.text().strip() or srv.name
        srv.port, srv.max_mem = self.f_port.value(), self.f_max.value()
        srv.min_mem, srv.java_path = min(self.f_min.value(), srv.max_mem), self.f_java.text().strip()
        srv.tuned = self.f_tuned.isChecked()
        srv.save()
        if srv.kind == "paper" and self.f_vanilla.isChecked() != papermode.is_on(srv.dir):
            self.paper_mode(srv, self.f_vanilla.isChecked())
        if self.hub.connected() and playit.shared(srv.id):
            self.hub.fix(srv)  # the address follows the port
        self.refresh(select=srv.id)
        r = self.runner(srv)
        self.say(_tr('Settings saved.') + (_tr(' Restart the server to apply them.') if r and r.running() else ""))

    def paper_mode(self, srv, on):
        r = self.runner(srv)
        if r and r.running():
            return QMessageBox.information(self, _tr("Like vanilla"), _tr("Stop the server first: Paper only reads these settings when it opens."))
        try:
            papermode.turn_on(srv.dir) if on else papermode.turn_off(srv.dir)
        except (OSError, RuntimeError, ValueError) as e:
            QMessageBox.warning(self, _tr("Like vanilla"), err_text(e))

    def more_fast(self):
        srv = self.current()
        if srv and srv.kind not in boost.LOADERS:
            return QMessageBox.information(self, _tr("Performance mods"), _tr("Only servers with Fabric, Forge or NeoForge have mods. Paper is already a faster server by itself."))
        self.fast_mods()

    def fast_mods(self):
        """The same performance mods of the Optimize page, only the ones that work in a server."""
        srv = self.current()
        if not srv:
            return
        r = self.runner(srv)
        if r and r.running():
            return QMessageBox.information(self, _tr("Performance mods"), _tr('Stop the server first.'))
        from .ui_boost import ReportDialog, names_of
        parts = [p for p in boost.parts_for("server") if p.on]
        mine = boost.mine(srv)
        box = QMessageBox(QMessageBox.Question, _tr("Performance mods"), _tr("Install up to {} mods that make “{}” lighter? Players don't need to install anything, and the game stays the same.").format(len(parts), srv.name) + "\n\n" + names_of(f"{p.title}: {p.note}" for p in parts), QMessageBox.Cancel, self)
        go = box.addButton(_tr("Install"), QMessageBox.AcceptRole)
        out = box.addButton(_tr("Take them out"), QMessageBox.DestructiveRole) if mine else None
        box.exec()
        if box.clickedButton() is go:
            def ok(res):
                ReportDialog(self, _tr("Done"), ((_tr("Installed"), [f"{n} {v}".strip() for n, v in res.added]), (_tr("Already there"), sorted(set(res.had))), (_tr("Left out"), [f"{t}: {w}" for t, w in res.skipped]))).exec()
                self.refresh(select=srv.id)
            run_job(self, _tr("Performance mods"), lambda prog: boost.install(srv, [p.key for p in parts], prog, "server"), ok)
        elif out and box.clickedButton() is out:
            gone, stay = boost.remove(srv)
            self.refresh(select=srv.id)
            self.say(_tr("{} mods were taken out.").format(len(gone)) + (" " + _tr("These stay, because other mods of yours need them:") + " " + ", ".join(stay) if stay else ""))

    def addresses(self, srv):
        return f"localhost:{srv.port}", f"{servers.lan_ip()}:{srv.port}"

    def fill_info(self, srv):
        local, lan = self.addresses(srv)
        loader = f" ({srv.loader_version})" if srv.loader_version else ""
        self.info.setText(
            _tr('<h3>{}</h3><p>{} {}{}<br>Folder: {}</p><p>On this computer, join with <b>{}</b><br>On your home network (same Wi-Fi), join with <b>{}</b></p><p>For friends on the internet, open the <b>playit</b> tab: it gives you an address with nothing to set up. Who prefers it can forward TCP port {} on the router instead.</p>').format(srv.name, servers.KINDS[srv.kind], srv.mc, loader, srv.dir, local, lan, srv.port))

    def copy_address(self, lan):
        srv = self.current()
        if srv:
            QApplication.clipboard().setText(self.addresses(srv)[1 if lan else 0])
            self.say(_tr('Address copied.'))

    # ---------- datapacks of the selected server ----------
    def dp_refresh(self):
        srv = self.current()
        self.dp_list.clear()
        if not srv:
            return
        w = srv.world_dir()
        self.dp_label.setText(_tr('Datapacks of the world “{}”').format(w.name) + ("" if w.exists() else _tr(' (the world is created when the server first starts; datapacks you add now are used from the start)')))
        for p in srv.list_datapacks():
            it = QListWidgetItem(p.name + ("  (zip)" if p.suffix == ".zip" else ""))
            it.setData(Qt.UserRole, str(p))
            self.dp_list.addItem(it)

    def dp_install_current(self):
        srv = self.current()
        pack = self.win.dp.root
        if not srv:
            return
        if not pack:
            return self.say(_tr('Open a datapack in the Datapack Editor first (second tab).'))
        if not self.win.dp.save_all():
            return
        try:
            dpmod.install(pack, srv.world_dir())
        except OSError as e:
            return QMessageBox.warning(self, _tr('Install'), err_text(e))
        self.after_install(srv.world_dir())

    def dp_add_zip(self):
        srv = self.current()
        f = srv and QFileDialog.getOpenFileName(self, _tr('Choose a datapack .zip'), str(Path.home()), _tr('Datapacks (*.zip)'))[0]
        if f:
            srv.datapacks_dir().mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, srv.datapacks_dir() / Path(f).name)
            self.after_install(srv.world_dir())

    def dp_remove(self):
        it = self.dp_list.currentItem()
        if not it:
            return
        p = Path(it.data(Qt.UserRole))
        if QMessageBox.question(self, _tr('Remove datapack'), _tr('Remove “{}” from this server?').format(p.name)) == QMessageBox.Yes:
            shutil.rmtree(p) if p.is_dir() else p.unlink()
            self.dp_refresh()

    def dp_open(self):
        srv = self.current()
        if srv:
            srv.datapacks_dir().mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(srv.datapacks_dir())))

    def dp_reload(self):
        srv = self.current()
        r = srv and self.runner(srv)
        if r and r.running():
            r.send_command("reload")
        else:
            self.say(_tr('The server is not running. Datapacks load when it starts.'))

    def after_install(self, world):
        """A datapack was copied into `world`: refresh the list and offer /reload when that server is running."""
        self.dp_refresh()
        for srv in self.servers:
            if srv.world_dir() == Path(world):
                r = self.runner(srv)
                if r and r.running() and QMessageBox.question(self, _tr('Datapack installed'), _tr('Installed into “{}”. Run /reload now so the running server loads it?').format(srv.name)) == QMessageBox.Yes:
                    r.send_command("reload")
                else:
                    self.say(_tr('Installed into “{}”.').format(srv.name) + ("" if r and r.running() else _tr(' It loads when the server starts.')))
