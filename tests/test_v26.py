"""Logic of 2.6.0: colours, tellraw per version, checker details that need no game data."""
import json, os, sys, tempfile
from pathlib import Path
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", IGORSBOX_LANG="en")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from igorsbox import cmdtree, colors as K, completions, paths, valuecheck as V
paths.ensure()
bad = []


def check(ok, name):
    print("ok  " if ok else "FAIL", name)
    if not ok:
        bad.append(name)


# --- colours
for t, want in {"#FF8800": 16746496, "ff8800": 16746496, "0xFF8800": 16746496, "16746496": 16746496, "255, 136,0": 16746496, "gold": 0xFFAA00,
                "Dark Red": 0xAA0000, "#f80": 0xFF8800, "0": 0, "16777215": 0xFFFFFF, "16777216": None, "256,0,0": None, "#GG0000": None, "": None, "banana": None}.items():
    check(K.read(t) == want, f"colour: {t!r} -> {K.read(t)}")
check(all(K.read(K.hexa(n)) == n for n in range(0, K.MAX, 70001)), "colour: HEX and number are the same colour")
check(K.mix([K.DYES["red"]]) == K.DYES["red"], "dye: one dye keeps its colour")
check(K.mix([K.DYES["black"]] * 5 + [K.DYES["cyan"]] * 2) == 0x1B4144, f"dye: the example of the Minecraft Wiki -> {K.hexa(K.mix([K.DYES['black']] * 5 + [K.DYES['cyan']] * 2))}")
names, c, diff = K.recipe(K.DYES["lime"])
check(names == ("lime",) and diff == 0, "dye: recipe of a plain dye is the dye")
check(K.mix([K.DYES[x] for x in K.recipe(0xFF8800)[0]]) == K.recipe(0xFF8800)[1], "dye: the suggested recipe really gives that colour")
check(K.leather_item("leather_boots", 255, 129) == "leather_boots[dyed_color=255]" and K.leather_item("leather_boots", 255, 26) == "leather_boots{display:{color:255}}", "leather: by version")
check(K.text_field(0xFF8800, 71) == 'color:"#FF8800"' and K.text_field(0xFF8800, 48) == '"color":"#FF8800"' and K.text_field(0xFF8800, 129, True) == '"color":"#FF8800"', "text colour: by version and JSON")
check(K.at('tellraw @a {text:"a",color:"#FF8800"}', 30) == (28, 35, 0xFF8800) and K.at("x[dyed_color=255]", 14) == (13, 16, 255) and K.at("say 1", 4) is None, "colour under the cursor")
g = json.loads(K.gradient("a <b> ç", [0xFF0000, 0x0000FF]))
check("".join(x if isinstance(x, str) else x["text"] for x in g) == "a <b> ç" and g[1]["color"] == "#FF0000" and g[-1]["color"] == "#0000FF", "gradient keeps the text and the two ends")
check(K.steps([1], 3) == [1, 1, 1] and len(json.loads(K.gradient("x", [1, 2]))) == 2 and json.loads(K.gradient(" a", [1, 2]))[1]["text"] == " ", "gradient: short texts")
from igorsbox.ui_dpextra import tellraw_json  # noqa: E402
old, new = (json.loads(tellraw_json("Hi", "#FF8800", click_cmd="/x", hover="h", fmt=f)) for f in (48, 71))
check(old["clickEvent"]["value"] == "/x" and new["click_event"]["command"] == "/x" and new["hover_event"]["value"] == "h" and "clickEvent" not in new, "tellraw: the events follow the version")

# --- tokens
check(completions.tokenize("say it's [a b] 'c d' ")[0] == ["say", "it's", "[a b]", "'c d'"], "words: an apostrophe is not a quote")
check([x[0] for x in cmdtree.spans("a b{c:'x y',d:\"z }\"} e")] == ["a", "b{c:'x y',d:\"z }\"}", "e"], "words: quotes inside brackets")
check([x[0] for x in cmdtree.spans("a b[c d")] == ["a", "b[c d"], "words: an open bracket takes the rest")


# --- checker
def msg(fn, *a):
    try:
        fn(*a)
        return ""
    except V.Bad as e:
        return f"{e.a}-{e.b} {e.msg}"


cx = V.Ctx(None, 129)
check(msg(V.check_entity, cx, "@e[type=pig,limt=1]", {}) == '12-16 Unknown selector option “limt”. Did you mean “limit”?', "checker: points at the wrong word")
check("#FF8800" in msg(V.check_component_arg, cx, '{text:"a",color:"#12345G"}'), "checker: bad HEX")
check("“#{}”".format("FF8800") in msg(V.check_component_arg, cx, '{text:"a",color:"FF8800"}'), "checker: HEX without #")
for s in ("", "{", "[", '"', "{a", "{a:", "@e[", "@", "@e[scores={", "a[", "a[b=", "a[b={", "{a:[I;", "\\", "'\\", "$(", "[[[[[{"):
    for p in ("entity", "item_stack", "item_predicate", "block_state", "component", "nbt_tag", "nbt_path", "particle", "int_range", "time", "objective_criteria", "item_slot", "swizzle"):
        for f in (26, 48, 129):
            try:
                V.check_arg(V.Ctx(None, f), "minecraft:" + p, {}, s)
            except V.Bad:
                pass
            except Exception as e:  # noqa: BLE001
                check(False, f"checker: half-typed {p} {s!r} crashed: {e!r}")
check(True, "checker: half-typed values never crash")


class Eng:
    registry = type("R", (), {"loaded": False, "idset": staticmethod(lambda n: set()), "states": {}})
    project, fmt, exact = None, 129, True


r = V.check_file(Eng, "recipe", '{\n "type": "crafting_shaped",\n "pattern": ["AB"],\n "key": {"A": "stone"},\n "result": {"id": "stick"}\n}')
check([(x[0], x[3]) for x in r] == [(2, "error")] and "“B”" in r[0][4], "JSON: the problem is on its own line")
check(V.check_file(Eng, "recipe", "{") == [] and V.check_file(Eng, "nothing", "{}") == [] and V.check_file(Eng, None, "{}") == [], "JSON: syntax errors and other files are left alone")
for k in V.FILES:
    for t in ("{}", "[]", "1", "null", '"x"', '{"type":1}', '{"values":{}}', '{"criteria":[]}', '{"criteria":{"a":1},"display":3,"rewards":[]}',
              '{"type":"crafting_shaped","pattern":3,"key":[]}', '{"type":"crafting_shapeless","ingredients":{},"result":[]}', '{"pools":3,"condition":[1]}'):
        try:
            V.check_file(Eng, k, t)
        except Exception as e:  # noqa: BLE001
            check(False, f"JSON: odd {k} {t} crashed: {e!r}")
check(True, "JSON: odd files never crash")
print("FAILURES:", bad)
sys.exit(bool(bad))
