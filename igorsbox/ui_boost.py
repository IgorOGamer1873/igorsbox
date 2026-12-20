"""The Optimize page: performance mods, video, memory and this computer, with one button for everything and one to take it all back."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from . import boost as B, icons, modcheck, sources, tune, videoopts
from .i18n import _tr
from .ui import EscDialog, err_text, run_async
from .ui_extras import run_job
from .ui_home import card, section
from .ui_shell import empty_page, scrolled


def muted(text=""):
    lb = QLabel(text)
    lb.setObjectName("muted")
    lb.setWordWrap(True)
    return lb


def names_of(rows):
    return "\n".join("• " + r for r in rows)


class ReportDialog(EscDialog):
    """What was done, one line each."""

    def __init__(self, parent, title, groups):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        for name, rows in groups:
            if not rows:
                continue
            lay.addWidget(section(name))
            ls = QListWidget()
            ls.setWordWrap(True)
            ls.addItems(rows)
            ls.setMinimumHeight(min(220, 30 + 24 * len(rows)))
            lay.addWidget(ls, len(rows))
        ok = QPushButton(_tr("OK"))
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        lay.addWidget(ok, 0, Qt.AlignRight)


class TroubleDialog(EscDialog):
    """Before the game opens: the mods that will not let it. choice: fix | play | None"""

    def __init__(self, parent, inst, problems, playing=True):
        super().__init__(parent)
        self.choice, self.problems = None, problems
        self.setWindowTitle(_tr("The mods need attention"))
        self.setMinimumWidth(600)
        lay = QVBoxLayout(self)
        lay.addWidget(muted(_tr("With “{}” like this, the game would probably close with an error. This is what Igor's Box found, and what it does if you press the red button:").format(inst.name)))
        ls = self.list = QListWidget()
        ls.setWordWrap(True)
        for p in problems:
            ls.addItem(p.text + "\n→ " + B.plan_of(p))
        ls.setMinimumHeight(220)
        lay.addWidget(ls, 1)
        row = QHBoxLayout()
        self.b_fix = icons.put(QPushButton(_tr("Fix everything")), "wrench", "on_accent")
        self.b_fix.setDefault(True)
        self.b_play = icons.put(QPushButton(_tr("Play anyway")), "play")
        self.b_play.setVisible(playing)
        close = icons.put(QPushButton(_tr("Cancel")), "x")
        for b, c in ((self.b_fix, "fix"), (self.b_play, "play")):
            b.clicked.connect(lambda _=False, c=c: self.pick(c))
        close.clicked.connect(self.reject)
        for b in (self.b_play, close):
            b.setAutoDefault(False)
        row.addWidget(self.b_fix)
        row.addWidget(self.b_play)
        row.addStretch()
        row.addWidget(close)
        lay.addLayout(row)

    def pick(self, c):
        self.choice = c
        self.accept()


def fix(parent, inst, problems, after=None):
    """Repairs, says what happened and calls after()."""
    def ok(rows):
        ReportDialog(parent, _tr("The mods were fixed"), ((_tr("What was done"), [said for _p, said in rows]),)).exec()
        if after:
            after()
    run_job(parent, _tr("Fixing the mods"), lambda prog: B.repair(inst, problems, prog), ok)


class BoostPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win, self.inst, self.infos, self.now, self.turn, self.problems = win, None, [], {}, 0, []
        self.boxes, self.pc = {}, {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack)
        self.stack.addWidget(empty_page("gauge", _tr("Nothing to optimize yet"), _tr("Create your Minecraft first, and come back here to make it faster."), ((_tr("New instance"), "plus", lambda: (win.show_page(1), win.add_instance())),)))
        inner = QWidget()
        wide = QHBoxLayout(inner)
        wide.setContentsMargins(24, 18, 24, 20)
        box = QWidget()
        box.setMaximumWidth(980)
        wide.addWidget(box)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        self.stack.addWidget(scrolled(inner))

        top, tl = card()
        tl.addWidget(section(_tr("Which Minecraft?")))
        row = QHBoxLayout()
        self.which = QComboBox()
        self.which.setMinimumWidth(260)
        self.which.activated.connect(lambda _i: self.choose(self.which.currentData()))
        self.b_all = icons.put(QPushButton(_tr("Optimize everything")), "zap", "on_accent")
        self.b_all.setObjectName("big")
        self.b_all.setDefault(True)
        self.b_all.clicked.connect(lambda: self.everything())
        self.b_undo = icons.put(QPushButton(_tr("Undo everything")), "undo-2")
        self.b_undo.clicked.connect(lambda: self.undo_all())
        row.addWidget(self.which, 1)
        row.addWidget(self.b_all)
        row.addWidget(self.b_undo)
        tl.addLayout(row)
        self.state = muted()
        tl.addWidget(self.state)
        lay.addWidget(top)

        # mods
        c, cl = card()
        head = QHBoxLayout()
        head.addWidget(section(_tr("Performance mods")))
        head.addStretch()
        self.b_mods = icons.put(QPushButton(_tr("Install what is ticked")), "download")
        self.b_mods.clicked.connect(lambda: self.add_mods())
        self.b_out = icons.put(QPushButton(_tr("Take them out")), "trash-2")
        self.b_out.clicked.connect(lambda: self.take_out())
        head.addWidget(self.b_mods)
        head.addWidget(self.b_out)
        cl.addLayout(head)
        self.mods_note = muted()
        cl.addWidget(self.mods_note)
        self.parts = QWidget()
        g = self.grid = QGridLayout(self.parts)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(24)
        fast, look = [p for p in B.PARTS if not p.extra], [p for p in B.PARTS if p.extra]
        for n, p in enumerate(fast):
            self.add_part(p, n // 2, n % 2)
        at = len(fast) // 2 + 1
        g.addWidget(muted(_tr("Not for FPS, but they go well together:")), at, 0, 1, 2)
        for n, p in enumerate(look):
            self.add_part(p, at + 1 + n // 2, n % 2)
        cl.addWidget(self.parts)
        lay.addWidget(c)

        # video
        c, cl = card()
        cl.addWidget(section(_tr("Video settings of the game")))
        self.video_note = muted()
        cl.addWidget(self.video_note)
        row = QHBoxLayout()
        self.level = QComboBox()
        for k, (name, what, _v) in videoopts.LEVELS.items():
            self.level.addItem(name, k)
            self.level.setItemData(self.level.count() - 1, what, Qt.ToolTipRole)
        self.level_note = muted()
        self.level.currentIndexChanged.connect(lambda _i: self.level_note.setText(videoopts.LEVELS[self.level.currentData()][1]))
        self.level.setCurrentIndex(1)
        self.b_video = icons.put(QPushButton(_tr("Use these")), "check")
        self.b_video.clicked.connect(lambda: self.set_video())
        self.b_video_undo = icons.put(QPushButton(_tr("Go back to mine")), "undo-2")
        self.b_video_undo.clicked.connect(lambda: self.back_video())
        for w in (self.level, self.b_video, self.b_video_undo):
            row.addWidget(w)
        row.addStretch()
        cl.addLayout(row)
        cl.addWidget(self.level_note)
        lay.addWidget(c)

        # memory and Java
        c, cl = card()
        cl.addWidget(section(_tr("Memory and Java")))
        row = QHBoxLayout()
        self.mem_note = muted()
        self.b_mem = icons.put(QPushButton(""), "memory-stick")
        self.b_mem.clicked.connect(lambda: self.set_memory())
        row.addWidget(self.mem_note, 1)
        row.addWidget(self.b_mem)
        cl.addLayout(row)
        self.java = QCheckBox(_tr("Open the game with the Java settings Mojang recommends"))
        self.java.setToolTip(_tr("They depend on the version of the game, and make the small freezes shorter. Arguments you wrote yourself always win."))
        self.java.toggled.connect(lambda on: self.keep("java_tune", on))
        cl.addWidget(self.java)
        lay.addWidget(c)

        # this computer
        c, cl = card()
        cl.addWidget(section(_tr("This computer")))
        cl.addWidget(muted(_tr("For every Minecraft you open here. Nothing needs an administrator, and what changes goes back.")))
        for key, title, what, why in tune.choices():
            b = QCheckBox(title)
            b.setEnabled(not why)
            b.toggled.connect(lambda on, key=key: self.keep_pc(key, on))
            self.pc[key] = b
            cl.addWidget(b)
            note = muted(what + (" " + why if why else ""))
            note.setContentsMargins(26, 0, 0, 4)
            cl.addWidget(note)
        b = icons.put(QPushButton(_tr("See what is using memory and close it.").rstrip(".")), "eye")
        b.clicked.connect(lambda: win.show_page(5))
        cl.addWidget(b, 0, Qt.AlignLeft)
        lay.addWidget(c)

        # do the mods work together?
        c, cl = card()
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(section(_tr("Do the mods work together?")))
        self.check_note = muted()
        col.addWidget(self.check_note)
        self.b_fix = icons.put(QPushButton(_tr("See and fix")), "wrench")
        self.b_fix.clicked.connect(lambda: self.see_problems())
        row.addLayout(col, 1)
        row.addWidget(self.b_fix)
        cl.addLayout(row)
        self.check = QCheckBox(_tr("Check this before each game opens"))
        self.check.toggled.connect(lambda on: self.keep("check_mods", on))
        cl.addWidget(self.check)
        lay.addWidget(c)
        lay.addStretch()
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(b is self.b_all)

    def add_part(self, p, r, c):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 2, 0, 2)
        l.setSpacing(0)
        b = QCheckBox(p.title)
        b.setChecked(p.on)
        b.toggled.connect(lambda _on: self.count())
        note = muted(p.note)
        note.setContentsMargins(26, 0, 0, 0)
        l.addWidget(b)
        l.addWidget(note)
        l.addStretch()
        self.boxes[p.key] = (b, note, p)
        self.grid.addWidget(w, r, c)
        self.grid.setColumnStretch(c, 1)

    # ---------- what is shown ----------
    def on_show(self, inst=None):
        insts = sorted(self.win.instances, key=lambda i: -i.last_played)
        self.stack.setCurrentIndex(1 if insts else 0)
        if not insts:
            self.inst = None
            return
        want = inst.id if inst else self.inst.id if self.inst else None
        self.which.clear()
        for i in insts:
            self.which.addItem(f"{i.name}  ·  {sources.LOADERS[i.loader]} {i.mc}", i.id)
        s = self.win.settings
        for b, v in ((self.java, s["java_tune"]), (self.check, s["check_mods"]), *((b, (s["pc_tune"] or {}).get(k) and b.isEnabled()) for k, b in self.pc.items())):
            b.blockSignals(True)
            b.setChecked(bool(v))
            b.blockSignals(False)
        self.choose(want if any(i.id == want for i in insts) else insts[0].id)

    def choose(self, iid):
        self.inst = next((i for i in self.win.instances if i.id == iid), None)
        self.which.setCurrentIndex(max(0, self.which.findData(iid)))
        self.turn += 1
        n, i = self.turn, self.inst
        for _k, (b, _note, p) in self.boxes.items():
            b.blockSignals(True)
            b.setChecked(p.on)
            b.setEnabled(True)
            b.blockSignals(False)
        self.state.setText(_tr("Looking at the mods…"))
        self.b_all.setEnabled(False)

        def work():
            infos = B.scan(i)
            return infos, B.active(i, infos), modcheck.problems(infos, i.mc, i.loader, B.loader_version(i)), bool(B.mine(i, infos))

        run_async(work, lambda r: self.got(*r) if n == self.turn else None, lambda e: (self.state.setText(err_text(e)), self.b_all.setEnabled(True)) if n == self.turn else None)

    def got(self, infos, now, problems, ours):
        i = self.inst
        self.infos, self.now, self.problems = infos, now, problems
        why = B.supported(i.loader, i.mc)
        self.parts.setVisible(not why)
        self.b_out.setVisible(ours)
        for k, (b, note, p) in self.boxes.items():
            b.blockSignals(True)
            if k in now:
                b.setChecked(True)
            b.setEnabled(k not in now)
            b.blockSignals(False)
            note.setText(_tr("On: {}").format(now[k]) if k in now else p.note)
        self.mods_note.setText(why or _tr("They come from Modrinth, in the right version. What does not exist for Minecraft {} yet, or does not go along with your mods, is left out and you are told.").format(i.mc))
        self.count()
        lv = videoopts.level_of(i)
        done = B.load(i)
        self.video_note.setText(_tr("Waiting: “{}” comes in the second time the game opens, because the settings file does not exist yet.").format(videoopts.LEVELS[lv][0]) if done.get("video_wait") else
                                _tr("In use: “{}”.").format(videoopts.LEVELS[lv][0]) if lv else _tr("They are yours. Igor's Box keeps them and can put them back."))
        self.b_video_undo.setVisible(bool(lv))
        on = sum(1 for x in infos if x.on)
        mem, good = i.max_mem or self.win.settings["max_mem"], tune.good_memory(on)
        self.mem_note.setText(_tr("This one can use up to {} MB. For {} mods in a computer with {} GB, {} MB is a good amount. Much more than needed makes the game freeze more, not less.").format(mem, on, round(tune.total_mb() / 1024), good))
        self.b_mem.setText(_tr("Use {} MB").format(good))
        self.b_mem.setVisible(mem != good)
        self.check_note.setText(_tr("{} problem(s) found. The game may not open like this.").format(len(problems)) if problems else _tr("Nothing wrong found in {} mods.").format(on) if on else _tr("There are no mods here."))
        self.b_fix.setVisible(bool(problems))
        self.b_all.setEnabled(True)
        n = len([k for k in now if not self.boxes.get(k, (0, 0, B.CROWD))[2].extra])
        bits = [_tr("{} performance mods").format(n) if n else _tr("no performance mods")]
        bits.append(_tr("video: {}").format(videoopts.LEVELS[lv][0]) if lv else _tr("your video settings"))
        self.state.setText(_tr("Now: {}.").format(", ".join(bits)))
        self.b_undo.setVisible(ours or bool(done))

    def count(self):
        n = len(self.wanted())
        self.b_mods.setEnabled(n > 0)
        self.b_mods.setVisible(not (self.inst and B.supported(self.inst.loader, self.inst.mc)))

    def wanted(self):
        return [k for k, (b, _n, _p) in self.boxes.items() if b.isChecked() and b.isEnabled()]

    # ---------- doing ----------
    def keep(self, key, on):
        self.win.settings[key] = bool(on)
        self.win.settings.save()

    def keep_pc(self, key, on):
        d = {**(self.win.settings["pc_tune"] or {}), key: bool(on)}
        self.win.settings["pc_tune"] = d
        self.win.settings.save()
        if not on:
            if key == "power":
                tune.power_back()
            elif key in ("gpu", "record"):
                tune.windows_back([key])

    def free(self):
        if self.inst and self.win.is_running(self.inst.id):
            QMessageBox.information(self, _tr("Optimize"), _tr('Close the game first.'))
            return False
        return self.inst is not None

    def add_mods(self):
        if self.free():
            keys = self.wanted()
            run_job(self, _tr("Performance mods"), lambda prog: B.install(self.inst, keys, prog), lambda r: self.told(r))

    def told(self, r, more=()):
        ReportDialog(self, _tr("Done"), ((_tr("Installed"), [f"{n} {v}".strip() for n, v in r.added]), (_tr("Also changed"), list(more)), (_tr("Already there"), sorted(set(r.had))), (_tr("Left out"), [f"{t}: {w}" for t, w in r.skipped]))).exec()
        self.after()

    def after(self):
        self.choose(self.inst.id)
        for w in self.win.instance_windows:
            if w.inst.id == self.inst.id:
                w.mods.reload()

    def take_out(self):
        if not self.free():
            return
        names = [i.name for i in B.mine(self.inst)]
        if QMessageBox.question(self, _tr("Take them out"), _tr("Remove these {} mods that Igor's Box installed here? The ones you installed yourself stay.\n\n{}").format(len(names), names_of(sorted(names)))) != QMessageBox.Yes:
            return
        self.removed(B.remove(self.inst))
        self.after()

    def removed(self, res):
        gone, stay = res
        if stay:
            QMessageBox.information(self, _tr("Take them out"), _tr("These stay, because other mods of yours need them:") + "\n\n" + names_of(stay))
        return gone

    def set_video(self):
        if self.free():
            videoopts.apply(self.inst, self.level.currentData())
            self.after()

    def back_video(self):
        if self.free():
            videoopts.undo(self.inst)
            self.after()

    def set_memory(self):
        i = self.inst
        d = B.load(i)
        d.setdefault("memory_before", i.max_mem)
        B.save(i, d)
        i.max_mem = tune.good_memory(sum(1 for x in self.infos if x.on))
        i.min_mem = min(i.min_mem, i.max_mem)
        i.save()
        self.after()

    def see_problems(self):
        if self.free() and self.problems:
            d = TroubleDialog(self, self.inst, self.problems, playing=False)
            if d.exec() and d.choice == "fix":
                fix(self, self.inst, self.problems, self.after)

    def everything(self):
        if not self.free():
            return
        i, keys = self.inst, self.wanted()
        why = B.supported(i.loader, i.mc)
        level = self.level.currentData()
        pc = [(k, b.text()) for k, b in self.pc.items() if b.isEnabled() and k != "glthread"]
        mem = i.max_mem or self.win.settings["max_mem"]
        rows = [] if why or not keys else [_tr("Install up to {} performance mods.").format(len(keys))]
        rows.append(_tr("Change the video settings of the game to “{}”.").format(videoopts.LEVELS[level][0]))
        rows.append(_tr("Give it the right memory, and the Java settings Mojang recommends."))
        rows += [_tr("Turn on: {}.").format(t) for _k, t in pc]
        text = _tr("In “{}”, Igor's Box will:").format(i.name) + "\n\n" + names_of(rows) + "\n\n" + (why + " " + _tr("For many more FPS, create an instance with Fabric.") + "\n\n" if why else "") + _tr("“Undo everything” takes it all back. Continue?")
        if QMessageBox.question(self, _tr("Optimize everything"), text) != QMessageBox.Yes:
            return

        def rest(r):
            more = []
            n = videoopts.apply(i, level)
            more.append(_tr("Video settings: “{}” ({} changed).").format(videoopts.LEVELS[level][0], n) if n is not None else _tr("Video settings: “{}”, the second time the game opens.").format(videoopts.LEVELS[level][0]))
            good = tune.good_memory(sum(1 for x in B.scan(i) if x.on))
            if good != mem:
                d = B.load(i)
                d.setdefault("memory_before", i.max_mem)
                B.save(i, d)
                i.max_mem, i.min_mem = good, min(i.min_mem, good)
                i.save()
                more.append(_tr("Memory: from {} MB to {} MB.").format(mem, good))
            self.java.setChecked(True)
            for k, t in pc:
                if not self.pc[k].isChecked():
                    self.pc[k].setChecked(True)
                    more.append(_tr("Turned on: {}.").format(t))
            self.told(r, more)

        if why or not keys:
            return rest(B.Result())
        run_job(self, _tr("Optimize everything"), lambda prog: B.install(i, keys, prog), rest)

    def undo_all(self):
        if not self.free():
            return
        i = self.inst
        names = [x.name for x in B.mine(i)]
        if QMessageBox.question(self, _tr("Undo everything"), _tr("In “{}”, take out the {} mods that Igor's Box installed, and put back your video settings and memory? The choices of “This computer” stay, because they are for every Minecraft.").format(i.name, len(names))) != QMessageBox.Yes:
            return
        res = B.remove(i)
        videoopts.undo(i)
        d = B.load(i)
        if "memory_before" in d:
            i.max_mem = d.pop("memory_before")
            i.save()
        B.save(i, d)
        self.removed(res)
        self.after()
