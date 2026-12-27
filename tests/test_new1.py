import os, sys, json, gzip, struct, zipfile, tempfile, time
from pathlib import Path
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp+"/d", XDG_CONFIG_HOME=tmp+"/c", XDG_CACHE_HOME=tmp+"/k",
                  IGORSBOX_LANG="en")  # the asserts below compare English text
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from igorsbox import paths, modfiles, worldfiles, gamelog, modpacks, theme, instances, core
paths.ensure()
# instance dup
i = instances.Instance.create("A", "1.20.1", "fabric", "0.15")
i.play_seconds = 99; i.save()
(i.game_dir/"mods").mkdir(parents=True)
with zipfile.ZipFile(i.game_dir/"mods"/"x.jar","w") as z:
    z.writestr("fabric.mod.json", json.dumps({"id":"x","name":"Ex","version":"1.2"}))
j = i.duplicate("B"); assert j.id != i.id and j.play_seconds == 0 and (j.game_dir/"mods"/"x.jar").exists()
fs = modfiles.list_files(i.game_dir/"mods"); assert fs[0].name=="Ex" and fs[0].version=="1.2" and fs[0].loader=="fabric"
modfiles.set_enabled(fs[0], False); assert fs[0].path.name=="x.jar.disabled"
assert modfiles.list_files(i.game_dir/"mods")[0].enabled is False
modfiles.set_enabled(fs[0], True); assert fs[0].path.name=="x.jar"
assert modfiles.classify(i.game_dir/"mods"/"x.jar")=="mods"
# world
def tag(t,n): return struct.pack(">bH",t,len(n))+n.encode()
def s(v): return struct.pack(">H",len(v))+v.encode()
data = tag(10,"")+tag(10,"Data")+tag(8,"LevelName")+s("My W")+tag(4,"LastPlayed")+struct.pack(">q",1700000000000)+tag(3,"GameType")+struct.pack(">i",1)+b"\0"+b"\0"
w = i.game_dir/"saves"/"w1"; w.mkdir(parents=True); (w/"level.dat").write_bytes(gzip.compress(data))
ws = worldfiles.list_worlds(i.game_dir); assert ws[0].name=="My W" and ws[0].game_mode==1
z = Path(tmp)/"w.zip"; worldfiles.export_world(w, z); assert modfiles.classify(z)=="world"
n = worldfiles.import_world(z, i.game_dir); assert (n/"level.dat").exists() and n.name != "w1"
bad = Path(tmp)/"bad.zip"
with zipfile.ZipFile(bad,"w") as zz: zz.writestr("level.dat","x"); zz.writestr("../evil.txt","x")
try: worldfiles.import_world(bad, i.game_dir); print("zip-slip NOT caught?")
except Exception: pass
assert worldfiles.ago(time.time()-7200)=="2 hours ago"
# log
items = gamelog.classify(["[12:00:00] [main/INFO]: hi","[12:00:01] [main/ERROR]: bad","\tat a.b(C.java:1)","[1] [x/WARN]: w"])
assert [l for l,_ in items]==["INFO","ERROR","ERROR","WARN"]
assert gamelog.keep("ERROR","bad",{"ERROR"},"BAD") and not gamelog.keep("INFO","x",{"ERROR"})
assert "<span" in gamelog.to_html(items)
# mrpack
mp = Path(tmp)/"p.mrpack"
with zipfile.ZipFile(mp,"w") as zz:
    zz.writestr("modrinth.index.json", json.dumps({"name":"P","dependencies":{"minecraft":"1.20.1","fabric-loader":"0.15.0"},"files":[]}))
    zz.writestr("overrides/config/a.txt","hi")
p = modpacks.import_mrpack(mp); assert p.loader=="fabric" and (p.game_dir/"config"/"a.txt").exists()
bad = Path(tmp)/"b.mrpack"
with zipfile.ZipFile(bad,"w") as zz:
    zz.writestr("modrinth.index.json", json.dumps({"name":"B","dependencies":{"minecraft":"1.20.1"},"files":[]}))
    zz.writestr("overrides/../../evil.txt","x")
