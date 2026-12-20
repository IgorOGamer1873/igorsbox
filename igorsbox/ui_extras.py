"""2.5.0 windows: updates, crash explanations, world backups, world diary and the screenshot gallery."""
import html
import threading
import time
from pathlib import Path

from PySide6.QtCore import QDate, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem,
                               QMessageBox, QPlainTextEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget)

from .i18n import _tr
from . import __version__, crashes, diary, updates, worldbackups as wb
from .core import Cancelled, Progress
from . import icons
from .ui_look import EmptyHint, icon_for
from .ui import EscDialog, ProgressDialog, err_text, run_async, ui_call


def run_job(parent, title, work, ok=None, fail=None):
    """Run work(prog) in a thread behind a progress window with Cancel. fail(e) also receives Cancelled."""
    cancel = threading.Event()
    dlg = ProgressDialog(parent, title, cancel)

    def job():
        return work(Progress(lambda t, f: ui_call(lambda: dlg.update_(t, f)), cancel))

    def good(res):
        dlg.accept()
        if ok:
            ok(res)

    def wrong(e):
        dlg.accept()
        if fail:
            fail(e)
        elif not isinstance(e, Cancelled):
            QMessageBox.critical(parent, title, err_text(e))

    run_async(job, good, wrong)
    dlg.exec()


def nice(mid):
    """minecraft:deepslate_diamond_ore -> Deepslate diamond ore"""
    t = mid.split(":", 1)[-1].split("/")[-1].replace("_", " ")
    return t[:1].upper() + t[1:]


def buttons(*pairs):
    row = QHBoxLayout()
    for text, fn in pairs:
        b = QPushButton(text)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _=False, fn=fn: fn())
        b.setText(text.strip("▶■ "))
        name = icon_for(text)
        if name:
            icons.put(b, name)
        row.addWidget(b)
    row.addStretch()
    return row


