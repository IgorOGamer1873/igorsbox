"""Invite friends to a server (code or .mrpack), and instances as a code: give one and receive one."""
from html import escape
from pathlib import Path

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QTextBrowser,
                               QVBoxLayout)

from . import feats, icons, modpacks, packcode, playit, servers, sources
from .i18n import _tr
from .ui import EscDialog, err_text, run_async
from .ui_extras import run_job
from .ui_look import fit_texts


def muted(text=""):
    lb = QLabel(text)
    lb.setObjectName("muted")
    lb.setWordWrap(True)
    return lb


def short(names, n=8):
    return ", ".join(names[:n]) + (" …" if len(names) > n else "")


def files_of(srv):
    return sum(1 for _ in (srv.dir / "mods").glob("*.jar")) if srv.kind in modpacks.SERVER_LOADERS else 0


class CodeBox(QGroupBox):
    """The code with its Copy button."""

    def __init__(self, title, text, button, fn):
        super().__init__(title)
        l = QVBoxLayout(self)
        l.addWidget(muted(text))
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setFixedHeight(64)
        self.view.hide()
        self.note = muted()
        self.note.hide()
        self.b_make, self.b_copy = QPushButton(button), QPushButton(_tr("Copy code"))
        self.b_make.setDefault(True)
        self.b_make.clicked.connect(lambda: fn())
        self.b_copy.clicked.connect(lambda: self.copy())
        self.b_copy.hide()
        row = QHBoxLayout()
        row.addWidget(self.b_make)
        row.addWidget(self.b_copy)
        row.addStretch()
        l.addWidget(self.view)
        l.addWidget(self.note)
        l.addLayout(row)

    def clear_code(self):
        for x in (self.view, self.note, self.b_copy):
            x.hide()
        self.b_make.show()

    def show_code(self, res, better):
        code, inside, missing, left = res
        feats.mark("invite")
        self.view.setPlainText(code)
        t = _tr("Ready: {} file(s) from Modrinth.").format(len(inside)) if inside else _tr("Ready.")
        if missing:
            t += "\n" + _tr("{} file(s) are not on Modrinth and cannot go in a code: {}").format(len(missing), short([p.name for p in missing])) + "\n" + better
        if left:
            t += "\n" + _tr("{} server-only mod(s) were left out.").format(len(left))
        if len(code) > 1900:
            t += "\n" + _tr("It is too long for one Discord message: send it as a file or through another app.")
        self.note.setText(t)
        for x in (self.view, self.note, self.b_copy):
            x.show()
        self.b_make.hide()
        self.note.setMinimumHeight(0)
        self.window().adjustSize()
        fit_texts(self.window())
        self.window().adjustSize()

    def copy(self):
        QGuiApplication.clipboard().setText(self.view.toPlainText())
        self.note.setText(_tr("Copied! Send it to your friend."))


