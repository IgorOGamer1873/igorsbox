"""3.1.0 logic: codes, invitations, tasks, Discord notices (against an imitation) and the lag meter (lines of real servers). NET=1 also asks the real Modrinth."""
import base64, hashlib, http.server, json, os, sys, tempfile, threading, time, zipfile, zlib
from datetime import datetime
from pathlib import Path
tmp = tempfile.mkdtemp()
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l", IGORSBOX_LANG="en")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from igorsbox import discord, lag, modpacks, packcode as pc, paths, serverextras as ex, servers, tasks
from igorsbox.core import Progress
from igorsbox.instances import Instance, list_instances
paths.ensure(); bad = []


def check(ok, what):
    print("ok  " if ok else "FAIL", what); bad.extend([] if ok else [what])


def refused(fn, *a):
    try: fn(*a)
    except pc.BadCode: return True
    return False


# --- codes
code = pc.pack("Meu pé de mod", "1.21.4", "fabric", "0.16.14", [("m", "AbCd1234", ""), ("r", "ZZZZ9999", "0a1b2c3d")], "amigos.ply.gg:25570")
d = pc.unpack("toma ai:\n```" + code + "``` bora")
check((d["name"], d["mc"], d["loader"], d["loader_version"], d["join"]) == ("Meu pé de mod", "1.21.4", "fabric", "0.16.14", "amigos.ply.gg:25570") and d["files"] == [("m", "AbCd1234", ""), ("r", "ZZZZ9999", "0a1b2c3d")], "a code goes and comes back, also in the middle of a message")
check(refused(pc.unpack, "oi") and refused(pc.unpack, "") and refused(pc.unpack, code[:-9]) and refused(pc.unpack, code[:30] + "x" + code[31:]), "text that is no code, cut or changed")
raw = lambda o: pc.MARK + base64.urlsafe_b64encode(zlib.compress(json.dumps(o).encode())).decode().rstrip("=")
base = {"n": "x", "m": "1.21.4", "l": "fabric", "v": "0.16", "f": []}
check(not refused(pc.unpack, raw(base)) and all(refused(pc.unpack, raw({**base, **x})) for x in ({"m": "../../x"}, {"m": 4}, {"l": "evil"}, {"v": "../../a"}, {"v": ""}, {"l": "vanilla"}, {"f": ["m../../etc"]}, {"f": ["xAbCd1234"]}, {"f": "abc"}, {"f": ["mAbCd1234"] * 2000})), "strange fields are refused")
check(refused(pc.unpack, raw("a" * 9_000_000)) and refused(pc.unpack, raw([1])), "a code that grows too much is refused")
check(pc.unpack(raw({**base, "j": "a b; rm"}))["join"] == "" and pc.good_address("1.2.3.4:99999") == "" and pc.good_address("--x") == "" and pc.good_address("a.b:1") == "a.b:1", "addresses")
big = pc.pack("g", "1.21.4", "fabric", "0.16", [("m", hashlib.sha1(str(n).encode()).hexdigest()[:8], "") for n in range(120)]); print("      120 mods =", len(big), "letters")


# --- make and build
def version(vid, pid, *files):
    return {"id": vid, "project_id": pid, "files": [{"filename": n, "url": "https://cdn/" + n, "primary": i == 0, "hashes": {"sha1": hashlib.sha1(n.encode()).hexdigest(), "sha512": "x"}} for i, n in enumerate(files)]}
i = Instance.create("Orig", "1.21.4", "fabric", "0.16.14"); m = i.game_dir / "mods"; m.mkdir(parents=True)
for n in ("a.jar", "b-extra.jar", "mine.jar", "off.jar.disabled", "srv.jar"): (m / n).write_bytes(n.encode())
VA, VB, VS = version("AAAAAAAA", "pa", "a.jar"), version("BBBBBBBB", "pb", "b.jar", "b-extra.jar"), version("SSSSSSSS", "ps", "srv.jar")
look = lambda todo: {p: x for p, x in {m / "a.jar": (VA, VA["files"][0], {}), m / "b-extra.jar": (VB, VB["files"][1], {}), m / "srv.jar": (VS, VS["files"][0], {"client_side": "unsupported"})}.items() if p in todo}
c, inside, missing, left = pc.make(i.game_dir, "Orig", "1.21.4", "fabric", "0.16.14", "x.y:1", for_friends=True, lookup=look); d = pc.unpack(c)
check([p.name for p in missing] == ["mine.jar"] and [p.name for p in left] == ["srv.jar"] and d["files"] == [("m", "AAAAAAAA", ""), ("m", "BBBBBBBB", hashlib.sha1(b"b-extra.jar").hexdigest()[:8])], "unknown, server-only, disabled and second files")
check(len(pc.make(i.game_dir, "O", "1.21.4", "fabric", "1", lookup=look)[1]) == 3 and pc.make(i.game_dir, "O", "1.21.4", "vanilla", "", lookup=look)[1] == [], "an instance shares everything; vanilla has no mods")


