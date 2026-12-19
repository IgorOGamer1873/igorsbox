"""2.8.0 windows for the Mods tab: profiles and the search for the mod that causes a problem."""
import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

from .i18n import _tr
from . import modfiles, modhunt, modprofiles as mp, worldbackups
from .ui import EscDialog, err_text
from .ui_extras import buttons, run_job


class ProfileDialog(EscDialog):
    """Name a profile and tick the mods that are on in it."""

    def __init__(self, parent, inst, name=None):
        super().__init__(parent)
        self.inst, self.old, self.saved = inst, name, ""
        self.files = modfiles.list_files(inst.game_dir / "mods")
        self.setWindowTitle(_tr("Edit mod profile") if name else _tr("New mod profile"))
        self.resize(460, 560)
        lay = QVBoxLayout(self)
        self.name_edit = QLineEdit(name or "")
        self.name_edit.setPlaceholderText(_tr("Profile name, for example: with friends"))
        hint = QLabel(_tr("Tick the mods that are on in this profile. Mods that others need, like Fabric API, should stay on."))
        hint.setWordWrap(True)
        hint.setObjectName("muted")
        self.list = QListWidget()
        on = {mp.base(f.filename) for f in self.files if f.enabled}
        if name:
            by = {mp.base(f.filename): f for f in self.files if f.enabled}
            on = set(by)
            for f, want in mp.plan(mp.load(inst)["profiles"][name], self.files)[0]:
                (on.add if want else on.discard)(mp.base(f.filename))
        for f in self.files:
            it = QListWidgetItem(f"{f.name}  {f.version}".strip())
            it.setToolTip(mp.base(f.filename))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if mp.base(f.filename) in on else Qt.Unchecked)
            self.list.addItem(it)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        row = buttons((_tr("All"), lambda: self.tick(Qt.Checked)), (_tr("None"), lambda: self.tick(Qt.Unchecked)))
        ok = QPushButton(_tr("Save profile"))
        ok.setDefault(True)
        ok.clicked.connect(self.store)
        row.addWidget(ok)
        for w in (self.name_edit, hint):
            lay.addWidget(w)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.msg)
        lay.addLayout(row)

    def tick(self, state):
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def store(self):
        on = {mp.base(f.filename) for i, f in enumerate(self.files) if self.list.item(i).checkState() == Qt.Checked}
        try:
            mp.save(self.inst, self.name_edit.text(), self.files, on, self.old)
        except (ValueError, OSError) as e:
            return self.msg.setText(err_text(e))
        self.saved = self.name_edit.text().strip()
        self.accept()


class ProfileBar(QWidget):
    """One line above the mod list: choose a profile, or make one."""

    def __init__(self, tab):
        super().__init__()
        self.tab, self.inst = tab, tab.inst
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.box = QComboBox()
        self.box.setMinimumWidth(190)
        self.box.activated.connect(self.chosen)
        self.more = QPushButton(_tr("Edit profile"))
        menu = QMenu(self)
        menu.addAction(_tr("Edit…")).triggered.connect(lambda: self.edit(True))
        menu.addAction(_tr("Keep the mods as they are now")).triggered.connect(self.keep_now)
        menu.addAction(_tr("Delete profile")).triggered.connect(self.drop)
        self.more.setMenu(menu)
        self.note = QLabel("")
        self.note.setObjectName("muted")
        self.hunt = QPushButton(_tr("Find the guilty mod…"))
        self.hunt.setToolTip(_tr("The game crashes or something is wrong? Tests half of the mods at a time until only the guilty one is left."))
        self.hunt.clicked.connect(self.open_hunt)
        lay.addWidget(QLabel(_tr("Profile:")))
        lay.addWidget(self.box)
        row = buttons((_tr("New profile…"), lambda: self.edit(False)))
        lay.addLayout(row)
        lay.addWidget(self.more)
        lay.addWidget(self.note, 1)
        lay.addWidget(self.hunt)

    def refresh(self):
        d = mp.load(self.inst)
        self.box.clear()
        self.box.addItem(_tr("No profile"), "")
        for n in d["profiles"]:
            self.box.addItem(n, n)
        self.box.setCurrentIndex(max(0, self.box.findData(d["active"])))
        self.more.setEnabled(bool(d["active"]))
        self.note.setText(_tr("(changed since you chose it)") if mp.changed(self.inst, self.tab.files) else "")
        busy = modhunt.Hunt.file(self.inst).exists()
        self.hunt.setText(_tr("Continue the search…") if busy else _tr("Find the guilty mod…"))
        self.box.setEnabled(not busy)

    def free(self):
        """Mods cannot be moved while the game uses them."""
        if self.tab.win.is_running(self.inst.id):
            QMessageBox.information(self, _tr("Mods"), _tr("Close the game first."))
            return False
        return True

    def chosen(self, _i):
        name = self.box.currentData()
        if not name:
            d = mp.load(self.inst)
            if d["active"]:
                d["active"] = ""
                mp._write(self.inst, d)
            return self.tab.reload()
        self.use(name)

    def use(self, name):
        if not self.free():
            return self.refresh()
        try:
            n, new, gone = mp.use(self.inst, name)
        except OSError as e:
            QMessageBox.warning(self, _tr("Mods"), err_text(e))
            return self.tab.reload()
        self.tab.reload()
        text = _tr("Profile “{}”: {} mod(s) changed.").format(name, n)
        if new:
            text += " " + _tr("Not in this profile, so left as they are: {}.").format(", ".join(new[:6]) + ("…" if len(new) > 6 else ""))
        if gone:
            text += " " + _tr("No longer in the folder: {}.").format(", ".join(gone[:6]) + ("…" if len(gone) > 6 else ""))
        self.tab.status.setText(text)

    def edit(self, existing):
        name = self.box.currentData() if existing else None
        if existing and not name:
            return
        if not self.tab.files:
            return self.tab.status.setText(_tr("Add some mods first."))
        d = ProfileDialog(self, self.inst, name)
        if d.exec() and d.saved:
            self.use(d.saved)

    def keep_now(self):
        name = self.box.currentData()
        if name:
            fs = modfiles.list_files(self.inst.game_dir / "mods")
            mp.save(self.inst, name, fs, {mp.base(f.filename) for f in fs if f.enabled}, name)
            self.tab.reload()
            self.tab.status.setText(_tr("Profile “{}” now has the mods as they are.").format(name))

    def drop(self):
        name = self.box.currentData()
        if name and QMessageBox.question(self, _tr("Delete profile"), _tr("Delete the profile “{}”? The mods stay as they are.").format(name)) == QMessageBox.Yes:
            mp.delete(self.inst, name)
            self.tab.reload()

    def open_hunt(self):
        if self.free():
            HuntDialog.show_for(self.tab)