class InviteDialog(EscDialog):
    def __init__(self, page, srv):
        super().__init__(page)
        self.page, self.srv = page, srv
        self.setWindowTitle(_tr("Invite friends to “{}”").format(srv.name))
        self.setMinimumWidth(580)
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.address = QLineEdit(page.hub.address(srv.id) if playit.shared(srv.id) else "")
        self.address.setPlaceholderText(_tr("e.g. play.example.com:25565 (optional)"))
        f.addRow(_tr("Server address"), self.address)
        self.hint = muted(_tr("It was filled in with the playit address. Who receives the invitation can read it.") if self.address.text() else _tr("This server has no internet address yet: the playit tab makes one. On the same Wi-Fi it is {}").format(page.addresses(srv)[1]))
        f.addRow("", self.hint)
        lay.addLayout(f)
        self.code = CodeBox(_tr("With Igor's Box: a code"), _tr("Your friend opens the Launcher → Import → From a code, and everything gets ready: Minecraft {}, the mods and the address. Then it is just pressing Play.").format(srv.mc),
                            _tr("Make the code"), self.make_code)
        lay.addWidget(self.code)
        g = QGroupBox(_tr("With any launcher: a file (.mrpack)"))
        gl = QVBoxLayout(g)
        gl.addWidget(muted(_tr("Works in Igor's Box, Prism and the Modrinth App, and also takes mods that are not on Modrinth. The world, passwords and server settings never go in.")))
        self.config = QCheckBox(_tr("Include the config folder"))
        self.config.setToolTip(_tr("Careful: some mods keep passwords and tokens in config. Look inside before turning this on."))
        self.config.setVisible(srv.kind in modpacks.SERVER_LOADERS and (srv.dir / "config").is_dir())
        self.careful = muted(_tr("Careful: some mods keep passwords and tokens in config. Look inside before turning this on."))
        self.careful.hide()
        self.config.toggled.connect(self.show_careful)
        gl.addWidget(self.config)
        gl.addWidget(self.careful)
        b = icons.put(QPushButton(_tr("Save the file…")), "save")
        b.clicked.connect(lambda: self.save_file())
        row = QHBoxLayout()
        row.addWidget(b)
        row.addStretch()
        gl.addLayout(row)
        lay.addWidget(g)
        self.address.textEdited.connect(lambda _t: self.code.clear_code())

    def show_careful(self, on):
        self.careful.setVisible(on)
        self.adjustSize()
        fit_texts(self)
        self.adjustSize()

    def join(self):
        """The address typed, or None when it makes no sense."""
        raw = self.address.text().strip()
        good = packcode.good_address(raw)
        if raw and not good:
            QMessageBox.warning(self, self.windowTitle(), _tr("This address does not look right. Example: play.example.com:25565"))
            return None
        return good

    def make_code(self):
        join, s = self.join(), self.srv
        if join is None:
            return
        loader, lv = (s.kind, s.loader_version) if s.kind in modpacks.SERVER_LOADERS else ("vanilla", "")

        def work(prog):
            prog.status(_tr("Looking up the mods on Modrinth…"))
            return packcode.make(s.dir, s.name, s.mc, loader, lv, join, kinds="m", for_friends=True)

        run_job(self, _tr("Making the code"), work, lambda res: self.code.show_code(res, _tr("Use the file below instead: it takes them along.")))

    def save_file(self):
        join, srv = self.join(), self.srv
        if join is None:
            return
        dst = QFileDialog.getSaveFileName(self, _tr("Modpack for friends"), str(Path.home() / f"{srv.id}.mrpack"), "Modrinth (*.mrpack)")[0]
        if not dst:
            return
        dst = dst if dst.endswith(".mrpack") else dst + ".mrpack"
        config = self.config.isChecked()

        def work(prog):
            prog.status(_tr("Looking up the mods on Modrinth…"))
            return modpacks.export_server_mrpack(srv, dst, join, config)

        def ok(res):
            listed, bundled, left = res
            feats.mark("invite")
            t = _tr("Saved to {}\n\n{} mod(s) are downloaded from Modrinth.").format(dst, len(listed))
            if bundled:
                t += "\n\n" + _tr("{} file(s) are not on Modrinth and went inside the pack. Check that their authors allow sharing: {}").format(len(bundled), short([p.name for p in bundled], 12))
            if left:
                t += "\n\n" + _tr("{} server-only mod(s) were left out: {}").format(len(left), short([p.name for p in left], 12))
            QMessageBox.information(self, _tr("Modpack for friends"), t)

        run_job(self, _tr("Creating the modpack"), work, ok)


def invite(page):
    srv = page.current()
    if srv:
        InviteDialog(page, srv).exec()


