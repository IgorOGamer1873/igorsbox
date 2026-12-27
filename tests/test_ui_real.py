"""Builds the real UI with Qt offscreen and pokes at it. Needs PySide6."""
import os, sys, json, zipfile, tempfile, traceback
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp+"/d", XDG_CONFIG_HOME=tmp+"/c", XDG_CACHE_HOME=tmp+"/k")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from igorsbox.i18n import _tr
from pathlib import Path
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import Qt, QMimeData, QUrl
app = QApplication(sys.argv)
# never block on modal message boxes
for n in ("information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.Ok))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
from igorsbox import paths, ui, instances, core, modfiles, worldfiles, gamelog, servers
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
    from igorsbox.ui_settings import SettingsDialog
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
    from igorsbox.ui import NewInstanceDialog
    d = NewInstanceDialog(w); d.show(); d.close()
    from igorsbox.ui_servers import NewServerDialog
    d = NewServerDialog(w.sv, []); d.show(); d.close()
step("new instance/server dialogs", newdlg)
def dp():
    w.show_page(2)
step("datapack page", dp)

def dpx():
    from igorsbox import ui_dpextra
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
    from igorsbox import modpacks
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
    plan = SimpleNamespace(cmd=[sys.executable, "-c", "import time,sys; print('[12:00:00] [main/ERROR]: kaboom', flush=True); time.sleep(0.3); sys.exit(3)"], cwd=i.game_dir, env={}, moved=[])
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
    from igorsbox import versions, sources, modrinth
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
    from igorsbox.ui_versions import VersionsDialog
    d = VersionsDialog(w); d.show(); assert d.preset().id == "ultimate" and not d.checks; d.preset_list.setCurrentRow(1); assert len(d.checks) == 6 and d.name.text().endswith("26.3"); d.close()
    w.open_versions if hasattr(w, "open_versions") else (_ for _ in ()).throw(AssertionError("no open_versions"))
step("Igor's Box Versions preset", versions_test)

def transfer_test():
    import gzip, struct
    from igorsbox import transfer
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
    from igorsbox.ui_transfer import TransferDialog
    d = TransferDialog(w); d.show()
    for i in range(d.cat.count()):
        d.cat.setCurrentIndex(i)
    d.close()
step("transfer between instances/servers", transfer_test)
def fusion_test():
    import hashlib, io, json as js, tarfile
    from igorsbox import fusion as fu, accounts as ac
    from igorsbox.core import Progress
    def archive(members):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            for name, data, mode in members:
                ti = tarfile.TarInfo(name); ti.size = len(data); ti.mode = mode; t.addfile(ti, io.BytesIO(data))
        return buf.getvalue()
    good = archive([("fusion/fusion", b"#!/bin/sh\n", 0o755), ("fusion/fusion-prepare", b"#!/bin/sh\nexit 1\n", 0o755), ("fusion/LICENSE", b"GPL", 0o644)])
    class R:
        def __init__(s, js=None, text=""): s.js, s.text = js, text
        def raise_for_status(s): pass
        def json(s): return s.js
    rel = {"tag_name": "v0.1.0", "assets": [{"name": "fusion-0.1.0-linux-x86_64.tar.gz", "browser_download_url": "u/fusion-0.1.0-linux-x86_64.tar.gz"},
                                           {"name": "SHA256SUMS", "browser_download_url": "u/SHA256SUMS"}]}
    real_get, real_dl = fu.S.get, fu.download
    def run(data, sums):
        fu.S.get = lambda url, timeout=0: R(rel) if "api.github" in url else R(None, sums)
        fu.download = lambda url, dest, sha1=None, size=None, prog=None: open(dest, "wb").write(data)
        return fu.install(Progress())
    try:
        if fu.why_not():
            return
        assert run(good, f"{'0' * 64}  fusion-0.1.0-linux-x86_64.tar.gz\n") is None
    except RuntimeError:
        assert not fu.installed()  # wrong checksum: nothing installed
    finally:
        fu.S.get, fu.download = real_get, real_dl
    try:
        assert run(good, hashlib.sha256(good).hexdigest() + "  fusion-0.1.0-linux-x86_64.tar.gz\n") == "0.1.0"
        assert fu.installed() == "0.1.0" and (fu.app() / "LICENSE").read_text() == "GPL" and os.access(fu.app() / "fusion", os.X_OK)
        bad = archive([("fusion/../../evil", b"x", 0o644)])
        rel["tag_name"] = "v0.1.1"
        try: run(bad, hashlib.sha256(bad).hexdigest() + "  fusion-0.1.0-linux-x86_64.tar.gz\n"); raise AssertionError("traversal")
        except RuntimeError: pass
        assert fu.installed() == "0.1.0"  # the bad one changed nothing
    finally:
        fu.S.get, fu.download = real_get, real_dl
    assert fu.installed() == "0.1.0" and not fu.prepared()  # the fake tool says no
    msa = ac.Account("msa", "Igor", "0123456789abcdef0123456789abcdef", access="tok")
    cmd, stdin = fu.command(msa)
    assert cmd[-1] == "--session-stdin" and js.loads(stdin) == {"name": "Igor", "uuid": msa.uuid, "access_token": "tok", "user_type": "msa"}
    cmd, stdin = fu.command(ac.offline_account("Igor"))
    assert cmd[-2:] == ["--name", "Igor"] and stdin is None and "--resources" in cmd
    (fu.game() / "saves").mkdir(parents=True, exist_ok=True)
    d = w.open_fusion(); app.processEvents()
    assert w.pages.currentIndex() == 1 and w.game_tabs.currentWidget() is d
    assert d.remove_btn.isEnabled() and "0.1.0" in d.state.text()
    first = d.current(); assert first and first.legacy and first.game_dir == fu.game(), first  # the Fusion of 4.0 became the first instance
    assert d.panel.b_play.isEnabled() and d.panel.b_play.text() == _tr("Play")
    fu.remove(); d.show_state()
    assert not fu.installed() and (fu.game() / "saves").is_dir() and not d.remove_btn.isEnabled()
    w.game_tabs.setCurrentIndex(0)
    from igorsbox.ui_versions import VersionsDialog
    v = VersionsDialog(w); v.show(); v.close()
step("fusion: install, checksum, account, remove", fusion_test)
def fc_test():
    import json as js
    import math
    from igorsbox import fc, servers as sv
    md = fc.mods_dir(); md.mkdir(parents=True, exist_ok=True)
    def mod(name, data):
        with zipfile.ZipFile(md / name, "w") as z:
            if data is not None: z.writestr("fabric.mod.json", js.dumps(data))
    mod("server.jar", {"id": "srv", "name": "Server mod", "entrypoints": {"main": ["a.B"]}})
    mod("both.jar", {"id": "both", "entrypoints": {"main": ["a.B"], "client": ["a.C"]}})
    mod("hud.jar", {"id": "hud", "environment": "client"})
    mod("api.jar", {"id": "fabric-api"})
    mod("forge.jar", None)
    got = {m[1]: (m[3], m[4]) for m in fc.mods()}
    assert got["srv"] == ("", True) and got["both"][1] and got["both"][0], got
    assert not got["hud"][1] and not got["fabric-api"][1] and not got["forge"][1], got
    assert not fc.eula_ok(); fc.accept_eula(); assert fc.eula_ok()
    fc.setup(31234); pr = sv.read_props(fc.server_dir() / "server.properties")
    assert pr["server-ip"] == "127.0.0.1" and pr["server-port"] == "31234" and pr["online-mode"] == "false", pr
    assert fc.is_ready("[22:01:02] [Server thread/INFO]: Done (3.2s)! For help, type \"help\"") and not fc.is_ready("<Igor> Done (fake)")
    assert fc.server_command("java")[-3:] == ["-jar", "fabric-server-launch.jar", "nogui"]
    from igorsbox import fusioninst as fi, fusion as fu
    (fi.root() / fi.LEGACY / fi.FILE).unlink(missing_ok=True)  # made by the step before, when there were no FC mods yet
    d = w.open_fusion(); app.processEvents()
    if fu.why_not():  # Windows: Fusion does not run there, the tab says so and lists nothing
        assert d.current() is None and d.stack.currentIndex() == 0 and not d.new_btn.isEnabled() and fu.why_not() in d.state.text()
    else:
        assert not w.fc_running() and d.current().legacy and d.current().fc  # it had FC mods: the first instance plays with mods
        assert not d.panel.links["worlds"].isHidden() and d.panel.b_play.text() == _tr("Play with mods")
    w.game_tabs.setCurrentIndex(0)
    # 0.2: what FC Bridge exports becomes a Fusion content mod
    jar = md / "gem.jar"
    with zipfile.ZipFile(jar, "w") as z:
        z.writestr("fabric.mod.json", js.dumps({"id": "gem"})); z.writestr("assets/gem/lang/en_us.json", "{}"); z.writestr("assets/minecraft/atlases/blocks.json", "{}"); z.writestr("assets/gem/textures/block/goo_still.png", b"png")
    boxes = [[[0, 0, 0, 1, 1, 1]]]
    export = {"format": 1, "blocks": [
        {"id": "gem:lamp", "properties": [["lit", "true", "false"]], "default_state": {"lit": "false"}, "template": "minecraft:redstone_lamp", "hardness": 0.3,
         "explosion_resistance": 0.3, "light": 0, "requires_tool": False, "friction": 0.6, "map_color": 1, "occludes": True, "sounds": "minecraft:glass",
         "states": [{"lit": "true"}, {"lit": "false"}], "outline": boxes * 2, "collision": boxes * 2, "state_light": [15, 0], "same_outline_as_template": True, "same_collision_as_template": True},
        {"id": "gem:odd", "properties": [["size", "tiny", "big"], ["wet", "true", "false"]], "default_state": {"size": "big", "wet": "false"}, "template": None, "hardness": 1, "explosion_resistance": 1,
         "light": 0, "requires_tool": False, "friction": 0.6, "map_color": 1, "occludes": False, "states": [{"size": "tiny", "wet": "true"}, {"size": "tiny", "wet": "false"}, {"size": "big", "wet": "true"}, {"size": "big", "wet": "false"}],
         "outline": [[[0, 0, 0, 1, 0.5, 1]]] * 2 + [[[0, 0, 0, 1, 1, 1]]] * 2, "collision": [[]] * 4, "state_light": [0] * 4},
        {"id": "gem:goo", "properties": [], "default_state": {}, "template": "minecraft:water", "template_item": "minecraft:air", "hardness": 100, "explosion_resistance": 100,
         "light": 0, "requires_tool": False, "friction": 0.6, "map_color": 12, "occludes": False, "states": [{}], "outline": [[]], "collision": [[]], "state_light": [0],
         "same_outline_as_template": True, "same_collision_as_template": True}],
        "items": [{"id": "gem:lamp", "max_stack_size": 64, "rarity": "common", "block": "gem:lamp"}, {"id": "gem:ruby", "max_stack_size": 16, "rarity": "rare"},
                  {"id": "gem:odd_seed", "max_stack_size": 64, "block": "gem:odd"}, {"id": "gem:goo", "max_stack_size": 64, "block": "gem:goo"},
                  {"id": "gem:goo_bucket", "max_stack_size": 1}],
        "fluids": [{"id": "gem:goo", "block": "gem:goo", "light": 0, "bucket": "gem:goo_bucket", "getTickDelay": 7, "getDropOff": 1, "getSlopeFindDistance": 9}],
        "jars": {"gem": {"version": "1.0", "name": "Gem", "path": str(jar)}, "minecraft": {"version": "26.4.1", "path": "/x"}}}
    (fc.server_dir() / "fc-content.json").write_text(js.dumps(export))
    inv = [[8 + c * 18, 84 + r * 18, 9 + r * 9 + c] for r in range(3) for c in range(9)] + [[8 + c * 18, 142, c] for c in range(9)]
    (fc.server_dir() / "fc-menus.json").write_text(js.dumps({"format": 1, "menus": [
        {"id": "gem:press", "slots": [[44, 20], [116, 38]], "player": inv, "results": [1], "data_slots": 2},
        {"id": "gem:odd_menu", "slots": [[8, 8]], "player": inv[:30]}]}))
    folders = fc.make_content(lambda t: None)
    assert [f.name for f in folders] == ["gem"], folders
    g = folders[0]; man = (g / "horizon-mod.toml").read_text()
    assert 'id = "gem"' in man and 'take = ["assets/gem", "assets/minecraft"]' in man and 'api = "0.2"' in man, man
    sha = man.split('sha512 = "')[1][:128]; assert (fusion_game := __import__("igorsbox.fusion", fromlist=["x"]).game() / "jars" / f"{sha}.jar").exists()
    lamp = js.loads((g / "data/gem/horizon/block/lamp.json").read_text())
    assert lamp["template"] == "minecraft:redstone_lamp" and lamp["item"] is True and "shapes" not in lamp and lamp["properties"]["sounds"] == "minecraft:glass", lamp
    odd = js.loads((g / "data/gem/horizon/block/odd.json").read_text())
    assert odd["template"] == "minecraft:stone" and odd["state_properties"] == {"size": {"type": "enum", "values": ["tiny", "big"]}, "wet": {"type": "boolean"}} and odd["item"] is False, odd
    assert odd["default_state"] == {"size": "tiny", "wet": "true"}, odd  # Java's first values: both sides number the states alike
    half, full = [[0, 0, 0, 1, 0.5, 1]], [[0, 0, 0, 1, 1, 1]]
    assert odd["shapes"] == {"properties": ["size", "wet"], "values": {"tiny,true": half, "tiny,false": half, "big,true": full, "big,false": full}} and odd["collision_shapes"] == {"default": []}, odd
    ruby = js.loads((g / "data/gem/horizon/item/ruby.json").read_text()); seed = js.loads((g / "data/gem/horizon/item/odd_seed.json").read_text())
    assert ruby == {"template": "minecraft:stick", "max_stack_size": 16, "rarity": "rare"} and seed["block"] == "gem:odd", (ruby, seed)
    assert not (g / "data/gem/horizon/item/lamp.json").exists()
    # water has no item, so the mod's goo item is its own (no block) and the goo block has none
    goo_item = js.loads((g / "data/gem/horizon/item/goo.json").read_text())
    assert goo_item == {"template": "minecraft:stick", "max_stack_size": 64}, goo_item
    # 0.5: the mod's fluid is a Fusion fluid in the world, which brings its block and bucket (not declared again);
    # a value out of Fusion's range (slope 9) is left to Fusion's default, the texture is the mod's <path>_still
    goo = js.loads((g / "data/gem/horizon/fluid/goo.json").read_text())
    assert goo == {"world": {"tick_delay": 7, "drop_off": 1}, "sprite": "gem:block/goo_still"}, goo
    assert not (g / "data/gem/horizon/block/goo.json").exists() and not (g / "data/gem/horizon/item/goo_bucket.json").exists()
    assert lamp["state_light"] == {"properties": ["lit"], "values": {"true": 15}, "default": 0}, lamp
    # 0.5: a mod's menu is declared with the screen the server's menu describes; one Fusion can not lay out is left out
    press = js.loads((g / "data/gem/horizon/menu/press.json").read_text())
    assert press == {"slots": 2, "data_slots": 2, "screen": {"width": 176, "height": 166, "slots": [[44, 20], [116, 38]], "inventory": [8, 84]}, "results": [1]}, press
    assert not (g / "data/gem/horizon/menu/odd_menu.json").exists()
    # the panel's picture is the mod's texture named after the menu (or its block), if it is big enough
    import struct
    def png(w, h):
        return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", w, h) + b"\x08\x06\x00\x00\x00"
    pics = Path(tempfile.mkdtemp()) / "pics.jar"
    with zipfile.ZipFile(pics, "w") as z:
        z.writestr("assets/gem/textures/gui/container/press.png", png(256, 256))
        z.writestr("assets/gem/textures/gui/small.png", png(64, 64))
        z.writestr("assets/gem/textures/gui/oven.png", png(176, 166))
    menu = {"id": "gem:press", "slots": [[44, 20], [116, 38]], "player": inv}
    assert fc.menu_declaration(menu, pics)[0]["screen"]["background"] == "gem:gui/container/press"
    assert "background" not in fc.menu_declaration(dict(menu, id="gem:small"), pics)[0]["screen"]
    assert fc.menu_declaration(dict(menu, id="gem:stove", **{"from": "gem:oven"}), pics)[0]["screen"]["background"] == "gem:gui/oven"
    # 0.6: a mod's living mob is a copy of the vanilla mob that moves most like it; a thrown thing is left out
    duck = {"id": "gem:duck", "category": "creature", "width": 0.6, "height": 0.6, "living": True, "mob": True, "flying": False, "swimming": False, "max_health": 7.0, "speed": 0.2}
    assert fc.entity_declaration(duck) == {"template": "minecraft:wolf", "width": 0.6, "height": 0.6, "attributes": {"minecraft:max_health": 7.0, "minecraft:movement_speed": 0.2}}
    assert fc.entity_declaration(dict(duck, flying=True))["template"] == "minecraft:parrot"
    assert fc.entity_declaration(dict(duck, category="monster"))["template"] == "minecraft:zombie"
    assert fc.entity_declaration(dict(duck, width=99)).get("width") is None
    assert fc.entity_declaration({"id": "gem:egg", "living": False, "mob": False}) is None
    # a GeckoLib model becomes Fusion's own model: vanilla's frame (x mirrored, y down from 24), pivots relative
    geo = {"format_version": "1.12.0", "minecraft:geometry": [{"description": {"texture_width": 64, "texture_height": 32},
           "bones": [{"name": "body", "pivot": [0, 4, 0], "cubes": [{"origin": [-3, 2, -5], "size": [6, 5, 8], "uv": [0, 0]}]},
                     {"name": "head", "parent": "body", "pivot": [1, 7, -2], "rotation": [10, 0, 0],
                      "cubes": [{"origin": [-2, 7, -6], "size": [4, 4, 4], "uv": {"north": {"uv": [20, 0], "uv_size": [4, 4]}}}]}]}]}
    part = fc.geo_part(geo)
    body = part["children"]["body"]
    assert body["pose"][:3] == [-0.0, 20.0, 0.0] and len(body["polygons"]) == 6, body["pose"]
    xs = sorted({v[0] for poly in body["polygons"] for v in poly}); ys = sorted({v[1] for poly in body["polygons"] for v in poly})
    assert xs == [-3.0, 3.0] and ys == [-3.0, 2.0], (xs, ys)
    head = body["children"]["head"]
    assert head["pose"][:3] == [-1.0, -3.0, -2.0] and abs(head["pose"][3] + 0.17453) < 1e-4 and len(head["polygons"]) == 1, head["pose"]
    north = head["polygons"][0]
    assert {v[2] for v in north} == {-4.0} and {(v[3], v[4]) for v in north} == {(20 / 64, 0.0), (24 / 64, 0.0), (20 / 64, 4 / 32), (24 / 64, 4 / 32)}
    assert fc.geo_part({"bones": []}) is None and fc.geo_part(geo, limit=3) is None
    # its walk/idle clips: GeckoLib's {"vector"} keyframes and Molang, in vanilla's frame (x and y rotation negated)
    clips = fc.geo_animations({"animations": {"animation.duck.walk": {"loop": True, "animation_length": 1.0, "bones": {
        "leg": {"rotation": {"0.0": {"vector": [0, 0, 0]}, "0.5": {"vector": [90, 0, 30]}}, "position": [0, 1, 0]},
        "tail": {"rotation": ["math.sin(query.anim_time * 360) * 10", 0, 0]}, "bad": {"rotation": ["query.unknown", 0, 0]}}},
        "animation.duck.idle": {"loop": True, "bones": {"head": {"rotation": {"0.0": [0, 45, 0], "2.0": [0, 0, 0]}}}}}})
    walk = clips["walk"]
    assert walk["loop"] and walk["length"] == 1.0 and set(walk["bones"]) == {"leg", "tail"}, walk
    assert walk["bones"]["leg"]["rotation"][1] == [0.5, round(-math.pi / 2, 5), -0.0, round(math.pi / 6, 5)], walk["bones"]["leg"]
    assert walk["bones"]["leg"]["position"] == [[0.0, -0.0, -1.0, 0.0]]
    assert len(walk["bones"]["tail"]["rotation"]) > 2 and clips["idle"]["length"] == 2.0
    assert fc.geo_animations({"animations": {"animation.x.fly": {"bones": {}}}}) == {}
step("fc: mods, eula, server settings, content for Fusion", fc_test)


def fc_worlds_test():
    import json as js
    from igorsbox import fc, servers as sv, ui_fcworlds
    # the world from before the list: found where it is, with what the server used (easy, no commands)
    old = fc.old_world(); old.mkdir(parents=True, exist_ok=True); (old / "level.dat").write_bytes(b"x")
    assert fc.worlds() == [old] and fc.settings(old)["name"] == _tr("FC world") and fc.settings(old)["difficulty"] == "easy", fc.settings(old)
    assert (old / "level.dat").read_bytes() == b"x"  # never touched
    made = fc.create_world("  My  creative/world ", gamemode="creative", difficulty="peaceful", cheats=True, seed="123", level_type="minecraft:flat", structures=False, bogus=1)
    assert made.parent == fc.worlds_dir() and made.name == "My-creative-world", made
    ws = fc.settings(made)
    assert (ws["name"], ws["gamemode"], ws["difficulty"], ws["cheats"], ws["seed"], ws["level_type"], ws["structures"]) == ("My creative/world", "creative", "peaceful", True, "123", "minecraft:flat", False), ws
    assert "bogus" not in js.loads((made / fc.META).read_text())
    assert fc.create_world("My creative world").name == "My-creative-world-2"
    try: fc.create_world("   "); raise AssertionError("empty name")
    except ValueError: pass
    fc.played(made); assert fc.worlds()[0] == made
    fc.setup(31235, made); pr = sv.read_props(fc.server_dir() / "server.properties")
    assert (pr["gamemode"], pr["difficulty"], pr["level-seed"], pr["generate-structures"], pr["level-name"], pr["hardcore"]) == ("creative", "peaceful", "123", "false", made.name, "false"), pr
    assert pr["level-type"] in ("minecraft:flat", "minecraft\\:flat"), pr["level-type"]
    assert json.loads(pr["generator-settings"])["layers"][-1]["block"] == "minecraft:grass_block", pr  # a flat world gets its layers
    fc.setup(31236, old); assert sv.read_props(fc.server_dir() / "server.properties")["generator-settings"] == "{}"
    assert fc.server_command("java", world=made)[-4:] == ["--universe", str(fc.worlds_dir()), "--world", made.name]
    assert fc.server_command("java", world=old)[-4:] == ["--universe", str(fc.server_dir()), "--world", "world"]
    # commands and a new game mode reach the player when they join; the mode only once
    assert fc.on_join(made, "Igor") == ["op Igor"]
    fc.edit_world(made, cheats=False, gamemode="survival", name="Renamed")
    assert fc.on_join(made, "Igor") == ["deop Igor", "gamemode survival Igor"] and fc.on_join(made, "Igor") == ["deop Igor"]
    assert fc.settings(made)["name"] == "Renamed" and fc.settings(made)["seed"] == "123"
    fc.edit_world(made, gamemode="survival"); assert fc.on_join(made, "Igor") == ["deop Igor"]  # same mode: nothing to give
    # delete only inside the list
    for bad in (fc.server_dir(), fc.home(), fc.mods_dir()):
        try: fc.delete_world(bad); raise AssertionError(bad)
        except ValueError: pass
    # the windows
    fd = w.open_fusion(); played = []
    d = ui_fcworlds.FCWorldsDialog(fd, played.append); d.show(); app.processEvents()
    names = [d.list.item(i).text().split("\n")[0] for i in range(d.list.count())]
    assert names[0] == "Renamed" and _tr("FC world") in names and len(names) == 3, names
    assert d.list.currentRow() == 0 and d.play_btn.isEnabled()
    assert ("\n" + _tr("not played yet")) not in d.list.item(0).text()
    new = ui_fcworlds.FCWorldDialog(d); new.show(); app.processEvents()
    assert new.seed.isVisible() and new.kind.isVisible()
    new.hardcore.setChecked(True); assert new.difficulty.currentData() == "hard" and not new.mode.isEnabled()
    new.name.setText("Hard one"); v = new.values(); assert v["hardcore"] and v["difficulty"] == "hard", v; new.close()
    ed = ui_fcworlds.FCWorldDialog(d, made); ed.show(); app.processEvents()
    assert not ed.seed.isVisible() and ed.name.text() == "Renamed" and not ed.cheats.isChecked(); ed.close()
    from audit import audit
    probs = audit(d); assert not probs, probs
    d.play_chosen(); assert played == [made], played
    assert not d.isVisible()
    d2 = ui_fcworlds.FCWorldsDialog(fd, played.append); d2.list.setCurrentRow(0)
    asked = []; warn = QMessageBox.warning
    QMessageBox.warning = staticmethod(lambda *a, **k: asked.append(a[2]) or QMessageBox.No)
    d2.delete_chosen(); assert made.exists() and len(asked) == 1, asked  # "No" keeps it
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Yes)
    try: d2.list.setCurrentRow(0); d2.delete_chosen()
    finally: QMessageBox.warning = warn
    assert not made.exists() and old.exists()
    assert [d2.list.item(i).text().split("\n")[0] for i in range(d2.list.count())] == [_tr("FC world"), "My creative world"] or d2.list.count() == 2
    d2.close(); w.game_tabs.setCurrentIndex(0)
    # FC needs Fusion 0.2.0 or newer: an older one is updated before playing
    from igorsbox import fusion as fu
    app_dir = fu.app(); app_dir.mkdir(parents=True, exist_ok=True)
    had = {n: (app_dir / n).read_bytes() for n in ("fusion", "version.txt") if (app_dir / n).exists()}
    try:
        (app_dir / "fusion").write_bytes(b"x")
        for v, good in (("0.1.0", False), ("0.3.0", False), ("0.4.0", True), ("0.10.0", True), ("1.0.0", True), ("oops", False)):
            (app_dir / "version.txt").write_text(v + "\n"); assert fc.fusion_ok() == good, v
    finally:
        for n in ("fusion", "version.txt"):
            (app_dir / n).unlink(missing_ok=True)
            if n in had: (app_dir / n).write_bytes(had[n])
