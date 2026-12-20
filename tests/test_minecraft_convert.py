"""The converter against REAL servers. Two datapacks are converted and opened: tests/old_pack.py (the old one must work in its own version first), and the
official files of an old Minecraft (recipes, advancements, loot tables) put in another namespace.

You must have accepted the Minecraft EULA (https://aka.ms/MinecraftEULA) to run this:
    IGORSBOX_TEST_EULA=1 python3 tests/test_minecraft_convert.py 1.20.1 26.4.1
CHECKER_HOME: an XDG-like folder (k, d) with the game data and servers already downloaded."""
import io, json, os, re, sys, tempfile, zipfile
from collections import Counter
from pathlib import Path
if os.environ.get("IGORSBOX_TEST_EULA") != "1" or len(sys.argv) != 3:
    sys.exit(__doc__)
tmp = tempfile.mkdtemp()
base = os.environ.get("CHECKER_HOME") or tmp
os.environ.update(HOME=tmp, XDG_DATA_HOME=base + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=base + "/k", IGORSBOX_LANG="en")
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import old_pack
from igorsbox import cmdtree, completions, core, datapacks as dp, dpconvert, dptest, paths
paths.ensure()
bad, prog = 0, core.Progress()
A, B = sys.argv[1:]
cmdtree.fetch_versions()
fa, fb = dp.format_for_mc(A), dp.format_for_mc(B)


def check(ok, what):
    global bad
    print(("ok   " if ok else "FAIL ") + f"{A} -> {B}: {what}", flush=True)
    bad += not ok


def problems(r, limit=14):
    kinds = Counter()
    if not r.started:
        print("\n".join("    end " + x[:500] for x in r.log.split("\n")[-12:]))
        print("\n".join("    log " + x[:700] for x in r.log.split("\n") if re.search(r"ERROR|Caused|>>|Exception|Failed|rror", x))[:9000])
    # conditions out of their place already were like that in the old version: it is how the test datapack is made
    r.problems[:] = [p for p in r.problems if p.level == "error" or "not provided in this context" not in p.message and "validation problem" not in p.message]
    for p in r.problems:
        key = re.sub(r"[a-z0-9_]+:[a-z0-9_/.]+", "X", p.message)[:90]
        kinds[key] += 1
        if kinds[key] == 1 and len(kinds) <= limit:
            print("   ", p.level, p.file, p.line, p.message[:900].replace("\n", " | "))
    return len(r.problems)


def scores(log):
    return {a: int(b) for a, b in re.findall(r"(#\w+) has (-?\d+) \[t\]", log)}


def engine(fmt):
    e = completions.Engine(); e.apply(cmdtree.fetch_bundle(fmt)); return e


# mobs only exist for the commands when their piece of the world is loaded
READY = ["forceload add 0 0", 'summon marker 4 -60 4 {Tags:["probe"]}', ("execute if entity @e[tag=probe] run say probe-ready", "probe-ready")]
ASK = [f"scoreboard players get #{x} t" for x in ("path", "nbt", "offer", "count", "magia", "rain", "block", "end")]
java, jar = dptest.prepare(B, "", prog)
root = old_pack.make(tmp)
if A != "1.20.1":
    root = dpconvert.convert(root, tmp, fa, "meio").out
rep = dpconvert.convert(root, tmp, fb, "novo", prog, engine(fb))
print(f"    {rep.changes} changes in {len(rep.files)} files")
for n in rep.notes:
    print("    note", n)
left = [x for x in rep.left if x[0] == "error"]
for x in left[:12]:
    print("    left", x)
check(not left, "the editor's checker finds nothing wrong")
r = dptest.run(rep.out, B, java, jar, prog, (), eula=True, extra=READY + ["function velho:comeca"] + ASK + ["data get entity @e[tag=z,limit=1] CustomName", "data get entity @e[tag=t,limit=1] text"], settle=0.1)
k = problems(r)
check(r.started and not k, "Minecraft opens the datapack without complaining")
got = scores(r.log)
check(got == {"#path": 1, "#nbt": 1, "#offer": 1, "#count": 2, "#magia": 8, "#rain": 1, "#block": 1, "#end": 1}, f"the function does the same as before {got}")
if got.get("#end") != 1:
    print("\n".join("    says " + x[:400] for x in r.log.split("\n") if "Server thread" in x and "Saving" not in x)[:6000])
check("Zé '1'" in r.log, "names stay")

# the official files
if fa < 45:
    old = Path(tmp) / "oficial"
    _j, jar_a = dptest.prepare(A, "", prog)
    z = zipfile.ZipFile(jar_a)
    inner = zipfile.ZipFile(io.BytesIO(z.read("META-INF/versions/" + z.read("META-INF/versions.list").decode().split("\n")[0].split("\t")[2])))
    n = 0
    for f in inner.namelist():
        m = re.match(r"data/minecraft/((?:recipes|advancements|loot_tables)/.*\.json)$", f)
        if m:
            t = old / "data/oficial" / m.group(1)
            t.parent.mkdir(parents=True, exist_ok=True)
            text = inner.read(f).decode()
            if "/recipes/" in f and "/advancements/" in f:  # they give recipes: ours are in our namespace
                if re.search(r'"minecraft:(armor_dye|map_cloning|tipped_arrow|suspicious_stew|shulker_box_coloring|decorated_pot)"', text):
                    continue
                text = re.sub(r'("recipe": "|"recipes": \[\s*")minecraft:', r"\1oficial:", text)
            t.write_text(text); n += 1
    (old / "pack.mcmeta").write_text(json.dumps({"pack": {"pack_format": fa, "description": "x"}}))
    rep = dpconvert.convert(old, tmp, fb, "oficial-novo", prog, engine(fb))
    check(len(list(rep.out.rglob("*.json"))) == n - sum("Left out" in x[2] for x in rep.notes), f"{n} official files converted")
    for x in Counter(n[2] for n in rep.notes).items():
        print("    note", x)
    left = [x for x in rep.left if x[0] == "error"]
    for k, x in {re.sub(r"“[^”]*”", "X", x[2])[:80]: x for x in left}.items():
        print("    left", x)
    check(not left, f"the editor's checker finds nothing wrong in them ({len(left)})")
    r = dptest.run(rep.out, B, java, jar, prog, (), eula=True, settle=0.1)
    k = problems(r)
    check(r.started and not k, f"Minecraft opens the official files ({k} complaints)")
print("FAILURES:", bad)
sys.exit(bool(bad))