class ShareCodeDialog(EscDialog):
    """An instance as a code."""

    def __init__(self, win, inst):
        super().__init__(win)
        self.inst = inst
        self.setWindowTitle(_tr("Share “{}” by code").format(inst.name))
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        self.code = CodeBox(_tr("Code"), _tr("It has the Minecraft version and the list of mods, resource packs and shaders that are on Modrinth. Worlds and settings do not go in."), _tr("Make the code"), self.make_code)
        lay.addWidget(self.code)

    def make_code(self):
        i = self.inst

        def work(prog):
            prog.status(_tr("Looking up the mods on Modrinth…"))
            return packcode.make(i.game_dir, i.name, i.mc, i.loader, i.loader_version)
        run_job(self, _tr("Making the code"), work, lambda res: self.code.show_code(res, _tr("To take them along, use “Export modpack (.mrpack)…”.")))


class FromCodeDialog(EscDialog):
    """Paste a code, see what is in it, make the instance."""

    def __init__(self, win, text=""):
        super().__init__(win)
        self.win, self.data, self.found, self.turn = win, None, [], 0
        self.setWindowTitle(_tr("Instance from a code"))
        self.resize(580, 460)
        lay = QVBoxLayout(self)
        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText(_tr("Paste here the code your friend sent. It starts with {}").format(packcode.MARK))
        self.edit.setFixedHeight(76)
        self.view = QTextBrowser()
        self.view.setHtml("<p>" + escape(_tr("What is inside shows up here before anything is downloaded.")) + "</p>")
        lay.addWidget(self.edit)
        lay.addWidget(self.view, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.go = bb.button(QDialogButtonBox.Ok)
        self.go.setText(_tr("Create"))
        self.go.setEnabled(False)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.edit.textChanged.connect(self.look)
        if text:
            self.edit.setPlainText(text)

    def look(self):
        self.turn += 1
        turn, text = self.turn, self.edit.toPlainText()
        self.go.setEnabled(False)
        self.data = None
        if not text.strip():
            return self.view.clear()
        try:
            data = packcode.unpack(text)
        except packcode.BadCode as e:
            return self.view.setHtml("<p>" + escape(str(e)) + "</p>")
        self.show_data(data, "<p>" + escape(_tr("Looking up the mods on Modrinth…")) + "</p>" if data["files"] else "")

        def ok(res):
            if turn != self.turn:
                return
            self.data, (self.found, gone) = data, res
            h = ""
            if self.found:
                h += "<p><b>" + escape(_tr("It downloads {} file(s) from Modrinth:").format(len(self.found))) + "</b><br>" + "<br>".join(escape(t) for _f, _x, t in self.found) + "</p>"
            if gone:
                h += "<p>⚠ " + escape(_tr("{} file(s) do not exist on Modrinth anymore and will be missing.").format(gone)) + "</p>"
            if self.found:
                h += "<p>" + escape(_tr("Mods are programs that run on your computer. Only use codes from people you trust.")) + "</p>"
            self.show_data(data, h)
            self.go.setEnabled(True)

        run_async(lambda: packcode.resolve(data), ok, lambda e: self.show_data(data, "<p>" + escape(err_text(e)) + "</p>") if turn == self.turn else None)

    def show_data(self, d, extra):
        h = f"<h3>{escape(d['name'])}</h3><p>Minecraft {escape(d['mc'])} · {sources.LOADERS[d['loader']]} {escape(d['loader_version'])}</p>"
        if d["join"]:
            h += "<p>" + _tr("Play goes straight into the server <b>{}</b>.").format(escape(d["join"])) + "</p>"
        self.view.setHtml(h + extra)


def from_code(win, text=None):
    if text is None:
        text = QGuiApplication.clipboard().text()
        text = text if packcode.CODE.search(text or "") else ""
    d = FromCodeDialog(win, text)
    if d.exec() and d.data:
        win.run_import(lambda prog: packcode.build(d.data, d.found, prog), _tr("Creating {}").format(d.data["name"]))


def share_code(win):
    i = win.need_instance()
    if i:
        ShareCodeDialog(win, i).exec()
