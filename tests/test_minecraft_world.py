"""The world editor against the real Minecraft. Usage: IGORSBOX_TEST_EULA=1 CHECKER_HOME=folder python3 tests/test_minecraft_world.py WORLDS 1.20.1 26.4.1 ...
WORLDS: the folder that tests/world_maker.py filled. Each world is copied, changed, and opened in the server of its version, which is asked what it sees."""
import hashlib, json, re, shutil, sys, tempfile
from pathlib import Path
from world_maker import Server, knock, new_server, protocol, stay, ver  # first: it prepares the folders
from igorsbox import nbt, world as W, worldedit as E, worldfind as F

E.COPIES = Path(tempfile.mkdtemp()) / "edits"
tree = lambda d: {str(p.relative_to(d)): hashlib.sha1(p.read_bytes()).hexdigest() for p in Path(d).rglob("*") if p.is_file() and p.name != "session.lock"}


def check(mc, worlds):
    v, src = ver(mc), Path(worlds) / mc
    k = json.loads((src / "known.json").read_text())
    srv, java = new_server(mc); w = srv.dir / "world"; shutil.copytree(src / "world", w)
    s, start, errs = None, tree(w), []

    def ok(what, good, info=""):
        if not good:
            errs.append(f"{what}: {info}")
    try:
        camel = v < (1, 21, 11); keep, tick = ("keepInventory", "randomTickSpeed") if camel else ("minecraft:keep_inventory", "minecraft:random_tick_speed")
        r = E.Rules(w); old = r.game_rules(); ok("rules found", old.get(keep) is False and old.get(tick) == 3, old)
        r.set_rule(keep, True); r.set_rule(tick, 7); r.put("time", 6000); r.put("weather", "thunder"); r.put("name", "Novo é 😀")
        x, y, z = k["base"]; r.put("spawn", [x + 5, 201, z + 5]); r.save("rules")
        if k["player"]:
            p = E.PlayerEdit(w, W.World(w).players()[0]); p.put("health", 7.0); p.put("level", 12); p.put("food", 11); p.put("mode", 1)
            p.put("pos", ("minecraft:the_nether", k["nether"][0] + 0.5, 103.0, k["nether"][2] + 0.5))
            bag = p.bag(); ok("bag", E.count(bag[0]) == 9 and bag[103]["id"] == "minecraft:diamond_helmet", bag)
            p.set_item(0, p.recount(bag[0], 20)); p.set_item(p.free(), p.new_item("emerald", 3)); p.set_item(103); p.set_item(100, p.new_item("iron_boots", 1)); p.set_item(3, None, True); p.set_item(7, p.new_item("gold_ingot", 4), True)
            p.save("player")
        over = W.World(w).dim("minecraft:overworld"); cx, cz = k["chests"][0][0] >> 4, k["chests"][0][2] >> 4
        E.delete_chunks(w, over, {(cx, cz)}, "chunk"); edited = tree(w)
        for c in E.copies(w):  # all undone, from the last to the first: the world is as it was, byte for byte
            if not c.what.startswith("Undid"):
                E.undo(w, c)
        ok("undo", tree(w) == start, [f for f in start if tree(w).get(f) != start[f]])
        for c in [c for c in E.copies(w) if c.what.startswith("Undid")]:  # and undoing the undoing brings it back
            E.undo(w, c)
        ok("redo", tree(w) == edited, [f for f in edited if tree(w).get(f) != edited[f]])

        s = Server(srv, java)
        try:
            E.Rules(w).save("x"); q = E.Rules(w); q.set_rule(tick, 9); q.save("x"); ok("busy", False, "wrote with the server on")
        except W.Busy:
            pass
        ok("is_open", W.is_open(w))
        num = lambda cmd: " ".join(re.sub(r"^\[[^]]*\] \[[^]]*\]: ", "", q) for q in s.ask(cmd))
        ok("gamerule", "true" in num("gamerule " + keep) and re.search(r"\b7\b", num("gamerule " + tick)), num("gamerule " + tick))
        t = re.search(r"(\d+)\D*$", num("time query " + ("day" if v >= (26, 1) else "daytime"))); a = num("time query daytime")
        ok("time", re.search(r"\b6[01]\d\d\b", a) or t and 6000 <= int(t.group(1)) < 6400, a)
        bx, by, bz = k["chests"][0]; ox, oy, oz = k["chests"][1]
        if v >= (1, 13):
            s.ask(f"forceload add {bx} {bz} {ox} {oz}")
            say = lambda a, b, c, n: num(f"execute if block {a} {b} {c} {n}")
            end = 0
            while "passed" not in say(bx, 250, bz, "air") and end < 200:
                stay_quiet = num("list"); end += 1
            ok("chunk made again", "failed" in say(bx, by, bz, "chest") and "passed" in say(bx, by, bz, "air"), say(bx, by, bz, "chest"))
            ok("the next chunk is the same", "passed" in say(ox, oy, oz, "barrel" if v >= (1, 14) else "dispenser"))
        else:
            num(f"tp @p 0 0 0")
            ok("chunk made again", "chest" not in num(f"testforblock {bx} {by} {bz} air").lower() or "Air" not in num(f"testforblock {bx} {by} {bz} chest"), num(f"testforblock {bx} {by} {bz} air"))
            ok("the next chunk is the same", "uccess" in num(f"testforblock {ox} {oy} {oz} dispenser"), num(f"testforblock {ox} {oy} {oz} dispenser"))
        if k["player"]:
            why, d = knock(srv.port, protocol(next(srv.dir.glob("*.jar"))), mc); ok("enters", not why, why)
            stay(d, lambda: any("Visita joined" in q for q in list(s.log)))
            g = lambda path: num(f"data get entity Visita {path}")
            ok("level", "12" in g("XpLevel"), g("XpLevel")); ok("health", re.search(r"\b[78]\.\d", g("Health")), g("Health")); ok("food", "11" in g("foodLevel"), g("foodLevel"))
            ok("mode", "1" in g("playerGameType"), g("playerGameType")); ok("nether", "the_nether" in g("Dimension"), g("Dimension"))
            inv, end = g("Inventory"), g("EnderItems"); ok("bag", re.search(r'ount: 20\b|20b', inv) and "emerald" in inv and "diamond_helmet" not in inv, inv); ok("ender", "gold_ingot" in end and "diamond" not in end, end)
            boots = g("equipment" if v >= (1, 21, 5) else "Inventory"); ok("boots", "iron_boots" in boots, boots)
            d.s.close(); s.wait("Visita left")
        s.ask("save-all"); s.stop()
        bad = [q for q in s.log if re.search(r"ERROR|Exception|orrupt|Failed|Couldn't", q) and not re.search(r"No key layers|handleDisconnection|Failed to (?:fetch|verify)|yggdrasil|ealms|banlist|banned-|ops\.json|whitelist\.json|operators list|white-list", q)]
        ok("log", not bad, bad[:3])
        e = E.Rules(w); ok("after", e.get("name") == ("Novo é 😀" if v >= (1, 13) else "world") and e.get("weather") == "thunder" and e.get("spawn") == [x + 5, 201, z + 5] and e.game_rules()[tick] == 7, [e.get(n) for n in ("name", "weather", "spawn")])
        ok("closed", not W.is_open(w))
    finally:
        if s and s.p.poll() is None:
            s.p.kill(); s.p.wait()
        srv.delete()
    return errs


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor
    bad = 0
    with ThreadPoolExecutor(3) as ex:  # each server takes 1 GB
        jobs = {mc: ex.submit(check, mc, sys.argv[1]) for mc in sys.argv[2:]}
        for mc, j in jobs.items():
            try:
                errs = j.result()
            except BaseException as e:
                errs = [f"{type(e).__name__}: {e}"]
            bad += bool(errs); print("FAIL" if errs else "ok  ", mc, *[x[:400] for x in errs], sep="\n      " if errs else " ", flush=True)
    print("FAILURES:", bad); sys.exit(bool(bad))
