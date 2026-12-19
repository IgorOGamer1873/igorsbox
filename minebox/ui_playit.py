"""playit tab of the Server Manager, and the hub that keeps playit's program running while a shared server is on."""
import re
import time

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QSpinBox, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import icons, playit
from .i18n import _tr
from .ui_look import more
from .ui import EscDialog, err_text, hide_console, run_async
from .ui_shell import empty_page


def size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024


class Hub(QObject):
    """One per window. `users` are the running servers that are shared; the program runs while there is any."""
    changed = Signal()
    stats = Signal()

    def __init__(self, win):
        super().__init__(win)
        self.win, self.users, self.data, self.problem, self.link, self.proc = win, {}, None, "", None, None
        self.loading, self.again, self.preparing, self.fails, self.started, self.closing = False, False, False, 0, 0.0, False
        self.poll = QTimer(self)
        self.poll.setSingleShot(True)
        self.poll.timeout.connect(self.load)
        self.retry = QTimer(self)
        self.retry.setSingleShot(True)
        self.retry.timeout.connect(self.start)
        self.waits = 0

    # --- state for the screens
    def connected(self):
        return bool(playit.secret())

    def state(self):
        """(pill state, words)"""
        if not self.connected():
            return "off", _tr("Not connected")
        if self.preparing:
            return "wait", _tr("Preparing…")
        if not self.link:
            return ("bad", self.problem) if self.problem else ("off", _tr("Turns on with the server"))
        s = self.link.state
        return {"online": ("on", _tr("Online")), "starting": ("wait", _tr("Connecting…")), "stopping": ("wait", _tr("Turning off…")),
                "bad_key": ("bad", _tr("Key refused")), "over_limit": ("bad", _tr("Too many computers in your playit account"))}.get(s, ("bad", _tr("Error")))

    def address(self, sid):
        return playit.address(self.data, playit.links().get(sid, {}).get("tunnel"))

    # --- servers
    def server_started(self, srv):
        if self.connected() and playit.shared(srv.id):
            self.users[srv.id] = srv
            self.start()
            self.fix(srv)

    def server_stopped(self, sid):
        if self.users.pop(sid, None) and not self.users:
            self.stop()

    def share(self, srv, on, running):
        playit.set_shared(srv.id, on)
        if on and running:
            self.server_started(srv)
        elif on:
            self.fix(srv)
        else:
            self.server_stopped(srv.id)
        self.changed.emit()

    def fix(self, srv):
        """Create the address the first time, and follow the server when its port changes."""
        def ok(res):
            self.got(res[0])
            if not playit.address(*res):
                self.waits = 0
                self.poll.start(2500)

        run_async(lambda: playit.ensure(srv.id, srv.name, srv.port), ok, self.failed)

    # --- what playit.gg knows
    def load(self):
        if not self.connected():
            return
        if self.loading:
            self.again = True
            return
        self.loading = True
        run_async(playit.rundata, self.loaded, self.load_failed)

    def loaded(self, data):
        self.loading = False
        self.got(data)
        if self.again:
            self.again = False
            self.load()
        elif data["pending"] and self.waits < 40:  # a new address takes a few seconds
            self.waits += 1
            self.poll.start(3000)

    def load_failed(self, e):
        self.loading = self.again = False
        self.failed(e)

    def got(self, data):
        self.data, self.problem = data, ""
        self.changed.emit()

    def failed(self, e):
        self.problem = err_text(e)
        self.changed.emit()

    # --- the program
    def start(self):
        self.retry.stop()
        if self.proc or self.preparing or not self.users or not self.connected():
            return
        self.preparing, self.closing = True, False
        self.changed.emit()

        def ok(path):
            self.preparing = False
            if self.users and not self.proc and self.connected():
                self.launch(playit.command(path))
            self.changed.emit()

        def bad(e):
            self.preparing = False
            self.failed(e)
            self.later()

        run_async(playit.prepare, ok, bad)

    def launch(self, cmd):
        p, self.link = QProcess(self), playit.Link()
        self.proc, self.started, self.rest = p, time.time(), b""
        env = QProcessEnvironment.systemEnvironment()
        env.remove("PLAYIT_LOG")
        p.setProcessEnvironment(env)
        hide_console(p)
        p.readyReadStandardOutput.connect(self.read)
        p.readyReadStandardError.connect(lambda: p.readAllStandardError())  # the same lines come through the protocol
        p.finished.connect(lambda *_: self.ended(p))
        p.errorOccurred.connect(lambda err: self.ended(p) if err == QProcess.FailedToStart else None)
        p.start(cmd[0], cmd[1:])

    def read(self):
        if not self.proc:
            return
        *lines, self.rest = (self.rest + bytes(self.proc.readAllStandardOutput())).split(b"\n")
        for line in lines:
            what = self.link.feed(line.decode(errors="replace"))
            if what == "hello":
                self.proc.write(self.link.subscribe().encode())
            elif what == "state":
                if self.link.state == "online":
                    self.fails = 0
                    self.load()
                elif self.link.state in ("bad_key", "over_limit", "error"):
                    self.problem = self.link.error or self.state()[1]
                self.changed.emit()
            elif what:
                self.stats.emit()

    def ended(self, p):
        if p is not self.proc:
            return
        self.proc, self.link = None, None
        p.deleteLater()
        if self.users and not self.closing:
            self.problem = _tr("The playit program closed by itself. Trying again…")
            self.later()
        elif self.users:  # turned on again while it was closing
            self.start()
        self.changed.emit()

    def later(self):
        self.fails += 1
        self.retry.start(min(60, 5 * 2 ** (self.fails - 1)) * 1000)

    def stop(self, wait=False):
        self.retry.stop()
        p = self.proc
        if not p:
            return
        self.closing = True
        p.closeWriteChannel()  # it ends when its input closes
        if wait:
            if not p.waitForFinished(3000):
                p.kill()
                p.waitForFinished(1000)
        else:
            QTimer.singleShot(5000, lambda: p.kill() if self.proc is p and self.closing else None)

    def shut_down(self):
        self.users.clear()
        self.stop(wait=True)

    def disconnect_all(self):
        self.shut_down()
        playit.forget()
        self.data, self.problem = None, ""
        self.changed.emit()


