"""playit.gg logic against a local imitation. AGENT=1 also downloads the real program and talks to it (it only sees the imitation)."""
import json, os, stat, subprocess, sys, tempfile
from pathlib import Path
tmp = tempfile.mkdtemp(); os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l")
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).parent)]
from playit_fake import KEY, PROGRAM, Site
from igorsbox import paths, playit
paths.ensure(); site = Site(); playit.API = site.url; bad = []


def check(x, name="?"):
    if not x: bad.append(name); print("FAIL", name)


def fails(fn, code):
    try: fn()
    except playit.PlayitError as e: check(e.code == code, f"{e.code} != {code}"); return e
    check(False, code)


c = playit.Claim(); check(len(c.code) == 10 and c.url.endswith(c.code)); check(not c.step() and not c.seen, "nobody opened it"); site.claim = "WaitingForUser"; check(not c.step() and c.seen, "open")
site.claim = "UserRejected"; fails(c.step, "UserRejected"); fails(playit.rundata, "AuthRequired"); site.claim = "UserAccepted"; check(c.step() and playit.secret() == KEY, "key saved")
if not paths.IS_WIN: check(stat.S_IMODE(playit.secret_file().stat().st_mode) == 0o600, "only the person reads the key")
check(not any(KEY in json.dumps(b) for _p, b in site.calls), "the key only goes in the header")
d, a = playit.ensure("s1", "Mundo do João é ótimo ✨ e tem um nome enorme", 25565); check(playit.address(d, a) == "", "still preparing"); d, b = playit.ensure("s1", "x", 25565); check(a == b and playit.address(d, a) == "mundo-1.gl.joinmc.link", "same address again")
check(site.tunnels[a]["name"] == "Mundo do Joao e otimo e tem um", site.tunnels[a]["name"]); check(playit.clean_name("★") == "Igors Box")
site.tunnels[a]["agent_config"]["fields"].append({"name": "proxy_protocol", "value": "proxy-protocol-v2"}); d, b = playit.ensure("s1", "x", 25570); check(a == b and playit.field(d["tunnels"][0], "local_port") == "25570" and playit.field(d["tunnels"][0], "proxy_protocol") == "proxy-protocol-v2", "port follows")
check(len(site.tunnels) == 1); d, b = playit.ensure("s2", "y", 25566); check(a != b and len(site.tunnels) == 2, "one address per server")
site.tunnels.pop(a); d, b = playit.ensure("s1", "x", 25570); check(a != b and b in site.tunnels, "deleted on the site: made again")
playit.save_links({}); site.slow = 0; playit.rundata(); d, n = playit.ensure("s1", "x", 25570); check(n == b, "reuses one that fits"); check(not playit.shared("s1")); playit.set_shared("s1", True); check(playit.shared("s1") and playit.links()["s1"]["tunnel"] == n)
v = playit.create("voz", 24454, "udp"); check(site.tunnels[v]["port_type"] == "udp"); playit.delete(v); e = fails(lambda: playit.delete(v), "TunnelNotFound"); check(str(e) == playit.ERRORS["TunnelNotFound"]); check(playit.drop_server("s1") == n and not playit.shared("s1"))
fails(lambda: playit.create("x", 80, "tcp"), "RequiresPlayitPremium"); site.fail["/v1/tunnels/create"] = (400, {"status": "fail", "data": "RequiresVerifiedAccount"}); e = fails(lambda: playit.create("x", 1), "RequiresVerifiedAccount"); check("e-mail" in str(e))
site.fail["/v1/tunnels/create"] = (200, {"oi": 1}); fails(lambda: playit.create("x", 1), "answer"); site.fail["/v1/tunnels/create"] = (429, {}); fails(lambda: playit.create("x", 1), "busy"); site.fail.clear()
playit.save_secret("cd" * 32); check(isinstance(fails(playit.rundata, "InvalidAgentKey"), playit.KeyRefused), "refused"); fails(lambda: playit.save_secret('x"\n'), "key"); playit.forget(); check(not playit.secret() and not playit.links()); playit.API = "http://127.0.0.1:9"; fails(playit.rundata, "offline"); playit.API = site.url
k = playit.Link(); p = subprocess.run([sys.executable, "-c", PROGRAM], input=k.subscribe(), capture_output=True, text=True); got = [k.feed(x) for x in p.stdout.splitlines()]; check(got == ["hello", "state", "state", "stats"] and k.state == "online" and k.stats["active_tcp"] == 2, got)
for st, want in (("has_invalid_secret", "bad_key"), ("disabled_over_limit", "over_limit"), ("error", "error"), ("starting", "starting")):
    k.feed(json.dumps({"message_kind": "event", "data": {"event": {"type": "lifecycle", "data": {"state": st, "data": {"message": "m"}}}}})); check(k.state == want, st)
k.feed("lixo " + KEY); check(k.log[-1] == "lixo …"); k = playit.Link(); k.feed('{"message_kind":"hello","data":{"protocol":{"ipc_version":9}}}'); check(k.state == "error" and "9" in k.error)
m = playit.platform.machine; playit.platform.machine = lambda: "sparc"; fails(playit.agent_file, "cpu"); playit.platform.machine = m
if os.environ.get("AGENT"):
    f = playit.prepare(); check(playit.prepare() == f and playit._sum(f) == playit.agent_file()[1][1]); f.write_bytes(b"x"); check(playit._sum(playit.prepare()) == playit.agent_file()[1][1], "a changed file is replaced")
    import queue, threading, time
    playit.save_secret(KEY); p = subprocess.Popen(playit.command(f), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env={"HOME": tmp, "API_BASE": site.url}); q = queue.Queue()
    threading.Thread(target=lambda: [q.put(x) for x in p.stdout], daemon=True).start(); k, seen, end = playit.Link(), [], time.time() + 12
    while time.time() < end and not (k.ready and k.state != "starting"):
        try: x = k.feed(q.get(timeout=0.5))
        except queue.Empty: continue
        if x == "hello": p.stdin.write(k.subscribe()); p.stdin.flush()
        seen.append(x)
    print("real program:", k.ready, k.state, k.error[:200], seen[:6], k.log[-3:]); check(k.ready, "the real program answered")
    t = time.time(); p.stdin.close(); check(p.wait(10) is not None, "ends with us"); print(f"closed in {time.time() - t:.1f}s rc={p.returncode}", p.stderr.read()[-300:])
print("ALL OK" if not bad else "FAILED", bad); sys.exit(bool(bad))
