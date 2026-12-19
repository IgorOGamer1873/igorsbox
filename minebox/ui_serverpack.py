"""Server windows of 2.5.0: modpack for friends (.mrpack in and out) and changing the Minecraft version."""
import json
import time
from pathlib import Path

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialogButtonBox, QFileDialog, QFormLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
                               QPushButton, QSpinBox, QTextBrowser, QVBoxLayout)

from .i18n import _tr
from . import modpacks, servers, serverversion as sv, sources
from .core import Cancelled
from .ui import EscDialog, err_text, run_async
from .ui_extras import buttons, run_job


def muted(text):
    lb = QLabel(text)
    lb.setObjectName("muted")
    lb.setWordWrap(True)
    return lb


def short(names, n=12):
    return ", ".join(names[:n]) + (" …" if len(names) > n else "")


# ---------- .mrpack ----------
class ExportPackDialog(EscDialog):
    def __init__(self, page, srv):
        super().__init__(page)
        self.srv = srv
        self.setWindowTitle(_tr("Modpack for friends"))
        self.setMinimumWidth(520)
        f = QFormLayout(self)
        f.addRow(muted(_tr("Creates a .mrpack with Minecraft {}, {} and the mods players need. Your friends import it in Igor's Box, Prism or the Modrinth App. The world, passwords and server settings never go in.").format(srv.mc, servers.KINDS[srv.kind])))
        self.address = QLineEdit()
        self.address.setPlaceholderText(_tr("e.g. play.example.com:25565 (optional)"))
        f.addRow(_tr("Server address"), self.address)
        f.addRow("", muted(_tr("With an address, the server already shows up in their multiplayer list. Everyone who gets the file can read it.")))
        self.config = QCheckBox(_tr("Include the config folder"))
        self.config.setEnabled(srv.kind in modpacks.SERVER_LOADERS and (srv.dir / "config").is_dir())
        f.addRow("", self.config)
        f.addRow("", muted(_tr("Careful: some mods keep passwords and tokens in config. Look inside before turning this on.")))
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)


def export_pack(page):
    srv = page.current()
    if not srv:
        return
    d = ExportPackDialog(page, srv)
    if not d.exec():
        return
    dst = QFileDialog.getSaveFileName(page, _tr("Modpack for friends"), str(Path.home() / f"{srv.id}.mrpack"), "Modrinth (*.mrpack)")[0]
    if not dst:
        return
    dst = dst if dst.endswith(".mrpack") else dst + ".mrpack"
    address, config = d.address.text(), d.config.isChecked()

    def work(prog):
        prog.status(_tr("Looking up the mods on Modrinth…"))
        return modpacks.export_server_mrpack(srv, dst, address, config)

    def ok(res):
        listed, bundled, left = res
        t = _tr("Saved to {}\n\n{} mod(s) are downloaded from Modrinth.").format(dst, len(listed))
        if bundled:
            t += "\n\n" + _tr("{} file(s) are not on Modrinth and went inside the pack. Check that their authors allow sharing: {}").format(len(bundled), short([p.name for p in bundled]))
        if left:
            t += "\n\n" + _tr("{} server-only mod(s) were left out: {}").format(len(left), short([p.name for p in left]))
        QMessageBox.information(page, _tr("Modpack for friends"), t)

    run_job(page, _tr("Creating the modpack"), work, ok)


class ImportPackDialog(EscDialog):
    def __init__(self, page, idx, mc, kind, lv):
        super().__init__(page)
        self.setWindowTitle(_tr("Server from a modpack"))
        self.setMinimumWidth(480)
        self.used = {s.port for s in page.servers}
        f = QFormLayout(self)
        n = sum(1 for x in idx.get("files", []) if x.get("env", {}).get("server") != "unsupported")
        f.addRow(muted(_tr("Minecraft {} · {} {} · {} file(s) for the server").format(mc, servers.KINDS[kind], lv, n)))
        self.name = QLineEdit(str(idx.get("name") or _tr("My server")))
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        base = int(page.win.settings["server_port"])
        self.port.setValue(next((p for p in range(base, min(base + 100, 65536)) if p not in self.used and servers.port_free(p)), base))
        self.ram = QSpinBox()
        self.ram.setRange(512, 65536)
        self.ram.setSingleStep(512)
        self.ram.setSuffix(" MB")
        self.ram.setValue(max(4096, int(page.win.settings["server_ram"])))
        self.eula = QCheckBox(_tr("I agree to the Minecraft EULA"))
        link = QLabel(_tr("<a href='{}'>Read the Minecraft EULA</a>").format(servers.EULA_URL))
        link.setOpenExternalLinks(True)
        f.addRow(_tr("Name"), self.name)
        f.addRow(_tr("Port"), self.port)
        f.addRow(_tr("Memory"), self.ram)
        f.addRow("", self.eula)
        f.addRow("", link)
        f.addRow("", muted(_tr("Mods are programs that run on your computer. Only import modpacks from people or sites you trust.")))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def accept(self):
        if not self.name.text().strip():
            return
        if self.port.value() in self.used:
            return QMessageBox.warning(self, self.windowTitle(), _tr("Another Igor's Box server already uses that port."))
        super().accept()


