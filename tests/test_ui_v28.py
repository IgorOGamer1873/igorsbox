"""2.8.0 windows: mod profiles, the search for the guilty mod, updates, datapack history and map, cleanup, calculators, Resource Pack Editor.
SHOTS=folder saves pictures. REAL=folder of a Minecraft version (versions/26.4) uses the real game instead of a small made-up one."""
import json, os, shutil, sys, tempfile, time, traceback, zipfile
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QDesktopServices, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox
app, said, answer = QApplication(sys.argv), [], [QMessageBox.Yes]
for n in ("information", "warning", "critical", "question"):
    setattr(QMessageBox, n, staticmethod(lambda *a, n=n, **k: (said.append((n, a[2])), answer[0])[1]))
from igorsbox import calc, cmdtree, completions, core, dphistory, modfiles, modupdates, paths, rp, sources, ui, updates
paths.ensure(); ui.init()
updates.latest = lambda: {"version": "0.1", "url": "", "notes": "", "asset": None}
V = "26.4"
sources.minecraft_versions = lambda: [{"id": v, "type": "release", "time": "", "url": "", "source": "mojang"} for v in (V, "1.21.4", "1.20.1")]
rp.online_formats = lambda: {V: 104, "1.21.4": 46, "1.20.1": 15}
cmdtree.fetch_bundle = lambda fmt: (_ for _ in ()).throw(RuntimeError("offline")); completions.fetch_registry = cmdtree.fetch_bundle
from igorsbox.instances import Instance
st = core.Settings(); ui.apply_theme(app, st)
fails, SHOTS = [], os.environ.get("SHOTS")


def pump(cond=lambda: False, limit=20):
    end = time.time() + limit
    while time.time() < end and not cond():
        app.processEvents(); time.sleep(0.005)
    return cond()


def shot(w, name):
    if SHOTS:
        pump(limit=0.4); w.grab().save(f"{SHOTS}/{name}.png")


def step(name, fn):
    try:
        fn(); print("ok  ", name)
    except Exception:
        fails.append(name); print("FAIL", name); traceback.print_exc()


def picture(w=16, h=16, color="#3366cc"):
    im = QImage(w, h, QImage.Format_ARGB32); im.fill(QColor(color)); im.setPixelColor(0, 0, QColor("#ff0000")); return im


from igorsbox.ui_rp import png_bytes
d = paths.VERSIONS / V
if os.environ.get("REAL"):
    src = Path(os.environ["REAL"]); shutil.copytree(src, d); j = json.loads((d / f"{V}.json").read_text()); idx = src.parents[1] / "assets" / "indexes" / f"{j['assetIndex']['id']}.json"
    (paths.ASSETS / "indexes").mkdir(parents=True); shutil.copy(idx, paths.ASSETS / "indexes"); pt = json.loads(idx.read_text())["objects"]["minecraft/lang/pt_br.json"]["hash"]
    if (src.parents[1] / "assets/objects" / pt[:2] / pt).exists(): (paths.ASSETS / "objects" / pt[:2]).mkdir(parents=True); shutil.copy(src.parents[1] / "assets/objects" / pt[:2] / pt, paths.ASSETS / "objects" / pt[:2])
