"""3.3.0: the Worlds page. WORLDS: the folder filled by tests/world_maker.py (real worlds). SHOTS=folder saves pictures."""
import json, os, shutil, sys, tempfile, time, traceback
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
WORLDS = Path(os.environ.get("WORLDS") or sys.exit("WORLDS=folder is needed"))
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox
app = QApplication(sys.argv)
asked = []
for n in ("information", "warning", "critical", "question"):
    setattr(QMessageBox, n, staticmethod(lambda *a, n=n, **k: (asked.append((n, a[2])), QMessageBox.Yes)[1]))
from igorsbox import core, gamelang, instances, paths, servers, ui, ui_look, updates, world as W, worldedit as E
paths.ensure(); ui.init()
updates.latest = lambda: {"version": "0.1", "url": "", "notes": "", "asset": None}
PT = {"minecraft:diamond": "Diamante", "minecraft:chest": "Baú", "minecraft:white_shulker_box": "Caixa de shulker branca", "minecraft:diamond_helmet": "Capacete de diamante", "minecraft:emerald": "Esmeralda", "minecraft:barrel": "Barril"}
gamelang.load = lambda: gamelang._names.update(PT) or gamelang._names  # without the internet
fails, SHOTS = [], os.environ.get("SHOTS")


def pump(cond=lambda: False, limit=30):
    end = time.time() + limit
    while time.time() < end and not cond():
        app.processEvents(); time.sleep(0.01)
    return cond()


def shot(w, name):
    if SHOTS:
        pump(limit=0.3); w.grab().save(f"{SHOTS}/{name}.png")


def step(name, fn):
    try:
        fn(); print("ok  ", name)
    except Exception:
        fails.append(name); print("FAIL", name); traceback.print_exc()


inst = {}
for mc in ("26.4.1", "1.20.1", "1.12.2"):
    i = instances.Instance.create("Mundo " + mc, mc, "vanilla", ""); inst[mc] = i.game_dir / "saves" / "casa"
    (i.game_dir / "saves").mkdir(parents=True, exist_ok=True); shutil.copytree(WORLDS / mc / "world", inst[mc])
srv = servers.create("Galera", "vanilla", "1.21.8", "", 25599, 1024); shutil.copytree(WORLDS / "1.21.8" / "world", srv.dir / "world")
KNOWN = {mc: json.loads((WORLDS / mc / "known.json").read_text()) for mc in inst}
st = core.Settings(); ui.apply_theme(app, st)
w = ui.MainWindow(); w.resize(1200, 760); w.show(); page = w.worlds; F, M, D = page.find_tab, page.map, page.edit
same = lambda a, b: Path(a).resolve() == Path(b).resolve()


def opened(path, tab):
    page.open_path(path, tab); assert pump(lambda: page.ref and same(page.ref.path, path) and page.world, 20), page.ref


def lists():
    w.show_page(9); assert pump(lambda: len(page.refs) == 4, 20), page.refs
    assert sum(bool(r.server) for r in page.refs) == 1 and page.list.count() == 4 and page.ref
    from igorsbox import ui_shell
    assert any(e[1] == ui_shell._tr("Worlds") for e in ui_shell.entries(w))


def find():
    for mc, path in inst.items():
        opened(path, 0); h = KNOWN[mc]["diamonds"]
        F.q.setText("diamante"); F.go.click(); assert pump(lambda: F.scan is not None, 60)
        F.filter_now(); assert sum(r[1] for r in F.rows) == sum(h.values()) + (1 if KNOWN[mc]["player"] else 0), (mc, F.sum.text())  # and the helmet
        F.q.setText("minecraft:diamond".split(":")[1] + " helmet"); F.filter_now(); assert len(F.rows) == (1 if KNOWN[mc]["player"] else 0)
    opened(inst["26.4.1"], 0); F.q.setText("diamante"); F.go.click(); pump(lambda: F.scan is not None, 60); F.filter_now()
    top = F.tree.topLevelItem(0); assert top.text(0) == "Baú" and top.childCount() == 3, (top.text(0), top.childCount())
    top.setExpanded(True); assert any("shulker" in top.child(n).text(0) for n in range(3))
    F.copy_tp(); x, y, z = KNOWN["26.4.1"]["chests"][0]; assert QApplication.clipboard().text() == f"/execute in minecraft:overworld run tp @s {x} {y} {z}"
    shot(w, "find")
    F.q.setText("asdfgh"); F.filter_now(); assert not F.rows and F.sum.text() and not F.b_map.isEnabled()
    F.q.setText(""); F.filter_now(); assert F.tree.topLevelItemCount() > 4; shot(w, "find-all")
    it = next(F.tree.topLevelItem(n) for n in range(F.tree.topLevelItemCount()) if F.tree.topLevelItem(n).text(2) == "minecraft:emerald" or F.tree.topLevelItem(n).text(2) == "minecraft:diamond")
    F.double(it, 0); assert F.rows and F.q.text() == "diamond"