step("fc: worlds (list, create, edit, op, delete)", fc_worlds_test)


def fc_mods_download_test():
    from igorsbox import fc, modrinth, ui as uimod
    from igorsbox.ui_fusion import FCModsDialog
    fd = w.open_fusion(); app.processEvents()
    if not __import__("igorsbox.fusion", fromlist=["x"]).why_not():
        assert fd.current().fc and not fd.panel.links["get"].isHidden() and fd.panel.links["get"].isEnabled()
        fc.select(fd.current())
    calls, hits = [], [{"project_id": "bop", "title": "Biomes", "author": "a", "description": "d", "downloads": 5, "icon_url": "", "server_side": "required"},
                        {"project_id": "sod", "title": "Sodium", "author": "b", "description": "d", "downloads": 9, "icon_url": "", "server_side": "unsupported"}]
    real_search, real_install, real_async = modrinth.search, modrinth.install_project, uimod.run_async
    import igorsbox.ui as U
    modrinth.search = lambda *a, **k: calls.append(("search", a)) or hits
    modrinth.install_project = lambda *a, **k: calls.append(("install", a)) or ["bop.jar"]
    U.run_async = lambda fn, ok, fail, *a, **k: ok(fn(*a, **k))
    try:
        d = FCModsDialog(fd); d.show(); app.processEvents()
        assert d.site.count() == 1 and d.site.currentData() == "modrinth" and not d.site.isVisible(), d.site.count()
        assert d.type.count() == 1 and d.type.currentData() == "mod"
        assert calls and calls[0] == ("search", ("", fc.MC, "fabric", "mod")), calls  # opens with the most downloaded
        d.q.setText("biomes"); d.do_search(); app.processEvents()
        assert calls[-1] == ("search", ("biomes", fc.MC, "fabric", "mod")), calls[-1]
        d.list.setCurrentRow(1); app.processEvents(); assert "⚠" in d.detail.text()
        d.list.setCurrentRow(0); app.processEvents(); assert "⚠" not in d.detail.text()
        d.do_install(); app.processEvents()
        kind, args = calls[-1]
        assert kind == "install" and args[0] == "bop" and args[1] == fc.MC and args[2] == "fabric" and args[4] == fc.mods_dir() and args[5] == {"P7dR8mSH"} and args[-1] == ".", args
        from audit import audit
        probs = audit(d) + audit(fd); assert not probs, probs
        d.close()
    finally:
        modrinth.search, modrinth.install_project, U.run_async = real_search, real_install, real_async
    w.game_tabs.setCurrentIndex(0)
