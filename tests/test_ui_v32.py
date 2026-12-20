"""3.2.0 windows: explanations, rename, live test, new creators and the converter. SHOTS=folder saves pictures. CHECKER_HOME: folder with game data."""
import json, os, shutil, sys, tempfile, time, traceback
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
data_home = os.environ.get("CHECKER_HOME")
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QHelpEvent, QTextCursor
from PySide6.QtWidgets import QApplication, QMessageBox, QToolTip
app = QApplication(sys.argv)
for n in ("information", "warning", "critical", "question"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.Yes))
sys.path.insert(0, str(Path(__file__).parent))
from igorsbox import cmdtree, core, datapacks as dp, paths, ui, updates
paths.ensure(); ui.init()
updates.latest = lambda: {"version": "0.1", "url": "", "notes": "", "asset": None}
if data_home:
    shutil.copytree(Path(data_home) / "k/igorsbox/mcdata", cmdtree.DIR, dirs_exist_ok=True)
st = core.Settings(); ui.apply_theme(app, st)
fails, SHOTS = [], os.environ.get("SHOTS")


def pump(cond=lambda: False, limit=30):
    end = time.time() + limit
    while time.time() < end and not cond():
        app.processEvents(); time.sleep(0.01)
    return cond()


def shot(w, name):
    if SHOTS:
        pump(limit=0.4); w.grab().save(f"{SHOTS}/{name}.png")


def step(name, fn):
    try:
        fn(); print("ok  ", name)
    except Exception:
        fails.append(name); print("FAIL", name); traceback.print_exc()


FMT = 129
pk = dp.create_pack(tmp, "galera", "x", FMT, "demo")
dp.create_load_tick(pk, "demo", FMT)
F = pk / "data/demo/function"
(F / "boss").mkdir()
(F / "boss/hit.mcfunction").write_text("# The boss hits everybody near\ndamage @p 5\n")
(F / "load.mcfunction").write_text('scoreboard objectives add coins dummy\nfunction demo:boss/hit\ngive @s diamond_sword[enchantments={sharpness:5},custom_name={text:"Espada"}]\n'
                                   'data modify storage demo:boss/hit a set value 1\ngive @s stick[custom_data={id:"demo:boss/hit"}]\n')
w = ui.MainWindow(); w.show(); w.resize(1200, 760); w.show_page(2); page = w.dp


def toolbar():
    """Everything in the bar of the editor fits in the size the window opens with."""
    w.resize(1040, 660); pump(limit=0.2)
    assert page.tb.sizeHint().width() <= page.tb.width(), (page.tb.sizeHint().width(), page.tb.width())
    w.resize(1200, 760)


def cur():
    return page.tabs.currentWidget()


def explain():
    page.open_pack(pk)
    assert pump(lambda: page.engine.tree and page.engine.exact), "game data did not load"
    page.open_file(F / "load.mcfunction")
    ed = cur().edit
    for (line, word), want in {(1, "boss/hit"): "everybody near", (2, "sharpness"): "sharpness", (2, "custom_name"): "stick[custom_name", (0, "objectives"): "scoreboard"}.items():
        col = ed.toPlainText().split("\n")[line].index(word) + 1
        h = ed.explain(line, col)
        assert h and want in h, (word, h)
    # by the mouse, at the real pixels
    c = QTextCursor(ed.document().findBlockByNumber(2)); c.setPosition(c.position() + ed.toPlainText().split("\n")[2].index("enchantments") + 4)
    r = ed.cursorRect(c); pos = QPoint(r.left() + 2, r.center().y())
    assert ed.spot(pos) == (2, c.positionInBlock()), (ed.spot(pos), c.positionInBlock())
    QApplication.sendEvent(ed.viewport(), QHelpEvent(QEvent.ToolTip, pos, ed.viewport().mapToGlobal(pos)))
    assert QToolTip.isVisible() and "enchantments" in QToolTip.text(), QToolTip.text()
    if SHOTS:
        tip = next((x for x in app.topLevelWidgets() if x.metaObject().className() == "QTipLabel" and x.isVisible()), None)
        tip and tip.grab().save(f"{SHOTS}/hover.png")
    assert ed.spot(QPoint(ed.viewport().width() - 3, ed.viewport().height() - 3)) is None, "empty area is not a word"
    from igorsbox.ui_datapacks import EDITOR
    EDITOR["hover"] = False
    assert ed.explain(1, 12) == ""
    EDITOR["hover"] = True
    page.explain()


