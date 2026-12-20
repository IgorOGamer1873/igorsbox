"""Prism-style instance window: mods, packs, shaders, worlds, screenshots, log, notes and settings."""
import shutil
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, QSize, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
                               QLineEdit, QListView, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                               QPushButton, QSpinBox, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
                               QInputDialog, QHeaderView)

from .i18n import _tr
from . import gamelog, icons, modfiles, modpacks, modupdates, sources, worldfiles
from .ui import EscDialog, ProgressDialog, instance_icon, run_async, err_text, ui_call
from .ui_extras import DiaryTab, WorldBackupsDialog, explain_log
from .ui_logview import LogView
from .ui_look import EmptyHint, dress_buttons, more, needs_selection, popup, side_nav
from .ui_shell import scrolled

KIND_TITLES = {"mods": "Mods", "resourcepacks": "Resource packs", "shaderpacks": "Shader packs"}
MODRINTH_TYPE = {"mods": "mod", "resourcepacks": "resourcepack", "shaderpacks": "shader"}


def human_size(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


def fmt_time(sec):
    h, m = divmod(int(sec) // 60, 60)
    return f"{h}h {m}m" if h else f"{m}m"


def urls_to_paths(mime):
    return [u.toLocalFile() for u in mime.urls() if u.isLocalFile()]


class DropZone(QLabel):
    """A dashed area that accepts files dragged from the file manager, or a click to browse."""
    dropped = Signal(list)
    clicked = Signal()

    def __init__(self, text):
        super().__init__(text)
        self.setObjectName("drop")
        self.setAlignment(Qt.AlignCenter)
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(40)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.setObjectName("dropActive")
            self.style().unpolish(self)
            self.style().polish(self)

    def dragLeaveEvent(self, e):
        self.setObjectName("drop")
        self.style().unpolish(self)
        self.style().polish(self)

    def dropEvent(self, e):
        self.dragLeaveEvent(e)
        files = urls_to_paths(e.mimeData())
        if files:
            e.acceptProposedAction()
            self.dropped.emit(files)

    def mousePressEvent(self, e):
        self.clicked.emit()


class FilesTab(QWidget):
    """Mods / resource packs / shader packs of one instance."""

    def __init__(self, win, inst, kind, folder_name=None):
        super().__init__()
        self.win, self.inst, self.kind, self.folder_name = win, inst, kind, folder_name
        self.files, self.updates = [], {}
        self.folder = inst.game_dir / (folder_name or kind)
        lay = QVBoxLayout(self)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QTreeWidget.ExtendedSelection)
        self.tree.setHeaderLabels([_tr('Name'), _tr('Version'), _tr('Type'), _tr('Size'), _tr('File')])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.itemChanged.connect(self.toggled)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.menu)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.drop = DropZone(_tr('Drop {} here, or click to add files…').format(KIND_TITLES[kind].lower()))
        self.drop.dropped.connect(self.add)
        self.drop.clicked.connect(self.pick)
        what = {"mods": _tr("Search mods"), "resourcepacks": _tr("Search resource packs"), "shaderpacks": _tr("Search shaders")}[kind]
        if folder_name == "plugins":
            what = _tr("Search plugins")
        self.btn_modrinth = icons.put(QPushButton(what), "search", "on_accent")
        self.btn_modrinth.setDefault(True)
        self.btn_modrinth.clicked.connect(self.browse)
        self.btn_add, self.btn_check, self.btn_update = QPushButton(_tr('Add files…')), QPushButton(_tr('Check for updates')), QPushButton(_tr('Update all'))
        self.btn_toggle, self.btn_remove, self.btn_folder = QPushButton(_tr('Enable / disable')), QPushButton(_tr('Remove')), QPushButton(_tr('Open folder'))
        for b, fn in ((self.btn_add, self.pick), (self.btn_check, self.check), (self.btn_update, self.update_all), (self.btn_toggle, self.toggle_selected),
                      (self.btn_remove, self.remove_selected), (self.btn_folder, self.open_folder)):
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, fn=fn: fn())
        self.btn_update.setEnabled(False)
        self.btn_update.hide()
        self.search = QLineEdit()
        self.search.setPlaceholderText(_tr('Filter…'))
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(90)
        self.search.setMaximumWidth(220)
        self.search.textChanged.connect(self.apply_filter)
        row = QHBoxLayout()
        narrow = not hasattr(inst, "id")  # inside the server page there is less room
        for w in (self.btn_modrinth, self.btn_add, *(() if narrow else (self.btn_check,)), self.btn_update):
            row.addWidget(w)
        row.addStretch()
        row.addWidget(self.search, 1)
        row.addWidget(more(*((self.btn_check, None) if narrow else ()), self.btn_toggle, self.btn_remove, None, self.btn_folder))
        lay.addLayout(row)
        needs_selection(self.tree, self.btn_toggle, self.btn_remove)
        EmptyHint(self.tree, {"mods": "puzzle", "resourcepacks": "palette", "shaderpacks": "sparkles"}[kind], _tr("Nothing installed yet"), _tr("Press the red button to search and install, or drop the files here."))
        self.profiles = None
        if kind == "mods" and hasattr(inst, "id"):  # the server page borrows this tab, and profiles belong to instances
            from .ui_mods import ProfileBar
            self.profiles = ProfileBar(self)
            lay.addWidget(self.profiles)
        lay.addWidget(self.tree, 1)
        lay.addWidget(self.drop)
        lay.addWidget(self.status)
        self.status.setWordWrap(True)
        if kind != "mods" and not narrow:
            self.btn_check.hide()
        dress_buttons(self)
        self.reload()

    def reload(self):
        self.files = modfiles.list_files(self.folder, self.kind)
        self.tree.blockSignals(True)
        self.tree.clear()
        for mf in self.files:
            it = QTreeWidgetItem([mf.name, mf.version, mf.loader or "", human_size(mf.size) if mf.size else "", mf.filename])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked if mf.enabled else Qt.Unchecked)
            it.setData(0, Qt.UserRole, str(mf.path))
            self.tree.addTopLevelItem(it)
        self.tree.blockSignals(False)
        for c in (1, 2, 3):
            self.tree.resizeColumnToContents(c)
        off = sum(1 for f in self.files if not f.enabled)
        self.status.setText(_tr('{} files').format(len(self.files)) + (_tr(', {} disabled').format(off) if off else ""))
        self.apply_filter()
        if self.profiles:
            self.profiles.refresh()

    def apply_filter(self, *_):
        t = self.search.text().lower()
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            it.setHidden(bool(t) and t not in (it.text(0) + it.text(4)).lower())

    def mf_of(self, it):
        p = it.data(0, Qt.UserRole)
        return next((f for f in self.files if str(f.path) == p), None)

    def selected(self):
        return [m for m in (self.mf_of(i) for i in self.tree.selectedItems()) if m]

    def toggled(self, it, col):
        if col != 0:
            return
        mf = self.mf_of(it)
        if not mf:
            return
        try:
            modfiles.set_enabled(mf, it.checkState(0) == Qt.Checked)
        except OSError as e:
            QMessageBox.warning(self, "Igor's Box", err_text(e))
        self.reload()

    def toggle_selected(self):
        sel = self.selected()
        for mf in sel:
            try:
                modfiles.set_enabled(mf, not mf.enabled)
            except OSError as e:
                QMessageBox.warning(self, "Igor's Box", err_text(e))
        self.reload()

    def remove_selected(self):
        sel = self.selected()
        if not sel:
            return
        if QMessageBox.question(self, _tr('Remove'), _tr('Delete {} file(s) from this instance?').format(len(sel))) != QMessageBox.Yes:
            return
        for mf in sel:
            try:
                modfiles.remove(mf)
            except OSError as e:
                QMessageBox.warning(self, "Igor's Box", err_text(e))
        self.reload()

    def pick(self):
        fl = {"mods": _tr('Mods (*.jar)'), "resourcepacks": _tr('Resource packs (*.zip)'), "shaderpacks": _tr('Shader packs (*.zip)')}
        files, _ = QFileDialog.getOpenFileNames(self, _tr('Add {}').format(KIND_TITLES[self.kind].lower()), str(Path.home() / _tr('Downloads')),
                                                fl[self.kind] + ";;" + _tr("All files") + " (*)")
        if files:
            self.add(files)

    def add(self, files):
        modfiles.add_files(files, self.folder)
        self.reload()
        self.status.setText(_tr('Added {} file(s). ').format(len(files)) + self.status.text())

    def open_folder(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))

    def browse(self):
        from .ui import ModsDialog
        ModsDialog(self, self.inst, MODRINTH_TYPE[self.kind], self.folder_name).exec()
        self.reload()

    def menu(self, pos):
        from PySide6.QtWidgets import QMenu
        if not self.tree.itemAt(pos):
            return
        m = QMenu(self)
        m.addAction(_tr('Enable / disable')).triggered.connect(self.toggle_selected)
        m.addAction(_tr('Remove')).triggered.connect(self.remove_selected)
        m.addAction(_tr('Copy file name')).triggered.connect(
            lambda: QGuiApplication.clipboard().setText("\n".join(f.filename for f in self.selected())))
        popup(m, self.tree.mapToGlobal(pos))

    # --- updates (Modrinth by file hash, then CurseForge for what Modrinth does not know)
    def check(self):
        self.btn_check.setEnabled(False)
        self.status.setText(_tr('Checking for updates…'))

        def ok(res):
            self.btn_check.setEnabled(True)
            self.updates = res["updates"]
            for i in range(self.tree.topLevelItemCount()):
                it = self.tree.topLevelItem(i)
                u = self.updates.get(Path(it.data(0, Qt.UserRole)))
                if u:
                    it.setText(1, f"{it.text(1)} → {u.version}")
                    self.tree.resizeColumnToContents(1)
                    it.setToolTip(1, f"{'CurseForge' if u.site == 'curseforge' else 'Modrinth'}: {u.filename}")
            self.btn_update.setEnabled(bool(self.updates))
            self.btn_update.setVisible(bool(self.updates))
            text = _tr('{} update(s) available').format(len(self.updates)) if self.updates else _tr('Everything is up to date.')
            if res["note"]:
                text += "  " + res["note"]
            elif res["unknown"]:
                text += "  " + _tr('Not checked, nobody knows these files: {}.').format(", ".join(res["unknown"][:6]) + ("…" if len(res["unknown"]) > 6 else ""))
            self.status.setText(text)

        def fail(e):
            self.btn_check.setEnabled(True)
            self.status.setText(_tr('Update check failed: ') + err_text(e))

        run_async(modupdates.check, ok, fail, list(self.files), self.inst.mc, self.inst.loader, self.win.settings["curseforge_key"])

    def update_all(self):
        if hasattr(self.inst, "id"):
            if self.win.is_running(self.inst.id):
                return QMessageBox.information(self, _tr('Mods'), _tr('Close the game first.'))
        elif self.inst.busy():
            return QMessageBox.information(self, _tr('Mods'), _tr('Stop the server first.'))
        todo = [(mf, self.updates[mf.path]) for mf in self.files if mf.path in self.updates]
        by_hand = [(mf.name, u.page) for mf, u in todo if not u.url]
        todo = [(mf, u) for mf, u in todo if u.url]
        self.btn_update.setEnabled(False)
        self.status.setText(_tr('Updating {} mod(s)…').format(len(todo)))
        key = self.win.settings["curseforge_key"]

        def work():
            bad = []
            for mf, u in todo:  # one that fails keeps its old file and does not stop the others
                name = mf.name
                try:
                    modupdates.apply(mf, u, key)
                except Exception as e:  # noqa: BLE001
                    bad.append(f"{name}: {err_text(e)}")
            return bad

        def ok(bad):
            self.updates = {}
            self.btn_update.hide()
            self.reload()
            self.status.setText(_tr('{} mod(s) updated.').format(len(todo) - len(bad)))
            if bad:
                QMessageBox.warning(self, _tr('Update all'), _tr('These could not be updated and stay as they were:') + "\n" + "\n".join(bad[:15]))
            if by_hand and QMessageBox.question(self, _tr('Update all'), _tr('The authors of these only allow downloading on the CurseForge site:\n{}\n\nOpen their pages?').format("\n".join(n for n, _p in by_hand))) == QMessageBox.Yes:
                for _n, page in by_hand[:10]:
                    QDesktopServices.openUrl(QUrl(page))

        run_async(work, ok, lambda e: (self.btn_update.setEnabled(True), self.status.setText(_tr('Update failed: ') + err_text(e))))


