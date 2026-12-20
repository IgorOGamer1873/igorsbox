"""2.6.1 windows: version of an instance (real Mojang/Fabric/Modrinth data) and the new editor shortcuts, with real key presses. SHOTS=folder saves pictures. CHECKER_HOME: folder with game data."""
import json, os, shutil, sys, tempfile, time, traceback
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QTabWidget
app, said = QApplication(sys.argv), []
for n in ("information", "warning", "critical", "question"):
    setattr(QMessageBox, n, staticmethod(lambda *a, n=n, **k: (said.append((n, a[2])), QMessageBox.Yes)[1]))
from igorsbox import cmdtree, completions, core, paths, ui, updates
paths.ensure(); ui.init()
if os.environ.get("CHECKER_HOME"):
    shutil.copytree(Path(os.environ["CHECKER_HOME"]) / "k" / "igorsbox" / "mcdata", cmdtree.DIR, dirs_exist_ok=True)
updates.latest = lambda: {"version": "0.1", "url": "", "notes": "", "asset": None}
from igorsbox import instversion as iv, ui_instversion as UV
from igorsbox.instances import Instance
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


inst = Instance.create("Survival", "1.21.1", "fabric", "0.16.5")
(inst.game_dir / "saves/W").mkdir(parents=True); (inst.game_dir / "saves/W/level.dat").write_text("old"); (inst.game_dir / "mods").mkdir()
# a real mod (Modrinth knows its hash) and one nobody knows
ver = next(v for v in core.get_json('https://api.modrinth.com/v2/project/fabric-api/version?game_versions=["1.21.1"]&loaders=["fabric"]'))
f = ver["files"][0]; core.download(f["url"], inst.game_dir / "mods" / f["filename"]); (inst.game_dir / "mods/mine.jar").write_bytes(b"mine")
w = ui.MainWindow(); w.show(); w.resize(1200, 760); w.refresh(); w.list.setCurrentRow(0)
now = lambda: next(i for i in w.instances if i.id == inst.id)


def drive(target, with_backup, name=""):
    """Answers the two windows like a person would."""
    def pick(self):
        self.show(); assert pump(lambda: self.tree.topLevelItemCount() and (self.loader.currentData() == "vanilla" or self.supported)), self.status.text()
        assert self.loader.currentData() == now().loader and not self.name.isVisible()
        it = next(self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount()) if self.tree.topLevelItem(i).text(0) == target)
        self.tree.setCurrentItem(it); assert pump(lambda: self.lver.currentData()); shot(self, name + "pick"); self.accept(); return bool(self.data)

    def confirm(self):
        self.show(); assert pump(lambda: self.yes.isEnabled()), self.view.toPlainText(); shot(self, name + "confirm"); texts.append(self.view.toPlainText())
        {True: self.yes.click, False: self.no.click, None: self.reject}[with_backup](); return self.choice is not None

    UV.PickVersionDialog.exec, UV.ConfirmChangeDialog.exec = pick, confirm
    UV.change_version(w)


texts = []


def version():
    names = lambda: sorted(p.name for p in (inst.game_dir / "mods").iterdir())
    n0 = names()
    drive("1.21.4", None); assert now().mc == "1.21.1" and names() == n0
    win = __import__("igorsbox.ui_instance", fromlist=["x"]).InstanceWindow(w, now(), "settings"); w.instance_windows.append(win); win.show(); shot(win, "settings")
    win.notes.text.setPlainText("my note")
    drive("1.21.4", True, "up_")
    assert now().mc == "1.21.4" and now().loader == "fabric" and now().notes == "my note" and not win.isVisible(), said
    assert "mine.jar.disabled" in names() and names() != n0 and not (inst.game_dir / "mods" / f["filename"]).exists(), names()
    assert len(iv.list_backups(now())) == 1
    n = len(said); drive("1.21.1", False, "down_"); assert "⚠" in texts[-1] and "⚠" not in texts[-2], texts
    assert said[n][0] == "warning" and now().mc == "1.21.1" and len(iv.list_backups(now())) == 1, said[n:]
    UV.GoBackDialog.exec = lambda self: (self.show(), shot(self, "back"), self.take(), bool(self.chosen))[-1]
    UV.go_back(w); assert now().mc == "1.21.1" and names() == n0 and len(iv.list_backups(now())) == 2, (names(), said[-3:])
    w.is_running = lambda i: True; n = len(said); UV.change_version(w); assert len(said) == n + 1 and now().mc == "1.21.1"; del w.is_running


def real_launch():
    """The game files of the new version really install (no game is opened)."""
    from igorsbox import installer
    i = now(); iv.change(i, "1.21.4", "fabric", "0.16.9", core.Progress(), False)
    vid = installer.ensure_loader(i, "", core.Progress()); assert "1.21.4" in vid and now().id == inst.id
    assert installer.merged(vid)["_jar"] == "1.21.4" and i.version_id == vid


step("change the version: cancel, with backup, without, go back, running game", version)
step("the loader of the new version installs", real_launch)

pk = Path(tmp) / "pack"
for p, t in {"data/demo/function/main.mcfunction": "say 1\nfunction demo:sub/other\nkill @e[tpye=zombie]\nsay 2\nsetblok 1 2 3\n", "data/demo/function/sub/other.mcfunction": "say x\n",
             "pack.mcmeta": json.dumps({"pack": {"min_format": 129, "max_format": 129, "description": "x"}})}.items():
    (pk / p).parent.mkdir(parents=True, exist_ok=True); (pk / p).write_text(t)
