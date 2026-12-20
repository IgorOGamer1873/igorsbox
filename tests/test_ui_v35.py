"""3.5.0 clicked for real: the Optimize page, the question before playing, NBT, the official launcher and the servers. SHOTS=folder saves pictures."""
import io, json, os, sys, tempfile, time, traceback, zipfile
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp(); T = Path(tmp)
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox, QPushButton
app = QApplication(sys.argv)
asked = []
for n in ("information", "warning", "critical", "question"):
    setattr(QMessageBox, n, staticmethod(lambda *a, n=n, **k: (asked.append((n, a[2])), QMessageBox.Yes)[1]))
from igorsbox import boost as B, instances, installer, nbt, official, papermode, paths, servers, tune, ui, ui_boost, ui_look, ui_nbt, ui_official, updates, videoopts as V, worldedit
paths.ensure(); ui.init()
updates.latest = lambda: {"version": "0.1", "url": "", "notes": "", "asset": None}
tune._power_now, tune._power_set = lambda: None, lambda v: False
fails, SHOTS = [], os.environ.get("SHOTS")


def pump(cond=lambda: False, limit=30):
    end = time.time() + limit
    while time.time() < end and not cond():
        app.processEvents(); time.sleep(0.005)
    return cond()


def shot(w, name):
    if SHOTS:
        pump(limit=0.3); w.grab().save(f"{SHOTS}/{name}.png")


def step(name, fn):
    try:
        fn(); print("ok  ", name)
    except Exception:
        fails.append(name); print("FAIL", name); traceback.print_exc()


def fab(i, v="1.0.0", **k):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("fabric.mod.json", json.dumps({"schemaVersion": 1, "id": i, "version": v, "name": i.title(), **k}))
    return b.getvalue()


def world(p):
    p.mkdir(parents=True); C = nbt.Compound
    (p / "level.dat").write_bytes(nbt.pack(C({"Data": C({"LevelName": nbt.Str("Casa"), "Time": nbt.Long(5), "raining": nbt.Byte(0), "Version": C({"Name": nbt.Str("26.4.1")}), "many": nbt.List([nbt.Int(n) for n in range(1300)], 3), "LastPlayed": nbt.Long(1)})})))


# a false Modrinth, and no internet
MODS = {"sodium": fab("sodium"), "lithium": fab("lithium")}


def install(inst, keys, prog=None, side="client"):
    d = B.folder_of(inst); d.mkdir(parents=True, exist_ok=True); r = B.Result([], [], [("Light", "nothing for it yet")])
    for k, s in (("engine", "sodium"), ("logic", "lithium")):
        if k in keys and not (d / f"{s}.jar").exists():
            (d / f"{s}.jar").write_bytes(MODS[s]); r.added.append((s.title(), "1.0.0")); B.save(inst, {**B.load(inst), "mods": [*B.load(inst).get("mods", []), {"id": s, "file": f"{s}.jar", "part": k, "name": s.title()}]})
    return r


reports = []
ui_boost.ReportDialog.exec = lambda self: (shot(self, "report"), reports.append([w.item(n).text() for w in self.findChildren(ui_boost.QListWidget) for n in range(w.count())]), 1)[2]
real_install = B.install
from igorsbox.core import Settings  # noqa: E402
ui.apply_theme(app, Settings())
win = ui.MainWindow(); win.resize(1180, 780); win.show(); pump(limit=0.5)
page = win.boost


def empty():
    win.show_page(10); assert page.stack.currentIndex() == 0; shot(win, "boost-empty")


