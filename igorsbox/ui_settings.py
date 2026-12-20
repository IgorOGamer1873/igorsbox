"""Settings dialog with a page for every area of Igor's Box."""
from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QSpinBox, QStackedWidget,
                               QVBoxLayout, QWidget)

from .i18n import _tr
from . import i18n, icons, paths, theme
from .core import apply_proxy
from .ui_shell import scrolled
from .ui import EscDialog


def _page():
    w = QWidget()
    f = QFormLayout(w)
    f.setLabelAlignment(Qt.AlignRight)
    f.setVerticalSpacing(10)
    return w, f


def _note(text):
    lb = QLabel(text)
    lb.setObjectName("muted")
    lb.setWordWrap(True)
    return lb


def _spin(lo, hi, val, step=1, suffix="", special=None):
    sp = QSpinBox()
    sp.setRange(lo, hi)
    sp.setSingleStep(step)
    if suffix:
        sp.setSuffix(suffix)
    if special:
        sp.setSpecialValueText(special)
    sp.setValue(val)
    return sp


class SettingsDialog(EscDialog):
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.s, self.win = settings, parent
        self.setWindowTitle(_tr('Settings'))
        self.resize(860, 600)
        s = settings
        lay = QVBoxLayout(self)
        body = QHBoxLayout()
        self.nav = QListWidget()
        self.nav.setObjectName("navlist")
        self.nav.setFixedWidth(200)
        self.pages = QStackedWidget()
        body.addWidget(self.nav)
        body.addWidget(self.pages, 1)
        lay.addLayout(body, 1)

        names = []
        about = (("palette", _tr("Colours, size of the text and language.")), ("cpu", _tr("How much of the PC the game can use. Each instance can have its own.")), ("gamepad-2", _tr("What happens when you press Play.")),
                 ("shield-check", _tr("What Igor's Box may do on the internet.")), ("archive", _tr("Copies of your worlds, made before the game opens.")), ("braces", _tr("How the editor helps while you type.")),
                 ("server", _tr("What new servers start with.")), ("sliders-horizontal", _tr("For special cases. Most people never need this.")))

        def add_page(name, w):
            self.nav.addItem(name)
            icon, text = about[self.nav.count() - 1]
            names.append(icon)
            page = QWidget()
            pl = QVBoxLayout(page)
            pl.setContentsMargins(14, 0, 6, 0)
            t, d = QLabel(name), QLabel(text)
            t.setObjectName("section")
            d.setObjectName("muted")
            d.setWordWrap(True)
            for x in (t, d):
                pl.addWidget(x)
            pl.addSpacing(8)
            pl.addWidget(w, 1)
            self.pages.addWidget(scrolled(page))

        # --- Appearance
        w, f = _page()
        self.theme = QComboBox()
        self.theme.addItem(_tr('Dark'), "dark")
        self.theme.addItem(_tr('Light'), "light")
        self.theme.setCurrentIndex(max(0, self.theme.findData(s["theme"])))
        self.accent = QComboBox()
        for k in theme.ACCENTS:
            self.accent.addItem(i18n.T(k.capitalize()), k)
        self.accent.setCurrentIndex(max(0, self.accent.findData(s["accent"])))
        self.font_sp = _spin(8, 18, int(s["ui_font_size"]), 1, " pt")
        self.icon = _spin(32, 128, int(s["icon_size"]), 8, " px")
        self.lang = QComboBox()
        for k, v in i18n.LANGUAGES.items():
            self.lang.addItem(v, k)
        self.lang.setCurrentIndex(max(0, self.lang.findData(i18n.detect_language())))
        self.view = QComboBox()
        self.view.addItem(_tr('Grid'), "grid")
        self.view.addItem(_tr('List'), "list")
        self.view.setCurrentIndex(max(0, self.view.findData(s["view"])))
        f.addRow(_tr('Theme'), self.theme)
        f.addRow(_tr('Accent colour'), self.accent)
        f.addRow(_tr('Text size'), self.font_sp)
        f.addRow(_tr('Instance icon size'), self.icon)
        f.addRow(_tr('Instance view'), self.view)
        f.addRow(_tr('Language'), self.lang)
        f.addRow("", _note(_tr("Language: only some labels are translated for now; the rest stay in English. Language and text size apply after restarting Igor's Box.")))
        add_page(_tr('Appearance'), w)

        # --- Java and memory
        w, f = _page()
        self.java = QLineEdit(s["java_path"])
        self.java.setPlaceholderText(_tr("Automatic (installed Java, or Igor's Box downloads one)"))
        jb = QPushButton(_tr('Browse…'))
        jb.clicked.connect(lambda: self.java.setText(QFileDialog.getOpenFileName(self, _tr('Select java'))[0] or self.java.text()))
        jr = QHBoxLayout()
        jr.addWidget(self.java, 1)
        jr.addWidget(jb)
        self.auto_java = QCheckBox(_tr('Download the right Java automatically when needed'))
        self.auto_java.setChecked(bool(s["auto_java"]))
        self.mn = _spin(128, 131072, s["min_mem"], 256, " MB")
        self.mx = _spin(256, 131072, s["max_mem"], 256, " MB")
        self.jvm = QLineEdit(s["jvm_args"])
        f.addRow(_tr('Java path'), jr)
        f.addRow("", self.auto_java)
        jnote = QLabel(_tr("Each game gets the Java version it asks for (for example 17 for Minecraft 1.20.1, 21 for 1.21, 25 for 26.x). A Java that is too new can break Forge and older versions, so Igor's Box downloads the exact one. A Java path above overrides this."))
        jnote.setWordWrap(True)
        jnote.setObjectName("muted")
        f.addRow("", jnote)
        f.addRow(_tr('Min memory'), self.mn)
        f.addRow(_tr('Max memory'), self.mx)
        f.addRow(_tr('JVM arguments'), self.jvm)
        self.tuned = QCheckBox(_tr("Open the game with the Java settings Mojang recommends"))
        self.tuned.setChecked(bool(s["java_tune"]))
        f.addRow("", self.tuned)
        f.addRow("", _note(_tr('Each instance can override these in its own Settings tab.')))
        add_page(_tr('Java and memory'), w)

        # --- Game
        w, f = _page()
        self.gw = _spin(0, 16384, s["win_w"], 1, " px")
        self.gh = _spin(0, 16384, s["win_h"], 1, " px")
        self.full = QCheckBox(_tr('Start games in fullscreen'))
        self.full.setChecked(bool(s["fullscreen"]))
        self.gargs = QLineEdit(s["game_args"])
        self.gargs.setPlaceholderText(_tr('Extra arguments added to every launch'))
        self.after = QComboBox()
        self.after.addItem(_tr("Keep Igor's Box open"), "keep")
        self.after.addItem(_tr("Minimize Igor's Box while playing"), "minimize")
        self.after.addItem(_tr("Hide Igor's Box while playing"), "hide")
        self.after.setCurrentIndex(max(0, self.after.findData(s["after_launch"])))
        self.show_console = QCheckBox(_tr('Show the game console when launching'))
        self.show_console.setChecked(bool(s["show_console"]))
        self.feats = QCheckBox(_tr("Achievements of Igor's Box (just for fun)"))
        self.feats.setChecked(bool(s["feats"]))
        self.confirm_quit = QCheckBox(_tr("Ask before closing Igor's Box while a game is running"))
        self.confirm_quit.setChecked(bool(s["confirm_quit_running"]))
        f.addRow(_tr('Window width'), self.gw)
        f.addRow(_tr('Window height'), self.gh)
        f.addRow("", self.full)
        f.addRow(_tr('Game arguments'), self.gargs)
        f.addRow(_tr('After launching'), self.after)
        f.addRow("", self.show_console)
        f.addRow("", self.confirm_quit)
        add_page(_tr('Game'), w)

        # --- Network and privacy
        w, f = _page()
        self.proxy = QLineEdit(s["http_proxy"])
        self.proxy.setPlaceholderText(_tr('e.g. http://127.0.0.1:8080 (empty = none)'))
        self.upload = QCheckBox(_tr('Allow uploading logs to mclo.gs (always asks first)'))
        self.upload.setChecked(bool(s["allow_log_upload"]))
        self.auto_upd = QCheckBox(_tr("Tell me when there is a new version of Igor's Box"))
        self.auto_upd.setChecked(bool(s["auto_check_updates"]))
        self.check_upd = QCheckBox(_tr("Use my own update address instead"))
        self.check_upd.setChecked(bool(s["check_updates"]))
        self.upd_url = QLineEdit(s["update_url"])
        self.upd_url.setPlaceholderText(_tr('URL of a JSON file: {"version": "1.6.0", "url": "https://…"}'))
        f.addRow(_tr('HTTP proxy'), self.proxy)
        f.addRow("", self.upload)
        f.addRow("", self.auto_upd)
        f.addRow("", _note(_tr("At startup, Igor's Box asks GitHub which version is the newest. Nothing about you is sent, and nothing is installed without asking.")))
        f.addRow("", self.check_upd)
        f.addRow(_tr('Update info URL'), self.upd_url)
        add_page(_tr('Network and privacy'), w)

        # --- Backups
        w, f = _page()
        self.wb_on = QCheckBox(_tr('Back up changed worlds automatically before launching the game'))
        self.wb_on.setChecked(bool(s["world_backup"]))
        self.wb_keep = _spin(1, 100, int(s["world_backup_keep"]), 1, " backups")
        self.wb_max = _spin(0, 1048576, int(s["world_backup_max_mb"]), 256, " MB", _tr('No limit'))
        self.wb_dir = QLineEdit(s["world_backup_dir"])
        self.wb_dir.setPlaceholderText(str(paths.DATA / "world-backups"))
        wbb = QPushButton(_tr('Browse…'))
        wbb.clicked.connect(lambda: self.wb_dir.setText(QFileDialog.getExistingDirectory(self, _tr('Backup folder')) or self.wb_dir.text()))
        wr = QHBoxLayout()
        wr.addWidget(self.wb_dir, 1)
        wr.addWidget(wbb)
        f.addRow("", self.wb_on)
        f.addRow(_tr('Keep last'), self.wb_keep)
        f.addRow(_tr('Skip worlds bigger than'), self.wb_max)
        f.addRow(_tr('Backup folder'), wr)
        f.addRow("", _note(_tr('Off by default. A world is copied only when it changed since its last backup, and only the newest copies of each world are kept. To restore one, open the instance → Worlds → Backups.')))
        add_page(_tr('Backups'), w)

        # --- Editor
        w, f = _page()
        self.e_font = _spin(7, 28, s["editor_font_size"], 1, " pt")
        self.e_tab = _spin(1, 8, s["editor_tab_size"], 1, " spaces")
        self.e_sug = QCheckBox(_tr('Command suggestions while typing'))
        self.e_sug.setChecked(bool(s["editor_suggest"]))
        self.e_lint = QCheckBox(_tr('Check commands for problems while typing'))
        self.e_lint.setChecked(bool(s["editor_lint"]))
        self.e_hover = QCheckBox(_tr('Explain commands, components and functions under the mouse'))
        self.e_hover.setChecked(bool(s["editor_hover"]))
        self.e_auto = QCheckBox(_tr('Auto-save files after editing'))
        self.e_auto.setChecked(bool(s["editor_autosave"]))
        f.addRow(_tr('Font size'), self.e_font)
        f.addRow(_tr('Tab width'), self.e_tab)
        f.addRow("", self.e_sug)
        f.addRow("", self.e_lint)
        f.addRow("", self.e_hover)
        f.addRow("", self.e_auto)
        add_page(_tr('Datapack Editor'), w)

        # --- Servers
        w, f = _page()
        self.sv_ram = _spin(512, 131072, s["server_ram"], 256, " MB")
        self.sv_port = _spin(1024, 65535, s["server_port"])
        self.sv_restart = QCheckBox(_tr('Restart servers automatically if they crash'))
        self.sv_restart.setChecked(bool(s["server_auto_restart"]))
        self.sv_keep = _spin(1, 100, s["server_backup_keep"], 1, " backups")
        self.sv_stop = QCheckBox(_tr('Back up the world every time a server stops'))
        self.sv_stop.setChecked(bool(s["server_backup_on_stop"]))
        f.addRow(_tr('Default RAM'), self.sv_ram)
        f.addRow(_tr('Default port'), self.sv_port)
        f.addRow("", self.sv_restart)
        f.addRow(_tr('Keep last'), self.sv_keep)
        f.addRow("", self.sv_stop)
        add_page(_tr('Servers'), w)

        # --- Window / tray + accounts / advanced
        w, f = _page()
        self.tray = QCheckBox(_tr("Keep Igor's Box in the system tray when the window is closed"))
        self.tray.setChecked(bool(s["close_to_tray"]))
        self.x11 = QCheckBox(_tr("Run Igor's Box in X11 mode (needed to show apps inside it on Wayland; applies after restart)"))
        self.x11.setChecked(bool(s["x11_mode"]))
        self.cid = QLineEdit(s["ms_client_id"])
        self.cid.setPlaceholderText(_tr('Leave empty (recommended)'))
        folder = QPushButton(_tr("Open Igor's Box data folder"))
        folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.DATA))))
        cfg = QPushButton(_tr('Open settings folder'))
        cfg.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(paths.CONFIG))))
        f.addRow("", self.tray)
        f.addRow("", self.feats)
        from . import updates
        self.in_menu = QCheckBox(_tr("Show in the app menu"))
        self.in_menu.setChecked(updates.in_menu())
        if updates.appimage():
            f.addRow("", self.in_menu)
        if not paths.IS_WIN:
            f.addRow("", self.x11)
        f.addRow(_tr('Microsoft client ID'), self.cid)
        f.addRow("", _note(_tr("Advanced, leave empty: Igor's Box signs in on the normal Microsoft page. Only fill this in to use your own Azure app (it must be approved by Mojang).")))
        self.cf = QLineEdit(s["curseforge_key"])
        self.cf.setEchoMode(QLineEdit.Password)
        self.cf.setPlaceholderText(_tr('Paste your key here to use CurseForge'))
        f.addRow(_tr('CurseForge API key'), self.cf)
        f.addRow("", _note(_tr("CurseForge only answers programs with a key, and its terms forbid sharing one, so each person uses their own. Ask for it at console.curseforge.com. It is kept only in this computer's settings file.")))
        f.addRow("", folder)
        f.addRow("", cfg)
        add_page(_tr('Advanced'), w)

        self.nav.setIconSize(QSize(18, 18))
        icons.keep(self.nav, lambda n: [n.item(i).setIcon(icons.icon(x)) for i, x in enumerate(names)])
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.nav.setCurrentRow(0)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def show_field(self, w):
        """Open on the page that holds this field, with the cursor in it."""
        for i in range(self.pages.count()):
            if self.pages.widget(i).isAncestorOf(w):
                self.nav.setCurrentRow(i)
        w.setFocus()

    def accept(self):
        s = self.s
        vals = {
            "theme": self.theme.currentData(), "accent": self.accent.currentData(), "ui_font_size": self.font_sp.value(),
            "icon_size": self.icon.value(), "view": self.view.currentData(), "language": self.lang.currentData(),
            "java_path": self.java.text().strip(), "auto_java": self.auto_java.isChecked(),
            "min_mem": self.mn.value(), "max_mem": max(self.mx.value(), self.mn.value()), "jvm_args": self.jvm.text().strip(), "java_tune": self.tuned.isChecked(),
            "win_w": self.gw.value(), "win_h": self.gh.value(), "fullscreen": self.full.isChecked(),
            "game_args": self.gargs.text().strip(), "after_launch": self.after.currentData(),
            "show_console": self.show_console.isChecked(), "confirm_quit_running": self.confirm_quit.isChecked(),
            "http_proxy": self.proxy.text().strip(), "allow_log_upload": self.upload.isChecked(),
            "auto_check_updates": self.auto_upd.isChecked(), "world_backup": self.wb_on.isChecked(), "world_backup_keep": self.wb_keep.value(),
            "world_backup_max_mb": self.wb_max.value(), "world_backup_dir": self.wb_dir.text().strip(),
            "check_updates": self.check_upd.isChecked(), "update_url": self.upd_url.text().strip(),
            "editor_font_size": self.e_font.value(), "editor_tab_size": self.e_tab.value(),
            "editor_suggest": self.e_sug.isChecked(), "editor_lint": self.e_lint.isChecked(),
            "editor_autosave": self.e_auto.isChecked(), "editor_hover": self.e_hover.isChecked(),
            "server_ram": self.sv_ram.value(), "server_port": self.sv_port.value(),
            "server_auto_restart": self.sv_restart.isChecked(), "server_backup_keep": self.sv_keep.value(),
            "server_backup_on_stop": self.sv_stop.isChecked(),
            "feats": self.feats.isChecked(), "close_to_tray": self.tray.isChecked(), "x11_mode": self.x11.isChecked(), "ms_client_id": self.cid.text().strip(),
            "curseforge_key": self.cf.text().strip(),
        }
        for k, v in vals.items():
            s[k] = v
        s.save()
        from . import updates
        if updates.appimage() and self.in_menu.isChecked() != updates.in_menu():
            updates.add_to_menu() if self.in_menu.isChecked() else updates.remove_from_menu()
        apply_proxy(s)
        if hasattr(self.win, "apply_settings"):
            self.win.apply_settings()
        super().accept()
