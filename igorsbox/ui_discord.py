"""Optional Discord notices of a server: the window, and the herald that sends them."""
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QCheckBox, QDialogButtonBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout

from . import feats, discord, icons, playit, serverextras
from .i18n import _tr
from .ui import EscDialog, err_text, run_async


class Herald(QObject):
    """Sends what each server asked to be told. Does nothing for a server without it."""
    result = Signal(str, str)

    def __init__(self, page):
        super().__init__(page)
        self.page, self.problems, self.waiting_address = page, {}, set()
        self.sender = discord.Sender(self.result.emit)
        self.result.connect(self.got)

    def got(self, sid, problem):
        if problem and self.problems.get(sid) != problem:
            name = next((s.name for s in self.page.servers if s.id == sid), sid)
            self.page.say(_tr("Discord notices of {}: {}").format(name, problem), 12000)
        self.problems[sid] = problem

    def tell(self, srv, kind, who=""):
        if kind == "on":
            feats.mark("server_on")
        cfg = serverextras.load(srv.id)["discord"]
        addr = ""
        if kind == "on" and discord.wants(cfg, "address") and playit.shared(srv.id):
            addr = self.page.hub.address(srv.id)
            if not addr:
                self.waiting_address.add(srv.id)  # a new address takes a moment: it goes alone when it arrives
        if discord.wants(cfg, {"again": "crash", "restart": "off"}.get(kind, kind)):
            self.sender.put(srv.id, cfg["url"], discord.message(kind, srv.name, who, addr))
        elif addr:
            self.sender.put(srv.id, cfg["url"], discord.message("address", srv.name, address=addr))

    def address_news(self):
        for sid in list(self.waiting_address):
            addr = self.page.hub.address(sid)
            srv = next((s for s in self.page.servers if s.id == sid), None)
            if not srv or self.page.state_of(srv) == "stopped":
                self.waiting_address.discard(sid)
            elif addr:
                self.waiting_address.discard(sid)
                cfg = serverextras.load(sid)["discord"]
                if discord.wants(cfg, "address"):
                    self.sender.put(sid, cfg["url"], discord.message("address", srv.name, address=addr))


class DiscordDialog(EscDialog):
    def __init__(self, page, srv):
        super().__init__(page)
        self.page, self.srv = page, srv
        self.setWindowTitle(_tr("Discord notices"))
        self.setMinimumWidth(560)
        cfg = serverextras.load(srv.id)["discord"]
        kinds = {**discord.DEFAULT, **cfg.get("kinds", {})}
        lay = QVBoxLayout(self)
        how = QLabel(_tr("In Discord, open the settings of the channel → Integrations → Webhooks → make one and copy its address. No bot is needed."))
        how.setWordWrap(True)
        lay.addWidget(how)
        f = QFormLayout()
        self.active = QCheckBox(_tr("Send notices of this server"))
        self.active.setChecked(bool(cfg.get("active")))
        self.url = QLineEdit(cfg.get("url", ""))
        self.url.setEchoMode(QLineEdit.Password)
        self.url.setPlaceholderText("https://discord.com/api/webhooks/…")
        self.test = icons.put(QPushButton(_tr("Send a test")), "message-circle")
        self.test.clicked.connect(lambda: self.send_test())
        row = QHBoxLayout()
        row.addWidget(self.url, 1)
        row.addWidget(self.test)
        f.addRow(_tr("Webhook"), row)
        f.addRow("", self.active)
        lay.addLayout(f)
        box = QGroupBox(_tr("Tell when"))
        bl = QVBoxLayout(box)
        self.kinds = {}
        for key, text in (("on", _tr("the server is ready to play")), ("off", _tr("it is turned off or restarted")), ("crash", _tr("it stops by itself")), ("join", _tr("somebody joins")),
                          ("leave", _tr("somebody leaves")), ("backup", _tr("a scheduled backup is done")), ("address", _tr("the playit address (everyone in the channel sees it)"))):
            c = self.kinds[key] = QCheckBox(text)
            c.setChecked(bool(kinds.get(key)))
            bl.addWidget(c)
        lay.addWidget(box)
        self.status = QLabel(page.herald.problems.get(srv.id) or _tr("The webhook is like a password: who has it can write in your channel. It stays only on this PC. If the PC turns off suddenly, no notice can be sent."))
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.url.textEdited.connect(lambda t: self.active.setChecked(bool(discord.clean_url(t))))

    def send_test(self):
        url = discord.clean_url(self.url.text())
        if not url:
            return self.status.setText(_tr("Paste the address of the webhook first. It starts with https://discord.com/api/webhooks/"))
        self.test.setEnabled(False)
        self.status.setText(_tr("Sending…"))

        def end(text):
            try:
                self.test.setEnabled(True)
                self.status.setText(text)
            except RuntimeError:  # the window was closed meanwhile
                pass
        run_async(lambda: discord.post(url, discord.message("test", self.srv.name)), lambda _r: end(_tr("Sent! Look at the channel.")), lambda e: end(err_text(e)))

    def accept(self):
        raw = self.url.text().strip()
        url = discord.clean_url(raw)
        if (raw or self.active.isChecked()) and not url:
            return QMessageBox.warning(self, self.windowTitle(), _tr("This is not the address of a Discord webhook. It starts with https://discord.com/api/webhooks/"))
        serverextras.put(self.srv.id, "discord", {"active": self.active.isChecked(), "url": url, "kinds": {k: c.isChecked() for k, c in self.kinds.items()}} if url else {})
        self.page.herald.problems.pop(self.srv.id, None)
        super().accept()


def open_dialog(page):
    srv = page.current()
    if srv and DiscordDialog(page, srv).exec():
        page.say(_tr("Discord notices saved."))
        page.show_discord()