else:
    d.mkdir(parents=True); obj = {"minecraft/lang/pt_br.json": json.dumps({"block.minecraft.stone": "Pedra"}).encode(), "minecraft/sounds/mob/creeper/say1.ogg": b"OggS" + b"\0" * 24 + b"\x01vorbis"}
    with zipfile.ZipFile(d / f"{V}.jar", "w") as z:
        for n in ("block/stone", "block/dirt", "item/diamond_sword", "item/stick"): z.writestr(f"assets/minecraft/textures/{n}.png", png_bytes(picture()))
        z.writestr("assets/minecraft/textures/block/fire_0.png", png_bytes(picture(16, 64))); z.writestr("assets/minecraft/textures/block/fire_0.png.mcmeta", '{"animation":{}}')
        for n in ("diamond_sword", "stick"): z.writestr(f"assets/minecraft/items/{n}.json", "{}"); z.writestr(f"assets/minecraft/models/item/{n}.json", "{}")
        z.writestr("assets/minecraft/models/item/handheld.json", "{}"); z.writestr("assets/minecraft/lang/en_us.json", json.dumps({"block.minecraft.stone": "Stone", "block.minecraft.dirt": "Dirt"}))
    (d / f"{V}.json").write_text(json.dumps({"id": V, "downloads": {"client": {"url": "x"}}, "assetIndex": {"id": "9", "url": "x"}, "libraries": []})); objs = {}
    for n, b in obj.items():
        import hashlib; h = hashlib.sha1(b).hexdigest(); objs[n] = {"hash": h, "size": len(b)}; p = paths.ASSETS / "objects" / h[:2] / h; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b)
    (paths.ASSETS / "indexes").mkdir(exist_ok=True); (paths.ASSETS / "indexes/9.json").write_text(json.dumps({"objects": objs}))
inst = Instance.create("Testes", V, "fabric", "0.20.1"); mods = inst.game_dir / "mods"; mods.mkdir(parents=True)
for m, dep in (("Fabric API", None), ("Sodium", "fabric-api"), ("Lithium", None), ("Iris", "sodium"), ("Bad Mod", "fabric-api"), ("Mod Menu", "fabric-api"), ("JEI", None), ("Jade", None)):
    i = m.lower().replace(" ", "-")
    with zipfile.ZipFile(mods / f"{i}-1.0.jar", "w") as z: z.writestr("fabric.mod.json", json.dumps({"id": i, "name": m, "version": "1.0", "depends": {dep: "*"} if dep else {}}))
inst.last_played = 5; inst.save()
w = ui.MainWindow(); w.resize(1040, 660); w.show(); w.refresh(); w.list.setCurrentRow(0)
on = lambda: {f.name for f in modfiles.list_files(mods) if f.enabled}


def toolbar():
    w.show_page(1); pump(limit=0.2); shot(w, "launcher")
    hidden = [a.text() for a in w.tb.actions() if a.isVisible() and not a.isSeparator() and w.tb.widgetForAction(a) and not w.tb.widgetForAction(a).isVisible()]
    print("      hidden in the toolbar at the default size:", hidden)
    for i, nav in ((6, w.nav_rp), (7, w.nav_calc), (2, w.nav_dp)): nav.click(); assert w.pages.currentIndex() == i and nav.isChecked()
    assert w.nav_sv.y() < w.nav_dp.y() < w.nav_rp.y() < w.nav_calc.y()