def the_map():
    F.tree.setCurrentItem(F.tree.topLevelItem(0)); F.on_map(); v = M.view; x, y, z = KNOWN["26.4.1"]["chests"][0]
    assert page.tabs.currentWidget() is M and (v.cx, v.cz) == (x, z) and pump(v.ready, 60)
    assert len([m for m in v.marks if m[3] == "found"]) >= 4 and any(m[3] == "spawn" for m in v.marks) and any(m[3] == "player" and m[2] == "Visita" or m[3] == "player" for m in v.marks)
    said = []; v.under_mouse.connect(said.append); a = v.to_screen(x + 0.5, z + 0.5); v.tell(a); assert "Baú" in said[-1] and f"Y {y}" in said[-1], said
    fx, fy, fz = KNOWN["26.4.1"]["floor"]; a = v.to_screen(fx + 1.5, fz + 1.5); img = v.grab().toImage(); r = img.devicePixelRatio(); c = img.pixelColor(int(a.x() * r), int(a.y() * r))
    assert c.red() > 120 > c.blue() and c.green() < 80, c.getRgb()  # the red wool
    shot(w, "map")
    before = v.to_world(QPointF(100, 50)); v.step_zoom(True, QPointF(100, 50)); after = v.to_world(QPointF(100, 50)); assert abs(before[0] - after[0]) < 1e-6 and v.zoom == 3
    for _ in range(20):
        v.step_zoom(False)
    assert v.zoom == 1 / 32 and v.seen(); v.grab(); v.go_to(x, z, 1)
    QTest.mousePress(v, Qt.LeftButton, Qt.NoModifier, QPoint(200, 200)); QTest.mouseMove(v, QPoint(150, 180)); QTest.mouseRelease(v, Qt.LeftButton, Qt.NoModifier, QPoint(150, 180)); assert (v.cx, v.cz) == (x + 50, z + 20)
    n = next(n for n in range(M.dims.count()) if M.dims.itemData(n).id == "minecraft:the_nether"); M.dims.setCurrentIndex(n); assert pump(v.ready, 60) and v.files; shot(w, "map-nether"); M.dims.setCurrentIndex(0); pump(v.ready, 60)


