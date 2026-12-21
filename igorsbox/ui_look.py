"""The same look for every window: a heading that says what it is for, an icon on each button, lists that explain themselves when empty.

The texts are the keys (in English, as in the code), so a new button called "Delete" gets its icon without any work."""
from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtWidgets import QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QListWidget, QMenu, QPushButton, QSizePolicy, QToolButton, QVBoxLayout

from . import icons
from .i18n import T, _tr

ICON_OF = {
    "trash-2": "Delete|Remove|Remove Fusion|Delete from library|Remove selected|Uninstall|Delete file|Delete downloaded test servers|Remove what is ticked|Remove from library|Delete profile|Remove row|Clear|Clear finished|Remove Igor's Box's launcher|Remove launcher from Igor's Box|Remove the Igor's Box launcher|Remove selected build",
    "folder-open": "Open folder|FC mods folder|Show in folder|Open logs folder|Open settings folder|Open Igor's Box data folder|Browse|Steam folder|Open|Add files|Use existing|Choose .json|Choose|Add from file|Add .zip|Show folder",
    "refresh-cw": "Reload|Refresh|Refresh Steam|Scan again|Look again|Check for updates|Run /reload|Update|Update all|Update now|Restart",
    "copy": "Copy|Copy image|Copy command|Copy code|Copy summary|Duplicate|Copy file name|Copy address for this computer|Copy address for my network|Copy selected →",
    "play": "Do it now|Play|Launch|Launch the test|Play this world|Start|Resume|Run the test|Run command with output|Listen|Continue the search|Run .exe|Play Fusion|Play with mods (FC)",
    "square": "Stop|Kill game|Force stop|End process|Force end|End selected", "pause": "Pause",
    "download": "Install what is ticked|Bring|Download|Download mods|Install|Install AppImage|Install .flatpak / .flatpakref|Download launcher|Download the original textures, sounds and texts|Import world|Install latest build|Save the original as|Import from username|Install from Datapack Editor",
    "upload": "Export .zip|Upload", "save": "Save|Save settings|Save profile|Save a version now|Save my current skin|Keep the mods as they are now",
    "x": "The problem happened|Close|Cancel", "rotate-ccw": "Stop and put the mods back", "arrow-right": "Skip this version|Next|Continue", "history": "Backups|Go back to a previous version|Go back to this one|Go back to this version|Restore selected|Back to the original|Bring back only this file|Start over",
    "archive": "Back up now|Back up and change", "layers": "Change version|Change without a backup", "wrench": "Fix everything|See and fix", "zap": "Optimize everything", "gauge": "Performance mods", "plus": "Add a value|Add|New task|New profile|New sound|Add row|Add game|New instance|New Fusion instance|New world|Create instance|Create|Create in the datapack|New…",
    "link": "Make the code", "pencil": "Pencil|Edit|Edit profile|Paint|Rename", "image": "Choose image|Replace with an image", "replace": "Replace all|Replace with a sound", "search": "Search|Find the guilty mod",
    "puzzle": "Open mods|Enable / disable", "external-link": "Open page|Open the page|Open sign-in page|Open in another program|Open launcher|Open Gear Lever", "settings": "Open Settings|Launch options",
    "stethoscope": "Explain this log", "scroll-text": "View log|Show output", "star": "Favorite|Remove favorite", "eye-off": "Hide", "eye": "Unhide|Show more", "info": "Details",
    "crown": "Make operator", "user-minus": "Remove operator|Remove from whitelist", "user-plus": "Add account|Add to whitelist", "door-open": "Kick", "ban": "Ban", "shield-check": "Unban", "monitor": "Run in Igor's Box",
    "list-checks": "All|Select all", "circle-dashed": "None|Select none", "arrow-up": "Go to top", "check": "Apply to my account|It worked|Leave it off and finish|Create it|OK", "text-cursor-input": "Insert into editor|Insert|Use the colour above", "log-in": "Sign in",
    "undo-2": "Undo|Undo last answer", "redo-2": "Redo", "eraser": "Eraser", "paint-bucket": "Fill", "pipette": "Pick colour|Pick", "clock": "Later", "file-plus": "New file|New function", "folder-plus": "New folder",
    "rocket": "Fusion", "key-round": "Trouble? Use a pasted address instead", "settings-2": "Manage", "map-pinned": "Items, map and editing"}
_names = {}


def plain_text(t):
    return t.replace("&", "").strip(" .…▶■→+✖").lower()


def icon_for(text):
    if not _names:
        for name, texts in ICON_OF.items():
            for t in texts.split("|"):
                for v in (t, T(t), T(t + "…"), T("▶  " + t), T("■  " + t)):
                    _names.setdefault(plain_text(v), name)
    return _names.get(plain_text(text)) if text else None


