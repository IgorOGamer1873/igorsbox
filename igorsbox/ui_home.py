"""Home: what to do first, what you were doing, and everything the app can do in plain words."""
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import __version__, icons, sources, worldfiles
from .i18n import _tr
from .ui import instance_icon
from .ui_shell import Tile


def card():
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(10)
    return f, lay


def section(text):
    lb = QLabel(text)
    lb.setObjectName("section")
    return lb


class HomePage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.recent_items = win, []
        inner = QWidget()
        wide = QHBoxLayout(inner)
        wide.setContentsMargins(24, 20, 24, 20)
        box = QWidget()
        box.setMaximumWidth(980)
        wide.addWidget(box)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        self.hero = QLabel("")
        self.hero.setObjectName("hero")
        self.sub = QLabel("")
        self.sub.setObjectName("muted")
        self.sub.setWordWrap(True)
        lay.addWidget(self.hero)
        lay.addWidget(self.sub)

        # first steps, until the first game was played
        self.first, fl = card()
        self.steps = []
        for title, text, button, fn in (
                (_tr("Add your account"), _tr("Microsoft, if you bought the game, or just a name."), _tr("Add account"), win.ask_account),
                (_tr("Create your Minecraft"), _tr("Pick a version. You can have as many as you want, each with its own worlds and mods."), _tr("Create"), lambda: (win.show_page(1), win.add_instance())),
                (_tr("Play"), _tr("The first time takes a few minutes, because the game is downloaded."), _tr("Play"), win.play_last)):
            row = QHBoxLayout()
            row.setSpacing(12)
            mark, col, b = QLabel(), QVBoxLayout(), QPushButton(button)
            mark.setFixedWidth(28)
            col.setSpacing(0)
            head, sub = section(title), QLabel(text)
            sub.setObjectName("muted")
            sub.setWordWrap(True)
            col.addWidget(head)
            col.addWidget(sub)
            b.setMinimumWidth(150)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            row.addWidget(mark)
            row.addLayout(col, 1)
            row.addWidget(b)
            fl.addLayout(row)
            self.steps.append((mark, b))
        lay.addWidget(self.first)

        # continue playing
        self.cont, cl = card()
        top = QHBoxLayout()
        top.setSpacing(14)
        self.pic, self.cont_name, self.cont_sub = QLabel(), QLabel(""), QLabel("")
        self.cont_name.setObjectName("title")
        self.cont_sub.setObjectName("muted")
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(section(_tr("Continue playing")))
        col.addWidget(self.cont_name)
        col.addWidget(self.cont_sub)
        self.play_btn = icons.put(QPushButton(_tr("Play")), "play", "on_accent")
        self.play_btn.setObjectName("big")
        self.play_btn.setDefault(True)
        self.play_btn.setMinimumWidth(150)
        self.play_btn.clicked.connect(win.play_last)
        top.addWidget(self.pic)
        top.addLayout(col, 1)
        top.addWidget(self.play_btn)
        cl.addLayout(top)
        self.recent_head = QLabel(_tr("Or go straight into a world (double-click):"))
        self.recent_head.setObjectName("muted")
        self.recent = QListWidget()
        self.recent.setIconSize(QSize(18, 18))
        self.recent.itemDoubleClicked.connect(self.play_recent)
        self.recent.itemActivated.connect(lambda _i: None)
        cl.addWidget(self.recent_head)
        cl.addWidget(self.recent)
        lay.addWidget(self.cont)

        # things left open
        self.opened, ol = card()
        ol.addWidget(section(_tr("Pick up where you left off")))
        self.opened_row = QHBoxLayout()
        ol.addLayout(self.opened_row)
        lay.addWidget(self.opened)

        lay.addWidget(section(_tr("What do you want to do?")))
        self.grid = QGridLayout()
        self.grid.setSpacing(10)
        self.tiles = [
            Tile("pickaxe", _tr("Play Minecraft"), _tr("Any version, with or without mods."), lambda: win.show_page(1)),
            Tile("users", _tr("Play with friends"), _tr("Make a server on this PC and send them the address."), lambda: win.show_page(3)),
            Tile("puzzle", _tr("Add mods"), _tr("Search and install in one click."), win.get_mods),
            Tile("braces", _tr("Create a datapack"), _tr("New recipes, commands and bosses, with help while you type."), lambda: win.show_page(2)),
            Tile("palette", _tr("Change how the game looks"), _tr("Paint textures, swap sounds and rename things."), lambda: win.show_page(6)),
            Tile("gauge", _tr("Get more FPS"), _tr("Performance mods and the right settings, with one button."), lambda: win.show_page(10)),
            Tile("shirt", _tr("Change skin"), _tr("See it in 3D before you use it."), win.open_skins),
            Tile("calculator", _tr("Do the maths"), _tr("Portals, anvil, XP, circles and chests."), lambda: win.show_page(7)),
            Tile("gamepad-2", _tr("Play other games"), _tr("Your Steam games and any other you add."), lambda: win.show_page(8))]
        self.columns = 0
        lay.addLayout(self.grid)
        self.arrange(3)
        foot = QHBoxLayout()
        for text, fn in ((_tr("Igor's Box v{}").format(__version__), None), (_tr("Check for updates"), win.look_for_update), (_tr("Update from file…"), win.update_from_file), (_tr("Achievements"), win.open_feats)):
            if fn is None:
                w = QLabel(text)
                w.setObjectName("muted")
            else:
                w = QPushButton(text)
                w.setFlat(True)
                w.clicked.connect(lambda _=False, fn=fn: fn())
                if fn == win.open_feats:
                    self.b_feats = w
            foot.addWidget(w)
        foot.addStretch()
        lay.addLayout(foot)
        lay.addStretch()

    def arrange(self, n):
        if n == self.columns:
            return
        self.columns = n
        for i, t in enumerate(self.tiles):
            self.grid.addWidget(t, i // n, i % n)
        for c in range(3):
            self.grid.setColumnStretch(c, 1 if c < n else 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.arrange(3 if self.width() >= 720 else 2)

    def play_recent(self, item):
        r = self.recent.row(item)
        if 0 <= r < len(self.recent_items):
            inst, world = self.recent_items[r]
            self.win.launch(inst, world=world.folder)

    def refresh(self):
        w = self.win
        self.b_feats.setVisible(bool(w.settings["feats"]))
        acct = w.accounts.selected()
        last = max(w.instances, key=lambda i: i.last_played, default=None)
        played = bool(last and last.last_played)
        ready = bool(acct) and played
        self.hero.setText(_tr("Hi, {}!").format(acct.name) if acct else _tr("Welcome to Igor's Box"))
        self.sub.setText(_tr("Press Ctrl+K at any time to search for anything in the app.") if ready else _tr("Minecraft, servers, datapacks and more in one place. Three steps and you are playing:"))
        done = (bool(acct), bool(w.instances), played)
        self.first.setVisible(not all(done))
        now = next((i for i, d in enumerate(done) if not d), 3)
        for i, (mark, b) in enumerate(self.steps):
            mark.setPixmap(icons.pixmap("circle-check" if done[i] else "circle", "accent" if done[i] or i == now else "muted", 24))
            b.setVisible(not done[i])
            b.setEnabled(i == now or i == 1)
            b.setDefault(i == now)
        self.cont.setVisible(played)
        if played:
            self.pic.setPixmap(instance_icon(last.loader, last.icon).pixmap(56, 56))
            self.cont_name.setText(last.name)
            self.cont_sub.setText(f"{sources.LOADERS[last.loader]} {last.mc}  ·  {worldfiles.ago(last.last_played)}")
        try:
            self.recent_items = worldfiles.recent_worlds(w.instances, 4)
        except Exception:  # noqa: BLE001
            self.recent_items = []
        self.recent.clear()
        for inst, wd in self.recent_items:
            self.recent.addItem(QListWidgetItem(icons.icon("globe", "muted", 18), f"{wd.name}   ·   {inst.name}   ·   {worldfiles.ago(wd.last_played)}"))
        for x in (self.recent, self.recent_head):
            x.setVisible(bool(self.recent_items))
        if self.recent_items:
            self.recent.setFixedHeight(self.recent.sizeHintForRow(0) * len(self.recent_items) + 8)
        while self.opened_row.count():
            old = self.opened_row.takeAt(0).widget()
            if old:
                old.deleteLater()
        left = []
        for key, icon, page, what in (("last_pack", "braces", 2, lambda p: w.dp.open_pack(p)), ("last_respack", "palette", 6, lambda p: w.rp.open_pack(p))):
            p = w.settings[key]
            if p and Path(p).is_dir():
                left.append((Path(p).name, icon, lambda page=page, p=p, what=what: (w.show_page(page), what(p))))
        left += [(s.name, "server", lambda s=s: (w.show_page(3), w.sv.refresh(select=s.id))) for s in w.sv.servers[:2]] if hasattr(w, "sv") else []
        for text, icon, fn in left:
            b = icons.put(QPushButton(text), icon)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            self.opened_row.addWidget(b)
        self.opened_row.addStretch()
        self.opened.setVisible(bool(left))
