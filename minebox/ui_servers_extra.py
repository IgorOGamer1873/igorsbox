"""Server Manager extras: backups, players, server mods/plugins."""
import re
import threading
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QGroupBox, QCheckBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QMessageBox,
                               QPushButton, QVBoxLayout, QWidget, QFileDialog)

from .i18n import _tr
from . import servers, worldfiles
from .ui_look import EmptyHint, more, needs_selection
from .ui import run_async, err_text
from .ui_instance import FilesTab, human_size

JOIN = re.compile(r"\]:\s+(\w{1,16}) joined the game")
LEAVE = re.compile(r"\]:\s+(\w{1,16}) left the game")


def track_players(runner, line):
    m = JOIN.search(line)
    if m:
        runner.online.add(m.group(1))
    m = LEAVE.search(line)
    if m:
        runner.online.discard(m.group(1))


class BackupsTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page, self.srv, self.files = page, None, []
        lay = QVBoxLayout(self)
        self.list = QListWidget()
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        bs = []
        for text, fn in ((_tr('Back up now'), self.make), (_tr('Restore selected…'), self.restore), (_tr('Delete'), self.delete), (_tr('Open folder'), self.open_folder)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            bs.append(b)
        bs[0].setDefault(True)
        row = QHBoxLayout()
        row.addWidget(bs[0])
        row.addWidget(bs[1])
        row.addStretch()
        row.addWidget(more(bs[2], None, bs[3]))
        needs_selection(self.list, bs[1], bs[2])
        EmptyHint(self.list, "archive", _tr("No backups yet"), _tr("Make one before changing the version or adding mods."))
        note = QLabel(_tr('Backups of the world folder. Restoring keeps your current world next to it, nothing is deleted.'))
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addLayout(row)
        lay.addWidget(note)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.status)

    def set_server(self, srv):
        self.srv = srv
        self.reload()

    def reload(self):
        self.list.clear()
        self.files = servers.list_backups(self.srv) if self.srv else []
        for f in self.files:
            self.list.addItem(f"{f.name}   ({human_size(f.stat().st_size)})")

    def running(self):
        r = self.page.runner(self.srv)
        return r if r and r.running() else None

    def make(self, quiet=False):
        srv = self.srv
        if not srv:
            return
        keep = self.page.win.settings["server_backup_keep"]
        r = self.running()
        self.status.setText(_tr('Backing up…'))
        if r:  # flush the world to disk first, then copy while saving is paused
            r.send_command("save-off")
            r.send_command("save-all flush")

        def work():
            if r:
                import time
                time.sleep(4)
            try:
                return servers.backup(srv, keep)
            finally:
                pass

        def finish():
            if r and r.running():
                r.send_command("save-on")

        def ok(p):
            finish()
            self.reload()
            self.status.setText(_tr('Saved {}').format(p.name) if p else _tr('There is no world to back up yet (start the server once).'))

        def fail(e):
            finish()
            self.status.setText(_tr('Backup failed: ') + err_text(e))

        run_async(work, ok, fail)

    def selected(self):
        r = self.list.currentRow()
        return self.files[r] if 0 <= r < len(self.files) else None

    def restore(self):
        f = self.selected()
        if not f or not self.srv:
            return
        if self.running():
            return QMessageBox.information(self, _tr('Restore'), _tr('Stop the server first.'))
        if QMessageBox.question(self, _tr('Restore backup'), _tr('Replace the current world with {}?\nThe current world is kept next to it with “.before-restore” in its name.').format(f.name)) != QMessageBox.Yes:
            return
        try:
            servers.restore_backup(self.srv, f)
            self.status.setText(_tr('Restored.'))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, _tr('Restore failed'), err_text(e))

    def delete(self):
        f = self.selected()
        if f and QMessageBox.question(self, _tr('Delete backup'), _tr('Delete {}?').format(f.name)) == QMessageBox.Yes:
            f.unlink(missing_ok=True)
            self.reload()

    def open_folder(self):
        if self.srv:
            d = servers.backups_dir(self.srv)
            d.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))


class PlayersTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page, self.srv = page, None
        lay = QVBoxLayout(self)
        self.online = QListWidget()
        self.lists = QLabel("")
        self.lists.setWordWrap(True)
        self.lists.setTextFormat(Qt.PlainText)
        self.note = QLabel("")
        self.note.setObjectName("muted")
        row, ops = QHBoxLayout(), []
        for text, tip, cmd in ((_tr('Make operator'), _tr("Can use all commands"), "op {}"), (_tr('Remove operator'), "", "deop {}"), (_tr('Kick'), _tr("Leaves now, and can come back"), "kick {}"), (_tr('Ban'), _tr("Leaves and cannot come back"), "ban {}")):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, c=cmd: self.act(c))
            row.addWidget(b)
            ops.append(b)
        row.addStretch()
        needs_selection(self.online, *ops)
        EmptyHint(self.online, "users", _tr("Nobody is playing now"), _tr("Who joins shows up here."))
        g1, g2 = QGroupBox(_tr("Online now")), QGroupBox(_tr("By name (the person can be offline)"))
        o, n = QVBoxLayout(g1), QVBoxLayout(g2)
        o.addWidget(self.online, 1)
        o.addLayout(row)
        row2 = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText(_tr('Player name…'))
        row2.addWidget(self.name, 1)
        for text, cmd in ((_tr('Add to whitelist'), "whitelist add {}"), (_tr('Remove from whitelist'), "whitelist remove {}"), (_tr('Unban'), "pardon {}")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, c=cmd: self.by_name(c))
            row2.addWidget(b)
        self.lists.setObjectName("muted")
        n.addLayout(row2)
        n.addWidget(self.lists)
        lay.addWidget(self.note)
        lay.addWidget(g1, 1)
        lay.addWidget(g2)
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.reload)
        self.timer.start()

    def set_server(self, srv):
        self.srv = srv
        self.reload()

    def runner(self):
        r = self.page.runner(self.srv) if self.srv else None
        return r if r and r.running() else None

    def reload(self):
        if not self.srv or not self.isVisible():
            return
        r = self.page.runner(self.srv)
        names = sorted(r.online) if r and r.running() else []
        if [self.online.item(i).text() for i in range(self.online.count())] != names:
            self.online.clear()
            self.online.addItems(names)
        import json

        def names_in(fn):
            try:
                return ", ".join(sorted(x.get("name", "?") for x in json.loads((self.srv.dir / fn).read_text())))
            except Exception:  # noqa: BLE001
                return "-"
        self.lists.setText(_tr('Operators: {}\nWhitelist: {}\nBanned: {}').format(names_in('ops.json'), names_in('whitelist.json'), names_in('banned-players.json')))
        self.note.setText("" if self.runner() else _tr('Start the server to manage players (actions are sent as server commands).'))

    def act(self, cmd):
        it = self.online.currentItem()
        if it:
            self.send(cmd.format(it.text()))

    def by_name(self, cmd):
        n = self.name.text().strip()
        if n:
            self.send(cmd.format(n))

    def send(self, text):
        r = self.runner()
        if r:
            r.send_command(text)
        else:
            self.note.setText(_tr('The server is not running.'))


class ModsHolder(QWidget):
    """Mods (Fabric/Forge/NeoForge) or plugins (Paper) of the selected server, with drag and drop and Modrinth."""

    def __init__(self, page):
        super().__init__()
        self.page, self.tab = page, None
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.info = QLabel(_tr('Vanilla servers have no mods or plugins. Use datapacks (Datapacks tab).'))
        self.info.setObjectName("muted")
        self.lay.addWidget(self.info)

    def set_server(self, srv):
        if self.tab is not None:
            self.lay.removeWidget(self.tab)
            self.tab.hide()  # it is deleted only later, and until then it would show through the new one
            self.tab.deleteLater()
            self.tab = None
        self.info.setVisible(not srv or srv.kind == "vanilla")
        if not srv or srv.kind == "vanilla":
            return
        folder = "plugins" if srv.kind == "paper" else "mods"
        fake = SimpleNamespace(name=srv.name, mc=srv.mc, loader=srv.kind, game_dir=srv.dir, busy=lambda: self.page.state_of(srv) != "stopped")
        self.tab = FilesTab(self.page.win, fake, "mods", folder)
        self.tab.btn_toggle.setText(_tr('Enable / disable'))
        self.lay.addWidget(self.tab)
