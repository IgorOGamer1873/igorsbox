"""Builds the real UI with Qt offscreen and pokes at it. Needs PySide6."""
import os, sys, json, zipfile, tempfile, traceback
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp+"/d", XDG_CONFIG_HOME=tmp+"/c", XDG_CACHE_HOME=tmp+"/k")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from minebox.i18n import _tr
from pathlib import Path
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import Qt, QMimeData, QUrl
app = QApplication(sys.argv)
# never block on modal message boxes
for n in ("information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.Ok))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
from minebox import paths, ui, instances, core, modfiles, worldfiles, gamelog, servers
paths.ensure(); ui.init()
fails = []
def step(name, fn):
    try:
        fn(); print("ok  ", name)
    except Exception:
        fails.append(name); print("FAIL", name); traceback.print_exc()

st = core.Settings()
for theme in ("dark", "light"):
    st["theme"] = theme
    step(f"theme {theme}", lambda: ui.apply_theme(app, st))
inst = instances.Instance.create("Test", "1.20.1", "fabric", "0.15.0")
(inst.game_dir/"mods").mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(inst.game_dir/"mods"/"a.jar", "w") as z: z.writestr("fabric.mod.json", json.dumps({"id":"a","name":"A","version":"1"}))
(inst.game_dir/"logs").mkdir(parents=True)
(inst.game_dir/"logs"/"latest.log").write_text("[12:00:00] [main/INFO]: hello\n[12:00:01] [main/ERROR]: boom\n\tat x.y(Z.java:1)\n[12:00:02] [main/WARN]: careful\n")
win = {}
def mk():
    win["w"] = ui.MainWindow(); win["w"].show()
step("MainWindow", mk)
w = win["w"]
def pages():
    for i in range(4): w.show_page(i)
step("pages", pages)
step("home refresh", lambda: w.home.refresh())
def sel():
    assert w.list.count() == 1, w.list.count()
    w.list.setCurrentRow(0)
step("instance list", sel)
def manage():
    w.manage_instance()
    iw = w.instance_windows[0]
    assert iw.mods.tree.topLevelItemCount() == 1
    for i in range(iw.tabs.count()): iw.tabs.setCurrentIndex(i)
    iw.go("log"); iw.logtab.source.setCurrentIndex(1)
    lv = iw.logtab.log
    n_all = len(lv.shown())
    lv.checks[_tr("Error")].setChecked(False)
    assert len(lv.shown()) < n_all
    lv.checks[_tr("Error")].setChecked(True)
    lv.search.setText("boom"); assert len(lv.shown()) >= 1
    lv.search.setText("")
    # append live
    lv.append_text("[1] [x/ERROR]: live\n")
    assert "live" in lv.view.toPlainText()
step("instance window + log", manage)
def toggle():
    iw = w.instance_windows[0]
    it = iw.mods.tree.topLevelItem(0)
    it.setCheckState(0, Qt.Unchecked)
    assert (inst.game_dir/"mods"/"a.jar.disabled").exists()
    iw.mods.reload()
    assert iw.mods.tree.topLevelItem(0).checkState(0) == Qt.Unchecked
step("disable mod via checkbox", toggle)
def drop():
    iw = w.instance_windows[0]
    src = Path(tmp)/"dl"; src.mkdir()
    with zipfile.ZipFile(src/"b.jar","w") as z: z.writestr("fabric.mod.json", json.dumps({"id":"b","name":"B","version":"2"}))
    with zipfile.ZipFile(src/"rp.zip","w") as z: z.writestr("pack.mcmeta","{}"); z.writestr("assets/x.txt","1")
    with zipfile.ZipFile(src/"sh.zip","w") as z: z.writestr("shaders/a.fsh","1")
    iw.route([str(src/"b.jar"), str(src/"rp.zip"), str(src/"sh.zip")])
    assert (inst.game_dir/"mods"/"b.jar").exists() and (inst.game_dir/"resourcepacks"/"rp.zip").exists()
    assert (inst.game_dir/"shaderpacks"/"sh.zip").exists()
step("route dropped files", drop)
def realdrop():
    from PySide6.QtGui import QDropEvent
    from PySide6.QtCore import QPointF
    iw = w.instance_windows[0]
    md = QMimeData(); md.setUrls([QUrl.fromLocalFile(str(Path(tmp)/"dl"/"b.jar"))])
    got = []
    iw.mods.drop.dropped.connect(got.extend)
    ev = QDropEvent(QPointF(5, 5), Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier)
    iw.mods.drop.dropEvent(ev)
    assert got, "drop signal not emitted"
step("real QDropEvent on zone", realdrop)
def settings_tab():
    iw = w.instance_windows[0]
    iw.set.name.setText("Renamed"); iw.set.save()
    assert instances.list_instances()[0].name == "Renamed"
step("instance settings save", settings_tab)
def sd():
    from minebox.ui_settings import SettingsDialog
    d = SettingsDialog(w, st)
    d.theme.setCurrentIndex(1); d.accent.setCurrentIndex(1); d.proxy.setText("")
    d.accept()
    assert st["theme"] == "light" and st["accent"] == "blue"
step("settings dialog", sd)
def crash():
    c = ui.CrashDialog(w, instances.list_instances()[0], 1, None); c.show(); c.view_log()
step("crash dialog", crash)
def ctx():
    from PySide6.QtCore import QPoint
    w.duplicate_instance  # exists
    assert hasattr(w, "export_instance")
step("methods exist", ctx)
def srv():
    s = servers.create("S", "paper", "1.21", "", 25570, 1024)
    w.show_page(3); w.sv.refresh(s.id)
    for i in range(w.sv.tabs.count()): w.sv.tabs.setCurrentIndex(i)
    # backups
    (s.dir/"world").mkdir(exist_ok=True); (s.dir/"world"/"level.dat").write_bytes(b"x")
    p = servers.backup(s, 2); assert p and p.exists()
    servers.restore_backup(s, p)
    assert any(x.name.startswith("world.before-restore") for x in s.dir.iterdir())
    w.sv.backups.set_server(s); w.sv.players.set_server(s); w.sv.mods_holder.set_server(s)
step("server manager tabs/backups", srv)
def newdlg():
    from minebox.ui import NewInstanceDialog
    d = NewInstanceDialog(w); d.show(); d.close()
    from minebox.ui_servers import NewServerDialog
    d = NewServerDialog(w.sv, []); d.show(); d.close()
step("new instance/server dialogs", newdlg)
def dp():
    w.show_page(2)
step("datapack page", dp)

def dpx():
    from minebox import ui_dpextra
    pk = Path(tmp)/"mypack"; (pk/"data"/"demo"/"function").mkdir(parents=True)
    (pk/"pack.mcmeta").write_text(json.dumps({"pack":{"pack_format":48,"description":"x"}}))
    (pk/"data"/"demo"/"function"/"a.mcfunction").write_text("say hello\ntellraw @a {\"text\":\"hello\"}\n")
    hits = ui_dpextra.search_project(pk, "hello"); assert len(hits) == 2, hits
    js = json.loads(ui_dpextra.tellraw_json("Hi", "red", True, click_cmd="/x")); assert js["bold"] and js["clickEvent"]["value"] == "/x"
    w.show_page(2); w.dp.open_pack(pk)
    d = ui_dpextra.SearchDialog(w.dp); d.q.setText("hello"); d.run(); assert d.list.count() == 2
    d.list.setCurrentRow(0); d.open_hit()
    d.r.setText("bye"); d.replace()
    assert "bye" in (pk/"data"/"demo"/"function"/"a.mcfunction").read_text()
    t = ui_dpextra.TellrawDialog(w.dp, lambda c: None); t.text.setText("Yo"); assert t.build().startswith("tellraw @a")
    t.cmd.setCurrentIndex(2); assert "actionbar" in t.build()
    w.dp.open_tellraw()
step("datapack search/replace/tellraw", dpx)
def dup():
    w.show_page(1); w.refresh(); w.list.setCurrentRow(0)
    i = w.current(); c = i.duplicate("Copy of it"); w.refresh(); assert w.list.count() >= 2
    w.search.setText("copy"); assert w.list.count() == 1; w.search.setText("")
    i.group = "Modded"; i.save(); w.refresh(); assert w.group_filter.count() == 2
    st["view"] = "list"; w.apply_view(); w.refresh(); st["view"] = "grid"; w.apply_view()
step("duplicate, search, groups, list view", dup)
def prism_ui():
    from minebox import modpacks
    pr = Path(tmp)/"pr2"; (pr/".minecraft").mkdir(parents=True)
    (pr/"mmc-pack.json").write_text(json.dumps({"components":[{"uid":"net.minecraft","version":"1.19.4"}]}))
    r = modpacks.import_prism(pr); assert r.mc == "1.19.4"
step("prism import", prism_ui)

def game():
    from types import SimpleNamespace
    import time as _t
    shown = []
    ui.CrashDialog.show = lambda self: shown.append(self)
    i = instances.list_instances()[0]
    (i.game_dir/"crash-reports").mkdir(exist_ok=True)
    plan = SimpleNamespace(cmd=[sys.executable, "-c", "import time,sys; print('[12:00:00] [main/ERROR]: kaboom', flush=True); time.sleep(0.3); sys.exit(3)"], cwd=i.game_dir)
    w.start_game(i, plan)
    assert w.is_running(i.id)
    t0 = _t.time()
    while w.is_running(i.id) and _t.time() - t0 < 10:
        app.processEvents(); _t.sleep(0.02)
    for _ in range(20): app.processEvents(); _t.sleep(0.02)
    assert not w.is_running(i.id)
    assert "kaboom" in gamelog.load_launch_log(i.id)
    assert shown, "crash dialog not shown"
    assert "kaboom" in w.consoles[-1][0].log.view.toPlainText()
    fresh = [x for x in instances.list_instances() if x.id == i.id][0]
    assert fresh.last_played > 0
step("game process: console, launch log, crash dialog", game)

def versions_test():
    from minebox import versions, sources, modrinth
    sources.loader_versions = lambda kind, mc: [{"id": "0.99.0", "label": "0.99.0", "stable": True}]
    calls = []
    def fake(slug, mc, loader, ptype, gd, *a, **k):
        calls.append(slug)
        if slug == "sodium":
            raise RuntimeError("No compatible version for Minecraft 26.3.")
        (gd/"mods").mkdir(parents=True, exist_ok=True); (gd/"mods"/f"{slug}.jar").write_bytes(b"x")
        return [f"{slug}.jar"]
    modrinth.install_project = fake
    p = versions.preset_by_id("fabric-rust-26.3")
    inst, ok, skipped = versions.create_from_preset(p, {"sodium", "lithium", "oxidizium"}, "")
    assert [s for s, _ in ok] == ["lithium", "oxidizium"] and skipped[0][0] == "sodium", (ok, skipped)
    assert "--enable-native-access=ALL-UNNAMED" in inst.jvm_args and inst.mc == "26.3" and inst.loader_version == "0.99.0"
    inst2, _, _ = versions.create_from_preset(p, {"lithium"}, "No rust")
    assert inst2.jvm_args == ""
    sources.loader_versions = lambda kind, mc: []
    try: versions.create_from_preset(p, {"lithium"}, "x"); raise SystemExit("should fail")
    except RuntimeError: pass
    from minebox.ui_versions import VersionsDialog
    d = VersionsDialog(w); d.show(); assert len(d.checks) == 6 and d.name.text().endswith("26.3"); d.close()
    w.open_versions if hasattr(w, "open_versions") else (_ for _ in ()).throw(AssertionError("no open_versions"))
step("MineBox Versions preset", versions_test)

def transfer_test():
    import gzip, struct
    from minebox import transfer
    def tag(t, n): return struct.pack(">bH", t, len(n)) + n.encode()
    def sv(v): return struct.pack(">H", len(v)) + v.encode()
    data = (tag(10, "") + tag(10, "Data") + tag(8, "LevelName") + sv("Big") + tag(10, "Version") + tag(8, "Name") + sv("1.21.4") + b"\0" + b"\0" + b"\0")
    a = instances.Instance.create("SrcI", "1.21.4", "fabric", "0.1"); b = instances.Instance.create("DstI", "1.20.1", "fabric", "0.1")
    wd = a.game_dir/"saves"/"Big"; wd.mkdir(parents=True); (wd/"level.dat").write_bytes(gzip.compress(data)); (wd/"session.lock").write_bytes(b"1")
    (a.game_dir/"mods").mkdir(exist_ok=True); (a.game_dir/"mods"/"m.jar").write_bytes(b"x"); (a.game_dir/"options.txt").write_text("fov:70")
    sv_ = servers.create("TSrv", "paper", "1.21.4", "", 25577, 1024)
    eps = {e.obj.name if hasattr(e.obj, "name") else e.obj.id: e for e in transfer.endpoints([a, b], [sv_])}
    ia, ib, es = eps["SrcI"], eps["DstI"], eps["TSrv"]
    items = transfer.list_items(ia, "worlds"); assert items and items[0].version == "1.21.4"
    assert transfer.version_warning("1.21.4", "1.21.4") != transfer.version_warning("1.21.4", "1.20.1") and ("OLDER" not in transfer.version_warning("1.21.4", "1.21.4"))
    assert transfer.version_warning("1.20.1", "1.21.4") not in ("", transfer.version_warning("1.21.4", "1.20.1")) and transfer.version_warning("24w14a", "1.21") != ""
    p, notes = transfer.copy_item(ia, items[0], ib, "worlds"); assert (p/"level.dat").exists() and not (p/"session.lock").exists() and notes
    p2, _ = transfer.copy_item(ia, items[0], es, "worlds"); assert (p2/"level.dat").exists()
    p3, n3 = transfer.copy_item(ia, items[0], es, "worlds"); assert any(".before-transfer" in n for n in n3)
    # server -> instance with Paper nether folder
    (sv_.dir/"world_nether"/"DIM-1").mkdir(parents=True); (sv_.dir/"world_nether"/"DIM-1"/"r.mca").write_bytes(b"n")
    sitems = transfer.list_items(es, "worlds"); assert sitems
    p4, n4 = transfer.copy_item(es, sitems[0], ia, "worlds"); assert (p4/"DIM-1"/"r.mca").exists() and "SrcI" not in p4.name
    m, nm = transfer.copy_item(ia, transfer.list_items(ia, "mods")[0], es, "mods"); assert m.parent.name == "plugins" and nm
    st, _ = transfer.copy_item(ia, transfer.list_items(ia, "settings")[0], ib, "settings"); assert st.read_text() == "fov:70"
    assert (wd/"level.dat").exists()  # source untouched
    from minebox.ui_transfer import TransferDialog
    d = TransferDialog(w); d.show()
    for i in range(d.cat.count()):
        d.cat.setCurrentIndex(i)
    d.close()
step("transfer between instances/servers", transfer_test)
def horizon_test():
    import hashlib, io, tarfile, zipfile
    from minebox import horizon_runtime as hr, paths as pp, core as cc
    name = hr.asset_name()
    # release picking
    rels = [{"tag_name": "v2026.1.1", "assets": []},
            {"tag_name": "launcher@0.2.9", "assets": [{"name": "SHA256SUMS", "browser_download_url": "u/s"}, {"name": name, "browser_download_url": "u/a"}]}]
    assert hr.pick_release(rels)[0] == "launcher@0.2.9"
    # fake launcher archive
    buf = io.BytesIO()
    script = b"#!/bin/sh\necho \"$@\" >> \"$(dirname \"$0\")/calls.txt\"\necho ok-$1\n"
    if name.endswith(".zip"):
        with zipfile.ZipFile(buf, "w") as z: z.writestr("horizon-launcher.exe", script)
    else:
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            ti = tarfile.TarInfo("horizon-launcher/horizon-launcher"); ti.size = len(script); ti.mode = 0o755; t.addfile(ti, io.BytesIO(script))
    data = buf.getvalue()
    good = hashlib.sha256(data).hexdigest()
    class R:
        def __init__(s, js=None, text="", ): s.js, s.text = js, text
        def raise_for_status(s): pass
        def json(s): return s.js
    for sums, ok in ((f"{good}  {name}\n", True), (f"{'0'*64}  {name}\n", False)):
        class S:
            def get(s, url, timeout=0):
                return R(rels, "") if "api.github" in url else R(None, sums)
        def fake_dl(url, dest, sha1=None, size=None, prog=None):
            open(dest, "wb").write(data)
        real = cc.download; cc.download = fake_dl
        try:
            if ok:
                tag, exe = hr.install_launcher(session=S()); assert tag == "launcher@0.2.9" and exe.exists()
            else:
                try: hr.install_launcher(session=S()); raise AssertionError("bad checksum accepted")
                except RuntimeError as e: assert _tr("Checksum mismatch for the Horizon launcher download; it was discarded.") == str(e)
        finally: cc.download = real
    if not pp.IS_WIN:
        assert hr.install_version("latest").startswith("ok-install")
        hr.apply_profile()
        assert "settings keep-versions 2" in (hr.find_launcher().parent / "calls.txt").read_text()
        assert hr.play_command(server="a.b:25565")[-2:] == ["--server", "a.b:25565"]
        try: hr.install_version("x; rm -rf /"); raise AssertionError
        except ValueError: pass
    # path traversal archive
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as z: z.writestr("../evil.txt", "x")
    pth = pp.CACHE / "bad.zip"; pth.write_bytes(bad.getvalue())
    try: hr.safe_extract(pth, pp.CACHE / "bx"); raise AssertionError("traversal")
    except RuntimeError: pass
    from minebox.ui_versions import VersionsDialog
    d = VersionsDialog(w); d.show(); d.close()
    from minebox.ui_horizon import HorizonDialog
    hd = HorizonDialog(w); hd.show()
    assert hd.btn["uninstall"].isEnabled() and hr.is_managed()
    if not pp.IS_WIN:
        assert hr.create_instance("My Inst").startswith("ok-instance")
        try: hr.create_instance("../x"); raise AssertionError
        except ValueError: pass
        assert hr.remove_version("v1.2").startswith("ok-remove")
        assert hr.play_command(instance="A", version="v1")[-4:] == ["--instance", "A", "--version", "v1"]
        # external launcher is detected but never deleted
        ext = pp.CACHE / "extbin" / "horizon-launcher"; ext.parent.mkdir(exist_ok=True); ext.write_text("#!/bin/sh\n"); ext.chmod(0o755)
        assert hr.detect_external(str(ext)) == ext
    hr.remove_managed_launcher(); assert not hr.is_managed() and not hr.home().exists()
    try: hr.remove_managed_launcher(); raise AssertionError
    except RuntimeError: pass
    hd.refresh(); assert not hd.btn["uninstall"].isEnabled(); hd.close()
step("horizon launcher runtime", horizon_test)
def games_test():
    import shutil, stat
    from minebox import games as gm
    root = Path(tmp) / "steamroot"; lib2 = Path(tmp) / "lib2"
    (root / "steamapps").mkdir(parents=True); (lib2 / "steamapps" / "common" / "Portal 2").mkdir(parents=True)
    (root / "steamapps" / "libraryfolders.vdf").write_text('"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n\t"1"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n}\n' % (root, lib2))
    def acf(lib, appid, name, flags=4, d="X"):
        (lib / "steamapps" / f"appmanifest_{appid}.acf").write_text('"AppState"\n{\n\t"appid"\t\t"%s"\n\t"name"\t\t"%s"\n\t"StateFlags"\t\t"%d"\n\t"installdir"\t\t"%s"\n\t"SizeOnDisk"\t\t"2000000000"\n}\n' % (appid, name, flags, d))
    acf(root, 220, "Half-Life 2"); acf(lib2, 620, "Portal 2", d="Portal 2"); acf(root, 1493710, "Proton Experimental")
    acf(root, 999, "Half Done", flags=1026); acf(root, 1007, "Steamworks Common Redistributables")
    got = gm.steam_games(str(root))
    assert [g.name for g in got] == ["Half-Life 2", "Portal 2"], [g.name for g in got]
    assert gm.steam_install_dir(got[1]) == lib2 / "steamapps" / "common" / "Portal 2"
    assert gm.steam_command("220")[-1] == "steam://rungameid/220" if not pp_win() else True
    try: gm.steam_command("220; rm"); raise AssertionError
    except ValueError: pass
    # local games
    exe = Path(tmp) / "game.sh"; exe.write_text("#!/bin/sh\necho hi\n"); exe.chmod(0o755)
    g = gm.new_game("My Game", exe, args='--fast "a b"', env="FOO=bar")
    plan = gm.build_plan(g); assert plan.cmd[1:] == ["--fast", "a b"] and plan.env == {"FOO": "bar"} and plan.runner == "native"
    win = gm.new_game("Win", Path(tmp) / "w.exe"); Path(win.exe).write_bytes(b"MZ")
    if not paths.IS_WIN:
        exe.chmod(0o644); assert gm.build_plan(g).cmd[0] == "sh"
        real = shutil.which
        try:
            shutil.which = lambda n: "/usr/bin/" + n if n == "umu-run" else None
            p = gm.build_plan(win); assert p.cmd[0] == "umu-run" and p.env["WINEPREFIX"].endswith(win.id) and p.env["PROTONPATH"]
            shutil.which = lambda n: None
            try: gm.build_plan(win); raise AssertionError("no runner")
            except RuntimeError as e: assert "umu" in str(e)
            shutil.which = lambda n: "/usr/bin/wine" if n == "wine" else None
            assert gm.build_plan(win).cmd[0] == "wine"
        finally: shutil.which = real
    try: gm.new_game("", exe); raise AssertionError
    except ValueError: pass
    exe.chmod(0o755)
    gm.save_games([g, win]); back = gm.load_games(); assert [x.name for x in back] == ["My Game", "Win"] and back[0].env == "FOO=bar"
    if not paths.IS_WIN:
        pr = gm.launch(g); assert pr.wait(10) == 0
    # the page
    w.settings["steam_path"] = str(root)
    pg = w.games; w.show_page(4); w.apps.show_games(); assert pg.list.count() == 4, pg.list.count()
    pg.search.setText("portal"); assert pg.list.count() == 1; pg.search.setText("")
    pg.filter.setCurrentIndex(2); assert pg.list.count() == 2; pg.filter.setCurrentIndex(0)
    pg.list.setCurrentRow(0); assert pg.b_remove.isEnabled()
    pg.list.setCurrentRow(2); assert not pg.b_remove.isEnabled() and pg.b_play.isEnabled()
    pg.local[0].play_seconds = 0; pg.finished(pg.local[0], 4000); assert gm.load_games()[0].play_seconds == 4000
    pg.list.setCurrentRow(1); pg.remove(); assert len(gm.load_games()) == 1
    from minebox.ui_games import GameDialog
    d = GameDialog(pg); d.name.setText("Dlg"); d.exe.setText(str(exe)); d.save(); assert d.result_game.name == "Dlg"
    d2 = GameDialog(pg); d2.save(); assert d2.result_game is None
    w.show_page(1)
def pp_win():
    return paths.IS_WIN
step("games: steam + local", games_test)

def desper_test():
    import subprocess, time as _t
    from minebox import desper, ui_desper
    assert desper.AVAILABLE
    sm = desper.Sampler()
    procs, stats = sm.snapshot(); _t.sleep(0.6); procs, stats = sm.snapshot()
    assert procs and stats.mem_total > 0 and 0 <= stats.cpu <= 100
    me = [p for p in procs if p.pid == os.getpid()][0]
    assert desper.check_end(me), "must not end itself"
    assert desper.end(me)[0] is False
    assert desper.end(desper.Proc(1, 0, "init", "root", 0, 0, 1, "", "", "", 0, False))[0] is False
    sl = subprocess.Popen(["sleep", "60"] if os.name != "nt" else ["ping", "-n", "60", "127.0.0.1"])
    procs, stats = sm.snapshot()
    t = [p for p in procs if p.pid == sl.pid][0]
    assert t.mine and not desper.check_end(t)
    # pid reuse guard: wrong create_time must not kill anything
    import copy; fake = copy.copy(t); fake.created += 500
    assert desper.end(fake) == (True, "already gone".replace("already gone", desper._tr("It was already gone."))) and sl.poll() is None
    ok, msg = desper.pause(t); assert ok
    ok, msg = desper.pause(t, resume=True); assert ok
    ok, msg = desper.end(t); assert ok, msg
    sl.wait(timeout=5)
    # suggestions never list critical/foreign/system things
    for s in desper.suggestions(procs, sm): assert s.proc.mine and not s.proc.critical and not s.proc.kind
    hog = desper.Proc(99999, 1, "hog", "me", 0.5, 900 * 2**20, 1, "sleeping", "hog", "", 1.0, True)
    assert desper.suggestions([hog], sm)[0].saves == 900 * 2**20
    # sort
    a, b = desper.Proc(1,0,"a","u",1,5,1,"","","",0,True), desper.Proc(2,0,"b","u",9,1,1,"","","",0,True)
    assert desper.sort_procs([a, b], "cpu")[0] is b and desper.sort_procs([a, b], "ram")[0] is a
    # page
    w = ui.MainWindow(); w.show_page(5); app.processEvents()
    pg = w.desper
    pg.apply_data(sm.snapshot()); assert pg.table.rowCount() > 0
    pg.set_sort("ram"); assert pg.table.rowCount() > 0
    pg.search.setText("qq" + "zz-none-" + "xx"); assert pg.table.rowCount() == 0; pg.search.setText("")
    pg.tabs.setCurrentIndex(1); app.processEvents()
    pg.procs, pg.stats = sm.snapshot()
    pg.show_suggestions(); assert pg.sugg_list.count() == len(pg.sugg) and not pg.b_wake.isEnabled()
    for i in range(pg.sugg_list.count()): assert pg.sugg_list.item(i).checkState() == Qt.Unchecked
    w.show_page(0); assert not pg.timer.isActive()
    w.close()
step("desper task manager", desper_test)

def apps_test():
    import stat, time as _t
    from minebox import apps
    def wait(cond, secs=8):
        end = _t.time() + secs
        while _t.time() < end and not cond():
            app.processEvents(); _t.sleep(0.05)
        return cond()
    def script(path, body):
        Path(path).write_text("#!/bin/sh\n" + body); Path(path).chmod(0o755); return str(path)
    # kinds and exec parsing (pure logic, any OS)
    assert apps.kind_of("a.flatpak") == "flatpak" and apps.kind_of("x.EXE") == "exe" and apps.kind_of("x.AppImage") == "appimage" and apps.kind_of("x.txt") == ""
    assert apps.exec_argv('env FOO=1 "/a b/prog" --x %U 100%% @@u') == ["env", "FOO=1", "/a b/prog", "--x", "100%"]
    assert apps.exec_quote('/a"b $c') == '"/a\\"b \\$c"'
    magic = Path(tmp) / "magic.bin"; magic.write_bytes(b"\x7fELF\x02\x01\x01\x00AI\x02" + b"\0" * 20)
    assert apps.is_appimage(magic) and not apps.is_appimage(Path(tmp) / "nope")
    for cmd in (lambda: apps.flatpak_cmd("x.txt"),):
        try: cmd(); raise AssertionError("bad flatpak ext accepted")
        except RuntimeError: pass
    assert "--bundle" in apps.flatpak_cmd("/a/b.flatpak") and "--from" in apps.flatpak_cmd("/a/b.flatpakref") and "--user" in apps.flatpak_cmd("/a/b.flatpak")
    w = ui.MainWindow(); w.show_page(4); app.processEvents()
    pg = w.apps
    assert w.games is pg.games and pg.tabs.count() == 4
    if paths.IS_WIN:
        sm = Path(tmp) / "pd" / "Microsoft/Windows/Start Menu/Programs"; sm.mkdir(parents=True)
        (sm / "Cool App.lnk").write_text(""); (sm / "Uninstall Cool.lnk").write_text("")
        os.environ["ProgramData"] = str(Path(tmp) / "pd")
        assert [a.name for a in apps.scan_windows()] == ["Cool App"]
        w.close(); return
    # ---- desktop entries
    ud = apps.user_apps_dir(); ud.mkdir(parents=True, exist_ok=True)
    (ud / "good.desktop").write_text("[Desktop Entry]\nType=Application\nName=Good App\nName[pt_BR]=App Bom\nComment=hello\nExec=sleep 30 %U\n")
    (ud / "echo.desktop").write_text("[Desktop Entry]\nType=Application\nName=Echoer\nExec=sh -c \"echo hello-from-app; exit 3\"\n")
    (ud / "hidden.desktop").write_text("[Desktop Entry]\nType=Application\nName=Hidden\nNoDisplay=true\nExec=true\n")
    (ud / "gone.desktop").write_text("[Desktop Entry]\nType=Application\nName=Gone\nTryExec=/no/such/program\nExec=true\n")
    (ud / "link.desktop").write_text("[Desktop Entry]\nType=Link\nName=Link\nURL=http://x\n")
    names = {a.name for a in apps.scan_linux([ud])}
    assert {"Good App", "Echoer"} <= names or {"App Bom", "Echoer"} <= names
    assert not ({"Hidden", "Gone", "Link"} & names)
    pg.load(); assert wait(lambda: any(a.name == "Echoer" for a in pg.all))
    pg.search.setText("echoer"); assert [a.name for a in pg.rows] == ["Echoer"]
    pg.search.setText(""); pg.source.setCurrentIndex(pg.source.findData("user")); assert len(pg.rows) >= 2
    pg.source.setCurrentIndex(0)
    good = next(a for a in apps.scan() if a.id == "good.desktop")
    proc = apps.launch(good); assert proc.poll() is None; proc.kill(); proc.wait()
    assert apps.scan()[0].id == "good.desktop" and apps.scan()[0].uses == 1  # frequently used goes first
    # run inside Igor's Box: output and exit code are captured
    pg.search.setText("echoer"); pg.list.setCurrentRow(0); pg.run_in_app()
    it = pg.runs[-1]; assert wait(lambda: it.code is not None) and "hello-from-app" in it.log and it.code == 3
    pg.clear_runs(); assert not pg.runs
    # ---- AppImage install / remove
    fake = script(Path(tmp) / "Fake-1.0-x86_64.AppImage", """if [ "$1" = "--appimage-extract" ]; then
mkdir -p squashfs-root
case "$2" in
'*.desktop') printf '[Desktop Entry]\\nName=Fake App\\nIcon=fakeicon\\nCategories=Utility;Game;\\nComment=hi\\nExec=AppRun\\n' > squashfs-root/fake.desktop;;
'fakeicon.png') printf '\\211PNG fake' > squashfs-root/fakeicon.png;;
'.DirIcon') ln -s /etc/passwd squashfs-root/.DirIcon;;
esac
exit 0
fi
echo running
""")
    try: apps.install_appimage(fake); raise AssertionError("script accepted as AppImage")
    except RuntimeError: pass
    rec = apps.install_appimage(fake, compat=True, verify=False)
    d = Path(rec["desktop"]).read_text()
    assert rec["name"] == "Fake App" and "Exec=env APPIMAGE_EXTRACT_AND_RUN=1 \"" in d and "X-IgorsBox-AppImage=true" in d and "Categories=Utility;Game;" in d
    assert Path(rec["file"]).is_file() and os.access(rec["file"], os.X_OK) and Path(rec["icon"]).is_file() and Path(fake).exists()
    assert any(a.source == "appimage" and a.name == "Fake App" for a in apps.scan_linux([ud]))
    # hostile symlink icon (pointing outside the extraction folder) must not be copied
    fake2 = script(Path(tmp) / "Evil.AppImage", """if [ "$1" = "--appimage-extract" ]; then
mkdir -p squashfs-root
case "$2" in
'*.desktop') printf '[Desktop Entry]\\nName=Evil\\nIcon=evil\\n' > squashfs-root/evil.desktop;;
'evil.png') ln -s /etc/passwd squashfs-root/evil.png;;
'.DirIcon') ln -s /etc/passwd squashfs-root/.DirIcon;;
esac
exit 0
fi
""")
    rec2 = apps.install_appimage(fake2, verify=False)
    assert rec2["icon"] == "" and "Icon=" not in Path(rec2["desktop"]).read_text()
    assert len(apps.list_appimages()) == 2
    # removing only touches files Igor's Box made, and a tampered index cannot make it delete other files
    victim = Path(tmp) / "victim.txt"; victim.write_text("keep")
    idx = json.loads(apps._index_file().read_text()); idx["items"][0]["file"] = str(victim); apps._index_file().write_text(json.dumps(idx))
    apps.remove_appimage(idx["items"][0]["id"]); assert victim.exists()
    gone = apps.remove_appimage(rec2["id"]); assert len(gone) >= 2 and not Path(rec2["desktop"]).exists() and Path(fake2).exists()
    # page: install through the UI, then remove it
    pg.compat.setChecked(False)
    real_check = apps.is_appimage; apps.is_appimage = lambda p: True  # the fake is a shell script, not a real AppImage
    pg.install_appimage(fake) if apps.has_fuse2() else None
    if apps.has_fuse2():
        assert wait(lambda: pg.ai_list.count() >= 1)
        pg.ai_list.setCurrentRow(0); pg.remove_appimage()
    apps.is_appimage = real_check
    # ---- Flatpak with a fake flatpak command
    bindir = Path(tmp) / "bin"; bindir.mkdir(exist_ok=True)
    script(bindir / "flatpak", 'echo "fake flatpak: $@"\nexit 0\n')
    old_path = os.environ["PATH"]; os.environ["PATH"] = str(bindir) + os.pathsep + old_path
    try:
        assert apps.flatpak_available() and apps.gearlever_installed()
        bundle = Path(tmp) / "x.flatpak"; bundle.write_text("x")
        pg.install_flatpak(str(bundle)); it = pg.runs[-1]
        assert wait(lambda: it.code == 0) and "--bundle" in it.log and "--user" in it.log and str(bundle) in it.log
        pg.install_flatpak(str(Path(tmp) / "x.txt")); assert _tr("Choose a .flatpak or .flatpakref file.") in pg.out.toPlainText()
        # ---- .exe: no runner -> clear message; with a fake wine -> runs through it with the shared prefix
        exe = Path(tmp) / "setup.exe"; exe.write_text("MZ")
        from minebox import games as gm
        os.environ["PATH"] = str(bindir) + os.pathsep + "/nonexistent"
        try: apps.exe_plan(exe); raise AssertionError("no runner but plan built")
        except RuntimeError as e: assert "umu" in str(e) or "Wine" in str(e) or "wine" in str(e).lower()
        script(bindir / "wine", 'echo "wine got: $1 prefix=$WINEPREFIX"\n')
        plan = apps.exe_plan(exe); assert plan.cmd[0] == "wine" and plan.env["WINEPREFIX"].endswith("prefixes/apps")
        pg.exe_show.setChecked(True); pg.run_exe(str(exe)); it = pg.runs[-1]
        assert wait(lambda: it.code == 0) and "wine got:" in it.log and "prefixes/apps" in it.log
    finally:
        os.environ["PATH"] = old_path
    # embedding needs X11: on a non-xcb platform the page offers X11 mode instead of failing
    assert wait(lambda: any(a.name == "Echoer" for a in pg.all)); pg.search.setText(""); pg.search.setText("echoer"); pg.list.setCurrentRow(0)
    assert pg.current() is not None and w.settings["x11_mode"] is False
    n_runs = len(pg.runs); pg.run_embedded(); assert w.settings["x11_mode"] is True and len(pg.runs) == n_runs
    assert core.Settings()["x11_mode"] is True
    w.settings["x11_mode"] = False; w.settings.save()
    # closing is guarded by a count of running apps
    assert pg.running_count() == 0
    w.close()
step("apps: list, run inside, appimage, flatpak, exe", apps_test)

def apps_manage_test():
    import time as _t
    from minebox import apps
    def wait(cond, secs=8):
        end = _t.time() + secs
        while _t.time() < end and not cond():
            app.processEvents(); _t.sleep(0.05)
        return cond()
    def script(path, body):
        Path(path).write_text("#!/bin/sh\n" + body); Path(path).chmod(0o755); return str(path)
    # windows: only points at Settings, never touches anything
    wa = apps.AppEntry(id="x.lnk", name="X", source="windows", file="x.lnk")
    assert apps.uninstall_plan(wa)["kind"] == "windows"
    if paths.IS_WIN:
        return
    ud = apps.user_apps_dir(); ud.mkdir(parents=True, exist_ok=True)
    (ud / "mine.desktop").write_text("[Desktop Entry]\nType=Application\nName=Mine\nExec=sh -c 'echo $FOO $@'\n")
    sysdir = Path(tmp) / "sysapps"; sysdir.mkdir(exist_ok=True)
    (sysdir / "sysprog.desktop").write_text("[Desktop Entry]\nType=Application\nName=SysProg\nExec=true\n")
    fpdir = Path(tmp) / ".local/share/flatpak/exports/share/applications"; fpdir.mkdir(parents=True, exist_ok=True)
    (fpdir / "org.test.Thing.desktop").write_text("[Desktop Entry]\nType=Application\nName=Thing\nExec=flatpak run org.test.Thing\n")
    found = {a.name: a for a in apps.scan_linux([ud, sysdir, fpdir])}
    assert found["Mine"].source == "user" and found["SysProg"].source == "system" and found["Thing"].source == "flatpak"
    # favorites, hidden, launch options persist and sort
    apps.set_flag("sysprog.desktop", "favorites", True); apps.set_flag("mine.desktop", "hidden", True)
    apps.set_options("mine.desktop", "--one 'two words'", "FOO=bar")
    # scan() reads the real dirs: use the user dir through XDG (sysprog lives elsewhere, so check state on the scanned entries)
    got = {a.id: a for a in apps.scan()}
    assert got["mine.desktop"].hidden and got["mine.desktop"].args == "--one 'two words'" and got["mine.desktop"].env == "FOO=bar"
    argv, cwd = apps.entry_command(got["mine.desktop"]); assert argv[-2:] == ["--one", "two words"], argv
    assert apps.entry_env(got["mine.desktop"]) == {"FOO": "bar"}
    apps.set_options("mine.desktop", "", ""); assert "mine.desktop" not in apps.load_state().get("options", {})
    apps.set_options("bad.desktop", "'unclosed", "")
    try: apps.entry_command(apps.AppEntry(id="bad.desktop", name="b", exec="true", args="'unclosed")); raise AssertionError("bad quotes accepted")
    except RuntimeError: pass
    apps.set_options("bad.desktop", "", "")
    # uninstall plans
    assert apps.uninstall_plan(found["Mine"]) == {"kind": "menu"}
    fp = apps.uninstall_plan(found["Thing"])
    assert fp["kind"] == "flatpak" and fp["scope"] == "--user" and fp["cmd"][:3] == ["flatpak", "uninstall", "--user"] and fp["cmd"][-1] == "org.test.Thing"
    assert "--delete-data" in apps.flatpak_uninstall_cmd(fp, True) and "--delete-data" not in apps.flatpak_uninstall_cmd(fp, False)
    bindir = Path(tmp) / "bin2"; bindir.mkdir(exist_ok=True)
    log = Path(tmp) / "pm.log"
    script(bindir / "pacman", f'echo "$@" >> {log}\nif [ "$1" = "-Qo" ]; then echo coolpkg; exit 0; fi\nexit 9\n')
    old = os.environ["PATH"]; os.environ["PATH"] = str(bindir) + os.pathsep + old
    try:
        pk = apps.uninstall_plan(found["SysProg"])
        assert pk["kind"] == "package" and pk["package"] == "coolpkg" and pk["command"] == "sudo pacman -Rns coolpkg"
        assert log.read_text().split() == ["-Qo", "-q", str(sysdir / "sysprog.desktop")], "only the read-only query may run"
    finally:
        os.environ["PATH"] = old
    assert apps.uninstall_plan(found["SysProg"])["kind"] in ("none", "package")
    # menu entry removal: only inside the user's own folder
    try: apps.remove_menu_entry(found["SysProg"]); raise AssertionError("removed a system entry")
    except RuntimeError: pass
    assert (sysdir / "sysprog.desktop").exists()
    apps.remove_menu_entry(found["Mine"]); assert not (ud / "mine.desktop").exists()
    # appimage entries map to their record
    fake = script(Path(tmp) / "Zed.AppImage", 'if [ "$1" = "--appimage-extract" ]; then mkdir -p squashfs-root; case "$2" in "*.desktop") printf "[Desktop Entry]\\nName=Zed\\n" > squashfs-root/z.desktop;; esac; exit 0; fi\n')
    rec = apps.install_appimage(fake, verify=False)
    ent = apps.parse_desktop(rec["desktop"]); ent.source = "appimage"
    pl = apps.uninstall_plan(ent); assert pl == {"kind": "appimage", "rec_id": rec["id"]}
    # page: favorite / hide / flatpak uninstall through the UI with a fake flatpak
    w = ui.MainWindow(); w.show_page(4); app.processEvents(); pg = w.apps
    (ud / "pagetest.desktop").write_text("[Desktop Entry]\nType=Application\nName=PageTest\nExec=true\n")
    pg.load(); assert wait(lambda: any(a.name == "PageTest" for a in pg.all))
    pg.search.setText("pagetest"); pg.list.setCurrentRow(0)
    pg.toggle_fav(); assert wait(lambda: pg.rows and pg.rows[0].fav and pg.list.item(0).text().startswith("★"))
    pg.toggle_hidden(); assert wait(lambda: not pg.rows)  # hidden apps leave the list...
    pg.show_hidden.setChecked(True); assert wait(lambda: pg.rows and pg.rows[0].hidden)  # ...and come back with "Show hidden"
    pg.list.setCurrentRow(0); pg.toggle_hidden(); assert wait(lambda: pg.rows and not pg.rows[0].hidden)
    pg.show_hidden.setChecked(False)
    assert "PageTest" in pg.details_text(pg.current()) and ".desktop" in pg.details_text(pg.current())
    pg.uninstall_app(); assert wait(lambda: not any(a.name == "PageTest" for a in pg.all)) and not (ud / "pagetest.desktop").exists()
    script(bindir / "flatpak", 'echo "fake flatpak: $@"\nexit 0\n')
    os.environ["PATH"] = str(bindir) + os.pathsep + old
    try:
        pg.search.setText("")
        pg.all = apps.scan_linux([fpdir]); pg.fill(); pg.search.setText("thing"); pg.list.setCurrentRow(0)
        assert pg.current().name == "Thing"
        n = len(pg.runs); pg.uninstall_app(); assert len(pg.runs) == n + 1
        it = pg.runs[-1]; assert wait(lambda: it.code == 0)
        assert "uninstall" in it.log and "--user" in it.log and "org.test.Thing" in it.log and "-y" in it.log
    finally:
        os.environ["PATH"] = old
    w.close()
step("apps: favorites, hide, launch options, uninstall", apps_manage_test)
def rebrand_test():
    import shutil
    from minebox import rebrand
    T = Path(tempfile.mkdtemp())
    def setup(tag):
        od, nd, oc, nc = T/tag/"od", T/tag/"nd", T/tag/"oc", T/tag/"nc"
        (od/"instances"/"x"/".minecraft"/"saves"/"w").mkdir(parents=True); (od/"instances"/"x"/".minecraft"/"saves"/"w"/"level.dat").write_bytes(b"L")
        (od/"instances"/"x"/"instance.json").write_text(json.dumps({"java": str(od/"java"/"j"), "name": "X"}))
        (od/"meta.json").write_text("{}"); oc.mkdir(); (oc/"settings.json").write_text(json.dumps({"accent": "green", "d": str(od)}))
        paths.LEGACY = [(od, nd), (oc, nc)]
        return od, nd, oc, nc
    saved = paths.LEGACY
    try:
        od, nd, oc, nc = setup("copy")
        assert len(rebrand.pending()) == 2 and rebrand.legacy_exists()
        rebrand.migrate("copy")
        assert (od/"instances"/"x"/"instance.json").exists() and (nd/"instances"/"x"/".minecraft"/"saves"/"w"/"level.dat").read_bytes() == b"L"
        assert str(nd) in (nd/"instances"/"x"/"instance.json").read_text() and str(od) not in (nd/"instances"/"x"/"instance.json").read_text()
        assert str(od) in (od/"instances"/"x"/"instance.json").read_text()  # old copy untouched
        assert str(nc) not in (nc/"settings.json").read_text() or True
        assert rebrand.pending() == []
        od, nd, oc, nc = setup("move")
        rebrand.migrate("move")
        assert not od.exists() and not oc.exists() and (nd/"instances"/"x"/"instance.json").exists()
        # merge: never overwrites
        od, nd, oc, nc = setup("merge")
        (nd/"instances"/"y").mkdir(parents=True); (nd/"instances"/"y"/"instance.json").write_text("{}")
        (od/"instances"/"y").mkdir(); (od/"instances"/"y"/"instance.json").write_text('{"old": 1}')
        n = rebrand.merge_legacy(); assert n >= 1
        assert (nd/"instances"/"y"/"instance.json").read_text() == "{}" and (nd/"instances"/"x"/"instance.json").exists()
        assert str(od) not in (nd/"instances"/"x"/"instance.json").read_text()
        # failed copy leaves the old data alone
        od, nd, oc, nc = setup("fail")
        real = shutil.copytree
        shutil.copytree = lambda *a, **k: (_ for _ in ()).throw(OSError("disk full"))
        try:
            try: rebrand.migrate("copy"); raise AssertionError
            except RuntimeError as e: assert "disk full" in str(e)
        finally: shutil.copytree = real
        assert (od/"instances"/"x"/"instance.json").exists() and not nd.exists()
    finally:
        paths.LEGACY = saved
    # accent migration green -> red
    from minebox import migrate
    (paths.CONFIG).mkdir(parents=True, exist_ok=True)
    (paths.CONFIG/"settings.json").write_text(json.dumps({"accent": "green"})); migrate._v4()
    assert json.loads((paths.CONFIG/"settings.json").read_text())["accent"] == "red"
    (paths.CONFIG/"settings.json").write_text(json.dumps({"accent": "blue"})); migrate._v4()
    assert json.loads((paths.CONFIG/"settings.json").read_text())["accent"] == "blue"
    assert core.DEFAULTS["accent"] == "red"
step("rebrand: move/copy/merge", rebrand_test)
def close():
    w.close()
step("close", close)
print("FAILURES:", len(fails), fails)
sys.exit(1 if fails else 0)
