"""Apps page: every program on this PC, apps run inside Igor's Box, installs (AppImage, Flatpak, .exe) and Games."""
import os
from pathlib import Path

import time

from PySide6.QtCore import QProcess, QProcessEnvironment, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QIcon, QWindow
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QDialogButtonBox, QFormLayout, QPushButton, QStackedWidget, QTabWidget, QVBoxLayout, QWidget)

from .i18n import _tr
from . import apps, paths, xembed
from .ui import EscDialog, err_text, run_async
from .ui_shell import scrolled
from .ui_look import EmptyHint, dress_buttons, head, more, popup, tab_icons
from .ui_games import GamesPage, letter_icon

MAX_LOG = 400_000


def app_icon(a):
    if a.icon:
        if os.path.isabs(a.icon) and os.path.exists(a.icon):
            ic = QIcon(a.icon)
            if not ic.isNull():
                return ic
        ic = QIcon.fromTheme(a.icon)
        if not ic.isNull():
            return ic
    return letter_icon(a.name)


class RunItem:
    def __init__(self, name, proc, gui=False):
        self.name, self.proc, self.log, self.code = name, proc, "", None
        self.gui, self.container, self.wid, self.watcher, self.timer = gui, None, 0, None, None
        self.hints, self.deadline, self.show_log, self.closing = set(), 0.0, False, False


class AppsPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.all, self.loaded, self.runs = [], False, []
        self.embedded_ids, self.embed_timeout = set(), 25.0
        self.games = GamesPage(win)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.build_apps_tab(), _tr('Apps'))
        self.tabs.addTab(self.games, _tr('Games'))
        self.tabs.addTab(scrolled(self.build_install_tab()), _tr('Install'))
        self.tabs.addTab(self.build_running_tab(), _tr('Running'))
        self.tabs.currentChanged.connect(self.tab_changed)
        tab_icons(self.tabs, "layout-grid", "gamepad-2", "download", "play")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 12)
        lay.addWidget(head("layout-grid", _tr("Apps and games"), _tr("Open any program on this PC, run it inside Igor's Box, or install new ones.")))
        lay.addWidget(self.tabs, 1)
        dress_buttons(self)
        self.setAcceptDrops(True)

    # ----- apps tab -----
    def build_apps_tab(self):
        w = QWidget()
        self.search = QLineEdit()
        self.search.setPlaceholderText(_tr('Search apps…'))
        self.search.textChanged.connect(self.fill)
        self.source = QComboBox()
        for label, key in ((_tr('All'), "all"), (_tr('System'), "system"), (_tr('Flatpak'), "flatpak"),
                           (_tr('AppImage'), "appimage"), (_tr('Mine'), "user"), (_tr('Windows'), "windows")):
            self.source.addItem(label, key)
        self.source.currentIndexChanged.connect(self.fill)
        self.show_hidden = QCheckBox(_tr('Show hidden'))
        self.show_hidden.toggled.connect(self.fill)
        self.list = QListWidget()
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.app_menu)
        self.list.setIconSize(QSize(40, 40))
        self.list.setSpacing(1)
        self.list.itemDoubleClicked.connect(lambda _i: self.open_app())
        self.list.currentRowChanged.connect(self.update_buttons)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.b_open = QPushButton(_tr('Open'))
        self.b_open.setDefault(True)
        self.b_open.clicked.connect(self.open_app)
        self.b_embed = QPushButton(_tr("Run in Igor's Box"))
        self.b_embed.clicked.connect(self.run_embedded)
        self.b_inapp = QPushButton(_tr('Run command with output'))
        self.b_inapp.clicked.connect(self.run_in_app)
        b_refresh = QPushButton(_tr('Refresh'))
        b_refresh.clicked.connect(self.load)
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(self.source)
        top.addWidget(self.show_hidden)
        self.b_fav = QPushButton(_tr('Favorite'))
        self.b_fav.clicked.connect(self.toggle_fav)
        self.b_hide = QPushButton(_tr('Hide'))
        self.b_hide.clicked.connect(self.toggle_hidden)
        self.b_details = QPushButton(_tr('Details…'))
        self.b_details.clicked.connect(self.show_details)
        self.b_opts = QPushButton(_tr('Launch options…'))
        self.b_opts.clicked.connect(self.edit_options)
        self.b_uninstall = QPushButton(_tr('Uninstall…'))
        self.b_uninstall.clicked.connect(self.uninstall_app)
        bar = QHBoxLayout()
        bar.addWidget(self.b_open)
        bar.addWidget(self.b_embed)
        bar.addWidget(self.status, 1)
        bar.addWidget(more(self.b_fav, self.b_hide, self.b_details, self.b_opts, None, self.b_inapp, b_refresh, None, self.b_uninstall))
        EmptyHint(self.list, "layout-grid", _tr("No program found"), _tr("Try another word or another filter."))
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.addLayout(top)
        lay.addWidget(self.list, 1)
        lay.addLayout(bar)
        self.update_buttons()
        return w

    def on_show(self):
        if self.tabs.currentIndex() == 1:
            self.games.on_show()
        if not self.loaded:
            self.load()
        self.refresh_installed()

    def tab_changed(self, i):
        if i == 1:
            self.games.on_show()
        elif i == 2:
            self.refresh_installed()

    def show_games(self):
        self.tabs.setCurrentIndex(1)

    def load(self):
        self.loaded = True
        self.status.setText(_tr('Looking for programs…'))
        run_async(apps.scan, self.loaded_apps, lambda e: self.status.setText(err_text(e)))

    def loaded_apps(self, found):
        self.all = found
        self.fill()

    def fill(self):
        q = self.search.text().strip().lower()
        key = self.source.currentData()
        self.rows = [a for a in self.all if (key == "all" or a.source == key) and (self.show_hidden.isChecked() or not a.hidden)
                     and (not q or q in a.name.lower() or q in a.comment.lower() or q in a.exec.lower())]
        self.list.clear()
        for a in self.rows:
            title = ("★ " if a.fav else "") + a.name + ("  (" + _tr("hidden") + ")" if a.hidden else "")
            it = QListWidgetItem(app_icon(a), title + (f"\n{a.comment}" if a.comment else ""))
            it.setToolTip(a.exec or a.file)
            self.list.addItem(it)
        self.status.setText(_tr("{} app(s)").format(len(self.rows)))
        if self.rows:
            self.list.setCurrentRow(0)
        self.update_buttons()

    def current(self):
        r = self.list.currentRow()
        return self.rows[r] if 0 <= r < len(getattr(self, "rows", [])) else None

    def update_buttons(self, _=None):
        a = self.current()
        self.b_open.setEnabled(a is not None)
        ok = a is not None and a.source != "windows" and not paths.IS_WIN
        self.b_inapp.setEnabled(ok)
        self.b_embed.setEnabled(ok)
        for b in (self.b_fav, self.b_hide, self.b_details, self.b_opts, self.b_uninstall):
            b.setEnabled(a is not None)
        self.b_opts.setEnabled(ok)
        self.b_fav.setText(_tr('Remove favorite') if a and a.fav else _tr('Favorite'))
        self.b_hide.setText(_tr('Unhide') if a and a.hidden else _tr('Hide'))
        self.b_open.setToolTip(_tr('Opens the program in its own window, like any other app.'))
        self.b_embed.setToolTip(_tr("Shows the program's window inside Igor's Box (Linux, X11 or XWayland).") if not paths.IS_WIN
                                else _tr("Running apps inside Igor's Box is only available on Linux for now."))
        self.b_inapp.setToolTip(_tr("Runs the program's command as a managed process and shows what it prints. Its own window opens as usual.") if not paths.IS_WIN
                                else _tr("Windows shortcuts can only be opened normally."))

    def open_app(self):
        a = self.current()
        if not a:
            return
        try:
            apps.launch(a)
            self.status.setText(_tr('Started {}.').format(a.name))
        except (RuntimeError, OSError) as e:
            QMessageBox.warning(self, _tr('Apps'), err_text(e))

    def run_in_app(self):
        a = self.current()
        if not a:
            return
        try:
            argv, cwd = apps.entry_command(a, in_app=True)
        except RuntimeError as e:
            return QMessageBox.warning(self, _tr('Apps'), err_text(e))
        apps.bump(a.id)
        self.start_run(a.name, argv, cwd, apps.entry_env(a) or None)

    # ----- manage -----
    def app_menu(self, pos):
        a = self.current()
        if not a:
            return
        m = QMenu(self)
        m.addAction(_tr('Open'), self.open_app)
        m.addAction(_tr("Run in Igor's Box"), self.run_embedded)
        m.addAction(_tr('Run command with output'), self.run_in_app)
        m.addSeparator()
        m.addAction(self.b_fav.text(), self.toggle_fav)
        m.addAction(self.b_hide.text(), self.toggle_hidden)
        m.addAction(_tr('Details…'), self.show_details)
        m.addAction(_tr('Launch options…'), self.edit_options)
        m.addSeparator()
        m.addAction(_tr('Uninstall…'), self.uninstall_app)
        popup(m, self.list.viewport().mapToGlobal(pos))

    def keep_selection(self, app_id):
        for i, a in enumerate(self.rows):
            if a.id == app_id:
                self.list.setCurrentRow(i)
                return

    def reload_keep(self, app_id):
        run_async(apps.scan, lambda found: (self.loaded_apps(found), self.keep_selection(app_id)))

    def toggle_fav(self):
        a = self.current()
        if a:
            apps.set_flag(a.id, "favorites", not a.fav)
            self.reload_keep(a.id)

    def toggle_hidden(self):
        a = self.current()
        if a:
            apps.set_flag(a.id, "hidden", not a.hidden)
            self.reload_keep(a.id)

    def details_text(self, a):
        mgr, pkg = ("", "")
        if a.source == "system" and a.file and not paths.IS_WIN:
            mgr, pkg = apps.owner_package(a.file)
        src = {"system": _tr('System'), "user": _tr('Mine'), "flatpak": _tr('Flatpak'), "appimage": _tr('AppImage'), "windows": _tr('Windows')}.get(a.source, a.source)
        lines = [(_tr('Name'), a.name), (_tr('Source'), src), (_tr('File'), a.file), (_tr('Command'), a.exec),
                 (_tr('Categories'), ", ".join(a.categories)), (_tr('Comment'), a.comment), (_tr('Times opened here'), str(a.uses))]
        if pkg:
            lines.append((_tr('Package'), f"{pkg} ({mgr})"))
        if a.args or a.env:
            lines.append((_tr('Launch options'), f"{a.args}  {a.env}".strip()))
        return "\n".join(f"{k}: {v}" for k, v in lines if v)

    def show_details(self):
        a = self.current()
        if not a:
            return
        d = EscDialog(self)
        d.setWindowTitle(a.name)
        d.resize(560, 320)
        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setPlainText(self.details_text(a))
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(d.reject)
        lay = QVBoxLayout(d)
        lay.addWidget(box)
        lay.addWidget(bb)
        d.exec()

    def edit_options(self):
        a = self.current()
        if not a:
            return
        d = EscDialog(self)
        d.setWindowTitle(_tr('Launch options') + " — " + a.name)
        args, env = QLineEdit(a.args), QLineEdit(a.env)
        args.setPlaceholderText(_tr('--flag value "another one"'))
        env.setPlaceholderText(_tr('NAME=value NAME2=value'))
        note = QLabel(_tr("Used when Igor's Box starts this app (Open, Run in Igor's Box, Run command). Leave both empty to go back to the default."))
        note.setObjectName("muted")
        note.setWordWrap(True)
        form = QFormLayout()
        form.addRow(_tr('Extra arguments'), args)
        form.addRow(_tr('Environment variables'), env)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        lay = QVBoxLayout(d)
        lay.addWidget(note)
        lay.addLayout(form)
        lay.addWidget(bb)
        if d.exec() == d.Accepted:
            apps.set_options(a.id, args.text(), env.text())
            self.reload_keep(a.id)

    def uninstall_app(self):
        a = self.current()
        if not a:
            return
        plan = apps.uninstall_plan(a)
        kind = plan["kind"]
        if kind == "windows":
            if QMessageBox.question(self, _tr('Uninstall'), _tr("Windows removes programs from Settings → Apps. Open it now?")) == QMessageBox.Yes:
                try:
                    os.startfile("ms-settings:appsfeatures")  # noqa: S606
                except (OSError, AttributeError) as e:
                    QMessageBox.warning(self, _tr('Uninstall'), err_text(e))
            return
        if kind == "package":
            return self.show_package_command(a, plan)
        if kind == "none":
            return QMessageBox.information(self, _tr('Uninstall'), _tr("Igor's Box could not find out how this program was installed, so it will not remove it. Use the tool you installed it with."))
        if kind == "menu":
            ask = _tr("Remove “{}” from the app menu?\nOnly the menu entry is deleted; the program itself stays on your PC.").format(a.name)
        elif kind == "appimage":
            ask = _tr("Uninstall “{}”?\nIts copy, menu entry and icon are deleted. Your original download is not touched.").format(a.name)
        else:
            scope = _tr("for all users (you may be asked for your password)") if plan["scope"] == "--system" else _tr("for your user")
            ask = _tr("Uninstall the Flatpak “{}” {}?").format(a.name, scope)
        if QMessageBox.question(self, _tr('Uninstall'), ask, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            if kind == "menu":
                apps.remove_menu_entry(a)
                self.status.setText(_tr('Removed from the menu: {}').format(a.name))
                self.load()
            elif kind == "appimage":
                gone = apps.remove_appimage(plan["rec_id"])
                self.status.setText(_tr('Removed {} file(s).').format(len(gone)))
                self.refresh_installed()
                self.load()
            else:
                data = QMessageBox.question(self, _tr('Uninstall'), _tr("Also delete the saved data of “{}” (settings, saves)?").format(a.name), QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes
                cmd = apps.flatpak_uninstall_cmd(plan, data)
                it = self.start_run(_tr("Uninstall {}").format(a.name), cmd, switch=True)
                it.proc.finished.connect(lambda code, _s: self.load())
        except (RuntimeError, OSError) as e:
            QMessageBox.warning(self, _tr('Uninstall'), err_text(e))

    def show_package_command(self, a, plan):
        d = EscDialog(self)
        d.setWindowTitle(_tr('Uninstall') + " — " + a.name)
        d.resize(560, 220)
        info = QLabel(_tr("“{}” belongs to the system package “{}”. Igor's Box does not remove system packages (it needs administrator rights and can take other software with it). Run this in a terminal if you are sure:").format(a.name, plan["package"]))
        info.setWordWrap(True)
        cmd = QLineEdit(plan["command"])
        cmd.setReadOnly(True)
        copy = QPushButton(_tr('Copy command'))
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(plan["command"]))
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(d.reject)
        lay = QVBoxLayout(d)
        lay.addWidget(info)
        lay.addWidget(cmd)
        lay.addWidget(copy)
        lay.addWidget(bb)
        d.exec()

    # ----- running tab -----
    def build_running_tab(self):
        w = QWidget()
        self.run_list = QListWidget()
        EmptyHint(self.run_list, "play", _tr("Nothing running"))
        self.run_list.setMaximumWidth(260)
        self.run_list.currentRowChanged.connect(self.show_run_log)
        self.run_log = QPlainTextEdit()
        self.run_log.setReadOnly(True)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.run_log)
        self.b_toggle = QPushButton(_tr('Show output'))
        self.b_toggle.clicked.connect(self.toggle_log)
        self.b_toggle.setEnabled(False)
        self.b_stop = QPushButton(_tr('Stop'))
        self.b_stop.clicked.connect(self.stop_run)
        self.b_clear = QPushButton(_tr('Clear finished'))
        self.b_clear.clicked.connect(self.clear_runs)
        info = QLabel(_tr("Programs started with “Run in Igor's Box” or from Install show up here with their output. Closing Igor's Box closes them."))
        info.setObjectName("muted")
        info.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.run_list)
        row.addWidget(self.stack, 1)
        bar = QHBoxLayout()
        bar.addWidget(self.b_stop)
        bar.addWidget(self.b_toggle)
        bar.addWidget(self.b_clear)
        bar.addStretch(1)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.addWidget(info)
        lay.addLayout(row, 1)
        lay.addLayout(bar)
        return w

    def start_run(self, name, argv, cwd="", env=None, switch=True, gui=False):
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        if cwd:
            proc.setWorkingDirectory(cwd)
        if env:
            e = QProcessEnvironment.systemEnvironment()
            for k, v in env.items():
                e.remove(k) if v is None else e.insert(k, v)
            proc.setProcessEnvironment(e)
        item = RunItem(name, proc, gui)
        self.runs.append(item)
        proc.readyReadStandardOutput.connect(lambda it=item: self.run_output(it))
        proc.finished.connect(lambda code, _st, it=item: self.run_ended(it, code))
        proc.errorOccurred.connect(lambda err, it=item: self.run_error(it, err))
        self.refresh_runs()
        self.run_list.setCurrentRow(len(self.runs) - 1)
        if switch:
            self.tabs.setCurrentIndex(3)
        proc.start(argv[0], argv[1:])
        return item

    def run_output(self, it):
        it.log = (it.log + bytes(it.proc.readAllStandardOutput()).decode(errors="replace"))[-MAX_LOG:]
        self.show_run_log()

    def run_error(self, it, err):
        if err == QProcess.FailedToStart:
            it.log += _tr("Could not start: {}").format(it.proc.program()) + "\n"
            it.code = -1
            self.refresh_runs()
            self.show_run_log()

    def run_ended(self, it, code):
        it.code = code
        it.log += "\n" + _tr("— finished with code {} —").format(code) + "\n"
        if it.container is not None:  # the app closed: its window is gone
            self.drop_container(it)
        self.refresh_runs()
        self.show_run_log()

    def refresh_runs(self):
        cur = self.run_list.currentRow()
        self.run_list.blockSignals(True)
        self.run_list.clear()
        for it in self.runs:
            state = _tr("running") if it.code is None else _tr("ended")
            self.run_list.addItem(f"{it.name} — {state}")
        self.run_list.setCurrentRow(min(max(cur, 0), len(self.runs) - 1) if self.runs else -1)
        self.run_list.blockSignals(False)

    def selected_run(self):
        r = self.run_list.currentRow()
        return self.runs[r] if 0 <= r < len(self.runs) else None

    def show_run_log(self, _=None):
        it = self.selected_run()
        self.run_log.setPlainText(it.log if it else "")
        self.run_log.verticalScrollBar().setValue(self.run_log.verticalScrollBar().maximum())
        if it and it.container is not None and not it.show_log:
            self.stack.setCurrentWidget(it.container)
        else:
            self.stack.setCurrentWidget(self.run_log)
        self.b_stop.setEnabled(bool(it) and (it.code is None or it.wid != 0 and it.container is not None))
        self.b_toggle.setEnabled(bool(it) and it.container is not None)
        self.b_toggle.setText(_tr('Show app') if it and it.show_log else _tr('Show output'))

    def toggle_log(self):
        it = self.selected_run()
        if it and it.container is not None:
            it.show_log = not it.show_log
            self.show_run_log()

    def drop_container(self, it):
        if it.container is not None:
            self.embedded_ids.discard(it.wid)
            self.stack.removeWidget(it.container)
            it.container.deleteLater()
            it.container = None
        it.show_log = False

    def stop_run(self):
        it = self.selected_run()
        if not it or (it.code is not None and it.container is None):
            return
        if QMessageBox.question(self, _tr('Apps'), _tr('Stop {}?\nUnsaved work in it may be lost.').format(it.name)) != QMessageBox.Yes:
            return
        if it.gui and it.wid and not it.closing and xembed.close_window(it.wid):
            it.closing = True  # asked its window to close politely; pressing Stop again ends the process
            return
        it.proc.terminate()

    def clear_runs(self):
        for r in self.runs:
            if r.code is not None:
                self.drop_container(r)
        self.runs = [r for r in self.runs if r.code is None]
        self.refresh_runs()
        self.show_run_log()

    def running_count(self):
        return sum(1 for r in self.runs if r.code is None)

    def stop_all(self):
        for r in self.runs:
            if r.code is None:
                r.proc.terminate()

    # ----- apps inside Igor's Box (X11 / XWayland) -----
    def run_embedded(self):
        a = self.current()
        if not a:
            return
        if paths.IS_WIN:
            return QMessageBox.information(self, _tr('Apps'), _tr("Running apps inside Igor's Box is only available on Linux for now."))
        if QGuiApplication.platformName() != "xcb":
            return self.offer_x11_mode()
        ok, why = xembed.available()
        if not ok:
            return QMessageBox.warning(self, _tr('Apps'), why)
        try:
            argv, cwd = apps.entry_command(a, in_app=True)
        except RuntimeError as e:
            return QMessageBox.warning(self, _tr('Apps'), err_text(e))
        apps.bump(a.id)
        argv = xembed.prepare_argv(argv)
        watcher = xembed.Watcher()
        watcher.taken = self.embedded_ids
        it = self.start_run(a.name, argv, cwd, {**apps.entry_env(a), **xembed.child_env()}, gui=True)
        it.watcher, it.hints = watcher, xembed.class_hints(argv, a.id)
        it.deadline = time.time() + self.embed_timeout
        it.log += _tr("Waiting for the window of {}…").format(a.name) + "\n"
        it.timer = QTimer(self)
        it.timer.setInterval(300)
        it.timer.timeout.connect(lambda: self.poll_embed(it))
        it.timer.start()
        self.show_run_log()
        return it

    def poll_embed(self, it):
        if it.wid:
            return it.timer.stop()
        pid = it.proc.processId()
        wid = it.watcher.find(xembed.process_tree(pid) if pid else set(), it.hints)
        if wid:
            return self.embed_window(it, wid)
        if time.time() > it.deadline:
            it.timer.stop()
            it.watcher.close()
            it.log += _tr("No window of this app showed up. It may not support X11, or it opened outside Igor's Box.") + "\n"
            it.show_log = True
            self.show_run_log()

    def embed_window(self, it, wid):
        it.timer.stop()
        it.watcher.close()
        win = QWindow.fromWinId(wid)
        if win is None:
            it.log += _tr("Could not take over the app's window.") + "\n"
            return self.show_run_log()
        cont = QWidget.createWindowContainer(win, self)
        cont.setMinimumSize(200, 150)
        it.container, it.wid, it.show_log = cont, wid, False
        self.embedded_ids.add(wid)
        self.stack.addWidget(cont)
        it.log += _tr("Window found and placed inside Igor's Box.") + "\n"
        self.show_run_log()

    def offer_x11_mode(self):
        s = self.win.settings
        if s["x11_mode"]:
            return QMessageBox.information(self, _tr('Apps'), _tr("X11 mode is on, but this session was not started that way. Quit and open Igor's Box again."))
        if QMessageBox.question(self, _tr('Apps'), _tr("Running apps inside Igor's Box needs X11 mode (on Wayland that means XWayland, which can look a little blurry on scaled screens). Turn it on? It takes effect the next time you start Igor's Box. You can turn it off in Settings.")) == QMessageBox.Yes:
            s["x11_mode"] = True
            s.save()
            QMessageBox.information(self, _tr('Apps'), _tr("Done. Quit and open Igor's Box again, then use “Run in Igor's Box”."))

    # ----- install tab -----
    def build_install_tab(self):
        w = QWidget()
        # AppImage
        gb_ai = QGroupBox(_tr('AppImage'))
        self.compat = QCheckBox(_tr('Compatibility mode (no FUSE needed, starts a bit slower)'))
        b_ai = QPushButton(_tr('Install AppImage…'))
        b_ai.clicked.connect(self.pick_appimage)
        self.b_gear = QPushButton(_tr('Open Gear Lever'))
        self.b_gear.clicked.connect(self.open_gearlever)
        self.b_gear.setEnabled(False)
        self.ai_list = QListWidget()
        EmptyHint(self.ai_list, "package", _tr("No AppImage installed"))
        self.ai_list.setMaximumHeight(110)
        self.b_ai_remove = QPushButton(_tr('Remove selected'))
        self.b_ai_remove.clicked.connect(self.remove_appimage)
        ai_note = QLabel(_tr("The file is copied to Igor's Box's own folder and added to your app menu. Your original file is not touched."))
        ai_note.setObjectName("muted")
        ai_note.setWordWrap(True)
        r1 = QHBoxLayout()
        for b in (b_ai, self.b_gear, self.b_ai_remove):
            r1.addWidget(b)
        r1.addStretch(1)
        l1 = QVBoxLayout(gb_ai)
        l1.addWidget(ai_note)
        l1.addWidget(self.compat)
        l1.addLayout(r1)
        l1.addWidget(self.ai_list)
        # Flatpak
        gb_fp = QGroupBox(_tr('Flatpak (Linux)'))
        self.b_fp = QPushButton(_tr('Install .flatpak / .flatpakref…'))
        self.b_fp.clicked.connect(self.pick_flatpak)
        fp_note = QLabel(_tr("Installs for your user with the flatpak command. Needs flatpak installed; missing runtimes are downloaded by flatpak."))
        fp_note.setObjectName("muted")
        fp_note.setWordWrap(True)
        l2 = QVBoxLayout(gb_fp)
        l2.addWidget(fp_note)
        l2.addWidget(self.b_fp, 0, Qt.AlignLeft)
        # exe
        gb_exe = QGroupBox(_tr('Windows programs (.exe)'))
        self.exe_show = QCheckBox(_tr("Show its output in Igor's Box"))
        b_exe = QPushButton(_tr('Run .exe…'))
        b_exe.clicked.connect(self.pick_exe)
        exe_note = QLabel(_tr("On Windows the file just runs. On Linux it runs through umu-run (Proton) or Wine, in a prefix shared by programs started from here."))
        exe_note.setObjectName("muted")
        exe_note.setWordWrap(True)
        l3 = QVBoxLayout(gb_exe)
        l3.addWidget(exe_note)
        l3.addWidget(self.exe_show)
        l3.addWidget(b_exe, 0, Qt.AlignLeft)
        drop = QLabel(_tr("You can also drag a file here."))
        drop.setObjectName("muted")
        self.out = QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setMaximumHeight(120)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.addWidget(gb_ai)
        lay.addWidget(gb_fp)
        gb_fp.setVisible(not paths.IS_WIN)
        lay.addWidget(gb_exe)
        lay.addWidget(drop)
        lay.addWidget(self.out)
        self.fp_run = None
        gb_ai.setVisible(not paths.IS_WIN)
        return w

    def refresh_installed(self):
        self.ai_list.clear()
        for r in apps.list_appimages():
            it = QListWidgetItem(r["name"] + ("  (" + _tr("compatibility mode") + ")" if r.get("compat") else ""))
            it.setData(Qt.UserRole, r["id"])
            self.ai_list.addItem(it)
        self.b_ai_remove.setEnabled(self.ai_list.count() > 0)
        if not paths.IS_WIN and apps.flatpak_available():
            run_async(apps.gearlever_installed, lambda ok: self.b_gear.setEnabled(bool(ok)))
        self.b_fp.setEnabled(apps.flatpak_available())
        self.b_fp.setToolTip("" if apps.flatpak_available() else _tr('flatpak is not installed.'))
        self.b_gear.setToolTip(_tr("Opens Gear Lever, if it is installed (flatpak it.mijorus.gearlever).") )

    def say(self, text):
        self.out.appendPlainText(text)

    def pick_appimage(self):
        f, _ = QFileDialog.getOpenFileName(self, _tr('Choose an AppImage'), str(Path.home()), _tr('AppImage (*.AppImage *.appimage);;All files (*)'))
        if f:
            self.install_appimage(f)

    def install_appimage(self, path):
        compat = self.compat.isChecked()
        if not compat and not apps.has_fuse2():
            ans = QMessageBox.question(self, _tr('AppImage'), _tr("FUSE 2 (libfuse2) does not seem to be installed, so AppImages may not start normally.\nInstall it (Arch: sudo pacman -S fuse2) or use compatibility mode.\n\nUse compatibility mode for this one?"))
            compat = ans == QMessageBox.Yes
        self.say(_tr('Installing {}…').format(Path(path).name))
        run_async(lambda: apps.install_appimage(path, compat=compat), self.appimage_done, lambda e: self.say(err_text(e)))

    def appimage_done(self, rec):
        self.say(_tr('Installed “{}”. It is in your app menu now.').format(rec["name"]))
        self.refresh_installed()
        self.load()

    def remove_appimage(self):
        it = self.ai_list.currentItem()
        if not it:
            return
        if QMessageBox.question(self, _tr('AppImage'), _tr("Remove “{}” from Igor's Box?\nIts copy, menu entry and icon are deleted. Your original download is not touched.").format(it.text())) != QMessageBox.Yes:
            return
        gone = apps.remove_appimage(it.data(Qt.UserRole))
        self.say(_tr('Removed {} file(s).').format(len(gone)))
        self.refresh_installed()
        self.load()

    def open_gearlever(self):
        import subprocess
        try:
            subprocess.Popen(apps.GEARLEVER_CMD, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            self.say(err_text(e))

    def pick_flatpak(self):
        f, _ = QFileDialog.getOpenFileName(self, _tr('Choose a Flatpak file'), str(Path.home()), _tr('Flatpak (*.flatpak *.flatpakref)'))
        if f:
            self.install_flatpak(f)

    def install_flatpak(self, path):
        try:
            cmd = apps.flatpak_cmd(path)
        except RuntimeError as e:
            return self.say(err_text(e))
        if not apps.flatpak_available():
            return self.say(_tr('flatpak is not installed.'))
        if QMessageBox.question(self, _tr('Flatpak'), _tr('Install {} for your user with flatpak?').format(Path(path).name)) != QMessageBox.Yes:
            return
        self.say(_tr('Running: {}').format(" ".join(cmd)))
        it = self.start_run("flatpak " + Path(path).name, cmd, switch=False)
        it.proc.finished.connect(lambda code, _s: (self.say(_tr('flatpak finished with code {}.').format(code)), self.load()))
        self.tabs.setCurrentIndex(3)

    def pick_exe(self):
        f, _ = QFileDialog.getOpenFileName(self, _tr('Choose a program'), str(Path.home()), _tr('Programs (*.exe *.bat *.cmd *.msi);;All files (*)'))
        if f:
            self.run_exe(f)

    def run_exe(self, path):
        try:
            if paths.IS_WIN or not self.exe_show.isChecked():
                apps.run_exe_open(path)
                return self.say(_tr('Started {}.').format(Path(path).name))
            plan = apps.exe_plan(path)
        except (RuntimeError, OSError) as e:
            return self.say(err_text(e))
        self.start_run(Path(path).name, plan.cmd, plan.cwd, plan.env)

    # ----- drag and drop -----
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            self.handle_path(u.toLocalFile())
        self.tabs.setCurrentIndex(2)

    def handle_path(self, path):
        kind = apps.kind_of(path)
        if kind == "appimage" and not paths.IS_WIN:
            self.install_appimage(path)
        elif kind == "flatpak" and not paths.IS_WIN:
            self.install_flatpak(path)
        elif kind == "exe":
            self.run_exe(path)
        else:
            self.say(_tr("Don't know what to do with {}. Use an AppImage, .flatpak, .flatpakref or .exe file.").format(Path(path).name))
