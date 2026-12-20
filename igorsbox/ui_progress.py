"""Advancements, statistics, ranking and the recap picture of a world: two tabs of the Worlds page."""
import re
import time
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import (QApplication, QComboBox, QDialogButtonBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton,
                               QSplitter, QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import advancements as A, discord, feats, icons, serverextras, world as W, worldmap, worldstats as S
from .i18n import _tr
from .ui import LOGO, EscDialog, err_text, run_async
from .ui_extras import run_job
from .ui_look import EmptyHint


def names_of(page):
    """{uuid: name} of everybody this world knows."""
    out = {**W.names_near(page.ref.path), **page.player_names()}
    for p in page.people:
        out.setdefault(p.uuid, p.name)
    return out


def jar_of(page):
    """(version, file of the game or None) of the world that is open"""
    mc = page.world.mc or page.ref.mc
    return mc, A.game_jar(mc, page.ref.server.dir if page.ref.server else None) if mc else None


def mods_of(ref):
    d = ref.server.dir if ref.server else ref.path.parent.parent if ref.path.parent.name == "saves" else None
    return sorted((d / "mods").glob("*.jar")) if d and (d / "mods").is_dir() else []


class Waiting(QWidget):
    """A tab that reads its things outside the window thread, when it is shown."""

    def __init__(self, page):
        super().__init__()
        self.page, self.read, self.turn = page, None, 0

    def new_world(self):
        self.read = None
        self.turn += 1
        self.clear()
        if self.isVisible():
            self.load()

    def showEvent(self, e):
        super().showEvent(e)
        if not self.read:
            self.load()

    def load(self):
        if not self.page.world:
            return
        self.turn += 1
        n, job = self.turn, self.work()
        run_async(job, lambda r: self.arrived(r) if n == self.turn else None, lambda e: self.failed(e) if n == self.turn else None)

    def arrived(self, r):
        self.read = r
        self.fill()


class Cell(QTreeWidgetItem):
    """Sorts by what it is worth, not by the text."""

    def __init__(self, texts, worth):
        super().__init__(texts)
        self.worth = worth

    def __lt__(self, other):
        c = self.treeWidget().sortColumn()
        return self.worth[c] < other.worth[c]


# ---------- advancements ----------
class AdvancementsTab(Waiting):
    def __init__(self, page):
        super().__init__(page)
        self.states = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        self.who, self.show_, self.q = QComboBox(), QComboBox(), QLineEdit()
        self.who.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        for k, t in (("all", _tr("All")), ("missing", _tr("Missing")), ("begun", _tr("Started")), ("got", _tr("Done"))):
            self.show_.addItem(t, k)
        self.q.setPlaceholderText(_tr("Filter: name or what to do"))
        self.q.setClearButtonEnabled(True)
        row = QHBoxLayout()
        row.addWidget(self.who)
        row.addWidget(self.show_)
        row.addWidget(self.q, 1)
        lay.addLayout(row)
        self.sum, self.bar = QLabel(""), QProgressBar()
        self.sum.setObjectName("muted")
        self.sum.setWordWrap(True)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        lay.addWidget(self.sum)
        lay.addWidget(self.bar)
        split = QSplitter()
        self.tree, self.info = QTreeWidget(), QTextBrowser()
        self.tree.setHeaderLabels([_tr("Advancement"), _tr("Progress"), _tr("When")])
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        for c in (1, 2):
            self.tree.header().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        EmptyHint(self.tree, "trophy", _tr("Nothing to show here"), _tr("What each player already did and what is missing. Minecraft saves it when the world closes and from time to time."))
        split.addWidget(self.tree)
        split.addWidget(self.info)
        split.setSizes([520, 280])
        split.setStretchFactor(0, 1)
        lay.addWidget(split, 1)
        self.b_get = icons.put(QPushButton(_tr("Download the list (30 MB)")), "download")
        self.b_get.setToolTip(_tr("The names and what each advancement needs are inside the game, and this version is not installed here."))
        self.b_get.clicked.connect(lambda: self.fetch())
        self.b_get.hide()
        lay.addWidget(self.b_get, 0, Qt.AlignLeft)
        self.who.currentIndexChanged.connect(lambda _i: self.show_player())
        self.show_.currentIndexChanged.connect(lambda _i: self.filter_now())
        self.q.textChanged.connect(lambda _t: self.filter_now())
        self.tree.currentItemChanged.connect(lambda it, _old: self.explain(it))

    def clear(self):
        self.states = []
        self.who.blockSignals(True)
        self.who.clear()
        self.who.blockSignals(False)
        self.tree.clear()
        self.info.clear()
        self.sum.setText("")
        self.bar.setValue(0)
        self.b_get.hide()

    def work(self):
        page = self.page
        path, names, mods = page.ref.path, names_of(page), mods_of(page.ref)
        mc, jar = jar_of(page)
        self.sum.setText(_tr("Reading the world…"))

        def job():
            goals, lang = A.catalog(jar, path, mods)
            return {"goals": goals, "lang": lang, "jar": jar, "mc": mc, "path": path,
                    "people": sorted(((names.get(u) or u[:8], u) for u in A.players(path) | {p for p in names if p in {x.uuid for x in page.people}}), key=lambda x: x[0].lower())}
        return job

    def failed(self, e):
        self.sum.setText(_tr("This world could not be opened: {}").format(err_text(e)))

    def fill(self):
        r, keep = self.read, self.who.currentData()
        self.who.blockSignals(True)
        self.who.clear()
        for n, u in r["people"]:
            self.who.addItem(n, u)
        self.who.setCurrentIndex(max(0, self.who.findData(keep)))
        self.who.blockSignals(False)
        self.b_get.setVisible(not r["jar"] and bool(r["mc"]))
        self.show_player()

    def show_player(self):
        r, u = self.read, self.who.currentData()
        self.states = A.mine(r["path"], u, r["goals"], r["lang"]) if r and u else []
        n, all_ = sum(s.done for s in self.states), len(self.states)
        self.bar.setMaximum(max(all_, 1))
        self.bar.setValue(n)
        if not r:
            text = ""
        elif not r["jar"]:
            text = _tr("Minecraft {} is not installed here, so its list of advancements is missing.").format(r["mc"] or "?")
            if all_:
                text += " " + _tr("These are only the ones of datapacks and mods.")
        elif not u:
            text = _tr("Nobody has played in this world yet.")
        else:
            text = _tr("{} of {} done ({}%)").format(n, all_, 100 * n // max(all_, 1))
        self.sum.setText(text)
        self.filter_now()

    def wanted(self, s):
        how, q = self.show_.currentData(), self.q.text().strip().lower()
        if how == "missing" and s.done or how == "got" and not s.done or how == "begun" and (s.done or not s.count[0]):
            return False
        return all(w in f"{s.goal.title} {s.goal.text} {s.goal.id}".lower() for w in q.split())

    def filter_now(self):
        self.tree.clear()
        self.info.clear()
        tabs = {}
        for s in self.states:
            tabs.setdefault(s.goal.tab, []).append(s)
        for tab, group in tabs.items():
            some = [s for s in group if self.wanted(s)]
            if not some:
                continue
            root = next((s.goal for s in group if s.goal.id.endswith("/root") or not s.goal.parent), None)
            old = tab.startswith("achievement.") or ":" in tab and tab.split(":")[1].startswith("achievement.")
            top = QTreeWidgetItem([_tr("Achievements") if old else root.title if root else tab, f"{sum(s.done for s in group)} / {len(group)}", ""])
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            for s in sorted(some, key=lambda s: (s.done, -s.count[0] / s.count[1], s.goal.title.lower())):
                it = QTreeWidgetItem([s.goal.title, _tr("Done") if s.done else f"{s.count[0]} / {s.count[1]}", s.when if s.done else ""])
                it.setIcon(0, icons.icon("circle-check" if s.done else "circle-dashed" if s.count[0] else "circle", "accent" if s.done else "muted", 18))
                it.setData(0, Qt.UserRole, s)
                top.addChild(it)
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)

    def explain(self, it):
        s = it.data(0, Qt.UserRole) if it else None
        if not s:
            return self.info.clear()
        g = s.goal
        kind = {"task": _tr("Advancement"), "goal": _tr("Goal"), "challenge": _tr("Challenge")}[g.frame]

        def esc(t):
            return re.sub(r"§.", "", t).replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>")
        h = [f"<h3>{esc(g.title)}</h3><p>{esc(g.text)}</p>", "<p>" + " · ".join(x for x in (kind, _tr("Secret") if g.hidden else "", esc(g.source)) if x) + "</p>"]
        if s.done:
            h.append("<p><b>" + _tr("Done") + "</b> " + esc(s.when) + "</p>")
        if s.missing:
            h.append("<p><b>" + _tr("Missing ({}):").format(len(s.missing)) + "</b><br>" + "<br>".join("☐ " + esc(x) for x in s.missing) + "</p>")
        if s.have and not s.done:
            h.append("<p><b>" + _tr("Already done ({}):").format(len(s.have)) + "</b><br>" + "<br>".join("☑ " + esc(x) for x in s.have) + "</p>")
        self.info.setHtml("".join(h))

    def fetch(self):
        mc = self.read["mc"]
        run_job(self, _tr("Downloading the list"), lambda prog: A.fetch_jar(mc, prog), lambda _f: self.load())


# ---------- statistics ----------
class StatsTab(Waiting):
    def __init__(self, page):
        super().__init__(page)
        self.stats = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 10, 0, 0)
        self.who = QComboBox()
        self.who.setMinimumWidth(200)
        self.sum = QLabel("")
        self.sum.setObjectName("muted")
        self.sum.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.who)
        row.addWidget(self.sum, 1)
        lay.addLayout(row)
        self.tree = QTreeWidget()
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setStretchLastSection(False)
        EmptyHint(self.tree, "chart-column", _tr("Nobody has played in this world yet"), _tr("Time played, blocks mined, deaths, distance and more show up here. Minecraft saves it when the world closes and from time to time."))
        lay.addWidget(self.tree, 1)
        self.b_recap = icons.put(QPushButton(_tr("Recap picture…")), "image", "on_accent")
        self.b_recap.setDefault(True)
        self.b_discord = icons.put(QPushButton(_tr("Send to Discord…")), "message-circle")
        self.b_again = icons.put(QPushButton(_tr("Refresh")), "refresh-cw")
        row = QHBoxLayout()
        for b in (self.b_recap, self.b_discord):
            row.addWidget(b)
        row.addStretch()
        row.addWidget(self.b_again)
        lay.addLayout(row)
        self.who.currentIndexChanged.connect(lambda _i: self.show_who())
        self.b_again.clicked.connect(lambda: self.load())
        self.b_recap.clicked.connect(lambda: self.recap())
        self.b_discord.clicked.connect(lambda: self.to_discord())
        self.clear()

    def clear(self):
        self.stats = []
        self.who.blockSignals(True)
        self.who.clear()
        self.who.blockSignals(False)
        self.tree.clear()
        self.sum.setText("")
        self.b_recap.setEnabled(False)
        self.b_discord.setVisible(bool(self.page.ref and self.page.ref.server))
        self.b_discord.setEnabled(False)

    def work(self):
        page = self.page
        path, names, mods, jar = page.ref.path, names_of(page), mods_of(page.ref), jar_of(page)[1]

        def job():
            stats = S.load(path, names)
            goals, lang = A.catalog(jar, path, mods) if jar else ({}, {})
            got = {s.uuid: sum(x.done for x in A.mine(path, s.uuid, goals, lang)) for s in stats}
            return {"stats": stats, "got": got, "goals": len(goals)}
        return job

    def failed(self, e):
        self.sum.setText(_tr("This world could not be opened: {}").format(err_text(e)))

    def fill(self):
        self.stats, keep = self.read["stats"], self.who.currentData()
        self.who.blockSignals(True)
        self.who.clear()
        if len(self.stats) > 1:
            self.who.addItem(_tr("Everybody (ranking)"), "")
        for s in self.stats:
            self.who.addItem(s.name, s.uuid)
        self.who.setCurrentIndex(max(0, self.who.findData(keep) if keep is not None else 0))
        self.who.blockSignals(False)
        self.b_recap.setEnabled(bool(self.stats))
        self.b_discord.setVisible(bool(self.page.ref.server))
        self.b_discord.setEnabled(bool(self.stats))
        self.show_who()

    def chosen(self):
        u = self.who.currentData()
        return next((s for s in self.stats if s.uuid == u), None)

    def show_who(self):
        s = self.chosen()
        self.tree.setSortingEnabled(False)
        self.tree.clear()
        if not self.stats:
            return self.sum.setText("")
        self.show_one(s) if s else self.show_ranking()
        both = S.everybody(self.stats) if not s else s
        self.sum.setText(_tr("{} played · {} travelled · {} block(s) mined").format(S.time_text(both.ticks), S.distance_text(both.distance), S.number(both.total("mined"))))

    def show_ranking(self):
        keys = list(S.RANKS)
        self.tree.setRootIsDecorated(False)
        self.tree.setColumnCount(len(keys) + 2)
        self.tree.setHeaderLabels([_tr("Player"), *(S.RANKS[k][0] for k in keys), _tr("Advancements")])
        for c in range(len(keys) + 2):
            self.tree.header().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        best = {k: max(S.RANKS[k][1](s) for s in self.stats) for k in keys}
        got = self.read["got"]
        top = max(got.values(), default=0)
        for s in self.stats:
            vals = [S.RANKS[k][1](s) for k in keys]
            it = Cell([s.name, *(S.RANKS[k][2](v) for k, v in zip(keys, vals)), str(got.get(s.uuid, 0))], [s.name.lower(), *vals, got.get(s.uuid, 0)])
            for c, (v, b) in enumerate([*((v, best[k]) for k, v in zip(keys, vals)), (got.get(s.uuid, 0), top)], 1):
                if v and v == b:
                    it.setText(c, "🏆 " + it.text(c))
            self.tree.addTopLevelItem(it)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(1, Qt.DescendingOrder)

    def show_one(self, s):
        self.tree.setRootIsDecorated(True)
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels([_tr("Statistic"), _tr("Amount")])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        c = s.custom
        hearts = lambda v: _tr("{} heart(s)").format(S.number(v / 20))  # noqa: E731  (kept in tenths of half a heart)
        general = [(_tr("Time played"), S.time_text(c["play_time"])), (_tr("Times it was entered"), S.number(c["leave_game"]) if c["leave_game"] else ""), (_tr("Deaths"), S.number(c["deaths"])),
                   (_tr("Since the last death"), S.time_text(c["time_since_death"]) if c["deaths"] else ""), (_tr("Mobs killed"), S.number(c["mob_kills"])), (_tr("Players killed"), S.number(c["player_kills"])),
                   (_tr("Damage dealt"), hearts(c["damage_dealt"])), (_tr("Damage taken"), hearts(c["damage_taken"])), (_tr("Jumps"), S.number(c["jump"])),
                   (_tr("Animals bred"), S.number(c["animals_bred"])), (_tr("Fish caught"), S.number(c["fish_caught"])), (_tr("Trades with villagers"), S.number(c["traded_with_villager"])),
                   (_tr("Nights slept"), S.number(c["sleep_in_bed"])), (_tr("Items enchanted"), S.number(c["enchant_item"])), (_tr("Chests opened"), S.number(c["open_chest"])), (_tr("Raids won"), S.number(c["raid_win"]))]
        if self.read["goals"]:
            general.append((_tr("Advancements"), f"{self.read['got'].get(s.uuid, 0)} / {self.read['goals']}"))
        parts = [(_tr("General"), "", [(a, b) for a, b in general if b and b != "0" and b != hearts(0)]),
                 (_tr("Distance"), S.distance_text(s.distance), [(S.way(w), S.distance_text(v)) for w, v in s.ways.most_common()])]
        parts += [(t, S.number(s.total(k)), [(S.thing(i), S.number(n)) for i, n in s.top(k, 20) if n]) for k, t in (
            ("mined", _tr("Blocks mined")), ("killed", _tr("Mobs killed")), ("killed_by", _tr("Killed by")), ("crafted", _tr("Items crafted")), ("used", _tr("Items used")),
            ("broken", _tr("Tools broken")), ("picked_up", _tr("Picked up")), ("dropped", _tr("Dropped")))]
        for n, (title, total, rows) in enumerate(parts):
            if not rows:
                continue
            top = QTreeWidgetItem([title, total])
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            for a, b in rows:
                top.addChild(QTreeWidgetItem([a, b]))
            self.tree.addTopLevelItem(top)
            top.setExpanded(n < 2)

    def recap(self):
        s = self.chosen() or S.everybody(self.stats)
        RecapDialog(self, self.page, s, None if not self.chosen() else (self.read["got"].get(s.uuid, 0), self.read["goals"]), len(self.stats)).exec()

    def to_discord(self):
        srv = self.page.ref.server
        url = discord.clean_url(serverextras.load(srv.id)["discord"].get("url"))
        if not url:
            return QMessageBox.information(self, _tr("Send to Discord"), _tr("This server has no Discord channel yet. Set it in Servers → More → Discord notices."))
        text = S.discord_text(srv.name, self.stats, self.read["got"])
        if QMessageBox.question(self, _tr("Send to Discord"), _tr("Send this to the channel of {}?").format(srv.name) + "\n\n" + re.sub(r"\\(.)", r"\1", text.replace("**", ""))) != QMessageBox.Yes:
            return
        self.b_discord.setEnabled(False)
        run_async(lambda: discord.post(url, text), lambda _r: (self.b_discord.setEnabled(True), self.page.say(_tr("Sent to Discord."))),
                  lambda e: (self.b_discord.setEnabled(True), QMessageBox.warning(self, _tr("Send to Discord"), str(e) if isinstance(e, discord.HookError) else _tr("Could not send to Discord."))))