class WorldsTab(QWidget):
    def __init__(self, win, inst, owner):
        super().__init__()
        self.win, self.inst, self.owner, self.worlds = win, inst, owner, []
        lay = QVBoxLayout(self)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setHeaderLabels([_tr('World'), _tr('Mode'), _tr('Last played'), _tr('Version'), _tr('Size'), _tr('Folder')])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.drop = DropZone(_tr('Drop a world (.zip or folder) here to import it, or click to choose…'))
        self.drop.dropped.connect(self.import_files)
        self.drop.clicked.connect(self.pick)
        b = {}
        for key, text, fn in (("play", _tr('Play this world'), self.play), ("import", _tr('Import world…'), self.pick), ("tools", _tr("Items, map and editing"), self.tools), ("backups", _tr('Backups…'), self.backups), ("export", _tr('Export .zip…'), self.export),
                              ("copy", _tr('Duplicate'), self.duplicate), ("delete", _tr('Delete'), self.delete), ("folder", _tr('Open folder'), self.open_folder)):
            b[key] = QPushButton(text)
            b[key].setAutoDefault(False)
            b[key].clicked.connect(lambda _=False, fn=fn: fn())
        b["play"].setDefault(True)
        row = QHBoxLayout()
        for k in ("play", "tools", "backups", "import"):
            row.addWidget(b[k])
        row.addStretch()
        row.addWidget(more(b["export"], b["copy"], b["delete"], None, b["folder"]))
        needs_selection(self.tree, b["play"], b["tools"], b["backups"], b["export"], b["copy"], b["delete"])
        self.tree.itemDoubleClicked.connect(lambda *_: self.play())
        EmptyHint(self.tree, "globe", _tr("No worlds yet"), _tr("They show up here after you create one in the game. You can also drop a world here to import it."))
        dress_buttons(self)
        for x in b.values():
            x.parent() or x.setParent(self)
        lay.addLayout(row)
        lay.addWidget(self.tree, 1)
        lay.addWidget(self.drop)
        lay.addWidget(self.status)
        self.reload()

    MODES = {0: _tr("Survival"), 1: _tr("Creative"), 2: _tr("Adventure"), 3: _tr("Spectator")}

    def reload(self):
        self.worlds = worldfiles.list_worlds(self.inst.game_dir)
        self.tree.clear()
        for w in self.worlds:
            it = QTreeWidgetItem([w.name + (" (hardcore)" if w.hardcore else ""), self.MODES.get(w.game_mode, "?"),
                                  worldfiles.ago(w.last_played), w.version, human_size(w.size), w.folder])
            self.tree.addTopLevelItem(it)
        for c in range(1, 5):
            self.tree.resizeColumnToContents(c)
        if self.worlds:
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        self.status.setText(_tr('{} world(s)').format(len(self.worlds)))

    def current(self):
        r = self.tree.indexOfTopLevelItem(self.tree.currentItem()) if self.tree.currentItem() else -1
        return self.worlds[r] if r >= 0 else None

    def need(self):
        w = self.current()
        if not w:
            self.status.setText(_tr('Select a world first.'))
        return w

    def tools(self):
        w = self.need()
        if w:
            self.win.worlds.open_path(w.path)
            self.win.raise_()
            self.win.activateWindow()

    def backups(self):
        w = self.need()
        if w:
            WorldBackupsDialog(self, self.win, self.inst, w).exec()
            self.reload()

    def play(self):
        w = self.need()
        if w:
            self.owner.play_world(w.folder)

    def pick(self):
        f = QFileDialog.getOpenFileNames(self, _tr('Import world'), str(Path.home() / _tr('Downloads')), _tr('World zip (*.zip)'))[0]
        if f:
            self.import_files(f)

    def import_files(self, files):
        bad = []
        for f in files:
            try:
                worldfiles.import_world(f, self.inst.game_dir)
            except Exception as e:  # noqa: BLE001
                bad.append(f"{Path(f).name}: {err_text(e)}")
        self.reload()
        if bad:
            QMessageBox.warning(self, _tr('Import world'), "\n".join(bad))

    def export(self):
        w = self.need()
        if not w:
            return
        dst = QFileDialog.getSaveFileName(self, _tr('Export world'), str(Path.home() / f"{w.folder}.zip"), _tr('Zip (*.zip)'))[0]
        if not dst:
            return
        self.status.setText(_tr('Exporting…'))
        run_async(worldfiles.export_world, lambda _: self.status.setText(_tr('Exported to {}').format(dst)),
                  lambda e: self.status.setText(_tr('Export failed: ') + err_text(e)), w.path, dst)

    def duplicate(self):
        w = self.need()
        if w:
            self.status.setText(_tr('Copying…'))
            run_async(worldfiles.duplicate_world, lambda _: (self.reload(), self.status.setText(_tr('Duplicated.'))),
                      lambda e: self.status.setText(_tr('Copy failed: ') + err_text(e)), w.path)

    def delete(self):
        w = self.need()
        if w and QMessageBox.question(self, _tr('Delete world'), _tr('Permanently delete “{}”? This cannot be undone. Consider exporting a backup first.').format(w.name)) == QMessageBox.Yes:
            shutil.rmtree(w.path, ignore_errors=True)
            self.reload()

    def open_folder(self):
        d = self.inst.game_dir / "saves"
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))


