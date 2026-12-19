"""Horizon manager: download or detect the official launcher, list/install/remove builds, create instances."""
import threading

from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget, QMessageBox, QPushButton, QVBoxLayout)

from .i18n import _tr
from . import horizon_runtime as hr
from .core import Progress
from .ui_look import EmptyHint
from .ui import EscDialog, ProgressDialog, err_text, run_async, ui_call


class HorizonDialog(EscDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Horizon")
        self.setMinimumWidth(640)
        hr.set_hint(win.settings["horizon_path"])
        lay = QVBoxLayout(self)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        note = QLabel(_tr("Horizon is Minecraft 26.3 rewritten in Rust. Igor's Box drives the official Horizon launcher through its documented commands; it needs your own Minecraft 26.3 copy and Microsoft account (set up once in Horizon's window). Fabric mods do not run on it."))
        note.setWordWrap(True)
        note.setObjectName("muted")
        self.builds = QListWidget()
        self.builds.setMinimumHeight(100)
        EmptyHint(self.builds, "package", _tr("No build installed"))
        self.builds.setMaximumHeight(110)
        self.insts = QListWidget()
        self.insts.setMinimumHeight(100)
        EmptyHint(self.insts, "rocket", _tr("No Horizon instance yet"))
        self.insts.setMaximumHeight(110)
        self.btn = {}

        def button(key, text, fn, tip=""):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            self.btn[key] = b
            return b

        top = QHBoxLayout()
        for b in (button("get", _tr('Download launcher'), self.get_launcher, _tr("Official launcher from GitHub, SHA256-checked, into Igor's Box's folder.")),
                  button("pick", _tr('Use existing…'), self.pick_existing, _tr("Point Igor's Box at a Horizon launcher you already installed.")),
                  button("open", _tr('Open launcher'), self.open_window, _tr('Sign in and prepare your Minecraft 26.3 files.')),
                  button("refresh", _tr('Refresh'), self.refresh)):
            top.addWidget(b)
        top.addStretch(1)
        row1 = QHBoxLayout()
        for b in (button("install", _tr('Install latest build'), self.install_build),
                  button("remove", _tr('Remove selected build'), self.remove_build, _tr("Runs the launcher's own remove command."))):
            row1.addWidget(b)
        row1.addStretch(1)
        row2 = QHBoxLayout()
        for b in (button("new", _tr('New instance…'), self.new_instance),
                  button("play", _tr('Play Horizon'), self.play)):
            row2.addWidget(b)
        row2.addStretch(1)
        row3 = QHBoxLayout()
        row3.addWidget(button("uninstall", _tr("Remove launcher from Igor's Box"), self.remove_launcher,
                              _tr("Deletes only the launcher program Igor's Box downloaded.")))
        row3.addStretch(1)
        for w in (self.status, note):
            lay.addWidget(w)
        lay.addLayout(top)
        lay.addWidget(QLabel(_tr('<b>Installed builds</b>')))
        lay.addWidget(self.builds)
        lay.addLayout(row1)
        lay.addWidget(QLabel("<b>" + _tr("Instances") + "</b>"))
        lay.addWidget(self.insts)
        lay.addLayout(row2)
        lay.addLayout(row3)
        self.refresh()

    # --- helpers
    def job(self, title, work, done=None):
        cancel = threading.Event()
        dlg = ProgressDialog(self, title, cancel)

        def work_p():
            return work(Progress(lambda t, f: ui_call(lambda: dlg.update_(t, f)), cancel))

        def ok(r):
            dlg.accept()
            self.refresh()
            if done:
                done(r)

        def fail(e):
            dlg.accept()
            self.refresh()
            QMessageBox.critical(self, title, err_text(e))

        run_async(work_p, ok, fail)
        dlg.exec()

    def refresh(self):
        exe = hr.find_launcher()
        if not exe:
            self.status.setText(_tr('Horizon launcher: not found. Download it or point to an existing one.'))
        else:
            kind = _tr("installed by Igor's Box") if hr.is_managed() else _tr("existing install (Igor's Box will not delete it)")
            self.status.setText(_tr('Horizon launcher: {}\n{}').format(kind, exe))
        self.builds.clear()
        self.insts.clear()
        if exe:
            for fn, lst, empty in ((lambda: hr.list_versions(installed=True), self.builds, _tr('(none installed)')),
                                   (hr.list_instances, self.insts, "(none)")):
                try:
                    lines = fn()
                except Exception as e:  # noqa: BLE001
                    lines = [_tr('(could not read: {})').format(str(e)[:120])]
                lst.addItems(lines or [empty])
        have = bool(exe)
        for k in ("open", "install", "remove", "new", "play", "refresh"):
            self.btn[k].setEnabled(have)
        self.btn["uninstall"].setEnabled(hr.is_managed())
        self.btn["get"].setText(_tr('Update launcher') if hr.is_managed() else _tr('Download launcher'))

    # --- actions
    def get_launcher(self):
        self.job(_tr('Horizon launcher'), lambda prog: hr.install_launcher(prog),
                 lambda r: QMessageBox.information(self, "Horizon", _tr('Installed {}.').format(r[0])))

    def pick_existing(self):
        path = QFileDialog.getOpenFileName(self, _tr('Select horizon-launcher'))[0]
        if path:
            self.win.settings["horizon_path"] = path
            self.win.settings.save()
            hr.set_hint(path)
            self.refresh()

    def open_window(self):
        try:
            hr.open_launcher_window()
        except (OSError, RuntimeError) as e:
            QMessageBox.warning(self, "Horizon", err_text(e))

    def install_build(self):
        def work(prog):
            hr.apply_profile()
            return hr.install_version("latest")

        self.job(_tr('Horizon build'), work, lambda r: QMessageBox.information(self, "Horizon", (r or _tr('Done.')).strip()[-600:]))

    def selected(self, lst):
        it = lst.currentItem()
        t = it.text().strip() if it else ""
        return "" if t.startswith("(") else t.lstrip("* ").strip()

    def remove_build(self):
        line = self.selected(self.builds)
        tag = line.split()[0] if line else ""
        if not tag or not hr.TAG_RE.match(tag):
            return QMessageBox.information(self, "Horizon", _tr('Select an installed build first.'))
        if QMessageBox.question(self, _tr('Remove build'), _tr("Remove Horizon build {}?\nThis uses the launcher's own remove command; your worlds are not part of a build.").format(tag)) != QMessageBox.Yes:
            return
        self.job(_tr('Removing build'), lambda prog: hr.remove_version(tag))

    def new_instance(self):
        name, ok = QInputDialog.getText(self, _tr('New Horizon instance'), _tr('Name:'))
        if ok and name.strip():
            try:
                hr.create_instance(name)
            except Exception as e:  # noqa: BLE001
                QMessageBox.warning(self, "Horizon", err_text(e))
            self.refresh()

    def play(self):
        line = self.selected(self.insts)
        try:
            hr.play(instance=line.split()[0] if line else None)
        except (OSError, RuntimeError) as e:
            QMessageBox.warning(self, "Horizon", err_text(e))

    def remove_launcher(self):
        if QMessageBox.question(self, _tr('Remove launcher'), _tr("Delete the Horizon launcher that Igor's Box downloaded?\n\nOnly the launcher program is deleted. Horizon's own data (builds, worlds, accounts) is kept; remove builds first if you want them gone. A launcher you installed yourself is never touched.")) != QMessageBox.Yes:
            return
        try:
            hr.remove_managed_launcher()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Horizon", err_text(e))
        self.refresh()