def rename():
    from igorsbox.ui_dprename import RenameDialog
    page.open_file(F / "boss/hit.mcfunction"); page.open_file(F / "load.mcfunction")
    c = cur().edit.textCursor(); c.setPosition(cur().edit.toPlainText().index("demo:boss/hit") + 3); cur().edit.setTextCursor(c)
    seen = []
    RenameDialog.exec = lambda d: (seen.append(d), d.show())[0]
    page.rename_here()
    d = seen[0]
    assert d.old == "boss/hit" and not d.go.isEnabled()
    d.name.setText("chefe/golpe"); assert pump(d.go.isEnabled, 5)
    assert len(d.plan.edits) == 2 and len(d.chosen()) == 1, [(e.shown, e.sure) for e in d.plan.edits]
    shot(d, "rename")
    d.do_it()
    t = (F / "load.mcfunction").read_text()
    assert "function demo:chefe/golpe" in t and "storage demo:boss/hit" in t and 'id:"demo:boss/hit"' in t
    assert (F / "chefe/golpe.mcfunction").is_file() and not (F / "boss").exists()
    assert F / "chefe/golpe.mcfunction" in page.open_tabs and F / "boss/hit.mcfunction" not in page.open_tabs, list(page.open_tabs)
    assert cur().path == F / "load.mcfunction" and cur().edit.toPlainText() == t
    from igorsbox import dphistory
    assert dphistory.versions(pk)[0].kind == "before"
    seen.clear(); page.rename_namespace(); d = seen[0]
    d.name.setText("nova"); assert pump(d.go.isEnabled, 5); shot(d, "rename-ns"); d.do_it()
    assert (pk / "data/nova/function/load.mcfunction").is_file() and "nova:load" in (pk / "data/minecraft/tags/function/load.json").read_text()
    assert cur().path == pk / "data/nova/function/load.mcfunction"
    from PySide6.QtTest import QTest
    seen.clear(); w.activateWindow(); cur().edit.setFocus(); pump(limit=0.1); QTest.keyClick(cur().edit, Qt.Key_F2); assert len(seen) == 1, "F2 in the open file"
    page.tree.setCurrentItem(next(i for i in page.tree.findItems("load.mcfunction", Qt.MatchExactly | Qt.MatchRecursive))); page.tree.setFocus(); QTest.keyClick(page.tree, Qt.Key_F2)
    assert len(seen) == 2 and seen[1].old == "load", "F2 in the list of files"
    d2 = RenameDialog(page, pk / "data/nova/function/load.mcfunction"); d2.name.setText("BAD name"); d2.look(); assert not d2.go.isEnabled() and d2.msg.text()
    d2.name.setText("chefe/golpe"); d2.look(); assert not d2.go.isEnabled(), "an existing name is refused"


