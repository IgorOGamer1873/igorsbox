"""2.6.0 windows: colour tool and the checker inside the editor. SHOTS=folder saves pictures. CHECKER_HOME: folder with game data."""
import json, os, shutil, sys, tempfile, time, traceback
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QMessageBox, QTabWidget
app = QApplication(sys.argv)
for n in ("information", "warning", "critical", "question"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.Yes))
from igorsbox import cmdtree, completions, core, paths, ui, updates
paths.ensure(); ui.init()
if os.environ.get("CHECKER_HOME"):
    shutil.copytree(Path(os.environ["CHECKER_HOME"]) / "k" / "igorsbox" / "mcdata", cmdtree.DIR, dirs_exist_ok=True)
updates.latest = lambda: {"version": "0.1", "url": "", "notes": "", "asset": None}
from igorsbox.ui_colors import ColorDialog
from igorsbox.ui_dpextra import TellrawDialog
st = core.Settings(); ui.apply_theme(app, st)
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


pk = Path(tmp) / "pack"
(pk / "data/demo/function").mkdir(parents=True); (pk / "data/demo/recipe").mkdir()
(pk / "pack.mcmeta").write_text(json.dumps({"pack": {"min_format": 129, "max_format": 129, "description": "x"}}))
fn, rec = pk / "data/demo/function/a.mcfunction", pk / "data/demo/recipe/r.json"
fn.write_text('kill @e[tpye=zombie]\ntellraw @a {text:"oi",color:"#FF8800"}\ngive @s leather_boots[dyed_color=255] \\\n  banana\n')
rec.write_text(json.dumps({"type": "minecraft:crafting_shapeless", "ingredients": ["minecraft:stoen"], "result": {"id": "minecraft:stick"}}, indent=1))
w = ui.MainWindow(); w.show(); w.resize(1200, 760); w.show_page(2); page = w.dp


def editor():
    page.open_pack(pk)
    assert pump(lambda: page.engine.tree and page.engine.exact and page.engine.registry.states), "game data did not load"
    page.open_file(fn); page.check_current()
    d = page.tabs.currentWidget().diags
    assert [(x[0], x[3]) for x in d] == [(0, "error"), (3, "error")], d
    assert fn.read_text().split("\n")[3][d[1][1]:d[1][2]] == "banana", d
    shot(w, "editor")
    page.open_file(rec); page.check_current()
    d = page.tabs.currentWidget().diags
    assert len(d) == 1 and d[0][0] == 3 and "stone" in d[0][4], d
    shot(w, "editor-json")


def colours():
    page.open_file(fn)
    tab = page.tabs.currentWidget()
    c = tab.edit.textCursor(); c.setPosition(tab.edit.toPlainText().index("#FF8800") + 3); tab.edit.setTextCursor(c)
    page.open_colors()
    d = page.findChildren(ColorDialog)[-1]
    assert d.value == 0xFF8800 and d.rows["text"].text() == 'color:"#FF8800"' and d.rows["leather"].text() == "dyed_color=16746496"
    assert d.rows["item"].text() == "give @s leather_chestplate[dyed_color=16746496]"
    shot(d, "colours")
    d.sliders[0].setValue(0); assert d.rows["hex"].text() == "#008800" and d.code.text() == "#008800"
    d.code.setText("255"); d.typed("255"); assert d.value == 255 and d.code.text() == "255"
    d.typed("nope"); assert d.value == 255 and d.say.text()
    d.put(d.rows["hex"].text())
    assert 'color:"#0000FF"' in tab.edit.toPlainText(), "Insert replaces the colour under the cursor"
    for n in ("red", "yellow", "yellow"):
        d.add_dye(n)
    assert d.value != 255 and d.mixed == ["red", "yellow", "yellow"]
    for i in range(12):
        d.add_dye("blue")
    assert len(d.mixed) == 8
    d.findChild(QTabWidget).setCurrentIndex(1); shot(d, "dyes")
    d.clear_mix(); assert not d.mixed
    d.g_text.setText("Fogo <x>"); d.g_mid.setText("gold"); assert json.loads(d.g_out.text())[1]["color"] == "#FF5555"
    d.findChild(QTabWidget).setCurrentIndex(2); shot(d, "gradient")
    d.g_from.setText("zzz"); assert d.g_out.text() == ""
    d.close()
    page.open_file(rec); page.open_colors()
    d = page.findChildren(ColorDialog)[-1]
    assert d.rows["text"].text().startswith('"color":') and d.rows["leather"].text().startswith('"minecraft:dyed_color":'); d.close()


def tellraw():
    t = TellrawDialog(page, lambda c: None, 129); t.color.setCurrentText("#ff8800"); t.click.setText("/x")
    assert '"color":"#ff8800"' in t.build() and "click_event" in t.build()


step("checker in functions and JSON", editor)
step("colour tool", colours)
step("tellraw with HEX", tellraw)
print("FAILED:", fails, flush=True)
os._exit(bool(fails))