step("fc: download mods from Modrinth", fc_mods_download_test)


def fusion_instances_test():
    from igorsbox import fc, fusion as fu, fusioninst as fi, accounts as ac
    from igorsbox.ui_fusion import FusionInstanceDialog
    if fu.why_not():
        return  # Windows: no instances (the fc step checked the empty tab)
    legacy = fi.get(fi.LEGACY)
    assert legacy and legacy.legacy and legacy.game_dir == fu.game() and legacy.fc_mods == fu.home() / "fc" / "mods"
    assert legacy.old_world == fu.home() / "fc" / "server" / "world"
    before = sorted(str(p.relative_to(fu.home())) for p in fu.home().rglob("*") if "instances" not in p.parts)
    # a new instance has folders of its own; FC follows the instance chosen
    page = w.open_fusion(); app.processEvents()
    n = page.list.count()
    d = FusionInstanceDialog(page); d.show(); app.processEvents()
    assert d.mem.isEnabled() is False
    from audit import audit
    probs = audit(d); assert not probs, probs
    d.name.setText("  "); asked = []; warn = QMessageBox.warning
    QMessageBox.warning = staticmethod(lambda *a, **k: asked.append(a[2]))
    try: d.save_inst()
    finally: QMessageBox.warning = warn
    assert asked and d.inst is None  # no name: nothing made
    d.name.setText("Modded  world"); d.fc_box.setChecked(True); assert d.mem.isEnabled(); d.mem.setValue(4096); d.save_inst()
    new = d.inst; assert new.name == "Modded world" and new.fc and new.server_mem == 4096 and new.game_dir == new.path / "game" and new.game_dir.is_dir()
    page.refresh(select=new.id); assert page.list.count() == n + 1 and page.current().id == new.id
    assert not page.panel.links["get"].isHidden() and page.panel.title.text() == "Modded world"
    probs = audit(page); assert not probs, probs
    fc.select(new)
    try:
        assert fc.mods_dir() == new.fc_mods and fc.worlds_dir() == new.fc_worlds and fc.old_world() is None and fc.game_dir() == new.game_dir
        assert [x.name for x in fc.worlds()] == []  # the worlds of the first instance are not here
        made = fc.create_world("Mine"); assert made.parent == new.fc_worlds
        cmd, _ = fu.command(ac.offline_account("Igor"), new.game_dir); assert cmd[cmd.index("--game-dir") + 1] == str(new.game_dir)
    finally:
        fc.select(None)
    assert fc.mods_dir() == fu.home() / "fc" / "mods"  # nothing chosen: the folders of 4.0 and 4.1
    # edit
    ed = FusionInstanceDialog(page, new); ed.name.setText("Plain"); ed.fc_box.setChecked(False); ed.save_inst()
    again = fi.get(new.id); assert again.name == "Plain" and not again.fc and again.server_mem == 4096
    page.refresh(); assert page.current().id == new.id and page.panel.links["get"].isHidden() and page.panel.b_play.text() == _tr("Play")
    # a newer Igor's Box's keys survive; broken files are skipped
    import json as js
    rec = new.path / fi.FILE; data = js.loads(rec.read_text()); data["future"] = 1; rec.write_text(js.dumps(data))
    fi.played(fi.get(new.id), 125); assert js.loads(rec.read_text())["future"] == 1 and fi.get(new.id).play_seconds == 125
    (fi.root() / "junk").mkdir(); (fi.root() / "junk" / fi.FILE).write_text("{oops")
    assert all(i.id != "junk" for i in fi.all_instances())
    # delete asks first; "No" keeps it
    page.refresh(select=new.id)
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.No)
    try: page.delete_instance()
    finally: QMessageBox.warning = warn
    assert new.path.is_dir()
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Yes)
    try: page.delete_instance()
    finally: QMessageBox.warning = warn
    assert not new.path.exists() and page.list.count() == n
    try: fi.delete(fi.FInst(id="..", name="x")); raise AssertionError("delete outside")
    except ValueError: pass
    # the data of the first instance never moved
    after = sorted(str(p.relative_to(fu.home())) for p in fu.home().rglob("*") if "instances" not in p.parts)
    assert before == after, set(before) ^ set(after)
    w.game_tabs.setCurrentIndex(0)