def import_pack(page, path=None):
    path = path or QFileDialog.getOpenFileName(page, _tr("Server from a modpack"), str(Path.home()), "Modrinth (*.mrpack)")[0]
    if not path:
        return
    title = _tr("Server from a modpack")
    try:
        idx, mc, kind, lv = modpacks.read_index(path)
    except (KeyError, ValueError, OSError, json.JSONDecodeError) as e:
        return QMessageBox.warning(page, title, _tr("This file is not a valid .mrpack: {}").format(err_text(e)))
    except Exception as e:  # noqa: BLE001
        return QMessageBox.warning(page, title, err_text(e))
    d = ImportPackDialog(page, idx, mc, kind, lv)
    if not d.exec():
        return
    name, port, ram, eula = d.name.text().strip(), d.port.value(), d.ram.value(), d.eula.isChecked()

    def work(prog):
        srv = modpacks.import_server_mrpack(path, name, port, ram, prog)
        try:
            servers.install(srv, page.win.settings["java_path"], prog)
            if eula:
                servers.accept_eula(srv)
        except BaseException:
            srv.delete()
            raise
        return srv

    def ok(srv):
        page.refresh(select=srv.id)
        page.say(_tr("Server “{}” is ready. Press Start.").format(srv.name), 9000)

    run_job(page, _tr("Creating {}").format(name), work, ok)


# ---------- version ----------
def stopped(page, srv, title):
    if page.state_of(srv) != "stopped" or srv.id in page.busy:
        QMessageBox.information(page, title, _tr("Stop the server first."))
        return False
    return True