def live():
    from igorsbox import dptest, ui_dplive
    java = Path(tmp) / "java"; java.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{Path(__file__).with_name("fake_mc.py")}"\n'); java.chmod(0o755)
    dptest.versions_for = lambda fmt: (["26.4.1", "26.4"], [])
    d = ui_dplive.LiveDialog(page); d.show(); assert pump(d.go.isEnabled, 5); shot(d, "live-start")
    d.eula.setChecked(False); d.start(); assert "EULA" in d.msg.text() and not d.ready
    d.close()
    bar = page.live_bar
    bar.begin("26.4.1", str(java), "x.jar")
    assert pump(lambda: bar.state == "ready", 15), bar.state
    assert bar.isVisibleTo(page) and not bar.problems
    fn = pk / "data/nova/function/load.mcfunction"
    page.open_file(fn)
    good = cur().edit.toPlainText()
    cur().edit.setPlainText("say a\n  givee @s dirt\ngivee x\n"); page.save()
    assert pump(lambda: bar.problems, 10), "the save did not reach the test world"
    ds = [x for x in cur().diags if x[4].startswith("Minecraft:")]
    assert ds and ds[0][0] == 2 and ds[0][3] == "error", cur().diags
    shot(w, "live-error")
    shown = []
    from igorsbox.ui_datapacks import ProblemsDialog
    ProblemsDialog.exec = lambda d: shown.append(d)
    bar.show_problems(); assert shown
    cur().edit.setPlainText(good); page.save()
    assert pump(lambda: not bar.problems and bar.state == "ready", 10)
    assert not [x for x in cur().diags if x[4].startswith("Minecraft:")]
    bar.run_function(); assert pump(lambda: "returned 7" in bar.answer, 10), bar.answer
    bar.live.proc.stdin.write("join\n"); bar.live.proc.stdin.flush(); assert pump(lambda: "Igor" in bar.text.text(), 5)
    shot(w, "live-ready")
    e = pk / "data/nova/enchantment/x.json"; e.parent.mkdir(); e.write_text('{"nada":1}'); page.after_save()
    assert pump(lambda: bar.state == "failed", 15), bar.state
    assert bar.problems and bar.problems[0].file == "data/nova/enchantment/x.json"
    e.unlink(); page.after_save(); assert pump(lambda: bar.state == "ready", 15)
    proc = bar.live.proc
    page.act_live.trigger(); assert bar.live is None and not bar.isVisibleTo(page); assert pump(lambda: proc.poll() is not None, 15)