class NewAddressDialog(EscDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(_tr("New address"))
        self.setMinimumWidth(460)
        f = QFormLayout(self)
        about = QLabel(_tr("Servers get their address by themselves. Use this for other things that also need one, like a voice chat mod or Geyser."))
        about.setWordWrap(True)
        about.setObjectName("muted")
        self.kind = QComboBox()
        for k, (label, _p, _port) in playit.KINDS.items():
            self.kind.addItem(label, k)
        self.name_edit, self.port = QLineEdit(), QSpinBox()
        self.port.setRange(1, 65535)
        self.kind.currentIndexChanged.connect(lambda _i: self.port.setValue(playit.KINDS[self.kind.currentData()][2]))
        self.kind.setCurrentIndex(2)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(_tr("Create"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        for a, b in ((None, about), (_tr("What for"), self.kind), (_tr("Name"), self.name_edit), (_tr("Port on this PC"), self.port), (None, bb)):
            f.addRow(b) if a is None else f.addRow(a, b)


class PlayitTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page, self.hub, self.srv, self.claim, self.filling, self.checked = page, page.hub, None, None, False, 0.0
        self.turn = 0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        lay.addWidget(self.stack)
        # 0: not connected
        self.stack.addWidget(empty_page("globe", _tr("Friends from anywhere"), _tr("playit.gg gives your server an address that works on the internet, for free and without touching the router. Igor's Box takes care of the rest."),
                                        ((_tr("Connect to playit.gg"), "link", self.connect_now),),
                                        (_tr("The playit.gg page opens in your browser."), _tr("Sign in there (or continue as a guest) and accept Igor's Box."), _tr("Done. The address shows up here, ready to send to your friends."))))
        terms = QLabel(_tr("playit.gg is a service of another company, not of Igor's Box. Its <a href='{}'>terms</a> apply (13 years or older).").format(playit.SITE + "/terms"))
        terms.setObjectName("muted")
        terms.setWordWrap(True)
        terms.setOpenExternalLinks(True)
        terms.setAlignment(Qt.AlignCenter)
        self.stack.widget(0).layout().addWidget(terms)
        # 1: waiting for the approval
        wait = QWidget()
        wl = QVBoxLayout(wait)
        wl.setAlignment(Qt.AlignCenter)
        wl.setSpacing(12)
        self.wait_head, self.wait_text = QLabel(""), QLabel("")
        self.wait_head.setObjectName("title")
        self.wait_text.setObjectName("muted")
        self.wait_text.setWordWrap(True)
        self.wait_text.setFixedWidth(480)
        self.wait_text.setAlignment(Qt.AlignCenter)
        self.url = QLineEdit()
        self.url.setReadOnly(True)
        self.url.setFixedWidth(360)
        row = QHBoxLayout()
        row.setAlignment(Qt.AlignCenter)
        for text, icon, fn in ((_tr("Open the page again"), "external-link", self.open_claim), (_tr("Copy link"), "copy", lambda: QGuiApplication.clipboard().setText(self.url.text())), (_tr("Cancel"), "x", self.cancel)):
            b = icons.put(QPushButton(text), icon)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            row.addWidget(b)
        for w in (self.wait_head, self.wait_text, self.url):
            wl.addWidget(w, 0, Qt.AlignHCenter)
        wl.addLayout(row)
        self.stack.addWidget(wait)
        # 2: connected
        area, on = QScrollArea(), QWidget()
        area.setWidgetResizable(True)
        area.setWidget(on)
        ol = QVBoxLayout(on)
        ol.setContentsMargins(4, 12, 4, 4)
        ol.setSpacing(10)
        top = QHBoxLayout()
        self.share = QCheckBox("")
        self.share.toggled.connect(self.toggle)
        self.pill = QLabel("")
        self.pill.setObjectName("pill")
        top.addWidget(self.share, 1)
        top.addWidget(self.pill)
        ol.addLayout(top)
        self.addr_head, self.addr = QLabel(_tr("Send this address to your friends:")), QLabel("")
        self.addr_head.setObjectName("muted")
        self.addr.setObjectName("address")
        self.addr.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.b_copy = icons.put(QPushButton(_tr("Copy address")), "copy", "on_accent")
        self.b_copy.setDefault(True)
        self.b_copy.clicked.connect(lambda: self.copy(self.addr.text()))
        ar = QHBoxLayout()
        ar.addWidget(self.addr)
        ar.addWidget(self.b_copy)
        ar.addStretch()
        ol.addWidget(self.addr_head)
        ol.addLayout(ar)
        self.warn = QLabel("")
        self.warn.setObjectName("warn")
        self.warn.setWordWrap(True)
        self.warn.setOpenExternalLinks(True)
        ol.addWidget(self.warn)
        self.traffic = QLabel("")
        self.traffic.setObjectName("muted")
        ol.addWidget(self.traffic)
        h = QLabel(_tr("All addresses of this PC"))
        h.setObjectName("section")
        ol.addSpacing(6)
        ol.addWidget(h)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([_tr("Name"), _tr("Address"), _tr("Port on this PC"), _tr("Used by"), _tr("State")])
        self.tree.setRootIsDecorated(False)
        self.tree.setMinimumHeight(130)
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tree.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self.copy(it.text(1)))
        self.tree.currentItemChanged.connect(lambda *_: self.b_del.setEnabled(self.tree.currentItem() is not None))
        ol.addWidget(self.tree, 1)
        row = QHBoxLayout()
        made = {}
        for key, text, icon, fn in (("copy", _tr("Copy"), "copy", lambda: self.copy(self.tree.currentItem().text(1)) if self.tree.currentItem() else None), ("new", _tr("New address…"), "plus", self.new_address),
                                    ("del", _tr("Delete…"), "trash-2", self.delete_address), ("again", _tr("Refresh"), "refresh-cw", self.hub.load), ("site", _tr("Open playit.gg"), "external-link", lambda: QDesktopServices.openUrl(QUrl(playit.SITE + "/account"))),
                                    ("log", _tr("Show log"), "scroll-text", self.toggle_log)):
            made[key] = b = icons.put(QPushButton(text), icon)
            b.clicked.connect(lambda _=False, fn=fn: fn())
        for k in ("copy", "new", "del"):
            row.addWidget(made[k])
        row.addStretch()
        row.addWidget(more(made["again"], made["site"], made["log"]))
        self.b_del, self.b_log = made["del"], made["log"]
        self.b_del.setEnabled(False)
        ol.addLayout(row)
        self.logview = QPlainTextEdit()
        self.logview.setReadOnly(True)
        self.logview.setMinimumHeight(120)
        self.logview.hide()
        ol.addWidget(self.logview)
        off = QPushButton(_tr("Disconnect this PC from playit.gg…"))
        off.setFlat(True)
        off.clicked.connect(self.disconnect_now)
        ol.addWidget(off, 0, Qt.AlignLeft)
        self.stack.addWidget(area)
        self.hub.changed.connect(self.sync)
        self.hub.stats.connect(self.sync_stats)
        self.sync()

    def set_server(self, srv):
        self.srv = srv
        self.sync()

    def showEvent(self, e):
        super().showEvent(e)
        if self.hub.connected() and time.time() - self.checked > 15:
            self.checked = time.time()
            self.hub.load()

    def copy(self, text):
        if text and "." in text:
            QGuiApplication.clipboard().setText(text)
            self.page.say(_tr("Address copied. Your friends paste it in Multiplayer → Add Server."))

    # --- drawing
    def sync(self):
        if self.claim:
            return self.stack.setCurrentIndex(1)
        if not self.hub.connected():
            return self.stack.setCurrentIndex(0)
        self.stack.setCurrentIndex(2)
        srv, hub = self.srv, self.hub
        on = bool(srv and playit.shared(srv.id))
        self.filling = True
        self.share.setText(_tr("Friends can join “{}” from the internet").format(srv.name) if srv else "")
        self.share.setChecked(on)
        self.filling = False
        st, words = hub.state()
        self.pill.setText(words if len(words) < 60 else _tr("Error"))
        self.pill.setProperty("state", st)
        self.pill.style().unpolish(self.pill)
        self.pill.style().polish(self.pill)
        a = hub.address(srv.id) if on else ""
        self.addr.setText(a or (_tr("Preparing the address…") if not hub.problem else "—"))
        for w in (self.addr, self.addr_head):
            w.setVisible(on)
        self.b_copy.setVisible(bool(a))
        self.warn.setText("<br>".join(self.warnings(srv, on)))
        self.warn.setVisible(bool(self.warn.text()))
        self.fill()
        self.sync_stats()

    def warnings(self, srv, on):
        out, hub = [], self.hub
        if hub.problem:
            out.append(_tr("<b>playit:</b> {}").format(hub.problem))
        for n in (hub.link.notices if hub.link else []) or (hub.data or {}).get("notices", []):
            link = str(n.get("resolve_link") or "")
            out.append(re.sub(r"[<>&]", "", str(n.get("message", ""))) + (f" <a href='{link}'>{_tr('Open')}</a>" if re.fullmatch(r"https://([\w-]+\.)*playit\.gg/[\w/?=&%.-]*", link) else ""))
        if srv and on:
            if self.page.state_of(srv) == "stopped":
                out.append(_tr("The server is off. Press Start: your friends can only join while it is running."))
            p = srv.props()
            if p.get("online-mode", "true") != "true" and p.get("white-list", "false") != "true":
                out.append(_tr("<b>Anyone with the address can join using any name,</b> because online mode and the whitelist are off. Turn on one of them in Settings."))
            t = next((t for t in (hub.data or {}).get("tunnels", []) if t["id"] == playit.links().get(srv.id, {}).get("tunnel")), {})
            if t.get("disabled_reason"):
                out.append(_tr("playit.gg turned this address off: {}").format(t["disabled_reason"]))
        return out

    def fill(self):
        keep = self.tree.currentItem().data(0, Qt.UserRole) if self.tree.currentItem() else None
        self.tree.clear()
        names = {s.id: s.name for s in self.page.servers}
        used = {v.get("tunnel"): names.get(k, "") for k, v in playit.links().items()}
        d = self.hub.data or {"tunnels": [], "pending": []}
        rows = [(t["id"], t["name"], t["display_address"], playit.field(t, "local_port") or "", _tr("Off") if t.get("disabled_reason") else _tr("Ready")) for t in d["tunnels"]]
        rows += [(t["id"], t["name"], "…", "", t.get("status_msg") or _tr("Preparing…")) for t in d["pending"]]
        for tid, name, a, port, state in rows:
            it = QTreeWidgetItem([name, a, port, used.get(tid, ""), state])
            it.setData(0, Qt.UserRole, tid)
            self.tree.addTopLevelItem(it)
            if tid == keep:
                self.tree.setCurrentItem(it)

    def sync_stats(self):
        k = self.hub.link
        s = k.stats if k else {}
        self.traffic.setVisible(bool(k and k.state == "online"))
        self.traffic.setText(_tr("Connections now: {}   ·   received {}   ·   sent {}").format(s.get("active_tcp", 0) + s.get("active_udp", 0), size(s.get("bytes_in", 0)), size(s.get("bytes_out", 0))))
        if self.logview.isVisible():
            self.logview.setPlainText("\n".join(k.log) if k else _tr("The playit program is not running."))
            self.logview.verticalScrollBar().setValue(self.logview.verticalScrollBar().maximum())

    def toggle_log(self):
        self.logview.setVisible(not self.logview.isVisible())
        self.b_log.setText(_tr("Hide log") if self.logview.isVisible() else _tr("Show log"))
        self.sync_stats()

    # --- approval
    def connect_now(self):
        self.claim, self.turn = playit.Claim(), self.turn + 1
        self.url.setText(self.claim.url)
        self.wait_head.setText(_tr("Waiting for you on the playit.gg page…"))
        self.wait_text.setText(_tr("Accept Igor's Box there. This screen notices by itself when you are done."))
        self.sync()
        self.open_claim()
        self.ask(self.turn)

    def open_claim(self):
        QDesktopServices.openUrl(QUrl(self.url.text()))

    def ask(self, turn):
        if turn != self.turn or not self.claim:
            return

        def ok(done):
            if turn != self.turn or not self.claim:
                return
            if not done:
                if self.claim.seen:
                    self.wait_head.setText(_tr("Almost there: accept on the page"))
                return QTimer.singleShot(2000, lambda: self.ask(turn))
            self.claim = None
            self.page.say(_tr("Connected to playit.gg!"), 8000)
            srv = self.srv
            if srv:  # whoever connects from a server wants that server shared
                self.hub.share(srv, True, self.page.state_of(srv) != "stopped")
            else:
                self.hub.load()
            self.sync()

        def bad(e):
            if turn != self.turn or not self.claim:
                return
            if getattr(e, "code", "") in ("offline", "busy"):
                self.wait_text.setText(err_text(e))
                return QTimer.singleShot(6000, lambda: self.ask(turn))
            self.cancel()
            QMessageBox.warning(self, "playit.gg", err_text(e))

        run_async(self.claim.step, ok, bad)

    def cancel(self):
        self.claim, self.turn = None, self.turn + 1
        self.sync()

    # --- actions
    def toggle(self, on):
        if not self.filling and self.srv:
            self.hub.share(self.srv, on, self.page.state_of(self.srv) != "stopped")

    def new_address(self):
        d = NewAddressDialog(self)
        if d.exec():
            name, port, kind = d.name_edit.text().strip() or d.kind.currentText(), d.port.value(), d.kind.currentData()

            def ok(_id):
                self.hub.waits = 0
                self.hub.load()
                if not self.hub.users:
                    self.page.say(_tr("Created. It works while a shared server is running."), 9000)

            run_async(lambda: playit.create(name, port, kind), ok, lambda e: QMessageBox.warning(self, _tr("New address"), err_text(e)))

    def delete_address(self):
        it = self.tree.currentItem()
        if not it or QMessageBox.question(self, _tr("Delete address"), _tr("Delete {} from your playit account? Friends who saved it will not be able to use it again.").format(it.text(1))) != QMessageBox.Yes:
            return
        tid = it.data(0, Qt.UserRole)
        for sid, v in playit.links().items():
            if v.get("tunnel") == tid:
                srv = next((s for s in self.page.servers if s.id == sid), None)
                playit.drop_server(sid)
                if srv:
                    self.hub.server_stopped(sid)
        run_async(lambda: playit.delete(tid), lambda _r: self.hub.load(), lambda e: (self.hub.load(), QMessageBox.warning(self, _tr("Delete address"), err_text(e))))

    def disconnect_now(self):
        if QMessageBox.question(self, "playit.gg", _tr("Disconnect this PC? Friends on the internet will not be able to join any more. Your addresses stay in your account on playit.gg, where you can delete them.")) == QMessageBox.Yes:
            self.hub.disconnect_all()