class ShotsTab(QWidget):
    def __init__(self, win, inst):
        super().__init__()
        self.inst, self.shots = inst, []
        lay = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.setViewMode(QListView.IconMode)
        self.list.setIconSize(QSize(200, 112))
        self.list.setGridSize(QSize(220, 140))
        self.list.setResizeMode(QListView.Adjust)
        self.list.setMovement(QListView.Static)
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
        self.list.itemDoubleClicked.connect(self.view)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        bs = []
        for text, fn in ((_tr('Open'), self.view), (_tr('Copy image'), self.copy), (_tr('Delete'), self.delete), (_tr('Reload'), self.reload), (_tr('Open folder'), self.open_folder)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            bs.append(b)
        row = QHBoxLayout()
        for b in bs[:3]:
            row.addWidget(b)
        row.addStretch()
        row.addWidget(more(*bs[3:]))
        needs_selection(self.list, *bs[:3])
        EmptyHint(self.list, "image", _tr("No screenshots yet"), _tr("Press F2 in the game to take one."))
        lay.addLayout(row)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.status)
        self.reload()

    def reload(self):
        self.shots = worldfiles.screenshots(self.inst.game_dir)
        self.list.clear()
        for f in self.shots[:200]:
            pm = QPixmap(str(f))
            it = QListWidgetItem(QIcon(pm.scaled(200, 112, Qt.KeepAspectRatio, Qt.SmoothTransformation)), f.stem[:19])
            it.setData(Qt.UserRole, str(f))
            self.list.addItem(it)
        self.status.setText(_tr('{} screenshot(s)').format(len(self.shots)) + (_tr(' (showing the newest 200)') if len(self.shots) > 200 else ""))

    def view(self, *_):
        it = self.list.currentItem()
        if it:
            QDesktopServices.openUrl(QUrl.fromLocalFile(it.data(Qt.UserRole)))

    def copy(self):
        it = self.list.currentItem()
        if it:
            QGuiApplication.clipboard().setPixmap(QPixmap(it.data(Qt.UserRole)))
            self.status.setText(_tr('Image copied to the clipboard.'))

    def delete(self):
        sel = self.list.selectedItems()
        if sel and QMessageBox.question(self, _tr('Delete'), _tr('Delete {} screenshot(s)?').format(len(sel))) == QMessageBox.Yes:
            for it in sel:
                Path(it.data(Qt.UserRole)).unlink(missing_ok=True)
            self.reload()

    def open_folder(self):
        d = self.inst.game_dir / "screenshots"
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))


