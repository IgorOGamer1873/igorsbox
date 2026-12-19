"""2.7.0 windows: Modrinth (real) and CurseForge (fake server) in one window, the key in Settings, the new loaders in the lists. SHOTS=folder saves pictures. CHECKER_HOME: folder with game data."""
import json, os, shutil, sys, tempfile, time, traceback
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QTabWidget
app, said = QApplication(sys.argv), []
for n in ("information", "warning", "critical", "question"):
    setattr(QMessageBox, n, staticmethod(lambda *a, n=n, **k: (said.append((n, a[2])), QMessageBox.Yes)[1]))
from igorsbox import cmdtree, completions, core, paths, ui, updates
paths.ensure(); ui.init()
updates.latest = lambda: {"version": "0.1", "url": "", "notes": "", "asset": None}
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


sys.path.insert(0, str(Path(__file__).resolve().parent))
import cf_fake as F
from igorsbox import curseforge, sources
real_get = core.S.get
core.S.get = lambda url, **k: F.get(url, **k) if any(d in url for d in ("curseforge.com", "forgecdn.net", "elsewhere.net")) else real_get(url, **k)
opened = []; QDesktopServices.openUrl = staticmethod(lambda u: opened.append(u.toString()))
inst = Instance.create("Neo", "1.20.1", "neoforge", "1.20.1-47.1.106")
w = ui.MainWindow(); w.show(); w.refresh(); w.list.setCurrentRow(0)


def search():
    from igorsbox.ui_settings import SettingsDialog
    d = ui.ModsDialog(w, inst, "mod"); d.show()
    assert pump(lambda: d.list.count() > 5), d.status.text(); shot(d, "modrinth")
    assert d.page.isEnabled() and d.page_of(d.hits[0]).startswith("https://modrinth.com/project/")
    d.site.setCurrentIndex(1); assert pump(lambda: d.setkey.isVisible()), d.status.text()
    assert not d.hits and not d.install.isEnabled() and not d.page.isEnabled(); shot(d, "nokey")

    def settings(self):
        self.show(); pump(limit=0.1); assert self.cf.isVisible() and self.cf.echoMode() == self.cf.EchoMode.Password
        shot(self, "settings"); self.cf.setText("  good-key "); self.accept(); return True
    SettingsDialog.exec = settings
    d.setkey.click(); assert pump(lambda: d.list.count() == 3), d.status.text()
    assert core.Settings()["curseforge_key"] == "good-key" and not d.setkey.isVisible(); shot(d, "curseforge")
    assert "&lt;b&gt;" in d.detail.text(), "text from the site is shown as text"
    for key, word in (("new-key", "Project ID"), ("bad", "console.curseforge.com")):
        w.settings["curseforge_key"] = key; d.do_search(); assert pump(lambda: word in d.detail.text()), d.detail.text()
        assert d.setkey.isVisible() == (key == "bad"); shot(d, "key_" + key)
    d.site.setCurrentIndex(1); w.settings["curseforge_key"] = "new-key"; d.q.setText("1"); d.do_search(); assert pump(lambda: len(d.hits) == 1), d.status.text()
    w.settings["curseforge_key"] = "good-key"; d.q.clear(); d.do_search(); assert pump(lambda: len(d.hits) == 3)
    row = next(i for i, h in enumerate(d.hits) if h["title"] == "Closed"); d.list.setCurrentRow(row)
    assert not d.install.isEnabled() and "⚠" in d.detail.text(); shot(d, "blocked"); d.page.click(); assert opened[-1].endswith("/m3")
    n = len(opened); d.list.setCurrentRow(next(i for i, h in enumerate(d.hits) if h["title"] == "Big")); d.install.click()
    assert pump(lambda: len(opened) > n), d.status.text()
    assert opened[-1].endswith("/m3/files/30") and "big-new.jar" in d.status.text() and "Gone" in d.status.text() and "Closed" in said[-1][1], (d.status.text(), said[-1:])
    assert (inst.game_dir / "mods/lib.jar").exists(); shot(d, "installed")
    # a slow answer of the other site must not replace the list
    d.site.setCurrentIndex(0); d.site.setCurrentIndex(1); pump(limit=4); assert [h["title"] for h in d.hits] == ["NeoOnly", "Big", "Closed"], d.hits[:2]
    d.close()


def lists():
    d = ui.NewInstanceDialog(w); d.show(); assert pump(lambda: d.tree.topLevelItemCount() > 0)
    for k, mc in (("neoforge", "1.20.1"), ("legacy-fabric", "1.8.9"), ("forge", "1.7.10")):
        d.loader.setCurrentIndex(d.loader.findData(k)); assert pump(lambda: d.supported and "1.21" not in (d.supported if k == "legacy-fabric" else ()))
        d.search.setText(mc); it = next(d.tree.topLevelItem(i) for i in range(d.tree.topLevelItemCount()) if d.tree.topLevelItem(i).text(0) == mc)
        d.tree.setCurrentItem(it); assert pump(lambda: d.lver.currentData()), k; shot(d, "new_" + k); d.search.setText("")
    d.close()
    from igorsbox.ui_servers import NewServerDialog
    v = NewServerDialog(w.sv, []); v.show(); assert pump(lambda: v.mc.count() > 0)
    for k, mc in (("neoforge", "1.20.1"), ("legacy-fabric", "1.8.9")):
        v.kind.setCurrentIndex(v.kind.findData(k)); assert pump(lambda: v.mc.findText(mc) >= 0), k
        v.mc.setCurrentIndex(v.mc.findText(mc)); assert pump(lambda: v.loader.currentData()), k


step("search: Modrinth, CurseForge without and with a key, blocked mods", search)
step("the new loaders are in the lists", lists)
print("FAILED:", fails, flush=True)
os._exit(bool(fails))