# ---------- updates ----------
class UpdateDialog(EscDialog):
    def __init__(self, win, info):
        super().__init__(win)
        self.win, self.info = win, info
        self.setWindowTitle(_tr("Update Igor's Box"))
        self.resize(560, 420)
        lay = QVBoxLayout(self)
        head = QLabel(_tr("<b>Igor's Box {} is out.</b> You have {}.").format(html.escape(info["title"] if info.get("title", "").startswith(info["version"] + " - ") else info["version"]), __version__))
        notes = QPlainTextEdit(info.get("notes") or _tr("No release notes."))
        notes.setReadOnly(True)
        how = updates.method()
        self.msg = QLabel({"pacman": _tr("This copy was installed with pacman. Update the source folder (git pull) and run makepkg -si in it."),
                           "source": _tr("This copy runs from a folder and has no updater. Download the new package from the site and run its installer.")}.get(
                               how, _tr("Your worlds, instances, servers and settings are not touched.")))
        self.msg.setWordWrap(True)
        self.msg.setObjectName("muted")
        row = QHBoxLayout()
        if how in ("script", "exe", "appimage") and info.get("asset"):
            go = QPushButton(_tr("Update now"))
            go.setDefault(True)
            go.clicked.connect(self.start_update)
            row.addWidget(go)
        for text, fn in ((_tr("Open the page"), lambda: QDesktopServices.openUrl(QUrl(info.get("url") or updates.SITE))),
                         (_tr("Skip this version"), self.skip), (_tr("Later"), self.reject)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            row.addWidget(b)
        row.addStretch()
        for w in (head, notes, self.msg):
            lay.addWidget(w)
        lay.addLayout(row)

    def skip(self):
        self.win.settings["skipped_version"] = self.info["version"]
        self.win.settings.save()
        self.reject()

    def start_update(self):
        if self.win.busy_with_games():
            return QMessageBox.information(self, _tr("Update Igor's Box"), _tr("Close the running games and servers first."))

        def ok(path):
            self.accept()
            self.win.run_updater(path)

        run_job(self, _tr("Downloading the update"), lambda prog: updates.fetch(self.info, prog), ok)


# ---------- crash explanation ----------
def findings_html(found):
    out = []
    for f in found:
        sure = "" if f.sure else " <i>(" + _tr("a guess") + ")</i>"
        out.append(f"<p><b>{html.escape(f.title)}</b>{sure}<br>{html.escape(f.advice)}</p>")
    return "".join(out)


class ExplainDialog(EscDialog):
    """What the log says, in plain words."""

    def __init__(self, parent, found):
        super().__init__(parent)
        self.setWindowTitle(_tr("What happened?"))
        self.resize(560, 360)
        lay = QVBoxLayout(self)
        b = QTextBrowser()
        b.setHtml(findings_html(found) if found else "<p>" + _tr("No known problem was recognised in this log. That does not mean it is fine: look for the first lines with “ERROR” or “Caused by”.") + "</p>")
        lay.addWidget(b)


# ---------- world backups ----------
class WorldBackupsDialog(EscDialog):
    def __init__(self, parent, win, inst, world):
        super().__init__(parent)
        self.win, self.inst, self.world, self.files = win, inst, world, []
        self.setWindowTitle(_tr("Backups of “{}”").format(world.name))
        self.resize(620, 420)
        lay = QVBoxLayout(self)
        self.auto = QCheckBox(_tr("Back up changed worlds automatically before launching the game (all instances)"))
        self.auto.setChecked(bool(win.settings["world_backup"]))
        self.auto.toggled.connect(self.set_auto)
        note = QLabel(_tr("Only the newest {} backups of each world are kept. Change that in Settings → Backups.").format(win.settings["world_backup_keep"]))
        note.setObjectName("muted")
        note.setWordWrap(True)
        self.list = QListWidget()
        self.msg = QLabel("")
        self.msg.setObjectName("muted")
        self.msg.setWordWrap(True)
        lay.addWidget(self.auto)
        lay.addWidget(note)
        lay.addLayout(buttons((_tr("Back up now"), self.make), (_tr("Restore selected…"), self.restore), (_tr("Delete"), self.remove),
                              (_tr("Open folder"), self.open_folder)))
        lay.addWidget(self.list, 1)
        lay.addWidget(self.msg)
        self.reload()

    def set_auto(self, on):
        self.win.settings["world_backup"] = bool(on)
        self.win.settings.save()

    def reload(self):
        from .ui_instance import human_size
        self.files = wb.list_backups(self.win.settings, self.inst.id, self.world.folder)
        self.list.clear()
        for f in self.files:
            st = f.stat()
            self.list.addItem(f"{time.strftime('%d/%m/%Y %H:%M', time.localtime(st.st_mtime))}   ·   {human_size(st.st_size)}")
        self.msg.setText(_tr("{} backup(s)").format(len(self.files)))

    def playing(self):
        if self.win.is_running(self.inst.id):
            QMessageBox.information(self, _tr("Backups"), _tr("Close the game first, so the world is not copied halfway through a save."))
            return True
        return False

    def make(self):
        if self.playing():
            return
        run_job(self, _tr("Backing up"), lambda prog: wb.backup_world(self.win.settings, self.inst.id, self.world.path, prog), lambda _: self.reload())

    def selected(self):
        r = self.list.currentRow()
        if not 0 <= r < len(self.files):
            self.msg.setText(_tr("Select a backup first."))
            return None
        return self.files[r]

    def restore(self):
        f = self.selected()
        if not f or self.playing():
            return
        if QMessageBox.question(self, _tr("Restore"), _tr("Put this backup back as “{}”?\n\nThe current world is not deleted: it moves to the folder saves-before-restore.").format(self.world.name)) != QMessageBox.Yes:
            return

        def ok(res):
            self.msg.setText(_tr("Restored.") + (" " + _tr("The previous world is in {}").format(res[1]) if res[1] else ""))

        run_job(self, _tr("Restoring"), lambda prog: wb.restore(f, self.inst.game_dir, self.world.folder), ok)

    def remove(self):
        f = self.selected()
        if f and QMessageBox.question(self, _tr("Delete"), _tr("Delete this backup? This cannot be undone.")) == QMessageBox.Yes:
            f.unlink(missing_ok=True)
            self.reload()

    def open_folder(self):
        d = wb.folder_for(self.win.settings, self.inst.id, self.world.folder)
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))


# ---------- diary ----------
class DiaryTab(QWidget):
    """World diary. source() -> ([(label, world folder, name)], [folders with usercache.json], id used by the sessions or None)."""

    def __init__(self, win, source):
        super().__init__()
        self.win, self.source, self.worlds, self.roots, self.iid, self.turn = win, source, [], [], None, 0
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.pick = QComboBox()
        self.pick.currentIndexChanged.connect(lambda _i: self.load())
        again = QPushButton(_tr("Reload"))
        again.clicked.connect(lambda: self.reload())
        row.addWidget(QLabel(_tr("World")))
        row.addWidget(self.pick, 1)
        row.addWidget(again)
        self.view = QTextBrowser()
        lay.addLayout(row)
        lay.addWidget(self.view, 1)

    def showEvent(self, e):
        super().showEvent(e)
        self.reload()

    def reload(self):
        keep = self.pick.currentText()
        self.worlds, self.roots, self.iid = self.source()
        self.pick.blockSignals(True)
        self.pick.clear()
        for label, _p, _n in self.worlds:
            self.pick.addItem(label)
        self.pick.setCurrentIndex(max(0, self.pick.findText(keep)) if self.worlds else -1)
        self.pick.blockSignals(False)
        self.load()

    def load(self):
        i = self.pick.currentIndex()
        if not 0 <= i < len(self.worlds):
            return self.view.setHtml("<p>" + _tr("No worlds yet.") + "</p>")
        _label, path, name = self.worlds[i]
        self.turn += 1
        turn, iid, extra = self.turn, self.iid, {a.uuid.replace("-", "").lower(): a.name for a in self.win.accounts.list if getattr(a, "uuid", "")}

        def work():
            players = diary.world_diary(path, *self.roots)
            for p in players:
                p["name"] = extra.get(p["uuid"].replace("-", "").lower(), p["name"])
            return diary_html(players, diary.sessions(iid, name) if iid else None, name)

        run_async(work, lambda t: self.view.setHtml(t) if turn == self.turn else None,
                  lambda e: self.view.setPlainText(err_text(e)) if turn == self.turn else None)