step("fusion: instances (first one, new, edit, FC folders, delete)", fusion_instances_test)


def fc_boost_test():
    from igorsbox import fc, fusioninst as fi
    from igorsbox.core import Progress
    from igorsbox.ui_fusion import FusionInstanceDialog
    import json as js
    asked = []
    class R:
        def __init__(self, slug): self.slug = slug
        def raise_for_status(self): pass
        def json(self):
            if self.slug == "scalablelux": return []  # no version for this Minecraft: left out
            return [{"name": self.slug + " 2", "files": [{"primary": True, "filename": f"{self.slug}-2.jar", "url": "u/" + self.slug, "hashes": {"sha1": "x"}, "size": 1}]}]
    real_get, real_dl = fc.S.get, fc.download
    fc.S.get = lambda url, **k: asked.append(url) or R(url.split("/project/")[1].split("/")[0])
    fc.download = lambda url, dest, *a, **k: dest.write_bytes(b"jar")
    try:
        jars = fc.boost_jars(Progress(), have_ids={"lithium"})  # the person has Lithium: theirs is used
        assert [j.name for j in jars] == ["ferrite-core-2.jar"], jars
        assert len(asked) == 2 and all("lithium" not in u for u in asked), asked
        n = len(asked); fc.boost_jars(Progress()); assert len(asked) == n + 1  # lithium was never asked; the others are fresh
        fc.S.get = lambda *a, **k: (_ for _ in ()).throw(OSError("offline"))
        idx = fc.boost_dir() / "boost.json"; os.utime(idx, (0, 0))  # a day later, without network: what is there is used
        assert sorted(j.name for j in fc.boost_jars(Progress())) == ["ferrite-core-2.jar", "lithium-2.jar"]
        assert js.loads(idx.read_text()) == {"lithium": "lithium-2.jar", "ferrite-core": "ferrite-core-2.jar", "scalablelux": None}
    finally:
        fc.S.get, fc.download = real_get, real_dl
    assert not any(fc.mods_dir().glob("*-2.jar"))  # never mixed with the person's mods
    if __import__("igorsbox.fusion", fromlist=["x"]).why_not():
        return
    page = w.open_fusion(); app.processEvents()
    d = FusionInstanceDialog(page); d.show(); app.processEvents()
    assert not d.boost.isEnabled(); d.fc_box.setChecked(True); assert d.boost.isEnabled()
    d.boost.setChecked(True); d.name.setText("Fast"); d.save_inst()
    assert fi.get(d.inst.id).boost
    page.refresh(select=d.inst.id); assert _tr("FC server optimized") in page.panel.sub.text()
    from audit import audit
    probs = audit(d); assert not probs, probs
    fi.delete(d.inst); page.refresh(); w.game_tabs.setCurrentIndex(0)
