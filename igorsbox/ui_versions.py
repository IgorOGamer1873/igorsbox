"""Igor's Box Versions dialog: pick a preset, tick the parts you want, create the instance."""
import subprocess
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
                               QVBoxLayout)

from .i18n import _tr
from . import paths, tune, versions
from .core import Cancelled, Progress
from .ui import EscDialog, ProgressDialog, err_text, run_async, ui_call


class VersionsDialog(EscDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.checks, self.created = win, {}, None
        self.setWindowTitle(_tr("Ready-made versions"))
        self.setMinimumWidth(620)
        lay = QVBoxLayout(self)
        self.preset_list = QListWidget()
        self.preset_list.setMaximumHeight(90)
        for p in versions.PRESETS:
            self.preset_list.addItem(_tr('{}  ·  Minecraft {}').format(p.name, p.mc) if p.mc else _tr('{}  ·  newest Minecraft').format(p.name))
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        self.parts = QVBoxLayout()
        self.warn = QLabel("")
        self.warn.setWordWrap(True)
        self.warn.setObjectName("muted")
        self.name = QLineEdit()
        self.go = QPushButton(_tr('Create instance'))
        self.go.setDefault(True)
        self.go.clicked.connect(self.create)
        self.hz_btn = QPushButton("Horizon…")
        self.hz_btn.setToolTip(_tr('Download or detect the Horizon launcher, manage builds and instances, or remove it.'))
        self.hz_btn.clicked.connect(self.open_horizon)
        note = QLabel(_tr("Horizon (Minecraft rewritten in Rust) is a separate program that follows the newest versions and uses its own .hmod mods, not Fabric. Igor's Box downloads the official Horizon launcher and uses its documented commands; Horizon itself needs your own Minecraft and Microsoft account (set up in its window once)."))
        note.setWordWrap(True)
        note.setObjectName("muted")
        lay.addWidget(QLabel("<b>" + _tr("Presets") + "</b>"))
        lay.addWidget(self.preset_list)
        lay.addWidget(self.summary)
        lay.addLayout(self.parts)
        lay.addWidget(self.warn)
        row = QHBoxLayout()
        row.addWidget(QLabel(_tr('Name:')))
        row.addWidget(self.name, 1)
        row.addWidget(self.go)
        lay.addLayout(row)
        lay.addSpacing(10)
        lay.addWidget(note)
        lay.addWidget(self.hz_btn, 0, Qt.AlignLeft)
        self.preset_list.currentRowChanged.connect(self.pick)
        self.preset_list.setCurrentRow(0)

    def preset(self):
        r = self.preset_list.currentRow()
        return versions.PRESETS[r] if 0 <= r < len(versions.PRESETS) else None

    def pick(self, _row=0):
        p = self.preset()
        while self.parts.count():
            w = self.parts.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.checks = {}
        if not p:
            return
        self.summary.setText(p.summary)
        self.name.setText(f"{p.name} {p.mc}".strip())
        for c in p.components:
            cb = QCheckBox(f"{c.title}  —  {c.note}" if len(c.note) < 70 else c.title)
            cb.setToolTip(c.note)
            cb.setMinimumHeight(24)
            cb.setChecked(c.default)
            self.checks[c.slug] = cb
            self.parts.addWidget(cb)
        self.warn.setText("\n".join("• " + w for w in p.warnings))
        self.layout().activate()
        self.resize(max(self.width(), 680), max(self.height(), self.sizeHint().height()))

    def create(self):
        p = self.preset()
        if not p:
            return
        chosen = {s for s, cb in self.checks.items() if cb.isChecked()}
        cancel = threading.Event()
        dlg = ProgressDialog(self, _tr('Creating {}').format(p.name), cancel)

        def work():
            prog = Progress(lambda t, f: ui_call(lambda: dlg.update_(t, f)), cancel)
            return versions.create_from_preset(p, chosen, self.name.text().strip(), prog)

        def ok(res):
            dlg.accept()
            inst, installed, skipped = res
            self.created = inst
            msg = _tr('Created “{}” with {} component(s).').format(inst.name, len(installed))
            if p.id == "ultimate" and any(k == "unlock" for k, *_r in tune.choices()) and not (self.win.settings["pc_tune"] or {}).get("unlock"):
                self.win.settings["pc_tune"] = {**(self.win.settings["pc_tune"] or {}), "unlock": True}
                self.win.settings.save()
                msg += "\n\n" + _tr("Turned on: {}.").format(_tr("FPS above the monitor"))
            if skipped:
                msg += _tr('\n\nNot installed:\n') + "\n".join(f"• {s}: {r}" for s, r in skipped)
            QMessageBox.information(self, _tr("Ready-made versions"), msg)
            self.win.refresh()
            self.accept()

        def fail(e):
            dlg.accept()
            if not isinstance(e, Cancelled):
                QMessageBox.critical(self, _tr("Ready-made versions"), err_text(e))

        run_async(work, ok, fail)
        dlg.exec()

    def open_horizon(self):
        from .ui_horizon import HorizonDialog
        HorizonDialog(self.win).exec()