def profiles():
    from igorsbox.ui_instance import InstanceWindow
    from igorsbox.ui_mods import ProfileDialog
    iw = InstanceWindow(w, inst, "mods"); iw.show(); t = iw.mods; bar = t.profiles
    assert bar.box.count() == 1 and not bar.more.isEnabled(), "no ready-made profiles"

    def fill(self):
        self.show(); self.name_edit.setText("leve")
        for i in range(self.list.count()):
            if self.list.item(i).text().startswith(("Iris", "JEI")): self.list.item(i).setCheckState(Qt.Unchecked)
        shot(self, "profile"); self.store(); return True
    ProfileDialog.exec = fill; bar.edit(False)
    assert on() == {"Fabric API", "Sodium", "Lithium", "Bad Mod", "Mod Menu", "Jade"} and bar.box.currentText() == "leve" and bar.more.isEnabled(), on()
    assert not bar.note.text(); t.tree.topLevelItem(0).setCheckState(0, Qt.Unchecked); assert bar.note.text(), "says that it changed"
    bar.chosen(0); assert len(on()) == 6; shot(iw, "mods")
    bar.box.setCurrentIndex(0); bar.chosen(0); assert bar.box.currentText() != "leve"
    for f in modfiles.list_files(mods): modfiles.set_enabled(f, True)
    t.reload()
    # updates
    up = modupdates.Update("curseforge", "2.0", "jade-2.0.jar", "https://x", None, "p"); blocked = modupdates.Update("curseforge", "3", "jei-3.jar", "", None, "https://www.curseforge.com/jei")
    modupdates.check = lambda files, mc, loader, key: {"updates": {f.path: up if f.name == "Jade" else blocked for f in files if f.name in ("Jade", "JEI")}, "unknown": ["Bad Mod"], "note": ""}
    t.btn_check.click(); assert pump(lambda: t.btn_update.isEnabled()) and "Bad Mod" in t.status.text(); shot(iw, "updates")
    opened = []; QDesktopServices.openUrl = staticmethod(lambda u: opened.append(u.toString())); gave = []
    modupdates.apply = lambda mf, u, key: gave.append(mf.name); t.btn_update.click(); assert pump(lambda: opened), t.status.text()
    assert gave == ["Jade"] and opened == ["https://www.curseforge.com/jei"]
    # the guilty mod
    played = []; w.launch = lambda i, *a, **k: played.append(on())
    bar.open_hunt(); h = w.hunts[inst.id]; shot(h, "hunt0"); assert h.b_start.isVisible() and not h.b_play.isVisible()
    (inst.game_dir / "saves/w").mkdir(parents=True); (inst.game_dir / "saves/w/level.dat").write_bytes(b"x")
    h.b_start.click(); assert pump(lambda: h.state is not None); assert list((paths.DATA / "world-backups").rglob("*.zip")), "worlds are copied first"
    n = 0
    while not h.state.result:
        h.b_play.click(); bad = "Bad Mod" in played[-1]; assert not bad or "Fabric API" in played[-1]
        h.game_closed(1 if bad else 0); assert h.seen.text()
        if n == 1:
            shot(h, "hunt1"); h.reject(); assert inst.id not in w.hunts; bar.open_hunt(); h = w.hunts[inst.id]; assert h.state.tries == 1, "continues after closing"
        (h.b_bad if bad else h.b_good).click(); n += 1; assert n < 12
    assert h.state.guilty == ["bad-mod-1.0.jar"] and h.b_off.isVisible() and "Bad Mod" in h.text.text(); shot(h, "hunt2")
    h.b_off.click(); assert "Bad Mod" not in on() and len(on()) == 7 and inst.id not in w.hunts and bar.box.isEnabled(), on()
    iw.close()


def server_mods():
    """The server page borrows the mods tab: no profiles there, and updates wait for the server to stop."""
    from igorsbox import servers
    for kind, folder in (("fabric", "mods"), ("paper", "plugins")):
        srv = servers.create(f"S {kind}", kind, V); (srv.dir / folder).mkdir(parents=True, exist_ok=True); shutil.copy(next(mods.glob("jade*")), srv.dir / folder / "jade-1.0.jar")
        w.show_page(3); w.sv.refresh(srv.id); t = w.sv.mods_holder.tab; assert t and t.profiles is None and len(t.files) == 1
        gave = []; modupdates.check = lambda files, mc, loader, key: {"updates": {files[0].path: modupdates.Update("modrinth", "2", "j.jar", "https://x", None, "p")}, "unknown": [], "note": ""}; modupdates.apply = lambda mf, u, key: gave.append(1)
        t.btn_check.click(); assert pump(lambda: t.btn_update.isEnabled()), t.status.text()
        old = w.sv.state_of; w.sv.state_of = lambda s: "running"; t.update_all(); assert not gave and said[-1][0] == "information"; w.sv.state_of = old; t.update_all(); assert pump(lambda: gave), t.status.text()


