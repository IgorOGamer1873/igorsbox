"""Logic of 2.6.1: changing the version of an instance (with/without backup, failure, going back) and finding ids in a datapack."""
import os, sys, tempfile, zipfile
from pathlib import Path
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", IGORSBOX_LANG="en")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from igorsbox import core, datapacks as dp, instversion as iv, modfiles, paths
from igorsbox.instances import Instance, list_instances
paths.ensure()
bad, P = [], core.Progress()


def check(ok, name):
    print("ok  " if ok else "FAIL", name)
    if not ok:
        bad.append(name)


def jar(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("fabric.mod.json", '{"id":"%s","name":"%s","version":"1"}' % (text, text))


i = Instance.create("Teste", "1.21.1", "fabric", "0.16.5")
g = i.game_dir
for n in "abc":
    jar(g / f"mods/{n}.jar", n)
(g / "mods/off.jar.disabled").write_bytes(b"off")
for f, t in {"saves/W/level.dat": "w-old", "saves/W/session.lock": "x", "config/a.txt": "cfg", "options.txt": "opt", "logs/latest.log": "log", "resourcepacks/r.zip": "rp"}.items():
    (g / f).parent.mkdir(parents=True, exist_ok=True); (g / f).write_text(t)
i.version_id = "fabric-old"; i.save()
state = lambda: {p.relative_to(g).as_posix(): p.read_bytes() for p in g.rglob("*") if p.is_file()}  # noqa: E731
disk = lambda: next(x for x in list_instances() if x.id == i.id)  # noqa: E731
meta = lambda x: (x.mc, x.loader, x.loader_version, x.version_id)  # noqa: E731
clean = lambda: not (i.dir / ".version-tmp").exists() and not list(i.dir.glob("version-leftovers-*"))  # noqa: E731
s0, m0 = state(), meta(i)
iv.installer.load_version_json = lambda v: {}
fails = False


def fake(url, dst, sha1=None, *a):
    if fails:
        raise IOError("no net")
    Path(dst).write_bytes(b"new " + url.encode())


iv.download = fake
mods = lambda: {m.path.name: m for m in modfiles.list_files(g / "mods")}  # noqa: E731
upd = lambda: {g / "mods/a.jar": {"filename": "a2.jar", "url": "u"}, g / "mods/c.jar": {"filename": "../../c.jar", "url": "c"}}  # noqa: E731

# failures at every stage leave everything exactly as it was
fails = True
for name, setup in (("download", None), ("rename", "ren"), ("save", "save")):
    fails = name == "download"
    real_move, real_set = iv.shutil.move, iv._set
    if setup == "ren":
        iv.shutil.move = lambda a, b: (_ for _ in ()).throw(OSError("busy")) if str(b).endswith("b.jar.disabled") else real_move(a, b)
    if setup == "save":
        iv._set = lambda inst, d: (_ for _ in ()).throw(OSError("full")) if d["mc"] == "26.4.1" else real_set(inst, d)
    try:
        iv.change(i, "26.4.1", "fabric", "0.17", P, True, upd(), [mods()["b.jar"]]); check(False, f"{name} failure raises")
    except OSError:
        check(state() == s0 and meta(i) == meta(disk()) == m0 and not iv.list_backups(i) and clean(), f"{name} failure: the instance is exactly as it was")
    iv.shutil.move, iv._set = real_move, real_set
fails = False

# without backup
r = iv.change(i, "26.4.1", "fabric", "0.17", P, False, upd(), [mods()["b.jar"]])
check(r["backup"] is None and not iv.list_backups(i) and clean(), "without a backup: none is made")
check(meta(disk()) == ("26.4.1", "fabric", "0.17", ""), "version, loader saved and installed id emptied")
check(sorted(mods()) == ["a2.jar", "b.jar.disabled", "c.jar", "off.jar.disabled"], f"mods updated/disabled, names stay inside mods: {sorted(mods())}")
check(not (i.dir / "c.jar").exists() and (g / "saves/W/level.dat").read_text() == "w-old", "worlds untouched, nothing outside the folder")

# with backup and back
s1, m1 = state(), meta(i)
r = iv.change(i, "26.4.1", "vanilla", "", P, True)
b = iv.list_backups(i)
check(len(b) == 1 and b[0][0] == r["backup"] and b[0][1]["loader"] == "fabric", "with a backup: listed with the old version")
names = zipfile.ZipFile(b[0][0] / "backup.zip").namelist()
check("saves/W/level.dat" in names and "options.txt" in names and not any(n.startswith(("logs", "resourcepacks")) or "session.lock" in n for n in names), "backup covers worlds, mods and settings only")
(g / "saves/W/level.dat").write_text("w-new"); (g / "saves/N").mkdir(); (g / "saves/N/level.dat").write_text("n"); (g / "mods/z.jar").write_bytes(b"z"); (g / "logs/latest.log").write_text("log2")
s2, m2 = state(), meta(i)
iv.revert(i, b[0][0], P)
s3 = state()
want = {k: v for k, v in s1.items() if not k.endswith("session.lock")} | {"logs/latest.log": b"log2"}
check(s3 == want and meta(disk()) == m1 and clean(), "go back: exactly the old files and version")
check(len(iv.list_backups(i)) == 2, "go back: what was there became a backup")
iv.revert(i, iv.list_backups(i)[0][0], P)
check({k: v for k, v in state().items()} == {k: v for k, v in s2.items() if not k.endswith("session.lock")} and meta(i) == m2, "going forward again works")

# dangerous zip
evil = iv.list_backups(i)[0][0]
with zipfile.ZipFile(evil / "backup.zip", "a") as z:
    z.writestr("../../../evil.txt", "x")
s4 = state()
try:
    iv.revert(i, evil, P); check(False, "unsafe backup refused")
except ValueError:
    check(state() == s4 and not list(Path(tmp).rglob("evil.txt")) and clean(), "unsafe backup refused, nothing changed")

# failure while putting back
n = len(iv.list_backups(i)); ok_one = iv.list_backups(i)[-1][0]; real_set = iv._set
iv._set = lambda inst, d: (_ for _ in ()).throw(OSError("full"))
try:
    iv.revert(i, ok_one, P); check(False, "failed revert raises")
except OSError:
    check(state() == s4 and clean(), "a failed go-back leaves everything in place")
iv._set = real_set

# the computer died halfway last time: the parked files survive
(i.dir / ".version-tmp/old").mkdir(parents=True); (i.dir / ".version-tmp/old/mod").write_text("only copy")
iv.change(i, "1.21.1", "vanilla", "", P, False)
left = list(i.dir.glob("version-leftovers-*/mod"))
check(len(left) == 1 and left[0].read_text() == "only copy", "leftovers of an interrupted change are kept")
check(iv.check_mods(i, "26.4.1", "vanilla") == ({}, [], []) and iv.check_mods(Instance("x", "x", "1.21.1", "fabric"), "1.21.1", "fabric") == ({}, [], []), "no mod check for Vanilla or a loader-only update")
c = i.duplicate("copy")
check(not (c.dir / "version-backups").exists() and (c.game_dir / "options.txt").exists(), "duplicating does not copy the backups")

# --- ids
pk = Path(tmp) / "pk"
for f in ("data/a/function/x/go.mcfunction", "data/a/loot_table/x/go.json", "data/a/functions/old.mcfunction", "data/a/tags/function/t.json"):
    (pk / f).parent.mkdir(parents=True, exist_ok=True); (pk / f).write_text("")
rel = lambda *a: [p.relative_to(pk).as_posix() for p in dp.find_id(pk, *a)]  # noqa: E731
check(rel("a:x/go", "function ")[0].endswith("mcfunction") and rel("a:x/go", "loot give @s loot ")[0].endswith("json"), "id: the word before picks the kind")
check(rel("a:old") == ["data/a/functions/old.mcfunction"] and rel("#a:t") == ["data/a/tags/function/t.json"] and rel("a:t") == [] and rel("a:../../../x") == [], f"id: old folders, tags, missing: {rel('#a:t')}")
print("FAILED" if bad else "ALL OK", bad); sys.exit(bool(bad))