class LogTab(QWidget):
    def __init__(self, win, inst):
        super().__init__()
        self.inst = inst
        lay = QVBoxLayout(self)
        self.log = LogView(win.settings, inst.id)
        self.source = QComboBox()
        self.source.currentIndexChanged.connect(self.load)
        refresh = QPushButton(_tr('Reload'))
        refresh.clicked.connect(self.fill)
        folder = QPushButton(_tr('Open logs folder'))
        folder.clicked.connect(self.open_folder)
        row = QHBoxLayout()
        row.addWidget(QLabel(_tr('Show:')))
        row.addWidget(self.source, 1)
        why = QPushButton(_tr('Explain this log'))
        why.clicked.connect(self.explain)
        for b in (refresh, folder, why):
            b.setAutoDefault(False)
        row.addWidget(why)
        row.addWidget(more(refresh, folder))
        lay.addLayout(row)
        lay.addWidget(self.log, 1)
        self.raw, self.explained = "", None
        self.sources = []
        self.fill()

    def fill(self, select=None):
        self.source.blockSignals(True)
        self.source.clear()
        self.sources = [(_tr("Last launch (Igor's Box console output)"), None)] + gamelog.list_log_files(self.inst.game_dir)
        for label, p in self.sources:
            self.source.addItem(label, str(p) if p else "")
        if select:
            i = self.source.findData(str(select))
            if i >= 0:
                self.source.setCurrentIndex(i)
        self.source.blockSignals(False)
        self.load()

    def load(self, *_):
        p = self.source.currentData()
        try:
            text = gamelog.read_text(p) if p else gamelog.load_launch_log(self.inst.id)
        except Exception as e:  # noqa: BLE001
            text = _tr('Could not read the file: {}').format(err_text(e))
        self.raw = text or ""
        self.log.set_text(text or _tr("Nothing here yet. Play once and the log shows up."))

    def explain(self):
        self.explained = explain_log(self, self.raw[-1_500_000:], None, self.inst.max_mem)

    def open_folder(self):
        d = self.inst.game_dir / "logs"
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))


