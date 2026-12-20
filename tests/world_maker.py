"""Makes worlds with known things inside, in real servers. Usage: IGORSBOX_TEST_EULA=1 CHECKER_HOME=folder python3 tests/world_maker.py OUT_FOLDER 1.20.1 26.4.1 ...
OUT/<version>/world and OUT/<version>/known.json (what must be found)."""
import json, os, re, shutil, socket, subprocess, sys, threading, time
from pathlib import Path
if os.environ.get("IGORSBOX_TEST_EULA") != "1":
    sys.exit("Set IGORSBOX_TEST_EULA=1 if you agree to the Minecraft EULA.")
home = os.environ["CHECKER_HOME"]
os.environ.update(HOME=home, XDG_DATA_HOME=home + "/d", XDG_CONFIG_HOME=home + "/c", XDG_CACHE_HOME=home + "/k", IGORSBOX_LANG="en")
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from igorsbox import core, nbt, paths, servers
from mc_client import PLAIN, knock, protocol, stay
paths.ensure()
ver = lambda mc: tuple(map(int, mc.split(".")))


class Server:
    """A real server in a folder. say(command) sends it, wait(regex) waits for a line."""

    def __init__(self, srv, java):
        self.srv, self.log = srv, []
        self.p = subprocess.Popen([java, "-Xmx1G", *srv.launch, "nogui"], cwd=srv.dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", bufsize=1)
        threading.Thread(target=lambda: [self.log.append(x.rstrip()) for x in self.p.stdout], daemon=True).start()
        self.at = 0
        self.wait(r"Done \(", 300)

    def wait(self, rx, limit=60):
        end = time.time() + limit
        while time.time() < end:
            for i in range(self.at, len(self.log)):
                if re.search(rx, self.log[i]):
                    self.at = i + 1
                    return self.log[i]
            if self.p.poll() is not None:
                break
            time.sleep(0.02)
        raise SystemExit(f"{self.srv.mc}: waited for {rx}\n" + "\n".join(self.log[-25:]))

    def say(self, *cmds):
        for c in cmds:
            self.p.stdin.write(c + "\n")
        self.p.stdin.flush()

    def ask(self, cmd, limit=30):
        """The lines that came out because of one command."""
        self.at = len(self.log); start = self.at
        self.say(cmd, "say igorsbox-end"); self.wait(r"igorsbox-end", limit)
        return self.log[start:self.at - 1]

    def stop(self):
        self.say("stop"); self.p.wait(120)


def new_server(mc, **props):
    srv = servers.create("Mundo " + mc, "vanilla", mc)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); srv.port = s.getsockname()[1]
    java = servers.install(srv, "", core.Progress()); (srv.dir / "eula.txt").write_text("eula=true\n")
    servers.write_props(srv.dir / "server.properties", {"online-mode": "false", "server-ip": "127.0.0.1", "level-seed": "igor", "view-distance": 6, "simulation-distance": 4, "spawn-protection": 0,
                                                        "max-tick-time": -1, "pause-when-empty-seconds": -1, "sync-chunk-writes": "false", **PLAIN, **props})
    return srv, java


def item(mc, name, n, slot=None, extra=""):
    """An item as NBT. extra: what goes in tag/components"""
    new = ver(mc) >= (1, 20, 5)
    s = f"Slot:{slot}b," if slot is not None else ""
    body = f'{s}id:"minecraft:{name}",' + (f"count:{n}" if new else f"Count:{n}b")
    return "{" + body + (("," + ("components:" if new else "tag:") + extra) if extra else "") + "}"


def box(mc, name, items):
    """A shulker box or bundle with items inside."""
    new = ver(mc) >= (1, 20, 5)
    inside = [item(mc, i, n, None if new or name == "bundle" else k) for k, (i, n) in enumerate(items)]
    if name == "bundle":
        return '{"minecraft:bundle_contents":[' + ",".join(inside) + "]}" if new else "{Items:[" + ",".join(inside) + "]}"
    if new:
        return '{"minecraft:container":[' + ",".join(f"{{slot:{k},item:{x}}}" for k, x in enumerate(inside)) + "]}"
    return "{BlockEntityTag:{Items:[" + ",".join(inside) + "]}}"


