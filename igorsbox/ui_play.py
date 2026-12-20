"""Panel next to the list of instances: everything about the one that is selected."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QMenu, QPushButton, QScrollArea, QVBoxLayout

from . import icons, sources, worldfiles
from .i18n import _tr
from .ui import instance_icon
from .ui_shell import fill_menu


class InstancePanel(QScrollArea):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setFixedWidth(270)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QFrame()
        body.setObjectName("side")
        self.setWidget(body)
        lay = QVBoxLayout(body)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(8)
        self.pic, self.title, self.sub = QLabel(), QLabel(""), QLabel("")
        self.title.setObjectName("title")
        self.sub.setObjectName("muted")
        for lb in (self.pic, self.title, self.sub):
            lb.setAlignment(Qt.AlignHCenter)
            lb.setWordWrap(lb is not self.pic)
            lay.addWidget(lb)
        self.b_play = icons.put(QPushButton(_tr("Play")), "play", "on_accent")
        self.b_play.setObjectName("big")
        self.b_play.setDefault(True)
        self.b_play.clicked.connect(lambda: win.stop_game() if win.current() and win.is_running(win.current().id) else win.launch())
        lay.addSpacing(4)
        lay.addWidget(self.b_play)
        lay.addSpacing(6)
        self.links = {}
        for key, text, icon, fn in (("mods", _tr("Mods"), "puzzle", lambda: win.manage_instance("mods")), ("worlds", _tr("Worlds"), "globe", lambda: win.manage_instance("worlds")),
                                    ("packs", _tr("Resource packs"), "palette", lambda: win.manage_instance("resourcepacks")), ("shots", _tr("Screenshots"), "image", lambda: win.manage_instance("screenshots")),
                                    ("fast", _tr("Optimize"), "gauge", win.optimize), ("all", _tr("Manage everything"), "settings-2", lambda: win.manage_instance()), ("folder", _tr("Open folder"), "folder-open", win.open_folder)):
            b = icons.put(QPushButton(text), icon)
            b.setObjectName("navitem")
            b.clicked.connect(lambda _=False, fn=fn: fn())
            self.links[key] = b
            lay.addWidget(b)
        self.b_more = icons.put(QPushButton(_tr("More options")), "ellipsis")
        self.b_more.setObjectName("navitem")
        self.more_menu = fill_menu(QMenu(self), (
            (_tr("Change version…"), "layers", win.change_version), (_tr("Go back to a previous version…"), "rotate-ccw", win.revert_version), None,
            (_tr("Duplicate…"), "copy", win.duplicate_instance), (_tr("Export modpack (.mrpack)…"), "upload", win.export_instance), (_tr("Share by code…"), "link", win.share_code),
            (_tr("Log…"), "scroll-text", lambda: win.manage_instance("log")), None, (_tr("Delete"), "trash-2", win.delete_instance)))
        self.b_more.clicked.connect(lambda: self.more_menu.popup(self.b_more.mapToGlobal(self.b_more.rect().bottomLeft())))
        lay.addWidget(self.b_more)
        lay.addStretch()

    def show_for(self, i):
        self.setVisible(i is not None)
        if not i:
            return
        self.pic.setPixmap(instance_icon(i.loader, i.icon).pixmap(64, 64))
        self.title.setText(i.name)
        lines = [f"{sources.LOADERS[i.loader]} {i.mc}"]
        if i.last_played:
            lines.append(_tr("Played {}").format(worldfiles.ago(i.last_played)))
        if i.play_seconds >= 60:
            lines.append(_tr("{}h {}m in total").format(i.play_seconds // 3600, i.play_seconds // 60 % 60))
        self.sub.setText("\n".join(lines))
        self.links["mods"].setVisible(i.loader != "vanilla")
        busy = self.win.is_running(i.id)
        icons.put(self.b_play, "square" if busy else "play", "on_accent")
        self.b_play.setText(_tr("Close the game") if busy else _tr("Play"))