def optimize():
    a = instances.Instance.create("Rápido", "26.4.1", "fabric", "0.20.1"); instances.Instance.create("Puro", "26.4.1", "vanilla", ""); win.refresh(); a = next(i for i in win.instances if i.id == a.id)
    win.show_page(10); page.on_show(a); assert page.stack.currentIndex() == 1 and pump(lambda: page.b_all.isEnabled()) and page.inst.id == a.id
    assert page.boxes["engine"][0].isChecked() and not page.boxes["far"][0].isChecked() and page.b_mods.isVisible() and not page.b_undo.isVisible() and not page.b_fix.isVisible()
    for n in ("boost",): shot(win, n)
    (a.game_dir / "options.txt").write_text('renderDistance:16\nrenderClouds:"true"\nmaxFps:120\n'); a.max_mem = 9000; a.save(); page.after(); pump(lambda: page.b_all.isEnabled())
    B.install = install; asked.clear(); page.b_all.click(); assert pump(lambda: len(reports) == 1) and "Rápido" in asked[0][1]; pump(lambda: page.b_all.isEnabled())
    i = page.inst; good = tune.good_memory(2); assert i.max_mem == good and V.level_of(i) == "medium" and B.active(i) == {"engine": "Sodium", "logic": "Lithium"} and any("Sodium" in r for r in reports[0]) and any("9000" in r for r in reports[0]), (i.max_mem, reports)
    assert page.b_undo.isVisible() and page.b_out.isVisible() and not page.boxes["engine"][0].isEnabled() and page.boxes["engine"][0].isChecked() and win.settings["java_tune"]; shot(win, "boost-done")
    page.b_all.click(); assert pump(lambda: len(reports) == 2); pump(lambda: page.b_all.isEnabled()); assert not any("1.0.0" in r for r in reports[1])
    page.b_undo.click(); pump(lambda: page.b_all.isEnabled()); assert page.inst.max_mem == 9000 and not list(B.folder_of(i).glob("*.jar")) and "renderDistance:16" in V.file_of(i).read_text() and not B.load(i) and not page.b_undo.isVisible(), B.load(i)
    v = next(x for x in win.instances if x.loader == "vanilla"); page.choose(v.id); pump(lambda: page.b_all.isEnabled()); assert not page.parts.isVisible() and not page.b_mods.isVisible(); shot(win, "boost-vanilla")
    page.b_all.click(); assert pump(lambda: len(reports) == 3) and B.load(v).get("video_wait") == "medium", B.load(v)


def choices():
    for k, b in page.pc.items():
        if b.isEnabled():
            b.setChecked(not b.isChecked()); assert win.settings["pc_tune"][k] == b.isChecked(); b.setChecked(False)
    page.java.setChecked(False); assert win.settings["java_tune"] is False; page.java.setChecked(True)


def before_play():
    i = next(x for x in win.instances if x.loader == "fabric"); m = i.game_dir / "mods"; m.mkdir(exist_ok=True)
    (m / "x.jar").write_bytes(fab("x", depends={"y": "*"})); (m / "y.jar.disabled").write_bytes(fab("y")); (m / "old.jar").write_bytes(fab("old", depends={"minecraft": "~1.20"}))
    from igorsbox import accounts; win.accounts.add(accounts.offline_account("Teste")); win.rebuild_accounts()
    went, seen = [], []
    installer.prepare = lambda *a, **k: (went.append(1), (_ for _ in ()).throw(RuntimeError("stop here")))[1]
    ans = ["cancel"]

    def ex(self):
        shot(self, "trouble"); seen.append([self.list.item(n).text() for n in range(self.list.count())])
        if ans[0] == "cancel": return 0
        {"fix": self.b_fix, "play": self.b_play}[ans[0]].click(); return 1
    ui_boost.TroubleDialog.exec = ex
    win.launch(i); assert pump(lambda: seen, 10), asked[-3:]
    pump(limit=0.3); assert len(seen[0]) == 2 and not went and "→" in seen[0][0], seen
    ans[0] = "play"; win.launch(i); assert pump(lambda: went, 10) and len(seen) == 2; pump(limit=0.3)
    ans[0] = "fix"; n = len(reports); win.launch(i); assert pump(lambda: len(went) == 2, 20) and len(seen) == 3 and len(reports) == n + 1; pump(limit=0.3)
    assert (m / "y.jar").exists() and (m / "old.jar.disabled").exists() and (m / "x.jar").exists()
    (m / "old.jar.disabled").rename(m / "old.jar"); win.settings["check_mods"] = False; win.launch(i); assert pump(lambda: len(went) == 3, 10) and len(seen) == 3; win.settings["check_mods"] = True; pump(limit=0.3)
    page.on_show(i); pump(lambda: page.b_all.isEnabled()); assert page.b_fix.isVisible(); page.b_fix.click(); assert pump(lambda: (m / "old.jar.disabled").exists()); pump(lambda: page.b_all.isEnabled() and not page.b_fix.isVisible(), 10); assert not page.b_fix.isVisible()