class R:
    def __init__(self, d): self.d = d
    def raise_for_status(self): pass
    def json(self): return self.d


real = pc.S; pc.S = type("S", (), {"get": staticmethod(lambda url, params, timeout: R([v for v in (VA, VB) if v["id"] in params["ids"]] if url.endswith("versions") else [{"id": "pa", "title": "Mod A"}]))})
found, gone = pc.resolve({**d, "files": d["files"] + [("m", "GONE0000", "")]}); pc.S = real
check([(f, x["filename"], t) for f, x, t in found] == [("mods", "a.jar", "Mod A"), ("mods", "b-extra.jar", "b-extra.jar")] and gone == 1, "what the ids are")
pc.download = lambda url, dst, sha1=None, size=None, prog=None: (dst.parent.mkdir(parents=True, exist_ok=True), dst.write_bytes(b"x"))
n = pc.build(d, found, Progress()); check(n.join_server == "x.y:1" and sorted(p.name for p in (n.game_dir / "mods").iterdir()) == ["a.jar", "b-extra.jar"] and n.loader_version == "0.16.14", "the friend's instance goes straight to the server")
count = len(list_instances()); evil = [("mods", {"filename": "../../../fora.jar", "url": "https://x", "hashes": {"sha1": "1"}}, "E")]; e = pc.build(d, evil, Progress()); check([p.name for p in (e.game_dir / "mods").iterdir()] == ["fora.jar"], "a file name cannot leave the folder")


def boom(*a, **k): raise OSError("net")
pc.download = boom
try: pc.build(d, found, Progress()); check(False, "must fail")
except OSError: check(len(list_instances()) == count + 1, "a failed download leaves nothing behind")

# --- .mrpack invitation
srv = servers.create("Amigos", "fabric", "1.21.4", "0.16.14", 25570); out = Path(tmp) / "p.mrpack"
modpacks.export_server_mrpack(srv, out, "amigos.ply.gg:1234", lookup=lambda t: {}); n = modpacks.import_mrpack(out)
check(n.join_server == "amigos.ply.gg:1234" and (n.game_dir / "servers.dat").exists(), "the file also leads to the server"); modpacks.export_server_mrpack(srv, out, lookup=lambda t: {}); check(modpacks.import_mrpack(out).join_server == "", "without an address it does not")
with zipfile.ZipFile(out, "a") as z: z.writestr("igorsbox.json", json.dumps({"join": "a --quick"}))
check(modpacks.import_mrpack(out).join_server == "", "a strange address is ignored"); count = len(list_instances())
with zipfile.ZipFile(out, "a") as z: z.writestr("overrides/../../../fora.txt", "x")
try: modpacks.import_mrpack(out); check(False, "must refuse")
except ValueError: check(len(list_instances()) == count and not list(Path(tmp).rglob("fora.txt")), "a pack that tries to leave its folder makes nothing")