class ChangeVersionDialog(EscDialog):
    def __init__(self, page, srv):
        super().__init__(page)
        self.page, self.srv, self.releases, self.plan, self.turn = page, srv, [], None, 0
        self.setWindowTitle(_tr("Change the version of “{}”").format(srv.name))
        self.resize(600, 520)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(_tr("Now: Minecraft {} ({})").format(srv.mc, " ".join(x for x in (servers.KINDS[srv.kind], srv.loader_version) if x))))
        self.mc = QComboBox()
        self.mc.currentIndexChanged.connect(lambda _i: self.check_plan())
        lay.addWidget(self.mc)
        self.view = QTextBrowser()
        lay.addWidget(self.view, 1)
        self.upd = QCheckBox(_tr("Update the mods that have the new version"))
        self.off = QCheckBox(_tr("Disable the mods that do not have it (they stay in the folder)"))
        for c in (self.upd, self.off):
            c.setChecked(True)
            c.setVisible(bool(sv.mods_folder(srv)))
            lay.addWidget(c)
        lay.addWidget(muted(_tr("First, the world, mods and settings are copied to the folder version-backups of this server. If something fails, everything goes back by itself.")))
        self.go = QPushButton(_tr("Back up and change"))
        self.go.setEnabled(False)
        self.go.clicked.connect(self.start_change)
        lay.addWidget(self.go)
        self.view.setPlainText(_tr("Loading versions…"))

        def load():
            rel = [v["id"] for v in sources.minecraft_versions() if v["type"] == "release"]
            return rel, sv.versions(srv.kind, rel)

        run_async(load, self.got_versions, lambda e: self.view.setPlainText(err_text(e)))

    def got_versions(self, res):
        self.releases, vs = res
        self.mc.blockSignals(True)
        self.mc.addItems([v for v in vs if v != self.srv.mc])
        self.mc.blockSignals(False)
        self.check_plan()

    def check_plan(self):
        mc = self.mc.currentText()
        self.plan = None
        self.go.setEnabled(False)
        if not mc:
            return self.view.setPlainText(_tr("There is no other version for this server software."))
        self.turn += 1
        turn = self.turn
        self.view.setPlainText(_tr("Checking mods and plugins for Minecraft {}…").format(mc))

        def work():
            return mc, sv.best_loader(self.srv.kind, mc), sv.check_mods(self.srv, mc)

        def ok(res):
            if turn == self.turn:
                self.plan = res
                self.show_plan()
                self.go.setEnabled(True)

        run_async(work, ok, lambda e: self.view.setPlainText(err_text(e)) if turn == self.turn else None)

    def show_plan(self):
        mc, lv, (updates, same, missing) = self.plan
        h = [f"<h3>Minecraft {mc}" + (f" · {servers.KINDS[self.srv.kind]} {lv}" if lv else "") + "</h3>"]
        if sv.is_downgrade(self.srv.mc, mc, self.releases):
            h.append("<p><b>⚠ " + _tr("This is an OLDER version. Minecraft cannot open worlds made in a newer one: the world may break or not open at all. The safe way back is “Go back to a previous version”.") + "</b></p>")
        else:
            h.append("<p>" + _tr("The world is converted the first time the server starts. After that it no longer opens in {}, except through the backup.").format(self.srv.mc) + "</p>")
        if sv.mods_folder(self.srv):
            from html import escape
            for title, names in ((_tr("Will be updated"), [Path(p).name for p in updates]), (_tr("Already work"), same),
                                 (_tr("Not found for this version on Modrinth"), [m.name for m in missing])):
                h.append(f"<p><b>{title} ({len(names)})</b>" + ("<br>" + "<br>".join(escape(n) for n in names) if names else "") + "</p>")
        self.view.setHtml("".join(h))

    def start_change(self):
        mc, lv, _mods = self.plan
        srv, page, title = self.srv, self.page, self.windowTitle()
        if not stopped(page, srv, title):
            return
        if sv.is_downgrade(srv.mc, mc, self.releases) and QMessageBox.warning(
                self, title, _tr("Go to an older version anyway? Your world may not open in {}.").format(mc), QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        upd, off = self.upd.isChecked(), self.off.isChecked()
        page.busy.add(srv.id)

        def ok(res):
            page.busy.discard(srv.id)
            page.refresh(select=srv.id)
            t = _tr("The server is now on Minecraft {}.").format(mc)
            if res["updated"]:
                t += "\n\n" + _tr("{} mod(s) updated.").format(len(res["updated"]))
            if res["disabled"]:
                t += "\n\n" + _tr("Disabled: {}").format(short(res["disabled"]))
            QMessageBox.information(page, title, t + "\n\n" + _tr("The backup is in {}").format(res["snapshot"]))

        def fail(e):
            page.busy.discard(srv.id)
            page.refresh(select=srv.id)
            if isinstance(e, Cancelled):
                return page.say(_tr("Cancelled. The server is as it was."))
            QMessageBox.critical(page, title, _tr("The change failed and the server went back to how it was.\n\n{}").format(err_text(e)))

        self.accept()
        run_job(page, title, lambda prog: sv.change(srv, mc, lv, page.win.settings["java_path"], prog, upd, off), ok, fail)


def change_version(page):
    srv = page.current()
    if srv and stopped(page, srv, _tr("Change version")):
        ChangeVersionDialog(page, srv).exec()


class RevertDialog(EscDialog):
    def __init__(self, page, srv, snaps):
        super().__init__(page)
        self.page, self.srv, self.snaps = page, srv, snaps
        self.setWindowTitle(_tr("Go back to a previous version"))
        self.resize(520, 320)
        lay = QVBoxLayout(self)
        lay.addWidget(muted(_tr("Puts the world, mods, settings and server software back as they were on that day. What you have now is saved first as another entry in this list.")))
        self.list = QListWidget()
        for _p, s, made in snaps:
            self.list.addItem(f"Minecraft {s['mc']}  ·  {servers.KINDS.get(s['kind'], s['kind'])}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(made))}")
        self.list.setCurrentRow(0)
        lay.addWidget(self.list, 1)
        lay.addLayout(buttons((_tr("Go back to this one"), self.start_revert), (_tr("Cancel"), self.reject)))

    def start_revert(self):
        r = self.list.currentRow()
        if r < 0:
            return
        snap, info, _made = self.snaps[r]
        page, srv = self.page, self.srv
        if QMessageBox.question(self, self.windowTitle(), _tr("Go back to Minecraft {}? Everything built in the world after that day stays only in the new backup.").format(info["mc"])) != QMessageBox.Yes:
            return
        page.busy.add(srv.id)

        def end(text):
            page.busy.discard(srv.id)
            page.refresh(select=srv.id)
            page.say(text, 9000)

        def fail(e):
            end(err_text(e))
            if not isinstance(e, Cancelled):
                QMessageBox.critical(page, self.windowTitle(), err_text(e))

        self.accept()
        run_job(page, self.windowTitle(), lambda prog: sv.revert(srv, snap, prog), lambda _: end(_tr("The server is back on Minecraft {}.").format(info["mc"])), fail)


def revert_version(page):
    srv = page.current()
    if not srv or not stopped(page, srv, _tr("Go back to a previous version")):
        return
    snaps = sv.list_snapshots(srv)
    if not snaps:
        return QMessageBox.information(page, _tr("Go back to a previous version"), _tr("There is nothing to go back to: this server never changed version here."))
    RevertDialog(page, srv, snaps).exec()
