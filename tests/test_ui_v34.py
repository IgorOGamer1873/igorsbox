"""3.4.0: advancements, statistics, recap and achievements of the app. WORLDS: the folder of tests/world_maker.py. SHOTS=folder saves pictures."""
import json, os, shutil, sys, tempfile, time, traceback, zipfile
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
WORLDS = Path(os.environ.get("WORLDS") or sys.exit("WORLDS=folder is needed"))
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton
app = QApplication(sys.argv)
asked = []
for n in ("information", "warning", "critical", "question"):
    setattr(QMessageBox, n, staticmethod(lambda *a, n=n, **k: (asked.append((n, a[2])), QMessageBox.Yes)[1]))
from igorsbox import core, discord, feats, gamelang, instances, paths, serverextras, servers, ui, ui_feats, ui_progress as P, updates
paths.ensure(); ui.init()
updates.latest = lambda: {"version": "0.1", "url": "", "notes": "", "asset": None}
gamelang.load = lambda: gamelang._names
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


def jar(path, folder):
    path.parent.mkdir(parents=True, exist_ok=True)
    words = {"t.r": "Minecraft", "t.a": "Adventuring Time", "t.b": "Stone Age", "t.s": "Stone"}

    def adv(t, crit, **k):
        return json.dumps({"display": {"title": {"translate": t}, "description": "Discover <everything>", "icon": {"id": "minecraft:stone"}, **k.pop("show", {})}, "criteria": {c: {} for c in crit}, **k})
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"data/minecraft/{folder}/story/root.json", adv("t.r", ["x"])); z.writestr(f"data/minecraft/{folder}/story/stone.json", adv("t.b", ["x"], parent="minecraft:story/root"))
        z.writestr(f"data/minecraft/{folder}/story/time.json", adv("t.a", [f"minecraft:biome_{n}" for n in range(20)], parent="minecraft:story/root", show={"frame": "challenge"})); z.writestr("assets/minecraft/lang/en_us.json", json.dumps(words))