def chunks():
    v, (x, y, z) = M.view, KNOWN["26.4.1"]["chests"][0]; v.go_to(x, z, 2); M.b_pick.setChecked(True); assert M.b_del.isVisible() and not M.b_del.isEnabled()
    a, b = v.to_screen(x // 16 * 16 + 2, z // 16 * 16 + 2).toPoint(), v.to_screen(x // 16 * 16 + 20, z // 16 * 16 + 14).toPoint()
    QTest.mousePress(v, Qt.LeftButton, Qt.NoModifier, a); QTest.mouseMove(v, b); QTest.mouseRelease(v, Qt.LeftButton, Qt.NoModifier, b)
    assert v.marked == {(x >> 4, z >> 4), ((x >> 4) + 1, z >> 4)}, v.marked; shot(w, "map-choose")
    QTest.mouseClick(v, Qt.RightButton, Qt.NoModifier, b); assert v.marked == {(x >> 4, z >> 4)}
    asked.clear(); M.delete(); over = W.World(inst["26.4.1"]).dim("minecraft:overworld")
    assert asked and (x >> 4, z >> 4) not in W.present(over.regions()[x >> 9, z >> 9]) and ((x >> 4) + 1, z >> 4) in W.present(over.regions()[x >> 9, z >> 9])
    c = E.copies(inst["26.4.1"]); assert len(c) == 1; E.undo(inst["26.4.1"], c[0]); assert (x >> 4, z >> 4) in W.present(over.regions()[x >> 9, z >> 9])


def edit():
    from igorsbox import ui_worlds as U
    rows = []
    U.ChangesDialog.exec = lambda self: (rows.append(self.list.toPlainText()), self.show(), shot(self, "changes"), self.hide(), True)[-1]
    for mc in ("26.4.1", "1.20.1"):
        opened(inst[mc], 2); assert pump(lambda: D.s is not None and not D.todo); D.load(); page.tabs.setCurrentIndex(2); assert not D.b_save.isEnabled()
        keep = next(k for k in D.r_rows if k.replace("_", "").lower().endswith("keepinventory")); box = D.r_rows[keep][1]
        box.setChecked(True); assert len(D.todo) == 1; box.setChecked(False); assert not D.todo; box.setChecked(True)
        D.r_find.setText(D.r_rows[keep][2].split(" ", 1)[1][:25] or "keep"); assert D.r_rows[keep][0].isVisibleTo(D) and sum(r[0].isVisibleTo(D) for r in D.r_rows.values()) < 6; D.r_find.clear()
        D.w_time.setValue(6000); D.w_rain.setCurrentIndex(1); D.w_name.setText("x"); D.w_name.textEdited.emit("Minha casa"); D.p_nums["level"].setValue(30); D.p_nums["health"].setValue(12.5)
        pos = D.who().get("pos"); D.p_pos[0].setValue(D.p_pos[0].value() + 5); assert any(k.endswith(":pos") for k in D.todo); D.p_pos[0].setValue(D.p_pos[0].value() - 5); assert not any(k.endswith(":pos") for k in D.todo) and D.who().get("pos") == pos
        D.to_spawn(); D.bag.setCurrentItem(D.bag.topLevelItem(0)); QInputDialog.getInt = staticmethod(lambda *a, **k: (33, True)); D.change_count()
        U.AddItemDialog.exec = lambda self: (self.q.setText("esmeralda"), self.n.setValue(3), True)[-1]; D.add_item()
        D.bag.setCurrentItem(next(D.bag.topLevelItem(n) for n in range(D.bag.topLevelItemCount()) if D.bag.topLevelItem(n).text(0) == "Capacete de diamante")); D.take_item()
        if mc == "26.4.1":
            shot(w, "edit"); D.area.verticalScrollBar().setValue(420); shot(w, "edit-2"); D.area.verticalScrollBar().setValue(900); shot(w, "edit-3"); D.area.verticalScrollBar().setValue(0)
        assert len(D.todo) == 10, D.todo
        asked.clear(); D.save(); assert pump(lambda: not D.todo and D.isEnabled(), 20) and not [a for a in asked if a[0] == "warning"], asked
        r = E.Rules(inst[mc]); p = E.PlayerEdit(inst[mc], W.World(inst[mc]).players()[0])
        assert r.game_rules()[keep] and r.get("time") == 6000 and r.get("weather") == "rain" and r.get("name") == "Minha casa" and p.get("level") == 30 and p.get("health") == 12.5
        assert E.count(p.bag()[0]) == 33 and p.bag()[1]["id"] == "minecraft:emerald" and 103 not in p.bag() and rows[-1].count("\n") == 9, rows
        # somebody else changed it in the meantime: nothing is written over
        D.r_rows[keep][1].setChecked(False); q = E.Rules(inst[mc]); q.put("time", 100); q.save("other"); asked.clear(); D.save(); assert pump(lambda: D.isEnabled() and asked, 20) and asked[-1][0] == "warning" and E.Rules(inst[mc]).game_rules()[keep]
        D.load(); U.UndoDialog.exec = lambda self: (self.show(), shot(self, "undo"), self.hide(), self.choose(), True)[-1]; D.undo(); assert E.Rules(inst[mc]).get("time") == 6000


def open_in_game():
    with W.Lock(inst["1.20.1"]):  # the same process can take its own lock again on Linux, so another one asks
        import subprocess
        code = f"import sys; sys.path.insert(0, {str(Path(__file__).resolve().parents[1])!r}); from igorsbox import world as W; print(W.is_open({str(inst['1.20.1'])!r}))"
        assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip() == "True"
    real, W.is_open = W.is_open, lambda p: True
    try:
        opened(inst["1.20.1"], 2); D.load(); assert D.warn.isVisibleTo(D); next(iter(D.r_rows.values()))[1]; D.w_time.setValue(1234); asked.clear(); D.save(); assert asked[-1][0] == "information" and D.todo
        page.list.setCurrentRow(next(n for n, r in enumerate(page.refs) if r.server)); assert asked[-1][0] == "question" and page.ref.server
    finally:
        W.is_open = real


def server():
    opened(srv.world_dir(), 2); D.load(); assert not D.warn.isVisibleTo(D) and D.w_rain.isVisibleTo(D) and page.ref.name == "Galera"
    w.show_page(3); w.sv.refresh(select=srv.id); w.sv.open_world_tools(); assert pump(lambda: w.pages.currentIndex() == 9 and page.ref.server)


def out_of_order():
    from igorsbox import ui_worlds as U
    real, calls = U.run_async, []
    U.run_async = lambda fn, ok=None, err=None, *a, **k: calls.append((fn, ok, a))
    try:
        page.reload(want=inst["1.20.1"]); page.reload(want=inst["1.12.2"]); page.reload(keep=True)
    finally:
        U.run_async = real
    for fn, ok, a in reversed([c for c in calls if c[0] is U.all_worlds]):
        ok(fn(*a))
    assert same(page.ref.path, inst["1.12.2"]), page.ref


def broken():
    d = Path(tmp) / "ruim"; d.mkdir(); (d / "level.dat").write_bytes(b"lixo"); page.extra.append(__import__("igorsbox.ui_worlds", fromlist=["x"]).Ref(d, "ruim", "x"))
    page.reload(want=d); assert pump(lambda: page.ref and same(page.ref.path, d)) and not page.tabs.isEnabled() and page.h_info.text(); page.reload(want=inst["26.4.1"]); assert pump(lambda: page.tabs.isEnabled())


step("list", lists); step("find", find); step("map", the_map); step("chunks", chunks); step("edit", edit); step("world open in the game", open_in_game); step("server", server); step("searches out of order", out_of_order); step("broken world", broken)
print("FAILED:", fails); sys.stdout.flush(); os._exit(bool(fails))