def datapack():
    w.show_page(2); p = w.dp; root = Path(tmp) / "pk"; fn = root / "data/a/function"; fn.mkdir(parents=True); (root / "pack.mcmeta").write_text('{"pack":{"pack_format":48,"description":"x"}}')
    (fn / "main.mcfunction").write_text("say oi\nfunction a:sub\nfunction a:gone\n"); (fn / "sub.mcfunction").write_text("function a:main\n"); (fn / "alone.mcfunction").write_text("say x\n")
    t = root / "data/minecraft/tags/function"; t.mkdir(parents=True); (t / "load.json").write_text('{"values":["a:main"]}')
    p.open_pack(root); p.open_file(fn / "main.mcfunction"); tab = p.tabs.currentWidget(); tab.edit.setPlainText("say um\n"); p.save(); assert not dphistory.versions(root), "off until turned on"
    from igorsbox.ui_dptools import HistoryDialog, MapDialog
    d = HistoryDialog(p); d.show(); assert not d.auto.isChecked() and d.vers.count() == 0
    QInputDialog.getText = staticmethod(lambda *a, **k: ("antes do boss", True)); d.make(); assert d.vers.count() == 1
    d.auto.setChecked(True); assert core.Settings()["dp_history_auto"]; tab.edit.setPlainText("say dois\nsay tres\n"); p.save(); assert len(dphistory.versions(root)) == 1, "not before its time"
    w.settings["dp_history_minutes"] = 0; (fn / "new.mcfunction").write_text("x"); p.open_file(fn / "new.mcfunction"); p.save_all(); d.fill(); assert d.vers.count() == 2
    d.vers.item(1).setSelected(True); assert d.changes.count() == 2; d.changes.setCurrentRow(0); assert "say dois" in d.view.toPlainText() and "say um" in d.view.toPlainText(); shot(d, "history")
    d.vers.item(0).setSelected(True); assert d.changes.count() == 2, "two versions compared"; d.vers.clearSelection(); d.vers.item(1).setSelected(True); d.go_back()
    assert (fn / "main.mcfunction").read_text() == "say um\n" and tab.edit.toPlainText() == "say um\n" and fn / "new.mcfunction" not in p.open_tabs and not (fn / "new.mcfunction").exists(); d.close()
    (fn / "main.mcfunction").write_text("say oi\nfunction a:sub\nfunction a:gone\n"); p.reload_open_tabs()
    m = MapDialog(p); m.show(); assert len(m.map.unused) == 1 and len(m.map.missing) == 1; top = m.tree.topLevelItem(0); assert top.child(0).text(0) == "a:main"
    top.child(0).setExpanded(True); kids = [top.child(0).child(i).text(0) for i in range(top.child(0).childCount())]; assert kids[0] == "a:sub" and kids[1].startswith("a:gone"), kids
    top.child(0).child(0).setExpanded(True); assert "↻" in top.child(0).child(0).child(0).text(0); shot(m, "map"); m.open_row(top.child(0).child(1)); assert p.tabs.currentWidget().path.name == "main.mcfunction" and p.tabs.currentWidget().edit.textCursor().blockNumber() == 2
    m.find_edit.setText("sub"); assert m.tree.topLevelItem(0).childCount() == 1 and "a:main" in m.tree.topLevelItem(0).child(0).text(0); m.close()
    for keys, name in ((Qt.Key_H, "open_history"), (Qt.Key_M, "open_map")):
        hit = []; a = next(a for a in p.actions() if a.shortcut().toString() == "Ctrl+Alt+" + chr(keys)); a.triggered.connect(lambda *_: hit.append(1)); HistoryDialog.exec = lambda self: 0
        p.tabs.currentWidget().edit.setFocus(); w.activateWindow(); pump(limit=0.1); QTest.keyClick(p.tabs.currentWidget().edit, keys, Qt.ControlModifier | Qt.AltModifier); assert hit, name
    assert p.close_pack()