def give(world, sub, u, ticks, deaths, done):
    for kind, d in (("stats", {"stats": {"minecraft:custom": {"minecraft:play_time": ticks, "minecraft:deaths": deaths, "minecraft:mob_kills": ticks // 500, "minecraft:walk_one_cm": ticks * 12, "minecraft:aviate_one_cm": ticks * 30, "minecraft:jump": ticks // 90, "minecraft:leave_game": 9, "minecraft:damage_dealt": 4200},
                                         "minecraft:mined": {"minecraft:stone": ticks // 60, "minecraft:deepslate": ticks // 80}, "minecraft:killed": {"minecraft:zombie": ticks // 900}, "minecraft:killed_by": {"minecraft:creeper": deaths}, "minecraft:crafted": {"minecraft:torch": ticks // 70}}, "DataVersion": 5141}),
                    ("advancements", {"minecraft:story/root": {"criteria": {"x": "2026-03-04 05:06:07 -0300"}, "done": True}, "minecraft:story/time": {"criteria": {f"minecraft:biome_{n}": "2026-03-04 05:06:07 -0300" for n in range(done)}, "done": False}})):
        f = world / sub / kind / f"{u}.json"; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(d))


A, B = "a9ebbbea-891b-3b65-be59-5c7c8972e072", "b9ebbbea-891b-3b65-be59-5c7c8972e073"
i = instances.Instance.create("Mundo", "26.4.1", "vanilla", ""); casa = i.game_dir / "saves" / "casa"; casa.parent.mkdir(parents=True, exist_ok=True); shutil.copytree(WORLDS / "26.4.1/world", casa); jar(paths.VERSIONS / "26.4.1/26.4.1.jar", "advancement")
mod = i.game_dir / "mods/legal.jar"; mod.parent.mkdir(); zipfile.ZipFile(mod, "w").close()
srv = servers.create("Galera", "vanilla", "1.21.8", "", 25599, 1024); mundo = srv.dir / "world"; shutil.copytree(WORLDS / "1.21.8/world", mundo)
shutil.rmtree(mundo / "stats", ignore_errors=True); shutil.rmtree(mundo / "advancements", ignore_errors=True); shutil.rmtree(mundo / "playerdata", ignore_errors=True); give(mundo, ".", A, 4_000_000, 12, 7); give(mundo, ".", B, 900_000, 40, 3)
(srv.dir / "usercache.json").write_text(json.dumps([{"uuid": A, "name": "Igor_1"}, {"uuid": B, "name": "Ana"}]))
feats.reset()
st = core.Settings(); ui.apply_theme(app, st)
w = ui.MainWindow(); w.resize(1200, 760); w.show(); page = w.worlds; G, Z = page.goals, page.stats


def before():
    assert set(feats.got()) == {"first_instance", "first_server", "server_on", "mod"} and not w.announcer.toast, feats.got()


def missing_list():
    w.sv.refresh(select=srv.id); page.open_path(mundo, 3); assert pump(lambda: G.read), G.sum.text()
    assert not G.states and G.b_get.isVisible() and "1.21.8" in G.sum.text(), G.sum.text()
    real, P.A.fetch_jar = P.A.fetch_jar, lambda mc, prog: jar(paths.CACHE / "game-files" / f"{mc}.jar", "advancement")
    G.b_get.click(); P.A.fetch_jar = real; assert pump(lambda: len(G.states) == 3) and not G.b_get.isVisible() and "33%" in G.sum.text(), G.sum.text()


def goals():
    assert [G.who.itemText(n) for n in range(G.who.count())] == ["Ana", "Igor_1"]; top = G.tree.topLevelItem(0); assert top.text(0) == "Minecraft" and top.text(1) == "1 / 3" and top.childCount() == 3
    t = next(top.child(n) for n in range(3) if top.child(n).text(0) == "Adventuring Time"); assert t.text(1) == "3 / 20"; G.tree.setCurrentItem(t); x = G.info.toPlainText(); assert "Biome 5" in x and "Discover <everything>" in x and "(17)" in x and "(3)" in x, x
    G.who.setCurrentIndex(1); assert next(s for s in G.states if len(s.goal.groups) > 1).count == (7, 20)
    for k, n in (("missing", 2), ("begun", 1), ("got", 1), ("all", 3)):
        G.show_.setCurrentIndex(G.show_.findData(k)); assert G.tree.topLevelItem(0).childCount() == n, k
    G.q.setText("stone age"); assert G.tree.topLevelItem(0).childCount() == 1; G.q.setText("xyz"); assert not G.tree.topLevelItemCount(); G.q.clear()
    G.tree.setCurrentItem(next(G.tree.topLevelItem(0).child(n) for n in range(3) if G.tree.topLevelItem(0).child(n).text(0) == "Adventuring Time")); shot(w, "goals")


def ranking():
    page.tabs.setCurrentWidget(Z); assert pump(lambda: Z.read); rows = lambda: [Z.tree.topLevelItem(n).text(0) for n in range(Z.tree.topLevelItemCount())]
    assert rows() == ["Igor_1", "Ana"] and "🏆" in Z.tree.topLevelItem(0).text(1) and "🏆" in Z.tree.topLevelItem(1).text(4); shot(w, "ranking"); Z.tree.sortByColumn(4, Qt.DescendingOrder); assert rows() == ["Ana", "Igor_1"]
    Z.who.setCurrentIndex(Z.who.findData(A)); assert Z.tree.columnCount() == 2 and any("55" in Z.tree.topLevelItem(0).child(n).text(1) for n in range(3)); shot(w, "stats-one"); Z.load(); read = Z.read; assert pump(lambda: Z.read is not read) and Z.who.currentData() == A
    Z.b_again.click(); Z.who.setCurrentIndex(0)


def to_discord():
    sent = []; real, discord.post = discord.post, lambda url, text: sent.append((url, text))
    try:
        assert Z.b_discord.isVisible(); asked.clear(); Z.to_discord(); assert asked[0][0] == "information" and not sent
        url = "https://discord.com/api/webhooks/123456789/" + "a" * 40; serverextras.put(srv.id, "discord", {"active": False, "url": url}); asked.clear(); Z.to_discord(); assert pump(lambda: sent) and sent[0][0] == url and "Igor\\_1" in sent[0][1] and "Igor_1" in asked[0][1] and url not in asked[0][1]
        pump(lambda: Z.b_discord.isEnabled()); QMessageBox.question, q = staticmethod(lambda *a, **k: QMessageBox.No), QMessageBox.question; Z.to_discord(); pump(limit=0.1); assert len(sent) == 1; QMessageBox.question = staticmethod(q)
    finally:
        discord.post = real


def recap():
    out = Path(tmp) / "foto"; QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(out), "")); seen = []

    def run(d):
        d.show(); assert pump(lambda: d.image is not None); shot(d, "recap-window"); d.copy(); assert not QApplication.clipboard().image().isNull(); d.save(); seen.append(d.image)
    P.RecapDialog.exec = run; Z.recap(); Z.who.setCurrentIndex(Z.who.findData(A)); Z.recap()
    f = out.with_name("foto.png"); assert f.is_file(); assert (seen[0].width(), seen[0].height()) == (1080, 1350); assert "recap" in feats.got(), feats.got()
    cols = {seen[0].pixelColor(x, 235).rgb() for x in range(0, 1080, 6)}; assert len(cols) > 5, cols
    if SHOTS:
        seen[0].save(SHOTS + "/recap-all.png"); seen[1].save(SHOTS + "/recap-one.png")
    assert P.recap_picture("x" * 200, P.S.Stats(name="y" * 90)).width() == 1080


def alone():
    page.open_path(casa, 4); assert pump(lambda: page.ref.path == casa and Z.read) and not Z.b_discord.isVisible() and Z.who.count() == 1 and Z.tree.columnCount() == 2; page.tabs.setCurrentWidget(G); assert pump(lambda: G.read and len(G.states) == 3)
    w.show_page(3); w.sv.refresh(select=srv.id); w.sv.open_world_tools(4); assert pump(lambda: page.ref.server and Z.read and page.tabs.currentWidget() is Z)


def own():
    pump(lambda: not w.announcer.toast and not w.announcer.queue, 0.1); w.announcer.queue.clear(); w.announcer.next(); feats.mark("undo"); feats.mark("converter"); assert pump(lambda: w.announcer.toast, 5) and w.announcer.queue == ["converter"]
    t = w.announcer.toast; assert t.geometry().right() < w.width() and t.isVisible(); shot(w, "toast"); w.announcer.next(); assert w.announcer.toast is not t and not w.announcer.queue
    d = ui_feats.FeatsDialog(w); d.show(); shot(d, "feats"); d.again(); assert not feats.got(); w.show_page(0); assert w.home.b_feats.isVisible(); w.settings["feats"] = False; w.apply_settings(); assert not w.home.b_feats.isVisible() and not feats.mark("map"); w.settings["feats"] = True; w.apply_settings()
    from igorsbox import ui_settings, ui_shell
    s = ui_settings.SettingsDialog(w, w.settings); s.feats.setChecked(False); s.accept(); assert not feats.on and not w.settings["feats"]; feats.on = True
    assert sum(e[1] == ui_shell._tr("Worlds") for e in ui_shell.entries(w)) >= 5


def bundle():
    started = []; real = ui.subprocess.Popen; ui.subprocess.Popen = lambda cmd, **k: started.append(cmd); f = Path(tmp) / "I.AppImage"; n = Path(tmp) / "n.AppImage"; elf = b"\x7fELF\x02\x01\x01\x00AI\x02"; f.write_bytes(elf + b"1"); n.write_bytes(elf + b"2")
    closed = []; w.close, c = lambda: (closed.append(1), len(closed) > 1)[1], w.close
    try:
        if paths.IS_WIN:
            paths.BUNDLE = "exe"; n.write_bytes(b"MZ"); cmd = [str(n), "/S", "/UPDATE"]
        else:
            paths.BUNDLE = "appimage"; os.environ["APPIMAGE"] = str(f); cmd = [str(f.resolve())]; asked.clear(); w.settings["menu_asked"] = False; w.ask_menu(); assert updates.in_menu() and len(asked) == 1; w.ask_menu(); assert len(asked) == 1
        asked.clear(); w.update_bundle(Path(tmp) / "nada"); assert asked[0][0] == "warning" and not started
        w.run_updater(n); assert not started and not w.quitting  # the person did not let it close
        w.run_updater(n); assert started == [cmd], started
    finally:
        paths.BUNDLE = ""; os.environ.pop("APPIMAGE", None); ui.subprocess.Popen = real; w.close = c


step("what was done before", before); step("version not installed", missing_list); step("advancements", goals); step("ranking", ranking); step("Discord", to_discord); step("recap", recap); step("played alone", alone); step("own achievements", own); step("AppImage and .exe", bundle)
print("FAILED:", fails); sys.stdout.flush(); os._exit(bool(fails))
