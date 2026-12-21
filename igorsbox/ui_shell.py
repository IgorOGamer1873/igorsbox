"""Pieces shared by the main window: tiles, page headers, empty screens, the account window and the Ctrl+K search."""
import unicodedata

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from . import icons
from .i18n import _tr
from .ui import EscDialog


class Tile(QPushButton):
    """A big button with icon, title and one line that says what it is for."""

    def __init__(self, icon, title, text, fn=None, checkable=False):
        super().__init__()
        self.setObjectName("tile")
        self.setCursor(Qt.PointingHandCursor)
        self.setCheckable(checkable)
        self.setAutoDefault(False)
        self.setAccessibleName(title)
        self.setAccessibleDescription(text)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(12)
        pic = icons.label(QLabel(), icon, "accent", 26)
        pic.setFixedWidth(28)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.head, self.sub = QLabel(title), QLabel(text)
        self.head.setObjectName("section")
        self.sub.setObjectName("muted")
        self.sub.setWordWrap(True)
        for w in (pic, self.head, self.sub):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        col.addWidget(self.head)
        col.addWidget(self.sub)
        col.addStretch()
        row.addWidget(pic, 0, Qt.AlignTop)
        row.addLayout(col, 1)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        if fn:
            self.clicked.connect(lambda _=False: fn())

    def sizeHint(self):
        return QSize(230, self.heightForWidth(max(200, self.width())))

    def minimumSizeHint(self):
        return QSize(180, self.heightForWidth(max(200, self.width())))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return max(64, self.layout().heightForWidth(w))


class PageHead(QFrame):
    """Title of a page and one line about it."""

    def __init__(self, title, text, *extra):
        super().__init__()
        self.setObjectName("head")
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 12, 18, 10)
        col = QVBoxLayout()
        col.setSpacing(0)
        t, s = QLabel(title), QLabel(text)
        t.setObjectName("title")
        s.setObjectName("muted")
        s.setWordWrap(True)
        col.addWidget(t)
        col.addWidget(s)
        row.addLayout(col, 1)
        for w in extra:
            row.addWidget(w, 0, Qt.AlignVCenter)


def scrolled(w):
    """A tall page inside a scroll area, so the window still fits a small screen."""
    from PySide6.QtWidgets import QScrollArea
    a = QScrollArea()
    a.setWidgetResizable(True)
    a.setWidget(w)
    return a


def empty_page(icon, title, text, actions, steps=()):
    """Screen for "nothing here yet": says what this is and what to do next. actions: (text, icon, fn); the first is the main one."""
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setAlignment(Qt.AlignCenter)
    lay.setSpacing(12)
    pic = icons.label(QLabel(), icon, "accent", 52)
    head, sub = QLabel(title), QLabel(text)
    head.setObjectName("hero")
    sub.setObjectName("muted")
    sub.setWordWrap(True)
    sub.setAlignment(Qt.AlignCenter)
    sub.setFixedWidth(520)
    lay.addWidget(pic, 0, Qt.AlignHCenter)
    lay.addWidget(head, 0, Qt.AlignHCenter)
    lay.addWidget(sub, 0, Qt.AlignHCenter)
    if steps:
        tips = QLabel("<br>".join(f"<b>{i}.</b>&nbsp; {t}" for i, t in enumerate(steps, 1)))
        lay.addWidget(tips, 0, Qt.AlignHCenter)
    row = QHBoxLayout()
    row.setAlignment(Qt.AlignCenter)
    row.setSpacing(8)
    for i, (label, name, fn) in enumerate(actions):
        b = icons.put(QPushButton(label), name, "on_accent" if i == 0 else "text")
        b.setDefault(i == 0)
        b.clicked.connect(lambda _=False, fn=fn: fn())
        row.addWidget(b)
    lay.addLayout(row)
    return w


def tool(text, icon, entries, parent):
    """Toolbar button that opens a menu. entries: (text, icon, fn) or None for a line."""
    from PySide6.QtWidgets import QMenu
    b, m = QToolButton(), QMenu(parent)
    b.setText(text)
    icons.put(b, icon)
    b.setIconSize(QSize(22, 22))
    b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
    b.setPopupMode(QToolButton.InstantPopup)
    fill_menu(m, entries)
    b.setMenu(m)
    return b


def fill_menu(m, entries):
    for e in entries:
        if e is None:
            m.addSeparator()
            continue
        text, icon, fn = e
        a = m.addAction(text)
        if icon:
            icons.put(a, icon)
        a.triggered.connect(lambda _=False, fn=fn: fn())
    return m