w.show_page(2); page = w.dp; main, other = pk / "data/demo/function/main.mcfunction", pk / "data/demo/function/sub/other.mcfunction"


def keys():
    page.open_pack(pk); assert pump(lambda: page.engine.tree and page.engine.exact)
    page.open_file(main); w.activateWindow(); ed = page.tabs.currentWidget().edit; ed.setFocus(); pump(limit=0.2)
    at = lambda: (page.tabs.currentWidget().path.name, page.tabs.currentWidget().edit.textCursor().blockNumber())

    def press(k, mod=Qt.NoModifier):
        QTest.keyClick(app.focusWidget() or page.tabs.currentWidget().edit, k, mod); pump(limit=0.05)

    C, S, A = Qt.ControlModifier, Qt.ShiftModifier, Qt.AltModifier
    press(Qt.Key_F8); assert at() == ("main.mcfunction", 2), (at(), page.tabs.currentWidget().diags)
    press(Qt.Key_F8); assert at()[1] == 4
    press(Qt.Key_F8); assert at()[1] == 2, "goes around"
    press(Qt.Key_F8, S); assert at()[1] == 4
    c = ed.textCursor(); c.setPosition(ed.document().findBlockByNumber(1).position() + 14); ed.setTextCursor(c)
    press(Qt.Key_F12); assert at()[0] == "other.mcfunction"
    press(Qt.Key_W, C); assert at()[0] == "main.mcfunction"
    press(Qt.Key_T, C | S); assert at()[0] == "other.mcfunction"
    size = int(w.settings["editor_font_size"]); cur = page.tabs.currentWidget().edit
    press(Qt.Key_Plus, C); press(Qt.Key_Equal, C); assert w.settings["editor_font_size"] == size + 2 == cur.font().pointSize()
    press(Qt.Key_Minus, C); assert cur.font().pointSize() == size + 1
    press(Qt.Key_0, C); assert cur.font().pointSize() == core.DEFAULTS["editor_font_size"] == int(core.Settings()["editor_font_size"])
    from igorsbox import ui_datapacks as D, ui_dpextra as X

    def quick(self):
        self.show(); self.q.setText("main demo"); shot(self, "quick"); QTest.keyClick(self.q, Qt.Key_Return); w.activateWindow(); pump(limit=0.1); return bool(self.chosen)
    X.QuickOpenDialog.exec = quick; press(Qt.Key_P, C); assert at()[0] == "main.mcfunction"
    opened = []; page.open_creator = opened.append
    for n in range(5):
        press(Qt.Key_1 + n, A)
    assert opened == list(__import__("igorsbox.ui_dpcreators", fromlist=["x"]).CREATORS), opened
    called = []; D.QDesktopServices.openUrl = lambda u: called.append(u); press(Qt.Key_R, C | S); assert len(called) == 1
    class Fake:
        def __init__(self, *a): called.append("new")
        def exec(self): return False
    D.NewPackDialog = Fake; press(Qt.Key_D, C | S); assert called[-1] == "new"
    ed = page.tabs.currentWidget().edit; ed.setFocus(); ed.insertPlainText("x"); press(Qt.Key_S, C); assert "x" in main.read_text() and not page.tabs.currentWidget().modified
    got = []
    for a in page.search_actions:
        if a.shortcut().toString():
            a.triggered.disconnect(); a.triggered.connect(lambda _=0, k=a.shortcut().toString(): got.append(k))
    for k, m in ((Qt.Key_N, C), (Qt.Key_F5, Qt.NoModifier), (Qt.Key_F6, Qt.NoModifier), (Qt.Key_I, C | S)):
        press(k, m)
    assert got == ["Ctrl+N", "F5", "F6", "Ctrl+Shift+I"], got
    al = [x.key().toString() for x in page.findChildren(QShortcut)] + [q.toString() for a in set(page.findChildren(__import__("PySide6.QtGui", fromlist=["QAction"]).QAction)) for q in a.shortcuts()]
    mine = [k for k in al if k and k != "Esc"]; mine.remove("F2")  # one in the file list, another in the open file: test_ui_v32 presses both
    assert len(mine) == len(set(mine)), sorted(k for k in mine if mine.count(k) > 1)
    assert "Del" in mine and "" not in [x.key().toString() for x in page.findChildren(QShortcut)], mine
    h = D.HelpDialog(page); h.show(); shot(h, "help"); shot(w, "editor")


def other_pages():
    got = []; w.add_instance = lambda *a: got.append("instance")
    assert w.sv.findChildren(QShortcut) is not None
    for a in w.sv.acts.values():
        if a.shortcut().toString():
            a.triggered.disconnect(); a.triggered.connect(lambda _=0, k=a.shortcut().toString(): got.append("server " + k))
    w.activateWindow()
    for n, focus in ((1, w.list), (3, w.sv.list)):
        w.show_page(n); focus.setFocus(); pump(limit=0.1)
        for k, m in ((Qt.Key_N, Qt.ControlModifier), (Qt.Key_F5, Qt.NoModifier), (Qt.Key_F5, Qt.ShiftModifier)):
            QTest.keyClick(app.focusWidget(), k, m); pump(limit=0.05)
    assert got == ["instance", "server Ctrl+N", "server F5", "server Shift+F5"], got


step("editor shortcuts", keys)
step("Ctrl+N in the launcher, Ctrl+N / F5 / Shift+F5 in the servers", other_pages)
print("FAILED:", fails, flush=True)
os._exit(bool(fails))
