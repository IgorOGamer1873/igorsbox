"""Can a player enter? Real servers: the live test and one made by the Server Manager. Usage: IGORSBOX_TEST_EULA=1 CHECKER_HOME=folder python3 tests/test_minecraft_join.py 26.4.1 ..."""
import json, os, queue, re, socket, struct, subprocess, sys, tempfile, zipfile
from pathlib import Path
if os.environ.get("IGORSBOX_TEST_EULA") != "1":
    sys.exit("Set IGORSBOX_TEST_EULA=1 if you agree to the Minecraft EULA.")
home = os.environ.get("CHECKER_HOME") or tempfile.mkdtemp()
os.environ.update(HOME=home, XDG_DATA_HOME=home + "/d", XDG_CONFIG_HOME=home + "/c", XDG_CACHE_HOME=home + "/k", IGORSBOX_LANG="en")
sys.path.insert(0, os.environ.get("CODE") or str(Path(__file__).resolve().parents[1]))
from igorsbox import core, datapacks as dp, dplive, dptest, paths, servers
paths.ensure()


def varint(n):
    out = b""
    while True:
        b, n = n & 127, n >> 7
        out += bytes([b | (128 if n else 0)])
        if not n:
            return out


def text(s):
    return varint(len(s.encode())) + s.encode()


class Door:
    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port), 10); self.s.settimeout(20); self.port = port

    def send(self, pid, data=b""):
        p = varint(pid) + data; self.s.sendall(varint(len(p)) + p)

    def num(self, read):
        n = i = 0
        while True:
            b = read(1)[0]; n |= (b & 127) << 7 * i; i += 1
            if not b & 128:
                return n

    def read(self, n):
        out = b""
        while len(out) < n:
            x = self.s.recv(n - len(out))
            if not x:
                raise EOFError("closed")
            out += x
        return out

    def packet(self):
        data = self.read(self.num(self.read)); return data[0], data[1:]

    def hello(self, proto, nxt):
        self.send(0, varint(proto) + text("127.0.0.1") + struct.pack(">H", self.port) + varint(nxt))


def protocol(jar):
    with zipfile.ZipFile(jar) as z:
        return json.loads(z.read("version.json"))["protocol_version"]


def knock(port, proto, name="Visita"):
    """-> "" when the server lets the player in, or the reason it gives for not letting."""
    d = Door(port); d.hello(proto, 2)
    d.send(0, text(name) + (bytes(16) if proto >= 764 else b"\0" if proto >= 761 else b"\0\0" if proto >= 759 else b""))
    pid, data = d.packet(); d.s.close()
    return "" if pid in (2, 3) else data.decode(errors="replace")  # 2 = welcome, 3 = turns on compression (comes right before the welcome)


bad = 0
for mc in sys.argv[1:]:
    java, jar = dptest.prepare(mc, "", core.Progress()); fmt = dp.format_for_mc(mc)
    root = dp.create_pack(tempfile.mkdtemp(), "porta", "x", fmt, "demo"); q = queue.Queue()
    live = dplive.Live(root, mc, java, jar, lambda k, d: k == "state" and d in ("ready", "failed") and q.put(d)); live.start()
    try:
        assert q.get(timeout=240) == "ready", live.log[-9:]
        why = knock(live.port, protocol(jar))
    finally:
        live.close()
    if why:
        print("".join(x + "\n" for x in live.log[-12:]))
    print("ok  " if not why else "FAIL", mc, "live test", why[:120], flush=True); bad += bool(why)
    srv = servers.create("Porta", "vanilla", mc)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); srv.port = s.getsockname()[1]
    try:
        java = servers.install(srv, "", core.Progress()); (srv.dir / "eula.txt").write_text("eula=true\n")
        servers.write_props(srv.dir / "server.properties", {"online-mode": "false", "server-ip": "127.0.0.1"})  # a visitor without an account; everything else as the Server Manager made it
        p = subprocess.Popen([java, "-Xmx1536M", f"-DbundlerRepoDir={dptest.BASE / 'bundler'}", "-jar", str(jar), "nogui"], cwd=srv.dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            log = []
            for ln in p.stdout:
                log.append(ln)
                if re.search(r"\]: Done \(", ln):
                    break
            assert p.poll() is None and "Done" in log[-1], log[-9:]
            why = knock(srv.port, protocol(jar))
        finally:
            p.communicate("stop\n", timeout=60)
    finally:
        srv.delete()
    print("ok  " if not why else "FAIL", mc, "new server", why[:120], flush=True); bad += bool(why)
print("FAILURES:", bad); sys.exit(bool(bad))
