import os, sys, tempfile, json, zipfile
os.environ["QT_QPA_PLATFORM"]="offscreen"
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp+"/d", XDG_CONFIG_HOME=tmp+"/c", XDG_CACHE_HOME=tmp+"/k")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)
from igorsbox import paths, ui, instances, core
paths.ensure(); ui.init()
theme = sys.argv[1] if len(sys.argv) > 1 else "dark"
st = core.Settings(); st["theme"] = theme; st.save()
ui.apply_theme(app, st)
i = instances.Instance.create("Survival 1.21", "1.21", "fabric", "0.16"); j = instances.Instance.create("Vanilla", "1.20.1", "vanilla", "")
(i.game_dir/"mods").mkdir(parents=True, exist_ok=True)
for n in ("sodium","lithium","iris"):
    with zipfile.ZipFile(i.game_dir/"mods"/f"{n}.jar","w") as z: z.writestr("fabric.mod.json", json.dumps({"id":n,"name":n.capitalize(),"version":"1.0.0"}))
(i.game_dir/"logs").mkdir(); (i.game_dir/"logs"/"latest.log").write_text("[12:00:00] [main/INFO]: Loading\n[12:00:01] [main/WARN]: slow\n[12:00:02] [main/ERROR]: boom\n\tat a.b(C.java:1)\n")
w = ui.MainWindow(); w.resize(1100, 700); w.show(); w.show_page(1); w.list.setCurrentRow(0)
def shot(widget, name): widget.grab().save(f"/tmp/shot_{theme}_{name}.png")
shot(w, "launcher"); w.show_page(0); shot(w, "home")
w.manage_instance(); iw = w.instance_windows[0]; iw.resize(960, 600); shot(iw, "instance")
iw.go("log"); iw.logtab.source.setCurrentIndex(1); shot(iw, "log")
iw.go("settings"); shot(iw, "isettings")
from igorsbox.ui_settings import SettingsDialog
d = SettingsDialog(w, st); d.show(); shot(d, "settings")
from igorsbox import servers
s = servers.create("My server", "paper", "1.21", "", 25565, 2048)
w.show_page(3); w.sv.refresh(s.id); w.sv.tabs.setCurrentIndex(0); w.resize(1100,700); shot(w, "server")
w.sv.tabs.setCurrentIndex(w.sv.tabs.count()-2); shot(w, "server_backups")
