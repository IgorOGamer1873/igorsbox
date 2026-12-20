"""Builds every window added in 2.5.0 offscreen with the real widgets. Set SHOTS=folder to also save pictures."""
import json, os, sys, tempfile, time, traceback, zipfile
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QMessageBox
app = QApplication(sys.argv)
said = []
for n in ("information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: (said.append(a[2] if len(a) > 2 else ""), QMessageBox.Yes)[1]))
QMessageBox.question = staticmethod(lambda *a, **k: (said.append(a[2]), QMessageBox.Yes)[1])
from igorsbox import core, datapacks as dp, diary, dptest, gamelog, instances, modfiles, paths, servers, serverversion as sv, ui, updates, worldbackups as wb
from igorsbox import ui_extras as X, ui_serverpack as SP, ui_dpcreators as C
from igorsbox.i18n import _tr
paths.ensure(); ui.init()
updates.latest = lambda: {"version": "0.1", "url": "", "notes": "", "asset": None}
st = core.Settings(); ui.apply_theme(app, st)
fails, SHOTS = [], os.environ.get("SHOTS")


def pump(cond=lambda: False, limit=8):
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


inst = instances.Instance.create("Survival", "1.21.1", "fabric", "0.16.5")
U = "11111111-2222-3333-4444-555555555555"
world = inst.game_dir / "saves" / "Mundo"
(world / "players/stats").mkdir(parents=True); (world / "players/advancements").mkdir()
from igorsbox import worldfiles
(world / "level.dat").write_bytes(b"\x0a\x00\x00\x00")
(world / "players/stats" / f"{U}.json").write_text(json.dumps({"stats": {"minecraft:custom": {"minecraft:play_time": 90000, "minecraft:deaths": 4, "minecraft:walk_one_cm": 1234500, "minecraft:mob_kills": 31}, "minecraft:mined": {"minecraft:deepslate_diamond_ore": 9, "minecraft:stone": 800}, "minecraft:killed_by": {"minecraft:creeper": 3}}}))
(world / "players/advancements" / f"{U}.json").write_text(json.dumps({"minecraft:story/mine_diamond": {"done": True, "criteria": {"a": "2026-12-01 12:00:00 +0000"}}}))
(inst.game_dir / "usercache.json").write_text(json.dumps([{"uuid": U, "name": "IgorOGamer"}]))
(inst.game_dir / "screenshots").mkdir()
for n in range(5):
    im = QImage(640, 360, QImage.Format_RGB32); im.fill(QColor.fromHsv(n * 60, 160, 180)); im.save(str(inst.game_dir / "screenshots" / f"2026-12-1{n}_10.00.00.png"))
t = diary.shot_time(inst.game_dir / "screenshots/2026-12-14_10.00.00.png")
(paths.DATA / "diary").mkdir(parents=True)
(paths.DATA / "diary" / f"{inst.id}.json").write_text(json.dumps({"sessions": [{"start": t - 600, "end": t + 600, "worlds": {"Mundo": {"play_ticks": 24000, "deaths": 1, "mob_kills": 5, "mined": 60, "distance_m": 900, "advancements": 1}}}]}))
w = ui.MainWindow(); w.resize(1280, 760); w.show(); w.show_page(1); w.list.setCurrentRow(0)
shot(w, "launcher")


def updates_dialog():
    d = X.UpdateDialog(w, {"version": "9.0.0", "url": "https://x", "notes": "- novidade", "asset": None}); d.show(); shot(d, "update")
    d.skip(); assert w.settings["skipped_version"] == "9.0.0"
    w.look_for_update(); assert pump(lambda: any(updates.__version__ in str(s) for s in said))


step("update window", updates_dialog)


def crash():
    gamelog.save_launch_log(inst.id, "- Mod 'Sodium' (sodium) 0.6.0 requires version 0.100 or later of mod 'Fabric API' (fabric-api), which is missing!\n")
    d = ui.CrashDialog(w, inst, 1, None); d.show(); assert "Fabric API" in d.summary; shot(d, "crash"); d.close()
    iw = X  # noqa: F841
    w.manage_instance("log"); lt = w.instance_windows[-1].logtab; lt.source.setCurrentIndex(0); lt.load(); lt.explain(); assert lt.explained
    shot(lt.explained, "explain"); lt.explained.close()


step("crash explanation", crash)


def backups():
    iw = w.instance_windows[-1]; iw.go("worlds"); shot(iw, "worlds")
    wd = worldfiles.list_worlds(inst.game_dir); assert wd, "no world listed"
    d = X.WorldBackupsDialog(iw, w, inst, wd[0]); d.show(); d.make(); pump(lambda: d.list.count() == 1, 3); assert d.list.count() == 1
    (world / "novo.txt").write_text("x"); d.list.setCurrentRow(0); d.restore(); pump(limit=0.3)
    assert (world / "level.dat").exists() and not (world / "novo.txt").exists()
    assert list((inst.game_dir / "saves-before-restore").glob("*/novo.txt")); shot(d, "world_backups")
    d.auto.setChecked(True); assert core.Settings()["world_backup"] is True; d.close()


step("world backups", backups)


def diary_tab():
    iw = w.instance_windows[-1]; iw.go("diary"); assert pump(lambda: "IgorOGamer" in iw.diary.view.toPlainText()), iw.diary.view.toPlainText()
    txt = iw.diary.view.toPlainText(); assert "Deepslate diamond ore" in txt and "14/12/2026" in txt; shot(iw, "diary")


step("diary", diary_tab)


def gallery():
    w.open_gallery(); g = w.gallery; assert pump(lambda: len(g.items) == 5); assert g.grid.count() == 5
    g.text.setText("mundo"); assert g.grid.count() == 1; g.text.setText(""); pump(limit=0.6); shot(g, "gallery")
    from PySide6.QtCore import QDate
    g.by_date.setChecked(True); g.d1.setDate(QDate(2026, 12, 11)); g.d2.setDate(QDate(2026, 12, 12)); assert g.grid.count() == 2
    g.grid.setCurrentRow(0); g.copy_shot(); g.close()


step("gallery", gallery)


def settings():
    from igorsbox.ui_settings import SettingsDialog
    d = SettingsDialog(w, w.settings); d.show()
    d.wb_keep.setValue(7); d.auto_upd.setChecked(False); d.nav.setCurrentRow(4); shot(d, "settings_backups"); d.accept()
    assert core.Settings()["world_backup_keep"] == 7 and core.Settings()["auto_check_updates"] is False


step("settings", settings)

# --- launch: backup first, and the question when it fails
from igorsbox import installer, accounts


def launching():
    w.accounts.selected = lambda: object(); w.accounts.save = lambda: None
    calls, started = [], []
    installer.prepare = lambda *a: calls.append("prepare") or "plan"
    w.start_game = lambda i, plan: started.append(plan)
    real = wb.backup_instance
    wb.backup_instance = lambda s, i, p=None: (calls.append("backup"), ([], []))[1]
    w.launch(inst); pump(lambda: bool(started), 3); assert calls == ["backup", "prepare"] and started == ["plan"], calls
    assert inst.id in w.before_play
    def boom(*a): raise OSError("disk")
    wb.backup_instance = boom; calls.clear(); started.clear()
    w.launch(inst); pump(lambda: bool(started), 3); assert calls == ["prepare"] and any("disk" in str(s) for s in said), (calls, said[-2:])
    wb.backup_instance = real


step("launch with automatic backup", launching)

# --- creators
w.show_page(2)


def folder_button():
    from PySide6.QtWidgets import QInputDialog
    a = next(a for a in w.dp.tb.actions() if a.text() == _tr("New Folder")); w.dp.open_pack(dp.create_pack(tmp, "pastas", "x", 48, "pastas"))
    QInputDialog.getText = staticmethod(lambda *a, **k: ("criada_pela_barra", True)); a.trigger()
    assert list((Path(tmp) / "pastas").rglob("criada_pela_barra"))


step("new folder button on the toolbar", folder_button)
root = dp.create_pack(tmp, "meu_pack", "x", 48, "meupack"); w.dp.open_pack(root)


def run_creator(cls, fill, name):
    def go():
        w.dp.open_creator(cls); d = w.dp.creator; fill(d); d.rebuild(); assert d.files, d.msg.text(); shot(d, "creator_" + name)
        files = dict(d.files); d.save_files(); assert all((root / f).exists() for f in files), files; d.close()
    step("creator " + name, go)


def boss_fill(d):
    d.label.setText("Rei Zumbi"); assert d.fid.text() == "rei_zumbi"
    d.attacks.add_row(kind="minions", every=15, power=4, value="husk"); d.attacks.add_row(kind="effect", value="poison")
    star = d.custom_items(); assert star, "custom item not offered"
    d.drops.add_row(item=star[0]); d.drops.add_row(item="diamond", min=2, max=5, chance=50.0); d.speech.setText("Quem ousa?")


run_creator(C.RecipeCreator, lambda d: ([d.cells[i].setText(x) for i, x in ((1, "diamond"), (4, "diamond"), (7, "#planks"))], d.out.setText("diamond_sword")), "recipe")
run_creator(C.LootCreator, lambda d: (d.rows.add_row(item="stick", chance=30.0), d.fid.setText("bau")), "loot")
run_creator(C.AdvancementCreator, lambda d: d.head.setText("Primeiro diamante"), "advancement")
run_creator(C.ItemCreator, lambda d: (d.label.setText("Espada de Fogo"), d.lore.setPlainText("Queima tudo"), d.ench.add_row(id="sharpness", level=7), d.held.add_row(id="speed", level=2), d.damage.setValue(15.0), d.speed.setValue(1.6)), "item")
run_creator(C.BossCreator, boss_fill, "boss")


def twice():
    w.dp.open_creator(C.BossCreator); d = w.dp.creator; boss_fill(d); said.clear(); d.save_files(); assert any("rei_zumbi" in str(s) for s in said), "no question before replacing"
    tag = json.loads((root / "data/minecraft/tags/function/tick.json").read_text()); assert len(tag["values"]) == len(set(tag["values"])) == 2, tag
    assert [x for x in dp.validate(root, w.dp.engine) if x[0] == "error"] == []; d.close()


step("creating again asks first and keeps the tags clean", twice)


def kinds():
    w.dp.open_creator(C.RecipeCreator); d = w.dp.creator; d.out.setText("leather"); d.cells[0].setText("rotten_flesh")
    for k in range(d.kind.count()):
        d.kind.setCurrentIndex(k); d.rebuild(); assert d.files, (d.kind.currentData(), d.msg.text())
    d.close(); w.dp.open_creator(C.AdvancementCreator); d = w.dp.creator; d.head.setText("x")
    for k in range(d.trig.count()):
        d.trig.setCurrentIndex(k); d.rebuild(); assert d.files, d.trig.currentData()
    d.close()


step("every recipe and advancement kind", kinds)


def tester():
    dptest.versions_for = lambda fmt: (["1.21.1"], ["1.21.4"])
    w.dp.open_test(); d = w.dp.tester; pump(lambda: d.go.isEnabled(), 3); assert d.go.isEnabled() and d.fns.count() >= 3
    d.start_test(); assert core.Settings()["test_eula"] is False, "ran without the EULA"
    d.eula.setChecked(True); d.fns.item(0).setCheckState(Qt.Checked); got = []
    dptest.prepare = lambda *a, **k: ("java", "jar")
    f = next(root.rglob("summon.mcfunction")).relative_to(root).as_posix()
    dptest.run = lambda r, mc, j, jar, p, fns, eula=False: (got.append((mc, fns, eula)), dptest.Result(True, [dptest.Problem("error", f, 2, "Unknown command")], "log", [(fns[0], ["hi"])], mc))[1]
    d.start_test(); pump(lambda: d.result is not None, 3); assert got == [("1.21.1", [d.fns.item(0).text()], True)], got
    d.open_problem(d.problems.item(0)); assert w.dp.tabs.currentWidget().edit.textCursor().blockNumber() == 1; shot(d, "test"); d.close()


step("test window", tester)
shot(w, "datapacks")

# --- servers
w.show_page(3)
srv = servers.create("Amigos", "fabric", "1.21.1", "0.16.5", 25599, 2048)
(srv.dir / "mods").mkdir(exist_ok=True); (srv.dir / "mods/a.jar").write_bytes(b"a"); (srv.dir / "server.jar").write_bytes(b"old")
w.sv.refresh(srv.id)


def version():
    sv.versions = lambda k, rel: ["26.4.1", "1.21.1", "1.20.6"]; sv.best_loader = lambda k, mc: "0.17"
    SP.sources.minecraft_versions = lambda: [{"id": v, "type": "release"} for v in ("26.4.1", "1.21.1", "1.20.6")]
    sv.check_mods = lambda s, mc: ({}, [], [f for f in modfiles.list_files(s.dir / "mods") if f.enabled])
    d = SP.ChangeVersionDialog(w.sv, srv); d.show(); assert pump(lambda: d.go.isEnabled()), d.view.toPlainText(); shot(d, "version")
    d.mc.setCurrentIndex(1); assert pump(lambda: d.go.isEnabled()); assert "⚠" in d.view.toPlainText()
    d.mc.setCurrentIndex(0); assert pump(lambda: d.go.isEnabled()); real = sv.change
    sv.change = lambda *a: real(*a, install=lambda s, j, p: (s.dir / "server.jar").write_bytes(b"new"))
    d.start_change(); pump(lambda: not w.sv.busy, 5); s = servers.list_servers()[0]; assert s.mc == "26.4.1", said[-1]
    assert (srv.dir / "mods/a.jar.disabled").exists()
    r = SP.RevertDialog(w.sv, w.sv.current(), sv.list_snapshots(s)); r.show(); shot(r, "revert"); r.start_revert(); pump(lambda: not w.sv.busy, 5)
    assert servers.list_servers()[0].mc == "1.21.1" and (srv.dir / "server.jar").read_bytes() == b"old" and (srv.dir / "mods/a.jar").exists()


step("server version: change and go back", version)


def packs():
    from igorsbox.ui_invite import InviteDialog; d = InviteDialog(w.sv, srv); d.show(); shot(d, "pack_export"); d.close()
    f = Path(tmp) / "p.mrpack"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("modrinth.index.json", json.dumps({"name": "Pacote", "files": [], "dependencies": {"minecraft": "1.21.1", "fabric-loader": "0.16.5"}}))
    SP.servers.install = lambda s, j, p: None
    SP.ImportPackDialog.exec = lambda self: (self.show(), shot(self, "pack_import"), self.eula.setChecked(True), True)[-1]
    SP.import_pack(w.sv, f); pump(lambda: len(servers.list_servers()) == 2, 4)
    s = next(x for x in servers.list_servers() if x.name == "Pacote"); assert s.kind == "fabric" and s.eula_ok()
    Path(f).write_text("lixo"); said.clear(); SP.import_pack(w.sv, f); assert said


step("server modpacks", packs)
for i in range(w.sv.tabs.count()):
    w.sv.tabs.setCurrentIndex(i)
w.sv.tabs.setCurrentIndex(1); shot(w, "servers")
pump(limit=0.5)
print("FAILURES:", fails)
sys.stdout.flush()
os._exit(bool(fails))