class NotesTab(QWidget):
    def __init__(self, win, inst):
        super().__init__()
        self.inst = inst
        lay = QVBoxLayout(self)
        self.text = QPlainTextEdit(inst.notes)
        self.text.setPlaceholderText(_tr('Notes about this instance (mod list, server addresses, to-dos…)'))
        lay.addWidget(self.text)

    def commit(self):
        if self.text.toPlainText() != self.inst.notes:
            self.inst.notes = self.text.toPlainText()
            self.inst.save()


class SettingsTab(QWidget):
    """Per-instance settings. Empty / 0 / 'Default' means: use the global setting."""

    def __init__(self, win, inst, owner):
        super().__init__()
        self.win, self.inst, self.owner = win, inst, owner
        lay = QVBoxLayout(self)
        g1 = QGroupBox(_tr('General'))
        f1 = QFormLayout(g1)
        self.name = QLineEdit(inst.name)
        self.group = QComboBox()
        self.group.setEditable(True)
        groups = sorted({i.group for i in win.instances if i.group})
        self.group.addItems([""] + groups)
        self.group.setCurrentText(inst.group)
        self.icon = QLineEdit(inst.icon)
        self.icon.setPlaceholderText(_tr("Default (Igor's Box icon)"))
        pick = QPushButton(_tr('Choose image…'))
        pick.clicked.connect(self.pick_icon)
        ir = QHBoxLayout()
        ir.addWidget(self.icon, 1)
        ir.addWidget(pick)
        info = QLabel(_tr('{} • Minecraft {}').format(sources.LOADERS[inst.loader], inst.mc) +
                      (f" • {inst.loader_version}" if inst.loader_version else "") +
                      _tr('  •  Played {}').format(fmt_time(inst.play_seconds)))
        info.setObjectName("muted")
        ver, back = QPushButton(_tr('Change version…')), QPushButton(_tr('Go back to a previous version…'))
        ver.clicked.connect(lambda: self.version_job("change_version"))
        back.clicked.connect(lambda: self.version_job("go_back"))
        vr = QHBoxLayout()
        vr.addWidget(ver)
        vr.addWidget(back)
        vr.addStretch()
        f1.addRow("", info)
        f1.addRow(_tr('Version'), vr)
        f1.addRow(_tr('Name'), self.name)
        f1.addRow(_tr('Group'), self.group)
        f1.addRow(_tr('Icon'), ir)
        g2 = QGroupBox(_tr('Java and memory (leave on Default to use the global settings)'))
        f2 = QFormLayout(g2)
        self.java = QLineEdit(inst.java_path)
        self.java.setPlaceholderText(_tr('Default'))
        jb = QPushButton(_tr('Browse…'))
        jb.clicked.connect(lambda: self.java.setText(QFileDialog.getOpenFileName(self, _tr('Select java'))[0] or self.java.text()))
        jr = QHBoxLayout()
        jr.addWidget(self.java, 1)
        jr.addWidget(jb)
        self.mn, self.mx = QSpinBox(), QSpinBox()
        for sp, val in ((self.mn, inst.min_mem), (self.mx, inst.max_mem)):
            sp.setRange(0, 131072)
            sp.setSingleStep(256)
            sp.setSpecialValueText(_tr('Default'))
            sp.setSuffix(" MB")
            sp.setValue(val)
        self.jvm = QLineEdit(inst.jvm_args)
        self.jvm.setPlaceholderText(_tr('Added after the global JVM arguments'))
        f2.addRow("Java", jr)
        f2.addRow(_tr('Min memory'), self.mn)
        f2.addRow(_tr('Max memory'), self.mx)
        f2.addRow(_tr('JVM arguments'), self.jvm)
        g3 = QGroupBox(_tr('Game window and launch'))
        f3 = QFormLayout(g3)
        self.w, self.h = QSpinBox(), QSpinBox()
        for sp, val in ((self.w, inst.win_w), (self.h, inst.win_h)):
            sp.setRange(0, 16384)
            sp.setSpecialValueText(_tr('Default'))
            sp.setSuffix(" px")
            sp.setValue(val)
        self.full = QCheckBox(_tr('Start in fullscreen'))
        self.full.setChecked(inst.fullscreen)
        self.args = QLineEdit(inst.game_args)
        self.args.setPlaceholderText(_tr('Extra game arguments'))
        self.server = QLineEdit(inst.join_server)
        self.server.setPlaceholderText(_tr('Join a server on launch, e.g. play.example.com:25565 (empty = off)'))
        f3.addRow(_tr('Width'), self.w)
        f3.addRow(_tr('Height'), self.h)
        f3.addRow("", self.full)
        f3.addRow(_tr('Game arguments'), self.args)
        f3.addRow(_tr('Auto-join server'), self.server)
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 6, 0)
        for g in (g1, g2, g3):
            il.addWidget(g)
        il.addStretch()
        lay.addWidget(scrolled(inner), 1)
        row = QHBoxLayout()
        save = QPushButton(_tr('Save settings'))
        save.setDefault(True)
        save.clicked.connect(self.save)
        self.msg = QLabel("")
        self.msg.setObjectName("muted")
        row.addWidget(save)
        row.addWidget(self.msg, 1)
        lay.addLayout(row)

    def version_job(self, name):
        """Runs after this window closes by itself (it holds the old data)."""
        from PySide6.QtCore import QTimer
        from . import ui_instversion
        win, inst = self.win, self.inst
        QTimer.singleShot(0, win, lambda: getattr(ui_instversion, name)(win, inst))

    def pick_icon(self):
        f = QFileDialog.getOpenFileName(self, _tr('Instance icon'), str(Path.home()), _tr('Images (*.png *.jpg *.jpeg *.svg)'))[0]
        if f:
            dst = self.inst.dir / ("icon" + Path(f).suffix.lower())
            try:
                shutil.copyfile(f, dst)
                self.icon.setText(str(dst))
            except OSError as e:
                QMessageBox.warning(self, "Igor's Box", err_text(e))

    def save(self):
        i = self.inst
        i.name = self.name.text().strip() or i.name
        i.group, i.icon = self.group.currentText().strip(), self.icon.text().strip()
        i.java_path, i.min_mem, i.max_mem = self.java.text().strip(), self.mn.value(), self.mx.value()
        i.jvm_args, i.win_w, i.win_h = self.jvm.text().strip(), self.w.value(), self.h.value()
        i.fullscreen, i.game_args, i.join_server = self.full.isChecked(), self.args.text().strip(), self.server.text().strip()
        i.save()
        self.msg.setText(_tr('Saved.'))
        self.owner.setWindowTitle(_tr("{} — Igor's Box").format(i.name))
        self.win.refresh()