def cleaning():
    from igorsbox.ui_cleanup import CleanupDialog
    for v in ("1.8.9", "1.12.2"): (paths.VERSIONS / v).mkdir(); (paths.VERSIONS / v / f"{v}.json").write_text('{"libraries":[]}'); (paths.VERSIONS / v / "x.jar").write_bytes(b"x" * 5_000_000)
    d = CleanupDialog(w); d.show(); assert pump(lambda: d.tree.topLevelItemCount() >= 2), d.total.text(); assert d.chosen() == [] and not d.go.isEnabled(), "nothing ticked"
    head = next(d.tree.topLevelItem(i) for i in range(d.tree.topLevelItemCount()) if d.tree.topLevelItem(i).childCount() == 2); head.setCheckState(0, Qt.Checked); assert len(d.chosen()) == 2 and d.go.isEnabled(); shot(d, "cleanup")
    head.child(0).setCheckState(0, Qt.Unchecked); keep = head.child(0).data(0, Qt.UserRole).split(":")[1]; answer[0] = QMessageBox.No; d.clean(); assert (paths.VERSIONS / "1.8.9").exists() and (paths.VERSIONS / "1.12.2").exists(), "No means no"
    answer[0] = QMessageBox.Yes; d.clean(); assert pump(lambda: len(list(paths.VERSIONS.glob("1.*"))) == 1); assert (paths.VERSIONS / keep).exists() and (paths.VERSIONS / V).exists(); pump(limit=0.5); d.close()


def calculators():
    w.show_page(7); c = w.calc; n = c.nether; n.ox.setValue(-801); assert n.nx.value() == -101; n.nz.setValue(50); assert n.oz.value() == 400; shot(w, "nether")
    c.tabs.setCurrentWidget(c.anvil); a = c.anvil; a.item.setCurrentIndex(0)

    def tick(*names):
        for i in range(a.list.count()): a.list.item(i).setCheckState(Qt.Checked if a.list.item(i).data(Qt.UserRole) in names else Qt.Unchecked)
    tick("sharpness", "looting", "unbreaking", "mending", "sweeping_edge", "fire_aspect", "knockback"); assert "49" in a.out.toPlainText(), a.out.toPlainText(); shot(w, "anvil"); a.levels["sharpness"].setCurrentIndex(4); assert "49" not in a.out.toPlainText()
    tick("sharpness", "smite"); assert "+" in a.out.toPlainText(); tick(); a.prior.setValue(6); tick("mending"); assert "40" in a.out.toPlainText(); a.prior.setValue(0)
    for i in range(a.item.count()): a.item.setCurrentIndex(i); assert a.list.count() >= 3
    c.tabs.setCurrentWidget(c.xp); assert "1" in c.xp.o1.text() and "30" in c.xp.o2.text(); shot(w, "xp"); c.tabs.setCurrentWidget(c.shape); s = c.shape; assert len(s.text.toPlainText().splitlines()) == 15; shot(w, "circle")
    s.kind.setCurrentIndex(2); s.layer.setValue(8); assert s.layer.isVisible() and s.layer.maximum() == 15; s.kind.setCurrentIndex(3); assert s.layer.maximum() == 8; shot(w, "dome"); s.kind.setCurrentIndex(1); assert s.h.isVisible() and len(s.text.toPlainText().splitlines()) == 9
    s.kind.setCurrentIndex(2); s.w.setValue(100); t = time.time(); s.layer.setValue(50); assert time.time() - t < 1; s.w.setValue(15)
    c.tabs.setCurrentWidget(c.stack); c.stack.parts[2].setValue(2); assert "3" in c.stack.back.text(); shot(w, "stacks")