# --- tasks
T = lambda *a: datetime(*a).timestamp()
day = tasks.new(time="04:00", days=[0, 1, 2, 3, 4]); fri = T(2026, 12, 18, 12); mon = T(2026, 12, 21, 4)
check(tasks.next_time(day, fri) == mon and tasks.next_time(day, mon - 1) == mon and tasks.next_time(day, mon) == T(2026, 12, 22, 4) and tasks.next_time({**day, "on": False}, fri) is None, "next time, skipping the weekend")
check([x[1] for x in tasks.due([day], mon - 3, mon + 2)] == [0] and tasks.due([day], mon + 2, mon + 7) == [] and [x[1] for x in tasks.due([day], mon - 302, mon - 297)] == [300] and [x[1] for x in tasks.due([day], mon - 62, mon - 57)] == [60], "once, with the two warnings")
check(tasks.due([day], mon - 7200, mon + 3600) == [] and tasks.due([day], mon, mon - 50) == [], "missed while the PC slept, or the clock went back")
hits = [t for t in range(0, 20000, 5) if any(not l for _x, l in tasks.due([tasks.new(mode="every", minutes=60, action="backup")], 1e9 + t, 1e9 + t + 5, 1e9))]; check(hits == [3595, 7195, 10795, 14395, 17995], "every hour since the server is on")
check(tasks.due([tasks.new(mode="every", minutes=60)], mon, mon + 5, None) == [], "no count with the server off"); both = [tasks.new(id="r"), tasks.new(action="backup", id="b")]; check([t["id"] for t, l in tasks.due(both, T(2026, 12, 21, 3, 59, 58), T(2026, 12, 21, 4, 0, 3))] == ["b", "r"], "the backup comes before the restart")
check(tasks.clean("oi\nstop\r\nop x") == "oi stop op x" and all(tasks.problem(tasks.new(**k)) for k in ({"time": "25:00"}, {"days": []}, {"action": "x"}, {"action": "say"}, {"action": "command", "text": "/"}, {"mode": "every", "minutes": 1}, {"mode": "every", "action": "start"})) and not tasks.problem(tasks.new()), "one line only, and what cannot be saved")
check(tasks.describe(day) == ("Restart the server", "Monday to Friday at 04:00") and tasks.describe(tasks.new(mode="every", minutes=90, action="command", text="/x"))[1].startswith("Every 90 minutes"), "in words")
ex.put("a/../b", "tasks", [day]); ex.put("a/../b", "discord", {"url": "u"}); check(ex.load("a/../b") == {"tasks": [day], "discord": {"url": "u"}} and all(p.parent == ex.FOLDER for p in ex.FOLDER.iterdir()) and (os.name != "posix" or oct(next(ex.FOLDER.iterdir()).stat().st_mode)[-3:] == "600"), "kept in a private file"); ex.drop("a/../b"); check(ex.load("a/../b") == {"tasks": [], "discord": {}}, "and deleted")

# --- Discord
got, answers = [], []


class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))); code, body = answers.pop(0) if answers else (204, {}); b = json.dumps(body).encode() if code != 204 else b""
        self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def log_message(self, *a): pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=web.serve_forever, daemon=True).start(); url = f"http://127.0.0.1:{web.server_port}/hook-secret"
HOOK = "https://discord.com/api/webhooks/123456789012345678/" + "a" * 68
check(discord.clean_url(" " + HOOK + "\n") == HOOK and not any(map(discord.clean_url, (HOOK.replace("discord.com", "discord.com.evil.x"), HOOK.replace("https", "http"), HOOK + "/../x", "", None, "https://x/" + HOOK))), "only addresses of Discord")
check(discord.wants({"active": True, "url": HOOK}, "on") and not discord.wants({"active": True, "url": HOOK}, "address") and not discord.wants({"url": HOOK}, "on") and not discord.wants({}, "on"), "nothing is sent without being turned on, and the address only if asked")
discord.post(url, "oi @everyone"); check(got[-1]["allowed_mentions"] == {"parse": []} and got[-1]["content"] == "oi @everyone", "nobody is pinged")
answers += [(429, {"retry_after": 0.2})]; got.clear(); discord.post(url, "x"); check(len(got) == 2, "waits when Discord asks")
def err(u, a):
    answers[:] = a
    try: discord.post(u, "x", tries=2)
    except discord.HookError as e: return str(e)
check("does not know" in err(url, [(404, {})]) and "error 500" in err(url, [(500, {})] * 2), "deleted webhook and Discord with problems"); e = err("http://127.0.0.1:1/hook-secret", []); check("reach" in e and "secret" not in e, "the address never shows up in an error")
res = []; s = discord.Sender(lambda *a: res.append(a), gather=0.3); answers.clear(); got.clear()
for k in range(5): s.put("a", url, f"m{k}")
check(s.flush() and len(got) == 1 and got[0]["content"] == "m0\nm1\nm2\nm3\nm4" and res == [("a", "")], "notices close together go as one, and closing waits for them")
msgs = [discord.message(k, "Meu_server*", "Ana_B", "x.y:1") for k in (*discord.KINDS, "again", "restart", "test")]; check(all("Meu\\_server\\*" in x for x in msgs) and "Ana\\_B" in msgs[3] and "`x.y:1`" in msgs[0], "names do not turn into formatting")