class AccountDialog(EscDialog):
    """First question of every new player: who are you? `choice` is "msa" or "offline"."""

    def __init__(self, parent, launching=False):
        super().__init__(parent)
        self.choice = None
        self.setWindowTitle(_tr("Add account"))
        self.setFixedWidth(500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)
        t = QLabel(_tr("Which account do you play with?"))
        t.setObjectName("title")
        lay.addWidget(t)
        if launching:
            s = QLabel(_tr("The game needs to know your name before it opens. This is asked only once."))
            s.setObjectName("muted")
            s.setWordWrap(True)
            lay.addWidget(s)
        lay.addWidget(Tile("circle-check", _tr("Microsoft account"), _tr("I bought Minecraft. Works in every server, with my skin."), lambda: self.pick("msa")))
        lay.addWidget(Tile("circle-user-round", _tr("Offline account"), _tr("Only a name, with no password. Good for playing alone and in servers that accept it."), lambda: self.pick("offline")))
        b = QPushButton(_tr("Not now"))
        b.setFlat(True)
        b.clicked.connect(self.reject)
        lay.addWidget(b, 0, Qt.AlignHCenter)

    def pick(self, what):
        self.choice = what
        self.accept()


# ---------- search ----------
def plain(t):
    return "".join(c for c in unicodedata.normalize("NFKD", t.lower()) if not unicodedata.combining(c))


def match(entries, text):
    """Entries (title, place, icon, fn[, more words]) that have every word; titles that start with the text come first."""
    words, t = plain(text).split(), plain(text).strip()
    hits = []
    for i, e in enumerate(entries):
        title = plain(e[0])
        hay = " ".join((title, plain(e[1]), plain(e[4]) if len(e) > 4 else ""))
        if all(w in hay for w in words):
            hits.append((0 if title.startswith(t) else 1 if all(w in title for w in words) else 2, i, e))
    return [e for _s, _i, e in sorted(hits, key=lambda h: h[:2])]


class SearchDialog(EscDialog):
    """Ctrl+K: type what you want and press Enter."""

    def __init__(self, parent, entries):
        super().__init__(parent)
        self.entries, self.found, self.go = entries, [], None
        self.setWindowTitle(_tr("Search"))
        self.resize(560, 420)
        lay = QVBoxLayout(self)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(_tr("What do you want to do? For example: skin, backup, anvil…"))
        self.edit.setClearButtonEnabled(True)
        self.list = QListWidget()
        self.list.setIconSize(QSize(20, 20))
        self.list.itemClicked.connect(lambda _i: self.choose())
        self.none = QLabel(_tr("Nothing found. Try another word."))
        self.none.setObjectName("muted")
        self.none.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.edit)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.none)
        self.edit.textChanged.connect(self.fill)
        self.edit.returnPressed.connect(self.choose)
        self.edit.installEventFilter(self)
        self.fill()

    def fill(self, *_):
        self.found = match(self.entries, self.edit.text())[:60]
        self.list.clear()
        for e in self.found:
            self.list.addItem(QListWidgetItem(icons.icon(e[2], size=20), f"{e[0]}   ·   {e[1]}"))
        self.list.setCurrentRow(0)
        self.none.setVisible(not self.found)

    def eventFilter(self, o, e):
        if o is self.edit and e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Down, Qt.Key_Up) and self.found:
            n = self.list.count()
            self.list.setCurrentRow((self.list.currentRow() + (1 if e.key() == Qt.Key_Down else -1)) % n)
            return True
        return super().eventFilter(o, e)

    def choose(self):
        r = self.list.currentRow()
        if 0 <= r < len(self.found):
            self.go = self.found[r][3]
            self.accept()