class HuntDialog(EscDialog):
    """Step by step: launch, play, say whether the problem happened."""

    def __init__(self, tab):
        super().__init__(tab)
        self.tab, self.win, self.inst = tab, tab.win, tab.inst
        self.setWindowTitle(_tr("Find the guilty mod — {}").format(self.inst.name))
        self.resize(600, 480)
        self.state = modhunt.Hunt.resume(self.inst)
        lay = QVBoxLayout(self)
        self.text = QLabel("")
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.RichText)
        self.safe = QCheckBox(_tr("Back up the worlds before starting"))
        self.safe.setChecked(True)
        self.mods = QListWidget()
        self.seen = QLabel("")
        self.seen.setWordWrap(True)
        self.seen.setObjectName("muted")
        lay.addWidget(self.text)
        lay.addWidget(self.safe)
        lay.addWidget(self.mods, 1)
        lay.addWidget(self.seen)
        self.b_start, self.b_play, self.b_bad, self.b_good, self.b_back, self.b_off, self.b_stop = made = [QPushButton(t) for t in (
            _tr("Start"), _tr("▶  Launch the test"), _tr("The problem happened"), _tr("It worked"), _tr("Undo last answer"), _tr("Leave it off and finish"),
            _tr("Stop and put the mods back"))]
        for b, fn in zip(made, (self.begin, self.launch, lambda: self.say(True), lambda: self.say(False), self.undo, self.leave_off, self.stop)):
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, fn=fn: fn())
        r1, r2 = QHBoxLayout(), QHBoxLayout()
        for b in made[:4]:
            r1.addWidget(b)
        for b in made[4:]:
            r2.addWidget(b)
        r1.addStretch()
        r2.addStretch()
        lay.addLayout(r1)
        lay.addLayout(r2)
        self.paint_step()

    @classmethod
    def show_for(cls, tab):
        old = tab.win.hunts.get(tab.inst.id)
        d = old or cls(tab)
        tab.win.hunts[tab.inst.id] = d
        d.show()
        d.raise_()

    def closed(self):
        self.win.hunts.pop(self.inst.id, None)
        self.tab.reload()

    def reject(self):  # closing the window keeps the search; it continues later
        self.closed()
        super().reject()

    def paint_step(self):
        h = self.state
        self.mods.clear()
        self.seen.setText("")
        steps = bool(h and not h.result)
        self.safe.setVisible(not h)
        for b, on in ((self.b_start, not h), (self.b_play, steps), (self.b_bad, steps), (self.b_good, steps), (self.b_back, bool(h and h.state["answers"])),
                      (self.b_off, bool(h and h.result == "found")), (self.b_stop, bool(h))):
            b.setVisible(on)
        self.mods.setVisible(bool(h))
        if not h:
            return self.text.setText(_tr("<h3>How it works</h3><p>Igor's Box turns on only part of your mods and you open the game to see if the problem is still there. Each answer cuts the suspects in half: 100 mods take about 8 tests. Mods that need others always go together with them.</p><p><b>Do not open a world you care about during the tests.</b> With mods off, Minecraft removes their blocks and items from the world. Make a new world to test.</p><p>At the end, or if you stop, all mods go back to how they are now.</p>"))
        names = h.state["names"]
        if not h.result:
            self.text.setText(_tr("<h3>Test {}</h3><p>These {} of {} mods are on. Launch the game, do what causes the problem and answer. About {} more test(s).</p><p><b>Use a new world, not one you care about.</b></p>").format(
                h.tries + 1, len(h.testing), len(names), h.left) if h.testing else
                _tr("<h3>Test {}</h3><p>All mods are off this time: is it really a mod? Launch the game and answer.</p><p><b>Use a new world, not one you care about.</b></p>").format(h.tries + 1))
            self.mods.addItems(sorted((names[n] for n in h.testing), key=str.lower))
        elif h.result == "found":
            who = ", ".join(f"<b>{html.escape(names[n])}</b>" for n in h.guilty)
            also = sorted({x for n in h.guilty for x in h.needed_by(n)} - {names[n] for n in h.guilty})
            t = (_tr("<h3>Found it: {}</h3><p>The problem shows with this mod and only what it needs. Look for an update of it, or leave it off.</p>") if len(h.guilty) == 1 else
                 _tr("<h3>These mods do not get along: {}</h3><p>Each one works alone, the problem shows when they are together. Leaving the first one off is enough.</p>")).format(who)
            if also:
                t += "<p>" + _tr("These need it and would be off too: {}.").format(html.escape(", ".join(also))) + "</p>"
            self.text.setText(t)
            self.mods.addItems([f"{names[n]}  ({n})" for n in h.guilty])
        elif h.result == "not_a_mod":
            self.text.setText(_tr("<h3>It is not a mod</h3><p>The problem also happens with every mod off. Look at the resource packs, shaders, Java, memory, the video driver or the world itself. The Log tab can explain the crash.</p>"))
        else:
            self.text.setText(_tr("<h3>The answers do not fit together</h3><p>The problem probably does not happen every time. Undo the last answer and test that step again, for longer.</p>"))

    def begin(self):
        files = [f for f in modfiles.list_files(self.inst.game_dir / "mods") if f.enabled]
        if not files:
            return QMessageBox.information(self, _tr("Mods"), _tr("No mod is turned on."))

        def go():
            try:
                self.state = modhunt.Hunt.start(self.inst)
            except OSError as e:
                return QMessageBox.warning(self, _tr("Mods"), err_text(e))
            self.apply_step()

        if not self.safe.isChecked():
            return go()

        def ok(res):
            skipped = res[1]
            if skipped and QMessageBox.question(self, _tr("World backup"), _tr("Too big, so not copied: {}\n\nStart without a backup of them?").format(", ".join(skipped))) != QMessageBox.Yes:
                return
            go()

        run_job(self, _tr("World backup"), lambda prog: worldbackups.backup_instance(self.win.settings, self.inst, prog), ok)

    def apply_step(self):
        """Put the mods of this test in place."""
        h = self.state
        if h and not h.result:
            try:
                gone = h.prepare()
            except OSError as e:
                QMessageBox.warning(self, _tr("Mods"), err_text(e))
                gone = ()
            if gone:
                QMessageBox.warning(self, _tr("Mods"), _tr("These files left the mods folder since the start: {}").format(", ".join(sorted(gone))))
        self.tab.reload()
        self.paint_step()

    def busy(self):
        if self.win.is_running(self.inst.id):
            self.seen.setText(_tr("Close the game first."))
            return True
        return False

    def launch(self):
        if not self.busy():
            self.seen.setText("")
            self.apply_step()
            self.win.launch(self.inst)

    def game_closed(self, code):
        """Called by the main window instead of the crash window."""
        self.seen.setText(_tr("The game closed with an error (code {}): that looks like the problem.").format(code) if code else
                          _tr("The game closed normally. Did the problem happen while you played?"))
        self.show()
        self.raise_()

    def say(self, problem):
        if not self.busy():
            self.state.answer(problem)
            self.apply_step()

    def undo(self):
        if not self.busy():
            self.state.back()
            self.apply_step()

    def end(self, without=()):
        if self.busy():
            return
        try:
            self.state.finish(without)
        except OSError as e:
            return QMessageBox.warning(self, _tr("Mods"), err_text(e))
        self.reject()

    def leave_off(self):
        self.end(self.state.guilty[:1])

    def stop(self):
        self.end()