def dress_buttons(root, roomy=False):
    """Icons for the push buttons that have none. `roomy` also stops them from being squeezed (windows, not pages)."""
    for b in root.findChildren(QPushButton):
        if b.objectName() in ("tile", "navitem", "brandbtn", "searchbtn") or b.isFlat() or isinstance(b.parent(), QDialogButtonBox):
            continue
        name = icon_for(b.text()) if b.icon().isNull() else None
        if name:
            if b.text()[:1] in "▶■":
                b.setText(b.text()[1:].strip())
            icons.put(b, name, "on_accent" if b.isDefault() else "text")
        if (roomy or b.isDefault()) and b.text():
            b.setMinimumWidth(max(b.minimumWidth(), b.sizeHint().width() + (10 if b.isDefault() else 2)))


def dress_tools(root):
    for b in root.findChildren(QToolButton):
        name = icon_for(b.text()) if b.text() and b.icon().isNull() and not b.defaultAction() else None
        if name:
            b.setIcon(icons.icon(name))
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)


def popup(menu, pos):
    """Context menus with the same icons as the buttons."""
    for a in menu.actions():
        if a.icon().isNull() and not a.isSeparator():
            name = icon_for(a.text())
            if name:
                a.setIcon(icons.icon(name))
    return menu.exec(pos)


def more(*buttons, text=None, parent=None):
    """One button with a menu in place of many. The real buttons stay (hidden), so what enables or renames them keeps working.
    None makes a line."""
    b = icons.put(QPushButton(text or _tr("More")), "ellipsis")
    b.setAutoDefault(False)
    b.hidden_buttons = buttons
    for x in buttons:
        if x is not None:
            x.setParent(b)
            x.hide()

    def show():
        m = QMenu(b)
        for x in buttons:
            if x is None:
                m.addSeparator()
                continue
            a = m.addAction(x.text())
            a.setEnabled(x.isEnabled())
            a.setToolTip(x.toolTip())
            a.triggered.connect(lambda _=False, x=x: x.click())
        popup(m, b.mapToGlobal(b.rect().bottomLeft()))
    b.clicked.connect(lambda: show())
    return b


def needs_selection(view, *buttons):
    """These buttons only make sense with something selected."""
    def sync(*_):
        try:
            on = bool(view.selectedItems())
            for b in buttons:
                b.setEnabled(on)
        except RuntimeError:  # the window is closing and the list is already gone
            pass
    view.itemSelectionChanged.connect(sync)
    m = view.model()
    m.modelReset.connect(sync)
    m.rowsRemoved.connect(sync)
    sync()


class EmptyHint(QObject):
    """Text in the middle of a list while it has no rows."""

    def __init__(self, view, icon, title, text=""):
        super().__init__(view)
        self.view = view
        self.box = QFrame(view.viewport())
        self.box.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.box.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(self.box)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(6)
        pic, self.head, self.sub = icons.label(QLabel(), icon, "muted", 34), QLabel(title), QLabel(text)
        self.head.setObjectName("section")
        self.sub.setObjectName("muted")
        for w in (self.head, self.sub):
            w.setAlignment(Qt.AlignCenter)
            w.setWordWrap(True)
        self.sub.setVisible(bool(text))
        lay.addWidget(pic, 0, Qt.AlignHCenter)
        lay.addWidget(self.head)
        lay.addWidget(self.sub)
        view.viewport().installEventFilter(self)
        m = view.model()
        for s in (m.rowsInserted, m.rowsRemoved, m.modelReset, m.layoutChanged):
            s.connect(self.sync)
        self.sync()

    def sync(self, *_):
        try:
            self.box.setVisible(self.view.model().rowCount() == 0)
            self.box.setGeometry(self.view.viewport().rect())
        except RuntimeError:  # the window is closing and the list is already gone
            pass

    def eventFilter(self, o, e):
        if e.type() == QEvent.Resize:
            self.box.setGeometry(self.view.viewport().rect())
        return False


def side_nav(tabs, names, width=190):
    """The tabs of a QTabWidget as a list at its left, with icons. Returns the list."""
    nav = QListWidget()
    nav.setObjectName("navlist")
    nav.setFixedWidth(width)
    nav.setIconSize(QSize(18, 18))
    tabs.tabBar().hide()
    tabs.setDocumentMode(True)
    for i in range(tabs.count()):
        nav.addItem(tabs.tabText(i))
    icons.keep(nav, lambda n: [n.item(i).setIcon(icons.icon(name)) for i, name in enumerate(names)])
    nav.setCurrentRow(tabs.currentIndex())
    nav.currentRowChanged.connect(lambda r: tabs.setCurrentIndex(r) if r >= 0 else None)
    tabs.currentChanged.connect(nav.setCurrentRow)
    return nav


