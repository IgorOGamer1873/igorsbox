"""Windows to change the version of an instance: choose, see what happens to the mods, change with or without a backup, go back."""
import time
from html import escape
from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPushButton, QTextBrowser, QVBoxLayout

from .i18n import _tr
from . import instversion as iv, serverversion, sources
from .core import Cancelled
from .ui import EscDialog, NewInstanceDialog, err_text, run_async
from .ui_extras import buttons, run_job
from .ui_serverpack import muted, short


def label_of(d):
    """{'mc', 'loader', 'loader_version'} -> Minecraft 1.21.1 · Fabric 0.16.5"""
    ld = d.get("loader") or "vanilla"
    return f"Minecraft {d['mc']} · " + " ".join(x for x in (sources.LOADERS.get(ld, ld), d.get("loader_version") or "") if x)


class PickVersionDialog(NewInstanceDialog):
    """The version list of New Instance, for an instance that already exists."""

    def __init__(self, parent, inst):
        super().__init__(parent)
        self.setWindowTitle(_tr("Change the version of “{}”").format(inst.name))
        self.touched = True  # never fills in the name
        self.easy.setRowVisible(self.name, False)
        self.head.setText(_tr("Which version do you want to change to?"))
        self.ok_btn.setText(_tr("Continue"))
        self.easy.insertRow(0, _tr("Now"), QLabel(label_of({"mc": inst.mc, "loader": inst.loader, "loader_version": inst.loader_version})))
        self.loader.setCurrentIndex(max(0, self.loader.findData(inst.loader)))
        if inst.loader not in self.easy_kind:  # Forge, NeoForge and Quilt live in the complete list
            self.more.setChecked(True)


