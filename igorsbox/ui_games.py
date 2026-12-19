"""Games page: Steam library (read only) and local games."""
import subprocess
import threading
import time

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QVBoxLayout, QWidget)

from .i18n import _tr
from . import games, paths
from . import icons
from .ui_look import EmptyHint, dress_buttons, head, more
from .ui import EscDialog, err_text, ui_call


def letter_icon(name, size=48):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    hue = sum(ord(c) for c in name) * 37 % 360
    p.setBrush(QColor.fromHsl(hue, 110, 90))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(0, 0, size, size, 10, 10)
    p.setPen(QColor("white"))
    f = QFont()
    f.setBold(True)
    f.setPixelSize(int(size * 0.5))
    p.setFont(f)
    p.drawText(pm.rect(), Qt.AlignCenter, (name.strip()[:1] or "?").upper())
    p.end()
    return QIcon(pm)


def pic_icon(path, name):
    if path:
        pm = QPixmap(path)
        if not pm.isNull():
            return QIcon(pm.scaled(48, 48, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    return letter_icon(name)


class GameDialog(EscDialog):
    def __init__(self, parent, game=None):
        super().__init__(parent)
        self.game = game
        self.setWindowTitle(_tr('Edit game') if game else _tr('Add game'))
        self.setMinimumWidth(520)
        self.name = QLineEdit(game.name if game else "")
        self.exe = QLineEdit(game.exe if game else "")
        self.args = QLineEdit(game.args if game else "")
        self.cwd = QLineEdit(game.cwd if game else "")
        self.env = QLineEdit(game.env if game else "")
        self.env.setPlaceholderText("NAME=value NAME2=value")
        self.icon = QLineEdit(game.icon if game else "")
        self.runner = QComboBox()
        for label, key in ((_tr('Automatic'), "auto"), (_tr('Native (run directly)'), "native"), (_tr('Proton via umu-launcher'), "umu"), ("Wine", "wine")):
            self.runner.addItem(label, key)
        if game:
            self.runner.setCurrentIndex(max(0, self.runner.findData(game.runner)))
        form = QFormLayout()
        form.addRow(_tr('Name'), self.name)
        form.addRow(_tr('Program'), self._pick(self.exe, _tr("Choose the game's program"), False))
        form.addRow(_tr('Arguments'), self.args)
        form.addRow(_tr('Start in folder'), self._pick(self.cwd, _tr('Choose the working folder'), True))
        if not paths.IS_WIN:
            form.addRow(_tr('Run with'), self.runner)
            form.addRow(_tr('Environment'), self.env)
        form.addRow(_tr('Icon (optional)'), self._pick(self.icon, _tr('Choose an image'), False, _tr('Images (*.png *.jpg *.jpeg *.svg *.ico)')))
        note = QLabel(_tr("Windows programs on Linux run through umu-launcher (Proton) or Wine if you have one installed. This is experimental: Igor's Box only builds the command, and some games need extra setup."))
        note.setWordWrap(True)
        note.setObjectName("muted")
        ok = QPushButton(_tr('Save'))
        ok.setDefault(True)
        ok.clicked.connect(self.save)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        if not paths.IS_WIN:
            lay.addWidget(note)
        lay.addWidget(ok, 0, Qt.AlignRight)
        self.result_game = None

    def _pick(self, edit, title, folder, flt=""):
        row = QHBoxLayout()
        b = icons.put(QPushButton(""), "folder-open")
        b.setAutoDefault(False)
        b.setToolTip(_tr("Browse…"))
        b.setFixedWidth(44)

        def choose():
            if folder:
                p = QFileDialog.getExistingDirectory(self, title)
            else:
                p = QFileDialog.getOpenFileName(self, title, "", flt or _tr('All files (*)'))[0]
            if p:
                edit.setText(p)
                if edit is self.exe and not self.name.text().strip():
                    self.name.setText(games.Path(p).stem.replace("_", " ").replace("-", " ").title())
        b.clicked.connect(choose)
        row.addWidget(edit, 1)
        row.addWidget(b)
        w = QWidget()
        row.setContentsMargins(0, 0, 0, 0)
        w.setLayout(row)
        return w

    def save(self):
        try:
            kw = dict(args=self.args.text().strip(), cwd=self.cwd.text().strip(), env=self.env.text().strip(),
                      icon=self.icon.text().strip(), runner=self.runner.currentData() or "auto")
            if self.game:
                if not self.name.text().strip() or not self.exe.text().strip():
                    raise ValueError(_tr('A name and a program are required.'))
                g = self.game
                g.name, g.exe = self.name.text().strip(), self.exe.text().strip()
                for k, v in kw.items():
                    setattr(g, k, v)
                self.result_game = g
            else:
                self.result_game = games.new_game(self.name.text(), self.exe.text(), **kw)
        except ValueError as e:
            return QMessageBox.warning(self, _tr('Games'), str(e))
        self.accept()


class GamesPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.steam, self.local, self.rows, self.running = [], [], [], {}
        self.search = QLineEdit()
        self.search.setPlaceholderText(_tr('Search…'))
        self.search.textChanged.connect(self.fill)
        self.filter = QComboBox()
        for label, key in ((_tr('All'), "all"), (_tr('Steam'), "steam"), (_tr('Local'), "local")):
            self.filter.addItem(label, key)
        self.filter.currentIndexChanged.connect(self.fill)
        add = QPushButton(_tr('Add game…'))
        add.clicked.connect(self.add_game)
        refresh = QPushButton(_tr('Refresh Steam'))
        refresh.clicked.connect(self.load)
        folder = QPushButton(_tr('Steam folder…'))
        folder.setToolTip(_tr('Only needed if Steam is installed somewhere unusual.'))
        folder.clicked.connect(self.pick_steam)
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(self.filter)
        self.list = QListWidget()
        self.list.setIconSize(QSize(48, 48))
        self.list.setSpacing(2)
        self.list.itemDoubleClicked.connect(lambda _i: self.play())
        self.list.currentRowChanged.connect(self.update_buttons)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.b_play = QPushButton(_tr('Play'))
        self.b_play.setDefault(True)
        self.b_play.clicked.connect(self.play)
        self.b_edit = QPushButton(_tr('Edit'))
        self.b_edit.clicked.connect(self.edit)
        self.b_remove = QPushButton(_tr('Remove from library'))
        self.b_remove.clicked.connect(self.remove)
        self.b_open = QPushButton(_tr('Open folder'))
        self.b_open.clicked.connect(self.open_folder)
        bar = QHBoxLayout()
        bar.addWidget(self.b_play)
        bar.addWidget(self.b_open)
        bar.addWidget(self.status, 1)
        bar.addWidget(add)
        bar.addWidget(more(self.b_edit, self.b_remove, None, refresh, folder))
        EmptyHint(self.list, "gamepad-2", _tr("No games yet"), _tr("Steam games show up by themselves. For the others, press “Add game”."))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 12)
        lay.addWidget(head("gamepad-2", _tr("Games"), _tr("Your Steam games and any other game on this PC, in one place.")))
        lay.addLayout(top)
        lay.addWidget(self.list, 1)
        lay.addLayout(bar)
        self.loaded = False
        self.update_buttons()
        dress_buttons(self)

    def on_show(self):
        if not self.loaded:
            self.load()
        else:
            self.fill()

    def load(self):
        self.loaded = True
        self.steam = games.steam_games(self.win.settings["steam_path"])
        self.local = games.load_games()
        self.fill()

    def fill(self, *_):
        q, kind = self.search.text().strip().lower(), self.filter.currentData()
        self.rows = []
        if kind in ("all", "local"):
            self.rows += [("local", g) for g in sorted(self.local, key=lambda g: g.name.lower())]
        if kind in ("all", "steam"):
            self.rows += [("steam", g) for g in self.steam]
        self.rows = [r for r in self.rows if q in r[1].name.lower()]
        self.list.clear()
        for kind_, g in self.rows:
            if kind_ == "steam":
                sub = _tr('Steam') + (f"  ·  {games.fmt_size(g.size)}" if g.size else "")
                icon = pic_icon(g.icon, g.name)
            else:
                t = games.fmt_time(g.play_seconds)
                sub = _tr('Local') + (_tr('  ·  played {}').format(t) if t else "")
                icon = pic_icon(g.icon, g.name)
            it = QListWidgetItem(icon, f"{g.name}\n{sub}")
            self.list.addItem(it)
        roots = games.steam_roots(self.win.settings["steam_path"])
        self.status.setText(_tr('{} Steam game(s), {} local game(s).').format(len(self.steam), len(self.local)) if roots or self.local else
                            _tr('Steam was not found. Use “Steam folder…” if it is installed somewhere unusual, or add a game manually.'))
        self.update_buttons()

    def current(self):
        r = self.list.currentRow()
        return self.rows[r] if 0 <= r < len(self.rows) else (None, None)

    def update_buttons(self, *_):
        kind, _g = self.current()
        self.b_play.setEnabled(bool(kind))
        self.b_open.setEnabled(bool(kind))
        self.b_edit.setEnabled(kind == "local")
        self.b_remove.setEnabled(kind == "local")

    def pick_steam(self):
        p = QFileDialog.getExistingDirectory(self, _tr('Choose your Steam folder (the one that contains “steamapps”)'))
        if p:
            self.win.settings["steam_path"] = p
            self.win.settings.save()
            self.load()

    def add_game(self):
        d = GameDialog(self)
        if d.exec() and d.result_game:
            self.local.append(d.result_game)
            games.save_games(self.local)
            self.fill()

    def edit(self):
        kind, g = self.current()
        if kind == "local" and GameDialog(self, g).exec():
            games.save_games(self.local)
            self.fill()

    def remove(self):
        kind, g = self.current()
        if kind != "local":
            return
        if QMessageBox.question(self, _tr('Remove game'), _tr("Remove “{}” from the library?\nThe game's files are not deleted.").format(g.name)) != QMessageBox.Yes:
            return
        self.local = [x for x in self.local if x.id != g.id]
        games.save_games(self.local)
        self.fill()

    def open_folder(self):
        kind, g = self.current()
        if kind == "steam":
            p = games.steam_install_dir(g)
        elif kind == "local":
            p = games.Path(g.cwd) if g.cwd else games.Path(g.exe).parent
        else:
            return
        if p and p.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
        else:
            QMessageBox.information(self, _tr('Games'), _tr('The folder was not found.'))

    def play(self):
        kind, g = self.current()
        try:
            if kind == "steam":
                games.launch_steam(g.appid)
                self.win.statusBar().showMessage(_tr('Asked Steam to start {}.').format(g.name), 6000)
            elif kind == "local":
                if g.id in self.running:
                    return QMessageBox.information(self, _tr('Games'), _tr('{} is already running.').format(g.name))
                proc = games.launch(g)
                self.running[g.id] = proc
                started = time.time()
                g.last_played = started

                def wait():
                    proc.wait()
                    ui_call(lambda: self.finished(g, int(time.time() - started)))
                threading.Thread(target=wait, daemon=True).start()
                self.win.statusBar().showMessage(_tr('Started {}.').format(g.name), 6000)
        except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as e:
            QMessageBox.warning(self, _tr('Games'), err_text(e))

    def finished(self, g, seconds):
        self.running.pop(g.id, None)
        for x in self.local:
            if x.id == g.id:
                x.play_seconds += seconds
                x.last_played = g.last_played
        games.save_games(self.local)
        self.fill()