def tab_icons(tabs, *names):
    tabs.setIconSize(QSize(16, 16))
    icons.keep(tabs, lambda t: [t.setTabIcon(i, icons.icon(n)) for i, n in enumerate(names)])


# ---------- headings of the windows ----------
# class name: (icon, title, one line). No title = the title of the window.
HEADS = {
    "CleanupDialog": ("brush-cleaning", _tr("Free disk space"), ""),
    "GalleryDialog": ("images", _tr("Your screenshots"), _tr("From all your instances, newest first. Double-click to open one.")),
    "SkinsDialog": ("shirt", _tr("Your skins"), _tr("Choose one to see it in 3D, then press the red button to wear it.")),
    "ModsDialog": ("download", "", _tr("Choose something in the list and press Install. What it needs to work comes along.")),
    "TransferDialog": ("arrow-left-right", _tr("Transfer"), ""),
    "VersionsDialog": ("layers", _tr("Ready-made versions"), _tr("A new instance with mods already chosen and tested together.")),
    "TroubleDialog": ("wrench", _tr("The mods need attention"), ""),
    "ReportDialog": ("circle-check", "", ""),
    "OfficialDialog": ("box", _tr("Bring from the official launcher"), _tr("Your profiles, worlds and mods, as new instances. The originals stay where they are.")),
    "AddDialog": ("plus", _tr("Add a value"), ""),
    "LongDialog": ("pencil", "", ""),
    "FusionInstanceDialog": ("rocket", "Fusion", _tr("Its own worlds, settings and mods")),
    "FCWorldsDialog": ("globe", _tr("FC worlds"), _tr("Choose the world to play with your Fabric mods.")),
    "FCModsDialog": ("download", "", _tr("Fabric mods for FC from Modrinth. What they need comes along. CurseForge comes later.")),
    "FCWorldDialog": ("globe", "", ""),
    "GameDialog": ("gamepad-2", "", _tr("Any game or program of yours. Only the name and the program are needed.")),
    "EditInstanceDialog": ("settings-2", "", ""),
    "LegacyLoginDialog": ("log-in", _tr("Sign in with Microsoft"), _tr("The sign-in happens on Microsoft's own page. Igor's Box never sees your password.")),
    "LoginDialog": ("log-in", _tr("Sign in with Microsoft"), _tr("The sign-in happens on Microsoft's own page. Igor's Box never sees your password.")),
    "UpdateDialog": ("sparkles", _tr("There is a new version"), ""),
    "ExplainDialog": ("stethoscope", _tr("What happened?"), _tr("What Igor's Box recognised in the log, and how to fix it.")),
    "CrashDialog": ("triangle-alert", _tr("The game closed with an error"), _tr("Calm down: this happens, and your worlds are still there.")),
    "WorldBackupsDialog": ("archive", "", _tr("Copies of this world, to go back if something goes wrong.")),
    "ProfileDialog": ("list-checks", _tr("Mod profile"), ""),
    "HuntDialog": ("search", _tr("Find the guilty mod"), ""),
    "ConfirmChangeDialog": ("layers", "", _tr("See what changes before deciding.")),
    "GoBackDialog": ("history", _tr("Go back to a previous version"), ""),
    "NewPackDialog": ("braces", _tr("New datapack"), _tr("Give it a name and choose the Minecraft version. The folders and files are made for you.")),
    "NewFileDialog": ("file-plus", _tr("New file"), _tr("Choose what it is and Igor's Box starts it with the right content.")),
    "WorldPicker": ("globe", "", ""), "ProblemsDialog": ("list-checks", _tr("Check of the datapack"), _tr("Double-click a problem to go to the line.")),
    "HelpDialog": ("circle-question-mark", _tr("Help of the editor"), ""), "QuickOpenDialog": ("search", _tr("Open a file"), _tr("Type part of the name and press Enter.")),
    "TellrawDialog": ("message-circle", _tr("Chat message"), _tr("Write it as you want to see it. The command is made for you.")),
    "ColorDialog": ("palette", _tr("Colours"), _tr("Choose a colour and copy it in the form the command needs.")),
    "HistoryDialog": ("history", _tr("History of the datapack"), _tr("Saved versions: choose one to see what changed, and go back if you want.")),
    "MapDialog": ("map", _tr("Map of the datapack"), ""), "TestDialog": ("play", _tr("Test the datapack"), ""),
    "RenameDialog": ("pencil", "", _tr("The name changes here and in every place that uses it.")), "LiveDialog": ("activity", _tr("Live test"), ""),
    "ConvertDialog": ("arrow-right-left", "", _tr("Takes an old datapack to a newer Minecraft, and tells what it could not fix.")),
    "RecipeCreator": ("hammer", "", ""), "LootCreator": ("box", "", ""), "AdvancementCreator": ("star", "", ""), "ItemCreator": ("wand-sparkles", "", ""), "BossCreator": ("crown", "", ""),
    "EnchantmentCreator": ("sparkles", "", ""), "TradeCreator": ("handshake", "", ""), "DialogCreator": ("message-square", "", ""), "StructureCreator": ("landmark", "", ""), "BiomeCreator": ("trees", "", ""),
    "PackDialog": ("palette", "", _tr("The name and the picture are what players see in the list of the game.")),
    "PaintDialog": ("paintbrush", "", _tr("Click to paint. Each square is one pixel of the texture.")), "ItemDialog": ("wand-sparkles", _tr("New look for an item"), ""),
    "InviteDialog": ("user-plus", "", _tr("They get the right Minecraft, the mods and the address, with nothing to set up.")), "ShareCodeDialog": ("link", "", _tr("A text to send to a friend, who makes the same instance with it.")),
    "FromCodeDialog": ("link", _tr("Instance from a code"), ""), "TaskDialog": ("clock", "", _tr("It runs by itself while Igor's Box is open.")), "DiscordDialog": ("message-circle", _tr("Discord notices"), _tr("Optional. A message in your channel when something happens in this server.")), "ImportPackDialog": ("package", _tr("New server from a modpack"), ""),
    "ChangeVersionDialog": ("layers", "", ""), "RevertDialog": ("history", _tr("Go back to a previous version"), ""),
    "NewServerDialog": ("server", _tr("New server"), _tr("It runs on this PC. You can change all of this later.")),
    "NewAddressDialog": ("globe", _tr("New address"), ""),
    "ChangesDialog": ("list-checks", _tr("Save these changes?"), _tr("A copy of the files that change is made first, so you can undo it.")),
    "UndoDialog": ("undo-2", _tr("Undo a change"), _tr("What Igor's Box changed in this world, the newest first.")),
    "AddItemDialog": ("plus", _tr("Add an item"), ""),
    "RecapDialog": ("image", _tr("Recap of the world"), _tr("A picture to save or to send to your friends.")),
    "FeatsDialog": ("trophy", _tr("Achievements of Igor's Box"), _tr("Just for fun. They stay on this computer, and can be turned off in Settings → Advanced.")),
    "SettingsDialog": ("settings", _tr("Settings"), _tr("Everything already works as it is. Change only what you want.")),
}