def respack():
    w.show_page(6); r = w.rp; assert pump(lambda: r.versions); shot(w, "rp_empty"); assert not r.pack_acts[0].isEnabled()
    from igorsbox import ui_rp

    def fill(self):
        self.show(); assert self.mc.currentText() == V, "suggests the version of the last instance"; self.name_edit.setText("Meu Pack"); self.desc.setText("oi"); shot(self, "rp_new"); self.store(); return self.path is not None
    ui_rp.PackDialog.exec = fill; r.new_pack(); assert pump(lambda: r.game), said[-2:]; x = r.textures; assert pump(lambda: not x.more_timer.isActive() and x.list.count() > 4)
    assert r.fmt == 104 and r.pack_acts[0].isEnabled()
    x.find_edit.setText("stone"); assert pump(lambda: x.list.count() and x.list.item(0).text() == "stone"); pump(lambda: not x.more_timer.isActive()); x.list.setCurrentRow(0); assert not x.before.pixmap().isNull() and x.after.pixmap().isNull() and not x.acts[4].isEnabled(); shot(w, "rp_tex")
    name = x.current()

    def draw(self):
        self.show(); c = self.canvas; self.set_color(QColor("#00ff00")); z = c.zoom; at = lambda a, b: QPoint(a * z + z // 2, b * z + z // 2)
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, at(2, 2)); QTest.mouseMove(c, at(6, 2)); QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, at(6, 2)); assert c.img.pixelColor(2, 2) == QColor("#00ff00")
        before = c.img.copy(); c.tool = "fill"; QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, at(10, 10)); assert c.img.pixelColor(10, 10) == QColor("#00ff00"); c.step_back(); assert c.img == before; c.step_on(); c.step_back()
        c.tool = "eraser"; QTest.mouseClick(c, Qt.LeftButton, Qt.NoModifier, at(8, 8)); assert c.img.pixelColor(8, 8).alpha() == 0; QTest.mouseClick(c, Qt.RightButton, Qt.NoModifier, at(2, 2)); assert c.color == QColor("#00ff00"); shot(self, "rp_paint"); return True
    ui_rp.PaintDialog.exec = draw; x.paint_it(); f = r.root / "assets" / name; assert QImage(str(f)).pixelColor(2, 2) == QColor("#00ff00") and QImage(str(f)).pixelColor(8, 8).alpha() == 0 and not x.after.pixmap().isNull() and x.list.currentItem().text().startswith("●") and not x.count.text().endswith(("0 changed by you", "0 mudadas por você")); shot(w, "rp_tex2")
    img = Path(tmp) / "p.png"; picture(32, 16).save(str(img)); QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(img), "")); answer[0] = QMessageBox.No; old = f.read_bytes(); x.replace(); assert f.read_bytes() == old and "32x16" in said[-1][1], "asks when the shape differs"; answer[0] = QMessageBox.Yes
    picture(32, 32).save(str(img)); x.replace(); assert QImage(str(f)).width() == 32; x.reset(); assert not f.exists() and not x.after.pixmap() or x.after.pixmap().isNull()
    x.find_edit.setText("fire_0"); assert pump(lambda: x.list.count() and x.list.item(0).text().endswith("fire_0") and len(x.names) < 9); x.list.setCurrentRow(0); n = x.current(); im = QImage.fromData(x.data(n)); x.save_image(n, im); assert (r.root / "assets" / (n + ".mcmeta")).exists(), "animation comes along"; x.reset()
    # texts
    t = r.texts; r.tabs.setCurrentWidget(t); assert t.wanted == ("en_us" if os.environ.get("IGORSBOX_LANG") == "en" else "pt_br"); t.lang.setCurrentText("pt_br"); t.wanted = "pt_br"; assert pump(lambda: t.lang.currentText() == "pt_br" and t.model.game.get("block.minecraft.stone") == "Pedra"), t.note.text(); t.find_edit.setText("pedra"); assert pump(lambda: 0 < t.proxy.rowCount() < 900)
    row = next(i for i in range(t.proxy.rowCount()) if t.proxy.index(i, 2).data() == "block.minecraft.stone"); assert t.proxy.setData(t.proxy.index(row, 1), "Pedrão"); g = r.root / "assets/minecraft/lang/pt_br.json"; assert json.loads(g.read_text()) == {"block.minecraft.stone": "Pedrão"}; shot(w, "rp_text"); t.proxy.setData(t.proxy.index(row, 1), ""); assert not g.exists()
    # sounds
    s = r.sounds; r.tabs.setCurrentWidget(s); s.find_edit.setText("creeper/say1"); assert pump(lambda: s.list.count() == 1); s.list.setCurrentRow(0); snd = Path(tmp) / "a.ogg"; snd.write_bytes(b"OggS" + b"\0" * 24 + b"\x01vorbis"); QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(snd), ""))
    s.replace(); assert pump(lambda: (r.root / "assets/minecraft/sounds/mob/creeper/say1.ogg").exists() and s.list.item(0).text().startswith("●")); shot(w, "rp_sound"); QInputDialog.getText = staticmethod(lambda *a, **k: ("boss.roar", True)); s.new(); assert pump(lambda: "/playsound meu_pack:boss.roar" in s.note.text()), s.note.text()
    # a new item
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(img), "")); cmd = []

    def item(self):
        self.show(); self.make(); assert self.msg.text(); self.pick_image(); self.name_edit.setText("rubi"); assert not self.number.isVisible(); shot(self, "rp_item"); self.make(); cmd.append(self.command); return bool(self.command)
    ui_rp.ItemDialog.exec = item; r.new_item(); assert cmd == ['/give @s diamond_sword[item_model="meu_pack:rubi"]'] and cmd[0] in said[-1][1]
    assert rp.check(r.root, r.game) == [], rp.check(r.root, r.game); r.check_pack(); assert said[-1][0] == "information"
    # files
    e = r.files; r.tabs.setCurrentWidget(e); e.show_text(r.root / "pack.mcmeta"); e.edit.selectAll(); e.edit.insertPlainText("{bad"); assert "JSON" in e.msg.text() and e.unsaved(); shot(w, "rp_files"); answer[0] = QMessageBox.Cancel; assert not r.confirm_close(); answer[0] = QMessageBox.Discard; assert r.confirm_close(); answer[0] = QMessageBox.Yes
    e.show_text(r.root / "pack.mcmeta"); e.edit.setPlainText(e.edit.toPlainText().replace("oi", "ola")); e.save(); assert '"ola"' in (r.root / "pack.mcmeta").read_text()
    # install, export, open the .zip
    QInputDialog.getItem = staticmethod(lambda *a, **k: (a[3][0], True)); r.install(); assert (inst.game_dir / "resourcepacks/Meu Pack/pack.mcmeta").exists(); z = Path(tmp) / "out.zip"; QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(z), "")); r.export(); r.unpack(z); assert pump(lambda: r.root.name == "out" and r.game), r.root
    r.open_from_instance(); assert pump(lambda: r.root == inst.game_dir / "resourcepacks/Meu Pack"); assert core.Settings()["last_respack"].endswith("Meu Pack")
    ui_rp.PackDialog.exec = lambda self: (self.mc.setCurrentText("1.20.1"), self.store(), True)[2]; r.edit_pack(); assert pump(lambda: r.fmt == 15) and r.game is None and not r.files.edit.toPlainText() and r.files.edit.isReadOnly() and r.get_game.isVisible() and json.loads((r.root / "pack.mcmeta").read_text())["pack"]["pack_format"] == 15; shot(w, "rp_nogame")


for name, fn in (("toolbar and sidebar", toolbar), ("profiles, updates and the guilty mod", profiles), ("mods of a server", server_mods), ("datapack history and map", datapack), ("cleanup", cleaning), ("calculators", calculators), ("resource packs", respack)):
    step(name, fn)
assert w.close() or True
print("FAILED:", fails, flush=True); shutil.rmtree(tmp, ignore_errors=True)
os._exit(bool(fails))