step("fc: optimize the FC server (performance mods apart)", fc_boost_test)


def java_mods_test():
    """Java mods of a Fusion instance: the choice in the dialog, its folder link and the line of the panel."""
    from igorsbox import fusioninst as fi, javabridge as jb
    from igorsbox.ui_fusion import FusionInstanceDialog
    if __import__("igorsbox.fusion", fromlist=["x"]).why_not():
        return
    page = w.open_fusion(); app.processEvents()
    d = FusionInstanceDialog(page); d.show(); app.processEvents()
    assert d.java.currentData() == "off" and [d.java.itemData(i) for i in range(d.java.count())] == list(jb.MODES)
    d.java.setCurrentIndex(d.java.findData("live")); d.name.setText("Java"); d.save_inst()
    inst = fi.get(d.inst.id); assert inst.java_mods == "live" and inst.java_dir.is_dir()
    from audit import audit
    probs = audit(d); assert not probs, probs
    page.refresh(select=inst.id); app.processEvents()
    assert page.panel.links["java"].isVisibleTo(page.panel) and _tr("Java mods in real time: {}").format(0) in page.panel.sub.text()
    d2 = FusionInstanceDialog(page, inst); assert d2.java.currentData() == "live"
    d2.java.setCurrentIndex(d2.java.findData("ahead")); d2.save_inst(); page.refresh(select=inst.id)
    assert fi.get(inst.id).java_mods == "ahead" and _tr("Java mods translated ahead: {}").format(0) in page.panel.sub.text()
    d2.java.setCurrentIndex(d2.java.findData("off")); d2.save_inst(); page.refresh(select=inst.id)
    assert not page.panel.links["java"].isVisibleTo(page.panel)
    fi.delete(inst); page.refresh(); w.game_tabs.setCurrentIndex(0)