def creators():
    """Every form makes files that the editor's own checker accepts; the real Minecraft is tests/test_minecraft_more.py."""
    from igorsbox import dpmore as M, ui_dpmore as U
    from tests_more import cube
    base = {"features": [], "effects": {"water_color": "#3f76e4"}, "attributes": {}, "temperature": 0.8, "downfall": 0.4, "has_precipitation": True, "carvers": []}
    M.biome_base = lambda v, n: base
    made = {}

    def go(cls, fill, name):
        page.open_creator(cls); d = page.creator
        fill(d); pump(limit=0.3); d.rebuild()
        pump(lambda: bool(d.files), 5)
        assert d.save_btn.isEnabled(), (cls.__name__, d.msg.text())
        shot(d, name); d.save_files(); made[name] = list(d.files)
        assert "✖" not in d.msg.text() and all((pk / f).exists() for f in d.files), d.msg.text()
        d.close()

    def ench(d):
        d.label.setText("Gelo Eterno"); d.does.add_row(kind="potion", power=3.0, value="slowness"); d.does.add_row(kind="function", value="nova:load")
    go(U.EnchantmentCreator, ench, "c-enchantment")

    def trade(d):
        d.label.setText("Zé"); d.deals.table.cellWidget(0, 4).setText("diamond"); d.deals.add_row(want="dirt", want_n=64, give="emerald")
        assert d.still.isVisible() and not d.level.isVisible()
    go(U.TradeCreator, trade, "c-trade")

    def trade_all(d):
        d.label.setText("Todos"); d.deals.table.cellWidget(0, 4).setText("diamond"); d.where.setCurrentIndex(1)
        assert not d.still.isVisible() and d.level.isVisible()
    go(U.TradeCreator, trade_all, "c-trade-all")

    def dialog(d):
        d.label.setText("Bem-vindo!"); d.lines.setPlainText("Oi\n\nTudo bem?"); d.buttons.add_row(label="Kit", kind="function", value="nova:load"); d.buttons.add_row(label="Site", kind="url", value="https://minecraft.net")
    go(U.DialogCreator, dialog, "c-dialog")
    f = Path(tmp) / "Minha Casa.nbt"; f.write_bytes(cube(4000)); trash = Path(tmp) / "lixo.nbt"; trash.write_bytes(b"oi")

    def structure(d):
        assert not d.save_btn.isEnabled()
        d.add_files([str(trash)]); assert "lixo.nbt" in d.msg.text()
        d.add_files([str(f)]); assert d.fid.text() == "minha_casa"
    go(U.StructureCreator, structure, "c-structure")

    def biome(d):
        d.label.setText("Floresta Vermelha"); d.hexes["grass"].setText("#aa2222"); d.spawn.add_row(mob="panda")
    go(U.BiomeCreator, biome, "c-biome")
    page.open_creator(U.BiomeCreator); d = page.creator; d.label.setText("x"); pump(limit=0.3); d.hexes["sky"].setText("azul"); d.rebuild()
    assert not d.save_btn.isEnabled() and "azul" in d.msg.text(); d.close()
    page.open_creator(U.StructureCreator); assert page.creator.place.findData("nova:floresta_vermelha") > 0, "biomes of the datapack are offered"; page.creator.close()
    assert "nova:gelo_eterno" in page.engine.project.ids["enchantment"]
    errs = [x for x in dp.validate(pk, page.engine) if x[0] == "error"]
    assert not errs, errs
    old = dp.create_pack(tmp, "velho", "x", 41, "v"); page.open_pack(old); pump(limit=0.3)
    for cls in (U.EnchantmentCreator, U.DialogCreator):
        page.open_creator(cls); d = page.creator; d.label.setText("x"); d.rebuild(); assert not d.save_btn.isEnabled() and "41" in d.msg.text(), d.msg.text(); d.close()
    page.open_creator(U.TradeCreator); assert page.creator.where.count() == 1; page.creator.close()
    page.open_pack(pk); pump(lambda: page.engine.exact, 10)


def converter():
    import old_pack
    from igorsbox import ui_dpconvert as U
    U.newer = lambda fmt: [(v, f) for v, f in (("26.4.1", 129), ("1.21.1", 48)) if f > fmt]
    old = old_pack.make(tmp); before = {f: f.read_bytes() for f in old.rglob("*") if f.is_file()}
    page.open_pack(old); page.open_convert(); d = page.converter
    assert pump(d.go.isEnabled, 5); assert d.name.text() == "velho 26.4.1"; shot(d, "convert")
    d.name.setText("a/b"); d.start(); assert d.msg.text() and not d.report
    d.name.setText("velho novo"); d.go.click(); assert pump(lambda: d.report, 30), d.msg.text()
    shot(d, "convert-done")
    assert {f: f.read_bytes() for f in old.rglob("*") if f.is_file()} == before, "the original changed"
    r = d.report
    assert not [x for x in r.left if x[0] == "error"], r.left
    assert r.notes and r.notes[0][1] == 5 and r.changes > 100
    note = d.list.topLevelItem(0).child(0); d.open_item(note)
    assert page.root == r.out and cur().path.name == "comeca.mcfunction" and cur().edit.textCursor().blockNumber() == 4
    d.go.click(); assert not d.isVisible()
    page.open_convert(); d = page.converter; pump(lambda: "newest" in d.msg.text() or "recente" in d.msg.text() or "nova" in d.msg.text(), 5); assert not d.go.isEnabled(); d.close()


step("explanations", explain); step("toolbar", toolbar); step("rename", rename); step("live test", live); step("creators", creators); step("converter", converter)
print("FAILED:", fails)
page.live_bar.stop()
pump(limit=0.2)
sys.stdout.flush()
os._exit(bool(fails))