def nbt_tab():
    i = next(x for x in win.instances if x.loader == "fabric"); w = i.game_dir / "saves/Casa"; world(w); world(i.game_dir / "saves/Outra")
    win.show_page(9); p = win.worlds; p.open_path(w, 5); t = p.nbt; assert pump(lambda: p.world and p.world.path == w and t.file, 10)
    top = t.tree.topLevelItem(0); data = top.child(0); assert data.text(0) == "Data" and data.isExpanded() and not t.b_save.isEnabled(); shot(win, "nbt")
    row = lambda k: next(data.child(n) for n in range(data.childCount()) if data.child(n).text(0) == k)  # noqa: E731
    QInputDialog.getText = staticmethod(lambda *a, **k: ("77", True)); t.tree.setCurrentItem(row("Time")); t.b_edit.click(); assert row("Time").text(1) == "77" and t.b_save.isEnabled()
    m = row("many"); m.setExpanded(True); assert m.childCount() == 501; t.change(m.child(500)); assert m.childCount() == 1300, m.childCount()
    t.q.setText("1299"); t.find_next(); assert t.tree.currentItem().text(1) == "1299"; t.q.setText("raining"); t.find_next(); assert t.tree.currentItem().text(0) == "raining"
    ui_nbt.AddDialog.exec = lambda self: (self.name.setText("novo"), self.type.setCurrentIndex(self.type.findData("text")), self.value.setText("oi"), shot(self, "nbt-add"), self.accept(), bool(self.made))[-1]
    t.b_add.click(); assert row("novo").text(1) == "oi"; t.tree.setCurrentItem(row("raining")); t.b_drop.click(); assert not any(data.child(n).text(0) == "raining" for n in range(data.childCount()))
    t.b_undo.click(); top = t.tree.topLevelItem(0); data = top.child(0); t.tree.setCurrentItem(row("novo")); QInputDialog.getText = staticmethod(lambda *a, **k: ("nome", True)); t.b_name.click(); assert row("nome")
    t.b_save.click(); d = nbt.read(w / "level.dat")[1]["Data"]; assert d["Time"] == 77 and d["nome"] == "oi" and "raining" in d and not t.b_save.isEnabled() and worldedit.copies(w)
    t.put_ = t.file.put(t.file.root["Data"], "Time", nbt.Long(3)); QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No); r = p.list.currentRow(); p.list.setCurrentRow(1 - r); assert p.world.path == w and p.list.currentRow() == r and t.file.changed(); QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    p.list.setCurrentRow(1 - r); assert p.world.path != w and pump(lambda: t.file and not t.file.changed(), 5); t.open_(str(w / "level.dat")); assert t.file.world == w
    f = T / "solta.nbt"; f.write_bytes(nbt.dumps(nbt.Compound({"a": nbt.Int(1)}))); QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(f), "")); t.pick(); assert t.file.path == f and t.file.world is None
    f2 = T / "ruim.nbt"; f2.write_bytes(b"nada"); asked.clear(); t.open_(str(f2)); assert asked and asked[0][0] == "warning" and t.file.path == f