# --- lag: what real servers answered
V = "[21:33:50] [Server thread/INFO]: "; P = "[21:35:38 INFO]: "; N = V + "System chat: "; F = "[21:35:38] [Server thread/INFO] [minecraft/DedicatedServer]: "
for pre, perc in ((V, "Percentiles: P50: 0.7ms P95: 2.3ms P99: 3.0ms, sample: 100"), (P, "Percentiles: P50: 0.7ms P95: 2.3ms P99: 3.0ms, sample: 100"), (N, "Percentiles: P50: 0.4ms P95: 0.5ms P99: 0.7ms. Sample: 100"), (F, "Percentiles: P50: 0.7ms P95: 2.3ms P99: 3.0ms, sample: 100")):
    a = lag.Meter(); assert a.question(100) == "tick query" and a.question(105) == ""
    mine = [a.feed(x, 100.1) for x in (pre + "The game is running normally", pre + "Target tick rate: 20.0 per second.", "Average time per tick: 80.0ms (Target: 50.0ms)", pre + perc)]; a.sample(500, 2, 101)
    check(mine == [True] * 4 and a.points[-1].tps == 12.5 and a.verdict(now=102)[0] == "wait" and a.question(105) == "tick query" and not a.feed(pre + "Ana joined the game", 106), "tick query: " + pre[:30])
for pre, unk in ((V, "Unknown command. Try /help for a list of commands"), (V, "Unknown command")):
    a = lag.Meter(); a.question(100); assert a.feed(pre + unk, 100.1) and a.how == "age"; assert a.question(101) == "time query gametime"; assert a.feed(pre + "Time is 160", 101); a.question(106); a.feed(pre + "Time is 220", 106); check(abs(a.tps - 12) < .01, "old servers: age of the world")
a = lag.Meter(); a.question(100); assert a.feed(V + "Unknown or incomplete command, see below for error", 100.1) and a.feed(V + "tick query<--[HERE]", 100.1) and a.question(101) == "time query gametime"; check(a.feed(V + "The time is 161", 101), "1.13 to 1.20.2")
a = lag.Meter(); a.question(1); a.feed(V + "Unknown command", 1.1); a.question(2); a.feed(V + "Unknown command", 2.1); check(a.question(50) == "" and a.verdict(now=50)[1] == "No TPS here", "no way to measure")
a = lag.Meter(); check(not a.feed(V + "The game is running normally") and not a.feed(V + "<Ana> The time is 12"), "answers to the person and the chat stay in the console"); a.question(); check(not a.feed(V + "<Ana> The game is running normally"), "the chat cannot answer")
a = lag.Meter(); a.question(100); a.feed("Average time per tick: 3.0ms (Target: 50.0ms)", 100); a.sample(1, 0, 101); assert a.verdict(now=101)[0] == "on"; a.feed(V + "Can't keep up! Is the server overloaded? Running 2034ms or 40 ticks behind", 102); check(a.verdict(now=103)[1] == "It choked a little" and a.verdict(now=500)[0] == "on", "can't keep up")
a.feed(P + "Server empty for 60 seconds, pausing", 110); a.sample(1, 0, 111); check(a.points[-1].tps is None and a.verdict(now=111)[1] == "Sleeping", "an empty server sleeps, it has no lag"); a.feed(V + "Ana joined the game", 120); check(not a.asleep, "and wakes up")

if os.environ.get("NET"):
    import importlib
    importlib.reload(pc); from igorsbox.modrinth import API; from igorsbox.core import S
    i = Instance.create("Real", "1.21.4", "fabric", "0.16.14"); from igorsbox import modrinth
    for p, t in (("sodium", "mod"), ("lithium", "mod"), ("fabric-api", "mod")): modrinth.install_project(p, "1.21.4", "fabric", t, i.game_dir)
    c, inside, missing, left = pc.make(i.game_dir, i.name, i.mc, i.loader, i.loader_version, "a.b:1"); d = pc.unpack(c); f, gone = pc.resolve(d); n = pc.build(d, f, Progress()); same = lambda x: {p.name: p.read_bytes() for p in (x.game_dir / "mods").iterdir()}
    check(len(inside) == 3 and not missing and not gone and same(n) == same(i), "real Modrinth: the copy is identical"); print("     ", c, [t for _a, _b, t in f])
print("FAILED:", bad, flush=True); os._exit(bool(bad))