def span(sec):
    h, m = divmod(int(sec) // 60, 60)
    return _tr("{} h {} min").format(h, m) if h else _tr("{} min").format(m)


def dist(m):
    return f"{m / 1000:.1f} km" if m >= 1000 else f"{m:.0f} m"


def diary_html(players, sessions, world):
    e, out = html.escape, []
    if not players:
        out.append("<p>" + _tr("Minecraft has not saved any statistics for this world yet. Play it and close the world once.") + "</p>")
    for p in players:
        rows = [(_tr("Time played"), span(p["play_ticks"] / 20)), (_tr("Deaths"), p["deaths"]), (_tr("Mobs killed"), p["mob_kills"]),
                (_tr("Players killed"), p["player_kills"]), (_tr("Blocks mined"), p["mined"]), (_tr("Items crafted"), p["crafted"]),
                (_tr("Distance"), dist(p["distance_m"])), (_tr("Jumps"), p["jumps"]), (_tr("Nights slept"), p["sleeps"]),
                (_tr("Damage dealt"), f"{p['damage_dealt'] / 2:.0f} ❤"), (_tr("Damage taken"), f"{p['damage_taken'] / 2:.0f} ❤")]
        out.append(f"<h2>{e(p['name'])}</h2><table cellpadding='3'>" + "".join(f"<tr><td>{e(k)}</td><td><b>{e(str(v))}</b></td></tr>" for k, v in rows) + "</table>")
        for title, key in ((_tr("Most mined"), "top_mined"), (_tr("Most killed"), "top_killed"), (_tr("What killed you"), "top_killed_by")):
            if p[key]:
                out.append(f"<p><b>{e(title)}:</b> " + ", ".join(f"{e(nice(k))} ({v})" for k, v in p[key]) + "</p>")
        adv = p["advancements"]
        out.append("<p><b>" + e(_tr("Advancements ({})").format(len(adv))) + "</b></p>")
        if adv:
            out.append("<ul>" + "".join(f"<li>{e(when[:16])} — {e(nice(k))}</li>" for when, k in reversed(adv[-40:])) + "</ul>")
    if sessions is not None:
        out.append("<h2>" + _tr("Play sessions") + "</h2>")
        if not sessions:
            out.append("<p>" + _tr("Igor's Box starts writing down sessions from version 2.5.0 on. The next time you play this world it appears here.") + "</p>")
        for s in reversed(sessions[-60:]):
            w = s["worlds"][world]
            out.append("<p><b>" + time.strftime("%d/%m/%Y %H:%M", time.localtime(s["start"])) + "</b> — " + e(
                _tr("{} in the world, {} deaths, {} mobs killed, {} blocks mined, {} walked, {} new advancements").format(
                    span(w["play_ticks"] / 20), int(w["deaths"]), int(w["mob_kills"]), int(w["mined"]), dist(w["distance_m"]), int(w["advancements"]))) + "</p>")
    return "".join(out)


# ---------- gallery ----------
class GalleryDialog(EscDialog):
    PAGE = 200

    def __init__(self, win):
        super().__init__(win)
        self.win, self.items, self.shown_items, self.limit, self.turn = win, [], [], self.PAGE, 0
        self.setWindowTitle(_tr("Screenshot gallery"))
        self.resize(980, 660)
        lay = QVBoxLayout(self)
        self.text = QLineEdit()
        self.text.setPlaceholderText(_tr("World, instance or file name…"))
        self.text.setClearButtonEnabled(True)
        self.inst = QComboBox()
        self.inst.addItem(_tr("All instances"), None)
        for i in sorted(win.instances, key=lambda i: i.name.lower()):
            self.inst.addItem(i.name, i.id)
        self.by_date = QCheckBox(_tr("From"))
        self.d1, self.d2 = QDateEdit(QDate.currentDate().addMonths(-1)), QDateEdit(QDate.currentDate())
        row = QHBoxLayout()
        row.addWidget(self.text, 1)
        row.addWidget(self.inst)
        row.addWidget(self.by_date)
        for k, d in enumerate((self.d1, self.d2)):
            if k:
                row.addWidget(QLabel(_tr("to")))
            d.setCalendarPopup(True)
            d.setDisplayFormat("dd/MM/yyyy")
            d.setEnabled(False)
            d.dateChanged.connect(lambda _d: self.show_first())
            self.by_date.toggled.connect(d.setEnabled)
            row.addWidget(d)
        self.grid = QListWidget()
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setIconSize(QSize(220, 124))
        self.grid.setGridSize(QSize(248, 186))
        self.hint = EmptyHint(self.grid, "image", _tr("No pictures here"), _tr("Press F2 in the game to take one."))
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        self.grid.setWordWrap(True)
        self.grid.itemDoubleClicked.connect(lambda _i: self.open_shot())
        self.msg = QLabel("")
        self.msg.setObjectName("muted")
        self.msg.setWordWrap(True)
        self.more = QPushButton(_tr("Show more"))
        self.more.clicked.connect(self.show_more)
        acts = buttons((_tr("Open"), self.open_shot), (_tr("Copy image"), self.copy_shot), (_tr("Show in folder"), self.open_folder))
        acts.addWidget(self.more)
        note = QLabel(_tr("The world of a picture is known only for games played from version 2.5.0 on, because Minecraft does not write it in the picture."))
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addLayout(row)
        lay.addWidget(self.grid, 1)
        lay.addLayout(acts)
        lay.addWidget(self.msg)
        lay.addWidget(note)
        self.text.textChanged.connect(lambda _t: self.show_first())
        self.inst.currentIndexChanged.connect(lambda _i: self.show_first())
        self.by_date.toggled.connect(lambda _b: self.show_first())
        self.msg.setText(_tr("Loading…"))
        run_async(diary.gallery, self.got, lambda e: self.msg.setText(err_text(e)), list(win.instances))

    def got(self, items):
        self.items = items
        self.show_first()

    def show_first(self):
        self.limit = self.PAGE
        self.fill()

    def show_more(self):
        self.limit += self.PAGE
        self.fill()

    def fill(self):
        dates = (self.d1.date().toPython(), self.d2.date().toPython()) if self.by_date.isChecked() else (None, None)
        hits = diary.filter_gallery(self.items, self.text.text(), self.inst.currentData(), *dates)
        self.shown_items = hits[:self.limit]
        self.more.setVisible(len(hits) > self.limit)
        self.msg.setText(_tr("{} of {} screenshot(s)").format(len(hits), len(self.items)))
        self.grid.clear()
        blank = QPixmap(220, 124)
        blank.fill(Qt.transparent)
        blank = QIcon(blank)
        for x in self.shown_items:
            where = ", ".join(x["worlds"]) or x["inst"].name
            it = QListWidgetItem(blank, f"{where if len(where) < 28 else where[:26] + '…'}\n{time.strftime('%d/%m/%Y %H:%M', time.localtime(x['time']))}")
            it.setToolTip(f"{x['inst'].name}\n{x['path']}")
            self.grid.addItem(it)
        self.turn += 1
        turn, paths = self.turn, [x["path"] for x in self.shown_items]

        def put(n, img):
            if turn == self.turn and n < self.grid.count():
                self.grid.item(n).setIcon(QIcon(QPixmap.fromImage(img)))

        def work():
            for n, p in enumerate(paths):
                if turn != self.turn:
                    return
                img = QImage(str(p))
                if not img.isNull():
                    img = img.scaled(220, 124, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    ui_call(lambda n=n, img=img: put(n, img))

        run_async(work)

    def closeEvent(self, e):
        self.turn += 1  # stops the thumbnail thread
        super().closeEvent(e)

    def current_path(self):
        r = self.grid.currentRow()
        if not 0 <= r < len(self.shown_items):
            self.msg.setText(_tr("Select a picture first."))
            return None
        return Path(self.shown_items[r]["path"])

    def open_shot(self):
        p = self.current_path()
        if p:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def open_folder(self):
        p = self.current_path()
        if p:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.parent)))

    def copy_shot(self):
        p = self.current_path()
        if p:
            QGuiApplication.clipboard().setPixmap(QPixmap(str(p)))
            self.msg.setText(_tr("Image copied to the clipboard."))


def explain_log(parent, text, code=None, max_mem=0):
    d = ExplainDialog(parent, crashes.explain(text, code, max_mem))
    d.show()
    return d