step("fusion: Java mods (translated ahead or in real time)", java_mods_test)


def github_limit_test():
    """GitHub's API answers 403 (60 questions an hour): the newest versions come from github.com's pages."""
    import requests
    from igorsbox import core, updates, fusion as fu
    class R:
        def __init__(self, code, text="", headers=None, url=""):
            self.status_code, self.text, self.headers, self.url = code, text, headers or {}, url
        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(f"{self.status_code} Client Error", response=self)
        def json(self): return {}
    pages = {"https://github.com/IgorOGamer1873/igorsbox/releases/latest": R(302, headers={"Location": "https://github.com/IgorOGamer1873/igorsbox/releases/tag/v9.9.9"}),
             "https://github.com/IgorOGamer1873/igorsbox/releases/tag/v9.9.9": R(200, "<title>Release 9.9.9 - Big &amp; New · IgorOGamer1873/igorsbox · GitHub</title>"),
             "https://github.com/IgorOGamer1873/fusion/releases/latest": R(302, headers={"Location": "https://github.com/IgorOGamer1873/fusion/releases/tag/v0.9.0"}),
             "https://github.com/IgorOGamer1873/fusion/releases/tag/v0.9.0": R(200, "<title>Release Fusion 0.9.0 · x</title>")}
    asked, real = [], core.S.get
    def fake(url, *a, **k):
        asked.append(url)
        return R(403) if url.startswith("https://api.github.com/") else pages[url]
    core.S.get = fake
    try:
        i = updates.latest()
        assert (i["version"], i["title"]) == ("9.9.9", "9.9.9 - Big & New") and updates.is_newer(i, "4.1.1"), i
        assert i["asset"]["url"] == f"https://github.com/IgorOGamer1873/igorsbox/releases/download/v9.9.9/{updates.asset_name()}" and i["sums_url"].endswith("/v9.9.9/SHA256SUMS"), i
        assert fu.latest() == ("0.9.0", "https://github.com/IgorOGamer1873/fusion/releases/download/v0.9.0/fusion-0.9.0-linux-x86_64.tar.gz",
                               "https://github.com/IgorOGamer1873/fusion/releases/download/v0.9.0/SHA256SUMS")
        # any other error is still an error
        core.S.get = lambda url, *a, **k: R(500)
        try: updates.latest(); raise AssertionError("500 passed")
        except requests.HTTPError: pass
    finally:
        core.S.get = real