def build(mc, out):
    v, t0 = ver(mc), time.time()
    srv, java = new_server(mc)
    try:
        s = Server(srv, java); s.say("save-all"); s.wait(r"Saved the")
        root = nbt.read(srv.dir / "world/level.dat")[1]["Data"]
        sx, sz = (root["spawn"]["pos"].values()[0], root["spawn"]["pos"].values()[2]) if "spawn" in root else (root["SpawnX"], root["SpawnZ"])
        x, z, y = sx // 16 * 16, sz // 16 * 16, 200
        old = v < (1, 13)
        block = lambda dx, dz, name, data="", yy=y: f"setblock {x + dx} {yy} {z + dz} {name}" + (f" 0 replace {data}" if old and data else data)
        if not old:
            s.ask(f"forceload add {x} {z} {x + 47} {z + 47}"); s.ask(f"execute in minecraft:the_nether run forceload add {x} {z}")
            for probe in (f"setblock {x + 47} 250 {z + 47} glass", f"execute in minecraft:the_nether run setblock {x + 4} 101 {z + 4} glass"):
                end = time.time() + 60
                while any(re.search("not loaded|Could not", q) for q in s.ask(probe)) and time.time() < end:
                    time.sleep(0.1)  # until the place is loaded
        have = {"world": 0, "nether": 0, "player": 0, "ender": 0}; places = []
        inside = [item(mc, "diamond", 5, 0), item(mc, "stone", 64, 1)]; have["world"] += 5
        if v >= (1, 11):
            inside.append(item(mc, "white_shulker_box", 1, 2, box(mc, "white_shulker_box", [("diamond", 7), ("dirt", 3)]))); have["world"] += 7
        if v >= (1, 17):
            inside.append(item(mc, "bundle", 1, 3, box(mc, "bundle", [("diamond", 3)]))); have["world"] += 3
        lines = s.ask(block(8, 8, "chest", "{Items:[" + ",".join(inside) + "]}")); places.append([x + 8, y, z + 8])
        lines += s.ask(block(30, 8, "barrel" if v >= (1, 14) else "dispenser", "{Items:[" + item(mc, "diamond", 2, 4) + "]}")); have["world"] += 2; places.append([x + 30, y, z + 8])
        cart = "chest_minecart" if v >= (1, 11) else "MinecartChest"
        lines += s.ask(f"summon {cart} {x + 8} {y + 1} {z + 24} {{NoGravity:1b,Items:[{item(mc, 'diamond', 4, 0)}]}}"); have["world"] += 4
        stand = "armor_stand" if v >= (1, 11) else "ArmorStand"
        hold = f"equipment:{{mainhand:{item(mc, 'diamond', 1)}}}" if v >= (1, 21, 5) else f"HandItems:[{item(mc, 'diamond', 1)},{{}}]" if v >= (1, 9) else f"Equipment:[{item(mc, 'diamond', 1)},{{}},{{}},{{}},{{}}]"
        lines += s.ask(f"summon {stand} {x + 24} {y} {z + 24} {{NoGravity:1b,{hold}}}"); have["world"] += 1
        # a painted floor, to check the colours of the map
        for k, (name, oldname, data) in enumerate((("red_wool", "wool", 14), ("blue_wool", "wool", 11), ("gold_block", "gold_block", 0), ("water", "water", 0))):
            a, b = x + 32 + 4 * (k % 2), z + 32 + 4 * (k // 2)
            lines += s.ask(f"fill {a} {y + 20} {b} {a + 3} {y + 20} {b + 3} " + (f"{oldname} {data}" if old else name))
        if not old:
            lines += s.ask(f"execute in minecraft:the_nether run setblock {x + 4} 100 {z + 4} chest{{Items:[{item(mc, 'diamond', 11, 0)}]}}"); have["nether"] = 11
        d = None
        if v == (1, 20, 1) or v >= (1, 20, 5):
            jar = next(srv.dir.glob("*.jar")); why, d = knock(srv.port, protocol(jar), mc); assert not why, why
            assert stay(d, lambda: any("Visita joined" in q for q in list(s.log))), s.log[-5:]
            lines += s.ask("give Visita diamond 9") + s.ask("item replace entity Visita enderchest.3 with diamond 6") + s.ask("item replace entity Visita armor.head with diamond_helmet") + s.ask("xp add Visita 7 levels")
            have["player"], have["ender"] = 9, 6
            d.s.close(); s.wait("Visita left", 20)
        bad = [q for q in lines if re.search(r"Unknown|Incorrect|<--|Expected|Invalid|Unable|Could not|not loaded|No such|Cannot|error|parse", q)]
        assert not bad, (mc, bad[:4])
        s.say("save-all flush" if v >= (1, 13) else "save-all"); s.wait(r"Saved the", 90); s.stop()
        dst = Path(out) / mc; shutil.rmtree(dst, ignore_errors=True); dst.mkdir(parents=True)
        shutil.copytree(srv.dir / "world", dst / "world")
        (dst / "known.json").write_text(json.dumps({"mc": mc, "diamonds": have, "chests": places, "floor": [x + 32, y + 20, z + 32], "spawn": [sx, sz], "nether": [x + 4, 100, z + 4], "base": [x, y, z], "player": bool(d)}))
        print("ok  ", mc, have, round(time.time() - t0), "s", flush=True)
    finally:
        if "s" in dir() and s.p.poll() is None:
            s.p.kill(); s.p.wait()
        srv.delete()


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as ex:
        jobs = {mc: ex.submit(build, mc, sys.argv[1]) for mc in sys.argv[2:]}
    bad = 0
    for mc, j in jobs.items():
        if j.exception():
            bad += 1; print("FAIL", mc, type(j.exception()).__name__, str(j.exception())[:1500])
    sys.exit(bool(bad))