def fit_texts(d):
    """Forms do not ask wrapped labels for their height, and the last line got cut."""
    for lb in d.findChildren(QLabel):
        if lb.wordWrap() and lb.isVisibleTo(d) and lb.width() > 60:
            need = lb.heightForWidth(lb.width())
            if need > lb.height():
                lb.setMinimumHeight(need)


def head(icon, title, text=""):
    f = QFrame()
    f.setObjectName("head")
    f.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
    row = QHBoxLayout(f)
    row.setContentsMargins(0, 0, 0, 6)
    row.setSpacing(12)
    row.addWidget(icons.label(QLabel(), icon, "accent", 30), 0, Qt.AlignTop)
    col = QVBoxLayout()
    col.setSpacing(1)
    t = QLabel(title)
    t.setObjectName("title")
    t.setWordWrap(True)
    t.setTextFormat(Qt.PlainText)
    col.addWidget(t)
    f.sub = None
    if text:
        s = f.sub = QLabel(text)
        s.setObjectName("muted")
        s.setWordWrap(True)
        col.addWidget(s)
    row.addLayout(col, 1)
    return f


def dress_window(d):
    """Once per window, when it first shows up."""
    h, lay = HEADS.get(type(d).__name__), d.layout()
    if h and lay is not None:
        f = head(h[0], h[1] or d.windowTitle(), h[2])
        if isinstance(lay, QFormLayout):
            lay.insertRow(0, f)
        elif isinstance(lay, QVBoxLayout):
            lay.insertWidget(0, f)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(max(lay.spacing(), 10))
    for b in d.findChildren(QPushButton):  # Qt paints the first button as the main one when nobody was chosen
        if not b.isDefault() and not isinstance(b.parent(), QDialogButtonBox):
            b.setAutoDefault(False)
    dress_buttons(d, roomy=True)
    dress_tools(d)
    if h and lay is not None:
        lay.activate()
        w = max(d.width(), d.minimumSizeHint().width())
        need = lay.heightForWidth(w) if lay.hasHeightForWidth() else 0
        d.resize(w, max(d.height(), min(max(d.sizeHint().height(), need), 700), d.minimumSizeHint().height()))