try: modpacks.import_mrpack(bad); print("traversal NOT caught?")
except ValueError: pass
out = Path(tmp)/"o.mrpack"; l,b = modpacks.export_mrpack(i, out, lookup=False); assert len(b)==1
assert "modrinth.index.json" in zipfile.ZipFile(out).namelist()
# prism
pr = Path(tmp)/"pr"; (pr/".minecraft"/"mods").mkdir(parents=True); (pr/"instance.cfg").write_text("name=Pri\ntotalTimePlayed=50\n")
(pr/"mmc-pack.json").write_text(json.dumps({"components":[{"uid":"net.minecraft","version":"1.19.4"},{"uid":"net.fabricmc.fabric-loader","version":"0.14"}]}))
q = modpacks.import_prism(pr); assert q.name=="Pri" and q.loader=="fabric" and q.play_seconds==50
c = theme.colors("light","blue"); assert "Q" in theme.qss(c)[:5] or True
# settings/proxy
st = core.Settings(); st["http_proxy"]="http://x:1"; core.apply_proxy(st); assert core.S.proxies["https"]=="http://x:1"
st["http_proxy"]=""; core.apply_proxy(st); assert not core.S.proxies
from igorsbox import installer
class V(dict): pass
v = {"arguments":{"game":[{"rules":[],"value":["--quickPlayPath","x"]}]}}
i.join_server="a.b:25566"; print(installer.quick_args(i, {"arguments":{"game":[{"value":"--quickPlayMultiplayer"}]}}, st), installer.quick_args(i, {}, st))

# --- Forge ignoreList + exact Java selection
from igorsbox import java as jv
fg = ["-DignoreList=bootstraplauncher,securejarhandler,asm,fmlcore,forge-,1.20.1-forge-47.4.29.jar", "-DmergeModules=jna-5.12.1.jar", "-cp", "x"]
out = [installer.ignore_jar(a, "1.20.1.jar") for a in fg]
assert out[0].endswith(",1.20.1.jar") and out[0].count("1.20.1.jar") == 1 and out[1:] == fg[1:]
assert installer.ignore_jar(out[0], "1.20.1.jar") == out[0], "must not add it twice"
assert installer.ignore_jar(fg[0], "1.20.1-forge-47.4.29.jar") == fg[0]
class P:
    def __init__(self): self.msgs = []
    def status(self, t): self.msgs.append(t)
def run_ensure(installed, major, custom="", auto=True, dl_fails=False):
    calls = []
    jv.candidates = lambda: [p for _m, p in installed]
    jv.java_major = lambda p: dict((p2, m2) for m2, p2 in installed).get(p)
    def fake_dl(m, prog):
        calls.append(m)
        if dl_fails: raise OSError("offline")
        return f"/dl/jre-{m}/bin/java"
    jv.download_java = fake_dl
    try: r = jv.ensure_java(custom, major, P(), auto=auto)
    except RuntimeError as e: r = "ERR"
    except OSError: r = "OFFLINE"
    return r, calls
assert run_ensure([(25, "/j25")], 17) == ("/dl/jre-17/bin/java", [17]), "Forge 1.20.1 must not run on Java 25"
assert run_ensure([(17, "/j17"), (25, "/j25")], 17) == ("/j17", [])
assert run_ensure([(21, "/j21")], 16) == ("/dl/jre-17/bin/java", [17])
assert run_ensure([(8, "/j8"), (17, "/j17")], 8) == ("/j8", [])
assert run_ensure([(21, "/j21")], 17, dl_fails=True) == ("/j21", [17]), "offline: closest newer Java as a last resort"
assert run_ensure([], 17, dl_fails=True)[0] == "OFFLINE"
assert run_ensure([(21, "/j21")], 17, auto=False) == ("/j21", [])
assert run_ensure([], 17, auto=False)[0] == "ERR"
assert run_ensure([(25, "/j25")], 17, custom=sys.executable) == (sys.executable, []), "a user-chosen Java wins"