# ---------- recap ----------
WIDE, TALL, TOP = 1080, 1350, 470


def ground(world, people):
    """A piece of the map around the spawn (or a player): 540 x 235 blocks, or closer when little was explored. None when there is nothing."""
    dim = world.dim("minecraft:overworld") or next(iter(world.dims()), None)
    if not dim:
        return None
    files = dim.regions()
    spots = [s[1:] for s in (world.spawn(), *(W.player_pos(p.data) for p in people)) if s and s[0] == dim.id]
    at = next(((x, z) for x, _y, z in spots if (int(x // 512), int(z // 512)) in files), None)
    if not at and files:
        rx, rz = next(iter(files))
        at = (rx * 512 + 256, rz * 512 + 256)
    if not at:
        return None
    known = sum((x, z) in seen for seen in [set().union(*(W.present(f) for (rx, rz), f in files.items() if abs(rx - at[0] // 512) < 2 and abs(rz - at[1] // 512) < 2))]
                for x in range(int(at[0]) // 16 - 16, int(at[0]) // 16 + 17) for z in range(int(at[1]) // 16 - 7, int(at[1]) // 16 + 8))
    size = 2 if known > 300 else 4 if known > 60 else 6  # of the 495 chunks that would show up
    w, h = WIDE // size, TOP // size
    x0, z0 = int(at[0]) - w // 2, int(at[1]) - h // 2
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(QColor("#1d222b"))
    p = QPainter(img)
    for rx in range(x0 // 512, (x0 + w) // 512 + 1):
        for rz in range(z0 // 512, (z0 + h) // 512 + 1):
            if (rx, rz) in files:
                try:
                    raw = worldmap.paint(worldmap.tile(files[rx, rz], dim.id))
                except (OSError, ValueError, KeyError, TypeError, IndexError):
                    continue
                p.drawImage(rx * 512 - x0, rz * 512 - z0, QImage(raw, 512, 512, 512 * 4, QImage.Format_ARGB32).copy())
    p.end()
    return img


def recap_lines(s):
    """The sentences of the picture: (number, what)"""
    out = [(S.time_text(s.ticks), _tr("playing"))]
    for n, what in ((s.total("mined"), _tr("blocks mined")), (s.custom["mob_kills"], _tr("mobs killed")), (s.custom["deaths"], _tr("deaths")), (s.total("crafted"), _tr("items crafted")), (s.custom["jump"], _tr("jumps"))):
        if n:
            out.append((S.number(n), what))
    if s.distance:
        out.insert(1, (S.distance_text(s.distance), _tr("travelled")))
    return out[:6]


def recap_picture(title, s, got=None, people=1, back=None):
    """The picture itself, 1080 x 1350."""
    img = QImage(WIDE, TALL, QImage.Format_RGB32)
    img.fill(QColor("#14171c"))
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    base = QApplication.font()

    def text(x, y, w, h, t, px, color="#e6e9ee", bold=False, flags=Qt.AlignLeft | Qt.AlignVCenter):
        f = QFont(base)
        f.setBold(bold)
        f.setPixelSize(px)
        p.setFont(f)
        while px > 16 and p.fontMetrics().horizontalAdvance(t) > w:
            px -= 2
            f.setPixelSize(px)
            p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(QRectF(x, y, w, h), flags, p.fontMetrics().elidedText(t, Qt.ElideRight, int(w)))
    if back:
        p.drawImage(QRectF(0, 0, WIDE, TOP), back)
    g = QLinearGradient(0, TOP - 300, 0, TOP)
    g.setColorAt(0, QColor(20, 23, 28, 0 if back else 255))
    g.setColorAt(1, QColor(20, 23, 28, 255))
    p.fillRect(QRectF(0, TOP - 300, WIDE, 301), g)
    text(60, TOP - 130, 960, 80, title, 68, "#ffffff", True)
    who = _tr("{} player(s)").format(people) if people > 1 and not s.uuid else s.name
    text(60, TOP - 46, 960, 44, who, 34, "#c3cad5")
    y = TOP + 34
    for n, (num, what) in enumerate(recap_lines(s)):
        x, yy = 60 + (n % 2) * 490, y + (n // 2) * 150
        box = QPainterPath()
        box.addRoundedRect(QRectF(x, yy, 470, 132), 18, 18)
        p.fillPath(box, QColor("#1d222b"))
        text(x + 26, yy + 18, 418, 60, num, 50, "#ff5a5d", True)
        text(x + 26, yy + 78, 418, 38, what, 28, "#c3cad5")
    y += 150 * ((len(recap_lines(s)) + 1) // 2) + 14
    rows = [(a, b) for a, b in (
        (_tr("Block of choice"), next((f"{S.thing(i)} ({S.number(n)})" for i, n in s.top("mined", 1) if n), "")), (_tr("Most hunted"), next((f"{S.thing(i)} ({S.number(n)})" for i, n in s.top("killed", 1) if n), "")),
        (_tr("Worst enemy"), next((f"{S.thing(i)} ({S.number(n)})" for i, n in s.top("killed_by", 1) if n), "")), (_tr("Advancements"), f"{got[0]} / {got[1]}" if got and got[1] else "")) if b]
    for a, b in rows:
        text(60, y, 360, 52, a, 30, "#8b95a5")
        text(420, y, 600, 52, b, 32, "#e6e9ee", True)
        y += 56
    logo = QImage(str(LOGO))
    if not logo.isNull():
        p.drawImage(QRectF(60, TALL - 70, 40, 40), logo)
    text(112, TALL - 72, 500, 44, "Igor's Box", 26, "#8b95a5")
    text(520, TALL - 72, 500, 44, time.strftime("%d/%m/%Y"), 26, "#8b95a5", flags=Qt.AlignRight | Qt.AlignVCenter)
    p.end()
    return img


class RecapDialog(EscDialog):
    def __init__(self, parent, page, stats, got, people):
        super().__init__(parent)
        self.page, self.image, self.args = page, None, (page.ref.name, stats, got, people)
        self.setWindowTitle(_tr("Recap of the world"))
        lay = QVBoxLayout(self)
        self.pic = QLabel(_tr("Drawing…"))
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setFixedSize(416, 520)
        lay.addWidget(self.pic, 0, Qt.AlignHCenter)
        bb = QDialogButtonBox()
        self.b_copy = bb.addButton(_tr("Copy"), QDialogButtonBox.ActionRole)
        self.b_save = bb.addButton(_tr("Save…"), QDialogButtonBox.ActionRole)
        self.b_save.setDefault(True)
        bb.addButton(_tr("Close"), QDialogButtonBox.RejectRole)
        for b in bb.buttons():
            b.setAutoDefault(b is self.b_save)
            b.setEnabled(b not in (self.b_copy, self.b_save))
        bb.rejected.connect(self.reject)
        self.b_copy.clicked.connect(lambda: self.copy())
        self.b_save.clicked.connect(lambda: self.save())
        lay.addWidget(bb)
        world, folk = page.world, page.people
        run_async(lambda: ground(world, folk), self.draw, lambda _e: self.draw(None))

    def draw(self, back):
        try:
            self.image = recap_picture(*self.args, back)
            small = self.image.scaled(self.pic.size() * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            small.setDevicePixelRatio(2)
            from PySide6.QtGui import QPixmap
            self.pic.setPixmap(QPixmap.fromImage(small))
            for b in (self.b_copy, self.b_save):
                b.setEnabled(True)
            self.b_save.setDefault(True)
        except RuntimeError:  # it was closed before the map was ready
            pass

    def copy(self):
        QApplication.clipboard().setImage(self.image)
        self.page.say(_tr("Copied."))
        feats.mark("recap")

    def save(self):
        name = re.sub(r'[\\/:*?"<>|]', "_", self.args[0]).strip(". ") or "world"
        f = QFileDialog.getSaveFileName(self, _tr("Save the picture"), str(Path.home() / f"{name}.png"), _tr("Picture (*.png)"))[0]
        if not f:
            return
        f = f if f.lower().endswith(".png") else f + ".png"
        if not self.image.save(f):
            return QMessageBox.warning(self, _tr("Save the picture"), _tr("The picture could not be saved there."))
        feats.mark("recap")
        self.page.say(_tr("Saved in {}").format(f))
        self.accept()
