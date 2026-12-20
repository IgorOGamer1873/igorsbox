"""The achievements of Igor's Box: the list, and the little notice when there is a new one."""
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QVBoxLayout, QWidget

from . import feats, icons, paths
from .i18n import _tr
from .ui import EscDialog
from .ui_shell import scrolled


class Toast(QFrame):
    """In a corner of the window, over everything, for a few seconds. A click sends it away."""

    def __init__(self, win, fid):
        super().__init__(win)
        icon, name, _what = feats.ALL[fid]
        self.setObjectName("card")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 18, 10)
        row.setSpacing(12)
        row.addWidget(icons.label(QLabel(), icon, "accent", 28))
        a, b = QLabel(_tr("New achievement!")), QLabel(name)
        a.setObjectName("muted")
        b.setObjectName("section")
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(a)
        col.addWidget(b)
        row.addLayout(col)
        self.adjustSize()
        self.move(win.width() - self.width() - 18, 18)
        self.show()
        self.raise_()

    def mousePressEvent(self, _e):
        self.hide()


class Announcer(QObject):
    """Receives them from any thread and shows one at a time."""
    new = Signal(str)

    def __init__(self, win):
        super().__init__(win)
        self.win, self.queue, self.toast = win, [], None
        self.new.connect(self.got)
        feats.listener = self.new.emit

    def got(self, fid):
        self.queue.append(fid)
        if not self.toast:
            self.next()

    def next(self):
        if self.toast:
            self.toast.deleteLater()
            self.toast = None
        if self.queue:
            self.toast = Toast(self.win, self.queue.pop(0))
            QTimer.singleShot(5000, self, self.next)


def catch_up(win):
    """The first time: what was already done counts, without a flood of notices."""
    if feats.FILE.exists() or not feats.on:
        return
    from . import playit
    sv, n = win.sv.servers, win.instances

    def some(d, pattern="*"):
        return d.is_dir() and any(d.glob(pattern))
    feats.catch_up(first_instance=n, five_instances=len(n) >= 5, first_game=any(i.last_played for i in n), first_server=sv, server_on=any((s.world_dir() / "level.dat").is_file() for s in sv),
                   mod=any(some(i.game_dir / "mods", "*.jar") for i in n), playit=any(playit.shared(s.id) for s in sv), first_datapack=win.settings["last_pack"], respack=win.settings["last_respack"],
                   map=some(paths.CACHE / "world-maps"), editor=some(paths.DATA / "world-edits"))


class FeatsDialog(EscDialog):
    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle(_tr("Achievements of Igor's Box"))
        self.resize(680, 560)
        lay = QVBoxLayout(self)
        got = feats.got()
        n = QLabel(_tr("{} of {} done ({}%)").format(len(got), len(feats.ALL), 100 * len(got) // len(feats.ALL)))
        lay.addWidget(n)
        box = QWidget()
        grid = QGridLayout(box)
        grid.setSpacing(8)
        for i, (fid, (icon, name, what)) in enumerate(feats.ALL.items()):
            c = QFrame()
            c.setObjectName("card")
            row = QHBoxLayout(c)
            row.setSpacing(12)
            row.addWidget(icons.label(QLabel(), icon, "accent" if fid in got else "muted", 28))
            a, b = QLabel(name), QLabel(what + (time.strftime("  ·  %d/%m/%Y", time.localtime(got[fid])) if fid in got else ""))
            a.setObjectName("section" if fid in got else "muted")
            b.setObjectName("muted")
            b.setWordWrap(True)
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(a)
            col.addWidget(b)
            row.addLayout(col, 1)
            grid.addWidget(c, i // 2, i % 2)
        lay.addWidget(scrolled(box), 1)
        bb = QDialogButtonBox()
        again = bb.addButton(_tr("Start over"), QDialogButtonBox.ResetRole)
        again.setAutoDefault(False)
        again.clicked.connect(lambda: self.again())
        ok = bb.addButton(_tr("Close"), QDialogButtonBox.RejectRole)
        ok.setDefault(True)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def again(self):
        if QMessageBox.question(self, self.windowTitle(), _tr("Forget all the achievements of Igor's Box and start over?")) == QMessageBox.Yes:
            feats.reset()
            self.accept()