class ConfirmChangeDialog(EscDialog):
    """Shows what the change does. choice: None (cancel), True (with backup) or False (without)."""

    def __init__(self, parent, inst, target, order):
        super().__init__(parent)
        self.inst, self.target, self.choice, self.plan = inst, target, None, ({}, [], [])
        self.older = serverversion.is_downgrade(inst.mc, target["mc"], order)
        self.setWindowTitle(_tr("Change the version of “{}”").format(inst.name))
        self.resize(620, 500)
        lay = QVBoxLayout(self)
        self.view = QTextBrowser()
        self.upd = QCheckBox(_tr("Update the mods that have the new version"))
        self.off = QCheckBox(_tr("Disable the mods that do not have it (they stay in the folder)"))
        self.ask = QLabel(_tr("Do you want to make a backup before changing?"))
        self.ask.setWordWrap(True)
        self.yes, self.no, cancel = QPushButton(_tr("Back up and change")), QPushButton(_tr("Change without a backup")), QPushButton(_tr("Cancel"))
        self.yes.setDefault(True)
        self.no.setAutoDefault(False)
        cancel.setAutoDefault(False)
        self.yes.clicked.connect(lambda: self.choose(True))
        self.no.clicked.connect(lambda: self.choose(False))
        cancel.clicked.connect(self.reject)
        lay.addWidget(self.view, 1)
        for c in (self.upd, self.off):
            c.setChecked(True)
            c.hide()
            lay.addWidget(c)
        lay.addWidget(self.ask)
        row = QHBoxLayout()
        for b in (self.yes, self.no, cancel):
            row.addWidget(b)
        lay.addLayout(row)
        self.yes.setEnabled(False)
        self.no.setEnabled(False)
        self.view.setPlainText(_tr("Checking the mods for Minecraft {}…").format(target["mc"]))

        def work():
            size, worlds = iv.backup_size(inst), iv.has_worlds(inst)
            try:
                return size, worlds, iv.check_mods(inst, target["mc"], target["loader"]), ""
            except Exception as e:  # noqa: BLE001  (Modrinth offline: the version can still change, the mods stay as they are)
                return size, worlds, ({}, [], []), err_text(e)

        run_async(work, self.ready, lambda e: self.view.setPlainText(err_text(e)))

    def ready(self, res):
        size, self.worlds, self.plan, problem = res
        updates, same, missing = self.plan
        i, h = self.inst, []
        h.append(f"<h3>{escape(label_of({'mc': i.mc, 'loader': i.loader, 'loader_version': i.loader_version}))} → {escape(label_of(self.target))}</h3>")
        if self.worlds and self.older:
            h.append("<p><b>⚠ " + _tr("This is an OLDER version. Minecraft cannot open worlds made in a newer one: they may break or not open at all. Make the backup.") + "</b></p>")
        elif self.worlds and i.mc != self.target["mc"]:
            h.append("<p>" + _tr("Each world is converted the first time you open it. After that it no longer opens in {}, except through the backup.").format(escape(i.mc)) + "</p>")
        if i.java_path:
            h.append("<p>⚠ " + _tr("This instance has its own Java in Settings. If the game does not open, clear that field so the right Java is chosen.") + "</p>")
        if problem:
            h.append("<p>⚠ " + _tr("The mods could not be checked, so they will stay as they are: {}").format(escape(problem)) + "</p>")
        elif self.target["loader"] == "vanilla":
            if (i.game_dir / "mods").is_dir() and any((i.game_dir / "mods").iterdir()):
                h.append("<p>" + _tr("Vanilla does not load mods. Yours stay in the folder for when you go back to a mod loader.") + "</p>")
        else:
            for title, names in ((_tr("Will be updated"), [Path(p).name for p in updates]), (_tr("Already work"), same),
                                 (_tr("Not found for this version on Modrinth"), [m.name for m in missing])):
                if names:
                    h.append(f"<p><b>{title} ({len(names)})</b><br>" + "<br>".join(escape(n) for n in names) + "</p>")
        self.view.setHtml("".join(h))
        self.upd.setVisible(bool(updates))
        self.off.setVisible(bool(missing))
        self.ask.setText(_tr("Do you want to make a backup before changing? It copies worlds, mods and settings (about {} MB) and lets you go back later.").format(
            max(1, size // 1048576)))
        self.yes.setEnabled(True)
        self.no.setEnabled(True)

    def choose(self, with_backup):
        if not with_backup and self.older and self.worlds and QMessageBox.warning(
                self, self.windowTitle(), _tr("Go to an older version without a backup? If a world breaks there is no way to recover it."),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.choice = with_backup
        self.accept()


def closed(win, inst, title):
    """The game cannot be open. Closes the instance's windows too: they hold (and save) the old data."""
    if win.is_running(inst.id):
        QMessageBox.information(win, title, _tr("Close the game first."))
        return False
    for w in list(win.instance_windows):
        if getattr(getattr(w, "inst", None), "id", None) == inst.id:
            w.close()
    return True


def fresh(win, iid):
    """The instance as it is on disk now."""
    win.refresh()
    return next((i for i in win.instances if i.id == iid), None)


def change_version(win, inst=None):
    inst, title = inst or win.need_instance(), _tr("Change version")
    if not inst or not closed(win, inst, title):
        return
    inst = fresh(win, inst.id)
    pick = PickVersionDialog(win, inst)
    if not pick.exec() or not pick.data:
        return
    t = {k: pick.data[k] for k in ("mc", "loader", "loader_version")}
    if all(t[k] == getattr(inst, k) for k in t):
        return QMessageBox.information(win, title, _tr("The instance already is on that version."))
    d = ConfirmChangeDialog(win, inst, t, [v["id"] for v in pick.versions])
    if not d.exec() or d.choice is None or not closed(win, inst, title):
        return
    updates, _same, missing = d.plan

    def ok(res):
        win.refresh()
        text = _tr("“{}” is now on {}. The game files are downloaded the next time you launch it.").format(inst.name, label_of(t))
        if res["updated"]:
            text += "\n\n" + _tr("{} mod(s) updated.").format(len(res["updated"]))
        if res["disabled"]:
            text += "\n\n" + _tr("Disabled: {}").format(short(res["disabled"]))
        if res["backup"]:
            text += "\n\n" + _tr("To undo it: right-click the instance → Go back to a previous version.")
        QMessageBox.information(win, title, text)

    def fail(e):
        win.refresh()
        if isinstance(e, Cancelled):
            return win.statusBar().showMessage(_tr("Cancelled. The instance is as it was."), 6000)
        QMessageBox.critical(win, title, _tr("The change failed and the instance went back to how it was.\n\n{}").format(err_text(e)))

    run_job(win, title, lambda prog: iv.change(inst, t["mc"], t["loader"], t["loader_version"], prog, d.choice,
                                               updates if d.upd.isChecked() else {}, missing if d.off.isChecked() else ()), ok, fail)


class GoBackDialog(EscDialog):
    def __init__(self, win, inst, backups):
        super().__init__(win)
        self.backups, self.chosen = backups, None
        self.setWindowTitle(_tr("Go back to a previous version"))
        self.resize(560, 320)
        lay = QVBoxLayout(self)
        lay.addWidget(muted(_tr("Puts the version, worlds, mods and settings of the instance back as they were on that day. What you have now is saved first as another entry in this list.")))
        self.list = QListWidget()
        for _p, info, made in backups:
            self.list.addItem(f"{label_of(info)}  ·  {time.strftime('%d/%m/%Y %H:%M', time.localtime(made))}")
        self.list.setCurrentRow(0)
        lay.addWidget(self.list, 1)
        lay.addLayout(buttons((_tr("Go back to this one"), self.take), (_tr("Cancel"), self.reject)))

    def take(self):
        r = self.list.currentRow()
        if r >= 0 and QMessageBox.question(self, self.windowTitle(), _tr("Go back to {}? What you built in the worlds after that day stays only in the new backup.").format(
                label_of(self.backups[r][1]))) == QMessageBox.Yes:
            self.chosen = self.backups[r]
            self.accept()


def go_back(win, inst=None):
    inst, title = inst or win.need_instance(), _tr("Go back to a previous version")
    if not inst or not closed(win, inst, title):
        return
    inst = fresh(win, inst.id)
    backups = iv.list_backups(inst)
    if not backups:
        return QMessageBox.information(win, title, _tr("There is nothing to go back to: no version change of this instance made a backup."))
    d = GoBackDialog(win, inst, backups)
    if not d.exec() or not d.chosen:
        return
    snap, info, _made = d.chosen

    def ok(_):
        win.refresh()
        win.statusBar().showMessage(_tr("“{}” is back on {}.").format(inst.name, label_of(info)), 9000)

    def fail(e):
        win.refresh()
        if not isinstance(e, Cancelled):
            QMessageBox.critical(win, title, err_text(e))

    run_job(win, title, lambda prog: iv.revert(inst, snap, prog), ok, fail)