def entries(win):
    """Everything the search knows."""
    from . import worldfiles
    P = _tr("Page")
    out = [(_tr("Home"), P, "house", lambda: win.show_page(0))]
    out += [(b.text().strip(), P, icon, b.click, words) for b, icon, words in win.nav_items]
    for i in sorted(win.instances, key=lambda i: -i.last_played):
        out.append((_tr("Play {}").format(i.name), _tr("Instance"), "play", lambda i=i: (win.select(i.id), win.launch(i)), _tr("start open launch")))
        out.append((_tr("Manage {}").format(i.name), _tr("Instance"), "settings-2", lambda i=i: (win.select(i.id), win.manage_instance()), "worlds"))
        if i.loader != "vanilla":
            out.append((_tr("Add mods to {}").format(i.name), _tr("Instance"), "puzzle", lambda i=i: (win.select(i.id), win.manage_instance("mods")), "mods install"))
    try:
        for inst, wd in worldfiles.recent_worlds(win.instances, 12):
            out.append((_tr("Enter the world {}").format(wd.name), inst.name, "globe", lambda i=inst, w=wd: win.launch(i, world=w.folder), _tr("play")))
    except Exception:  # noqa: BLE001  (an unreadable world must not break the search)
        pass
    for n, (text, icon, words) in enumerate(((_tr("Find items in a world"), "search", _tr("chest diamond lost where")), (_tr("Map of a world"), "map", _tr("see from above chunk")), (_tr("Edit a world"), "pencil", _tr("gamerule inventory spawn time weather")), (_tr("Advancements of a world"), "trophy", _tr("achievements missing biomes progress")),
                                              (_tr("Advancements of a world"), "trophy", _tr("achievements missing")), (_tr("Statistics and ranking of a world"), "chart-column", _tr("hours played deaths distance recap picture")), (_tr("NBT of a world"), "braces", _tr("level.dat edit values tree")))):
        out.append((text, _tr("Worlds"), icon, lambda n=n: (win.show_page(9), win.worlds.tabs.setCurrentIndex(n)), words))
    for s in win.sv.servers:
        out.append((s.name, _tr("Server"), "server", lambda s=s: (win.show_page(3), win.sv.refresh(select=s.id)), "server playit"))
    L, D, F, A = _tr("Launcher"), _tr("Datapack Editor"), _tr("Resource Pack Editor"), _tr("App")

    def on(page, fn):
        return lambda: (win.show_page(page), fn())

    out += [
        (_tr("New instance"), L, "plus", on(1, win.add_instance), _tr("create install minecraft version")),
        (_tr("Import a modpack (.mrpack)"), L, "download", on(1, win.import_mrpack), "curseforge modrinth"),
        (_tr("Instance from a code"), L, "link", on(1, win.import_code), _tr("friend share paste")), (_tr("Share an instance by code"), L, "link", on(1, win.share_code), _tr("friend send")),
        (_tr("Optimize"), L, "gauge", win.optimize, _tr("performance fps slow lag fast mods memory sodium")), (_tr("Bring from the official launcher"), L, "download", on(1, win.import_official), ".minecraft tlauncher"),
        (_tr("Import from Prism or MultiMC"), L, "download", on(1, win.import_prism)),
        (_tr("Transfer worlds and instances"), L, "arrow-left-right", on(1, win.open_transfer), _tr("copy move another launcher")),
        (_tr("Ready-made versions"), L, "layers", on(1, win.open_versions), "presets"),
        ("Fusion", L, "rocket", on(1, win.open_fusion), _tr("rust faster minecraft play")),
        (_tr("Screenshot gallery"), L, "images", win.open_gallery, "prints screenshots"),
        (_tr("Change skin"), L, "shirt", win.open_skins, "skin cape"),
        (_tr("Cleanup: free disk space"), L, "brush-cleaning", win.open_cleanup, _tr("delete space old")),
        (_tr("Add a Microsoft account"), A, "circle-user-round", win.add_msa, "login microsoft"),
        (_tr("Add an offline account"), A, "circle-user-round", win.add_offline, "login"),
        (_tr("New server"), _tr("Server"), "plus", on(3, win.sv.new_server), _tr("play with friends host")),
        (_tr("Connect to playit.gg"), _tr("Server"), "globe", on(3, win.sv.open_playit), _tr("friends internet address ip tunnel")),
        (_tr("Invite friends to the server"), _tr("Server"), "user-plus", on(3, win.sv.b_invite.click), _tr("code modpack share")), (_tr("Server tasks"), _tr("Server"), "clock", on(3, lambda: win.sv.tabs.setCurrentWidget(win.sv.tasks)), _tr("schedule restart backup automatic")),
        (_tr("Discord notices"), _tr("Server"), "message-circle", on(3, win.sv.open_discord), "webhook"), (_tr("Server performance"), _tr("Server"), "activity", on(3, win.sv.open_lag), _tr("lag tps memory slow")),
        (_tr("New datapack"), D, "plus", on(2, win.dp.new_pack)), (_tr("Open a datapack"), D, "folder-open", on(2, win.dp.open_dialog)),
        (_tr("New resource pack"), F, "plus", on(6, win.rp.new_pack), _tr("texture sound")), (_tr("Open a resource pack"), F, "folder-open", on(6, win.rp.open_dialog), _tr("texture sound")),
        (_tr("Achievements of Igor's Box"), A, "trophy", win.open_feats, _tr("trophy fun")),
        (_tr("Check for updates"), A, "refresh-cw", win.look_for_update, _tr("new version"))]
    if win.dp.root:
        out += [(a.text(), D, "braces", on(2, a.trigger), a.toolTip()) for a in win.dp.search_actions]
    for i in range(win.calc.tabs.count()):
        out.append((win.calc.tabs.tabText(i), _tr("Calculators"), "calculator", on(7, lambda i=i: win.calc.tabs.setCurrentIndex(i)), _tr("calculator")))
    for i, (name, words) in enumerate(win.settings_pages()):
        out.append((name, _tr("Settings"), "settings", lambda i=i: win.open_settings(i), words))
    return out
