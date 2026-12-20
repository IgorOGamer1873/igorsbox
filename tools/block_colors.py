"""Makes igorsbox/assets/blockcolors.json: one colour for each block, the average of its texture seen from above.
Run: python3 tools/block_colors.py client-new.jar client-old.jar ... (the first one wins)"""
import json, sys, zipfile
from pathlib import Path
from PySide6.QtGui import QImage

GRASS, LEAVES, WATER = (124, 173, 84), (88, 140, 48), (63, 100, 200)
TINT = {"spruce_leaves": (97, 153, 97), "birch_leaves": (128, 167, 85), "lily_pad": (32, 128, 48), "water": WATER, "water_cauldron": WATER, "redstone_wire": (200, 20, 10)}
for n in ("grass_block", "short_grass", "grass", "tall_grass", "fern", "large_fern", "potted_fern", "sugar_cane", "bush"):
    TINT[n] = GRASS
for n in ("oak_leaves", "jungle_leaves", "acacia_leaves", "dark_oak_leaves", "mangrove_leaves", "vine"):
    TINT[n] = LEAVES
FACES = ("up", "top", "end", "all", "texture", "cross", "plant", "pattern", "surface", "wool", "flowerbed", "front", "side", "particle", "0", "layer0")


def average(z, name):
    q = QImage.fromData(z.read(f"assets/minecraft/textures/{name}.png")).convertToFormat(QImage.Format_RGBA8888)
    w, b = min(q.width(), q.height()), bytes(q.constBits())
    r = g = bl = n = 0
    for y in range(w):  # only the first picture of the animated ones
        for x in range(w):
            p = y * q.bytesPerLine() + x * 4
            if b[p + 3] > 40:
                r, g, bl, n = r + b[p], g + b[p + 1], bl + b[p + 2], n + 1
    return (r // n, g // n, bl // n) if n else None


def model(z, name, seen=0):
    d = json.loads(z.read(f"assets/minecraft/models/{name.removeprefix('minecraft:')}.json"))
    up = model(z, d["parent"], seen + 1) if "parent" in d and seen < 20 and not d["parent"].startswith("builtin") else {}
    return {**up, **d.get("textures", {})}


def first_model(v):
    while isinstance(v, (list, dict)):
        if isinstance(v, list):
            v = v[0]
        elif "model" in v:
            return v["model"]
        else:
            v = v.get("apply") or next(iter(v.values()))
    return v


out = {}
for jar in sys.argv[1:]:
    with zipfile.ZipFile(jar) as z:
        for f in sorted(n for n in z.namelist() if n.startswith("assets/minecraft/blockstates/")):
            b = Path(f).stem
            if b in out:
                continue
            try:
                tex = model(z, first_model(list(json.loads(z.read(f)).values())[0]))
                got = lambda k: tex.get(k)
                name = next(tex[k] for k in (*FACES, *tex) if k in tex)
                for _ in range(9):
                    if isinstance(name, dict):
                        name = name["sprite"]
                    if name.startswith("#"):
                        name = tex[name[1:]]
                c = average(z, name.removeprefix("minecraft:"))
            except (KeyError, StopIteration, ValueError) as e:
                print("skip", b, repr(e)[:80]); continue
            if c and b in TINT:
                c = tuple(min(255, t * x // 255 + 10) for t, x in zip(TINT[b], c)) if b not in ("water",) else WATER
            if c:
                out[b] = "%02x%02x%02x" % c
Path(__file__).resolve().parent.parent.joinpath("igorsbox/assets/blockcolors.json").write_text(json.dumps(out, separators=(",", ":"), sort_keys=True))
print(len(out), "blocks")