class InstanceWindow(QDialog):
    """Non-modal window for one instance. Drop files anywhere on it."""

    def __init__(self, win, inst, start_tab=None):
        super().__init__(win)
        self.win, self.inst = win, inst
        QShortcut(QKeySequence(Qt.Key_Escape), self).activated.connect(self.close)
        self.setWindowTitle(_tr("{} — Igor's Box").format(inst.name))
        self.resize(960, 640)
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        head = QHBoxLayout()
        pic, title, sub = QLabel(), QLabel(inst.name), QLabel(f"{sources.LOADERS[inst.loader]} {inst.mc}")
        pic.setPixmap(instance_icon(inst.loader, inst.icon).pixmap(44, 44))
        title.setObjectName("title")
        title.setTextFormat(Qt.PlainText)
        sub.setObjectName("muted")
        self.play = icons.put(QPushButton(_tr("Play")), "play", "on_accent")
        self.play.setObjectName("big")
        self.play.setDefault(True)
        self.play.setMinimumWidth(130)
        self.play.clicked.connect(lambda: win.launch(inst))
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(title)
        names.addWidget(sub)
        head.setSpacing(12)
        head.addWidget(pic)
        head.addLayout(names)
        head.addStretch()
        head.addWidget(self.play)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(12)
        lay.addLayout(head)
        self.tabs = QTabWidget()
        self.mods = FilesTab(win, inst, "mods")
        self.res = FilesTab(win, inst, "resourcepacks")
        self.shaders = FilesTab(win, inst, "shaderpacks")
        self.worlds = WorldsTab(win, inst, self)
        self.shots = ShotsTab(win, inst)
        self.diary = DiaryTab(win, self.diary_source)
        self.logtab = LogTab(win, inst)
        self.notes = NotesTab(win, inst)
        self.set = SettingsTab(win, inst, self)
        pages = [(self.mods, _tr('Mods'), "puzzle")] if inst.loader != "vanilla" else []
        pages += [(self.worlds, _tr('Worlds'), "globe"), (self.res, _tr('Resource packs'), "palette"), (self.shaders, _tr('Shader packs'), "sparkles"), (self.shots, _tr('Screenshots'), "image"), (self.diary, _tr('Diary'), "book-open"),
                  (self.notes, _tr('Notes'), "notebook-pen"), (self.logtab, _tr('Log'), "scroll-text"), (self.set, _tr('Settings'), "settings")]
        for w, text, _icon in pages:
            self.tabs.addTab(w, text)
        self.nav = side_nav(self.tabs, [p[2] for p in pages])
        body = QHBoxLayout()
        body.addWidget(self.nav)
        body.addWidget(self.tabs, 1)
        lay.addLayout(body, 1)
        dress_buttons(self)
        if start_tab:
            self.go(start_tab)

    def diary_source(self):
        ws = [(w.name if w.name == w.folder else f"{w.name} ({w.folder})", w.path, w.folder) for w in worldfiles.list_worlds(self.inst.game_dir)]
        return ws, [self.inst.game_dir], self.inst.id

    def go(self, name):
        w = {"mods": self.mods, "resourcepacks": self.res, "shaderpacks": self.shaders, "worlds": self.worlds,
             "log": self.logtab, "diary": self.diary, "screenshots": self.shots, "notes": self.notes, "settings": self.set}.get(name)
        if w is not None and self.tabs.indexOf(w) >= 0:
            self.tabs.setCurrentWidget(w)

    def play_world(self, folder):
        self.win.launch(self.inst, world=folder)

    # --- drag and drop anywhere
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = urls_to_paths(e.mimeData())
        if not files:
            return
        e.acceptProposedAction()
        self.route(files)

    def route(self, files):
        groups, unknown = {}, []
        for f in files:
            k = modfiles.classify(f)
            if k == "unknown":
                unknown.append(f)
            else:
                groups.setdefault(k, []).append(f)
        msgs = []
        if "mods" in groups:
            if self.inst.loader == "vanilla":
                msgs.append(_tr('Mods need Fabric, Forge, NeoForge or Quilt; this instance is Vanilla.'))
            else:
                self.mods.add(groups["mods"])
                self.go("mods")
        if "resourcepacks" in groups:
            self.res.add(groups["resourcepacks"])
            self.go("resourcepacks")
        if "shaderpacks" in groups:
            self.shaders.add(groups["shaderpacks"])
            self.go("shaderpacks")
        if "world" in groups:
            self.worlds.import_files(groups["world"])
            self.go("worlds")
        if "datapack" in groups:
            ws = worldfiles.list_worlds(self.inst.game_dir)
            if not ws:
                msgs.append(_tr('Datapacks go into a world; create or import a world first.'))
            else:
                names = [w.name for w in ws]
                name, ok = QInputDialog.getItem(self, _tr('Install datapack'), _tr('Install into which world?'), names, 0, False)
                if ok:
                    dst = ws[names.index(name)].path / "datapacks"
                    modfiles.add_files(groups["datapack"], dst)
                    msgs.append(_tr('Datapack installed into “{}”.').format(name))
        if "modpack" in groups:
            msgs.append(_tr('A modpack creates a new instance. Close this window and use Add Instance → Import modpack.'))
        for f in unknown:
            msgs.append(_tr("Don't know what “{}” is, so I did not copy it. Use the Add files… button of the right tab.").format(Path(f).name))
        if msgs:
            QMessageBox.information(self, "Igor's Box", "\n".join(msgs))

    def closeEvent(self, e):
        self.notes.commit()
        self.win.instance_windows = [w for w in getattr(self.win, "instance_windows", []) if w is not self]
        super().closeEvent(e)