step("github: the API limit (403) falls back to github.com", github_limit_test)
def games_test():
    import shutil, stat
    from igorsbox import games as gm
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
    pg = w.games; w.show_page(8); assert pg.list.count() == 4, pg.list.count()
    pg.search.setText("portal"); assert pg.list.count() == 1; pg.search.setText("")
    pg.filter.setCurrentIndex(2); assert pg.list.count() == 2; pg.filter.setCurrentIndex(0)
    pg.list.setCurrentRow(0); assert pg.b_remove.isEnabled()
    pg.list.setCurrentRow(2); assert not pg.b_remove.isEnabled() and pg.b_play.isEnabled()
    pg.local[0].play_seconds = 0; pg.finished(pg.local[0], 4000); assert gm.load_games()[0].play_seconds == 4000
    pg.list.setCurrentRow(1); pg.remove(); assert len(gm.load_games()) == 1
    from igorsbox.ui_games import GameDialog
    d = GameDialog(pg); d.name.setText("Dlg"); d.exe.setText(str(exe)); d.save(); assert d.result_game.name == "Dlg"
    d2 = GameDialog(pg); d2.save(); assert d2.result_game is None
    w.show_page(1)
def pp_win():
    return paths.IS_WIN
step("games: steam + local", games_test)

def desper_test():
    import subprocess, time as _t
    from igorsbox import desper, ui_desper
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
    from igorsbox import apps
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
    assert pg.tabs.count() == 3 and w.pages.widget(8) is w.games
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
        from igorsbox import games as gm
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
    from igorsbox import apps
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
def accent_test():
    # accent migration green -> red
    from igorsbox import migrate
    (paths.CONFIG).mkdir(parents=True, exist_ok=True)
    (paths.CONFIG/"settings.json").write_text(json.dumps({"accent": "green"})); migrate._v4()
    assert json.loads((paths.CONFIG/"settings.json").read_text())["accent"] == "red"
    (paths.CONFIG/"settings.json").write_text(json.dumps({"accent": "blue"})); migrate._v4()
    assert json.loads((paths.CONFIG/"settings.json").read_text())["accent"] == "blue"
    assert core.DEFAULTS["accent"] == "red"
step("old green accent becomes red", accent_test)
def close():
    w.close()
step("close", close)
print("FAILURES:", len(fails), fails)
sys.exit(1 if fails else 0)