def bring():
    r = T / ".minecraft"; world(r / "saves/Vila"); (r / "versions/26.4.1").mkdir(parents=True)
    (r / "launcher_profiles.json").write_text(json.dumps({"profiles": {"1": {"name": "Meu", "lastVersionId": "26.4.1"}}}))
    official.default_folder = lambda: r; d = ui_official.OfficialDialog(win); d.show(); assert pump(lambda: d.rows, 10) and d.go.isEnabled() and d.tree.topLevelItemCount() == 1; shot(d, "official")
    d.tree.topLevelItem(0).setCheckState(0, Qt.Unchecked); assert not d.go.isEnabled(); d.tree.topLevelItem(0).setCheckState(0, Qt.Checked); d.go.click()
    assert pump(lambda: any(i.name == "Meu" for i in win.instances), 20); i = next(i for i in win.instances if i.name == "Meu"); assert (i.game_dir / "saves/Vila/level.dat").exists()


def server():
    s = servers.create("Papel", "paper", "26.4.1", "79", max_mem=4096); assert s.tuned; f = servers.create("Fabrico", "fabric", "26.4.1", "0.20.1")
    c = s.dir / "config"; c.mkdir(parents=True); (c / "paper-global.yml").write_text("unsupported-settings:\n  allow-piston-duplication: false\n"); (c / "paper-world-defaults.yml").write_text("hopper:\n  cooldown-when-full: true\n")
    win.show_page(3); sv = win.sv; sv.refresh(select=s.id); pump(limit=0.3); sv.load_settings(s) if sv.load_settings.__code__.co_argcount > 1 else sv.load_settings()
    assert not sv.f_vanilla.isHidden() and sv.b_fast.isHidden() and sv.f_tuned.isChecked(); sv.f_vanilla.setChecked(True); sv.f_tuned.setChecked(False); sv.save_btn.click(); pump(limit=0.3)
    assert papermode.is_on(s.dir) and "duplication: true" in (c / "paper-global.yml").read_text() and not next(x for x in servers.list_servers() if x.id == s.id).tuned
    sv.f_vanilla.setChecked(False); sv.save_btn.click(); pump(limit=0.3); assert not papermode.is_on(s.dir) and "duplication: false" in (c / "paper-global.yml").read_text()
    sv.refresh(select=f.id); pump(limit=0.3); sv.load_settings(f) if sv.load_settings.__code__.co_argcount > 1 else sv.load_settings(); assert sv.f_vanilla.isHidden() and not sv.b_fast.isHidden()
    QMessageBox.exec = lambda self: (shot(self, "srv-mods"), setattr(self, "_b", self.buttons()[[self.buttonRole(b) for b in self.buttons()].index(QMessageBox.AcceptRole)]))[0]; QMessageBox.clickedButton = lambda self: self._b
    n = len(reports); sv.fast_mods(); assert pump(lambda: len(reports) > n, 10) and (f.dir / "mods/lithium.jar").exists()


def places():
    from igorsbox import ui_shell
    words = [e[0] for e in ui_shell.entries(win)]; from igorsbox.i18n import _tr
    for w in ("Optimize", "Bring from the official launcher", "NBT of a world"): assert _tr(w) in words, w
    d = ui.NewInstanceDialog(win); d.loader.setCurrentIndex(d.loader.findData("fabric")); d.show(); pump(limit=0.2); assert d.fast.isVisible(); shot(d, "new"); d.loader.setCurrentIndex(d.loader.findData("vanilla")); assert not d.fast.isVisible(); d.reject()
    win.show_page(0); shot(win, "home"); win.show_page(1); shot(win, "play")
    for w in (page, win.worlds.nbt):
        reds = [b for b in w.findChildren(QPushButton) if b.isDefault() and b.window() is win and not page.stack.widget(0).isAncestorOf(b)]; assert len(reds) == 1, [b.text() for b in reds]


for n, f in (("empty page", empty), ("optimize everything and undo", optimize), ("choices of this computer", choices), ("question before playing", before_play), ("nbt tab", nbt_tab), ("official launcher", bring), ("servers", server), ("where it can be found", places)):
    step(n, f)
print("FAILED:" if fails else "all ok", *fails); sys.stdout.flush(); os._exit(bool(fails))
