"""Apps shown inside Igor's Box (X11). Needs an X server: xvfb-run -a python3 tests/test_embed.py"""
import os, sys, json, tempfile, time, traceback
tmp = tempfile.mkdtemp()
os.environ.update(QT_QPA_PLATFORM="xcb", HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k",
                  IGORSBOX_LANG=os.environ.get("IGORSBOX_LANG", "en"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pathlib import Path
from PySide6.QtWidgets import QApplication, QMessageBox
app = QApplication(sys.argv)
for n in ("information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.Ok))
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
from igorsbox import paths, ui, apps, xembed
from igorsbox.i18n import _tr
paths.ensure(); ui.init()
fails = []
def step(name, fn):
    try: fn(); print("ok  ", name)
    except Exception: fails.append(name); print("FAIL", name); traceback.print_exc()
def wait(cond, secs=15):
    end = time.time() + secs
    while time.time() < end and not cond():
        app.processEvents(); time.sleep(0.05)
    return cond()

assert app.platformName() == "xcb"
ok, why = xembed.available(); assert ok, why
# a tiny X11 app that stays open until its window is closed
client = Path(tmp) / "client.py"
client.write_text("import sys\nfrom PySide6.QtWidgets import QApplication, QLabel\napp = QApplication(sys.argv)\n"
                  "l = QLabel('EmbedMe'); l.setWindowTitle('EmbedMe'); l.resize(320, 200); l.show()\napp.exec()\n")
ud = apps.user_apps_dir(); ud.mkdir(parents=True, exist_ok=True)
(ud / "embedme.desktop").write_text(f"[Desktop Entry]\nType=Application\nName=EmbedMe\nExec={sys.executable} {client} %U\n")
(ud / "nowindow.desktop").write_text("[Desktop Entry]\nType=Application\nName=NoWindow\nExec=sleep 60\n")
w = ui.MainWindow(); w.show(); w.show_page(4); app.processEvents()
pg = w.apps
def pick(name):
    pg.load(); assert wait(lambda: any(a.name == name for a in pg.all))
    pg.search.setText(name); assert pg.rows and pg.rows[0].name == name; pg.list.setCurrentRow(0)

def parents_of(wid):
    out, cur = [], xembed.display.Display()
    d = cur
    win = d.create_resource_object("window", wid)
    while True:
        p = win.query_tree().parent
        if not p or p.id == d.screen().root.id: break
        out.append(p.id); win = p
    d.close(); return out

def embed_test():
    pick("EmbedMe")
    it = pg.run_embedded()
    assert it is not None and it.gui
    assert wait(lambda: it.container is not None), it.log
    assert it.wid and it.wid in pg.embedded_ids
    chain = parents_of(it.wid)
    assert int(it.container.winId()) in chain or int(w.winId()) in chain, (chain, int(w.winId()))
    assert pg.stack.currentWidget() is it.container and pg.tabs.currentIndex() == 2
    pg.toggle_log(); assert pg.stack.currentWidget() is pg.run_log and _tr("Window found and placed inside Igor's Box.") in pg.run_log.toPlainText()
    pg.toggle_log(); assert pg.stack.currentWidget() is it.container
    # Stop #1 asks the window to close politely; the client quits by itself
    pg.stop_run()
    assert wait(lambda: it.code is not None), "app did not close after WM_DELETE_WINDOW"
    assert it.container is None and it.wid not in pg.embedded_ids
    pg.clear_runs(); assert not pg.runs
step("embed an X11 app inside the window, toggle output, close politely", embed_test)

def second_test():
    # two apps at once get two different windows
    pick("EmbedMe")
    a, b = pg.run_embedded(), pg.run_embedded()
    assert wait(lambda: a.container is not None and b.container is not None), (a.log, b.log)
    assert a.wid != b.wid
    pg.stop_all()
    assert wait(lambda: a.code is not None and b.code is not None)
    pg.clear_runs()
step("two apps at the same time", second_test)

def nowindow_test():
    pick("NoWindow"); pg.embed_timeout = 1.5
    it = pg.run_embedded()
    assert wait(lambda: _tr("No window of this app showed up. It may not support X11, or it opened outside Igor's Box.") in it.log, 6) and it.container is None and pg.stack.currentWidget() is pg.run_log
    it.proc.terminate(); assert wait(lambda: it.code is not None); pg.clear_runs()
step("app without a window: clear message, no crash", nowindow_test)

def env_test():
    e = xembed.child_env(); assert e["GDK_BACKEND"] == "x11" and e["QT_QPA_PLATFORM"] == "xcb" and e["WAYLAND_DISPLAY"] is None
    assert xembed.prepare_argv(["flatpak", "run", "org.x.App"]) == ["flatpak", "run", "--nosocket=wayland", "org.x.App"]
    assert xembed.prepare_argv(["firefox"]) == ["firefox"]
    assert "firefox" in xembed.class_hints(["firefox", "%u"], "org.mozilla.firefox.desktop")
step("environment and flatpak arguments", env_test)

w.close()
print("FAILURES:", len(fails), fails)
sys.exit(1 if fails else 0)