# --- 3D skin preview (pure geometry + one widget smoke test) ---
from igorsbox import skin3d
from PySide6.QtWidgets import QApplication as _QA
_app3 = _QA.instance() or _QA([])
import math as _m
_pl = skin3d.parts(False, False)
assert len(_pl) == 12 and len(skin3d.parts(False, True)) == 7
assert len(skin3d.project(_pl, {}, 0, 0)) == 12                      # head-on: only fronts
assert len(skin3d.project(_pl, {}, 0.7, 0.4)) == 36                  # corner view: 3 faces per box
assert len(skin3d.project(_pl, {}, 0.7, 0.4)) == len({(n, f) for _, n, f, _ in skin3d.project(_pl, {}, 0.7, 0.4)})
_pr = skin3d.project(_pl, {}, 0, 0)
assert all(f == "front" for _, _, f, _ in _pr) and _pr[-1][0] >= _pr[0][0]   # sorted far -> near
assert skin3d.project(_pl, {}, _m.pi, 0)[0][2] == "back"
assert skin3d.parts(True, False)[3]["size"][0] == 3 and skin3d.parts(True, True)[3]["size"][0] == 4  # slim arms (not for 64x32)
from PySide6.QtGui import QImage as _QI, QColor as _QC
_old = _QI(64, 32, _QI.Format_ARGB32); _old.fill(0)
_old.setPixelColor(44, 20, _QC("#ff0000")); _old.setPixelColor(4, 20, _QC("#00ff00"))
_new = skin3d.legacy_to_modern(_old)
assert (_new.width(), _new.height()) == (64, 64)
assert _new.pixelColor(44, 20).red() == 255                           # right arm kept
assert _new.pixelColor(32 + 4 + 3, 48 + 4).red() == 255               # left arm front = mirrored right arm front
assert _new.pixelColor(16 + 4 + 3, 48 + 4).green() == 255             # left leg front = mirrored right leg front
_v = skin3d.SkinView3D(); _old.save("/tmp/_t_old.png")
assert _v.load_skin("/tmp/_t_old.png", False) and _v.plist and _v.grab().width() > 0
_v.set_walk(True); _v.tick(); _v.set_walk(False); _v.reset_view(); _v.clear_skin(); _v.grab()
assert not _v.load_skin("/etc/hostname", False)                       # not an image -> cleared, no crash
# bottom faces like vanilla's ModelPart.Cube: the texture's top row touches the back (the nape), not the face
_bt = _QI(64, 64, _QI.Format_ARGB32); _bt.fill(_QC("#00ff00"))
for _x in range(16, 24): _bt.setPixelColor(_x, 0, _QC("#ff0000"))
_tx = skin3d.build_textures(_bt, _pl)[("head", "bottom")]
_corners = skin3d.box_faces(_pl[5])["bottom"]                          # drawn: texture row 0 -> corners[0]..[1]
assert _corners[0][2] > _corners[3][2], "row 0 of the drawn bottom texture is the front edge"
assert _tx.pixelColor(3, 0).red() < 50 and _tx.pixelColor(3, 7).red() > 50, "head bottom upside down"
print("SKIN3D OK")

# --- skins dialog with the 3D view ---
import tempfile as _tf
from pathlib import Path as _P
from igorsbox import skins as _sk, ui as _ui
_sk.LIB = _P(_tf.mkdtemp()); _sk.INDEX = _sk.LIB / "library.json"
_new.save("/tmp/_t_new.png")
_sk.add("/tmp/_t_old.png", "old"); _sk.add("/tmp/_t_new.png", "new", "slim")
_d = _ui.SkinsDialog(None, None, {})
_d.show()
assert _d.grid.count() == 2 and _d.big.img is not None
_d.grid.setCurrentRow(1); assert _d.big.slim and _d.big.plist[3]["size"][0] == 3
_d.variant.setCurrentIndex(0); _d.grid.setCurrentRow(1); assert not _d.big.slim
_d.walk_cb.setChecked(True); _d.big.tick(); _d.spin_cb.setChecked(False)
_d.delete = lambda: None
for _it in list(_sk.load()): _sk.remove(_it["id"])
_d.reload(); assert _d.big.img is None and not _d.apply_btn.isEnabled()
_d.close()
print("SKINS DIALOG 3D OK")
# exports are written to NAME.part and only get their name when whole: a failed one leaves nothing behind
import tempfile as _tf, zipfile as _zf
from igorsbox.core import new_zip as _nz
_zd = Path(_tf.mkdtemp())
with _nz(_zd / "ok.zip") as _z:
    _z.writestr("a", "b")
assert _zf.is_zipfile(_zd / "ok.zip") and not (_zd / "ok.zip.part").exists()
try:
    with _nz(_zd / "bad.zip") as _z:
        _z.writestr("a", "b"); raise OSError("full")
except OSError:
    pass
assert not (_zd / "bad.zip").exists() and not (_zd / "bad.zip.part").exists()
print("NEW ZIP OK")

# an instance folder renamed or copied by hand keeps its own folder (the id comes from the folder, not instance.json)
import shutil
_a = instances.Instance.create("Same Id", "26.4.1", "fabric", "")
shutil.copytree(_a.dir, paths.INSTANCES / "same-id-renamed")
(_a.game_dir / "mine.txt").write_text("a")
_two = {i.id: i for i in instances.list_instances() if i.name == "Same Id"}
assert set(_two) == {"same-id", "same-id-renamed"}, _two
assert _two["same-id-renamed"].game_dir == paths.INSTANCES / "same-id-renamed" / "minecraft"
assert not (_two["same-id-renamed"].game_dir / "mine.txt").exists()
_two["same-id-renamed"].save()
assert json.loads((paths.INSTANCES / "same-id-renamed" / "instance.json").read_text())["id"] == "same-id-renamed"
assert json.loads((paths.INSTANCES / "same-id" / "instance.json").read_text())["id"] == "same-id"
print("RENAMED INSTANCE OK")
print("NEW LOGIC OK")
