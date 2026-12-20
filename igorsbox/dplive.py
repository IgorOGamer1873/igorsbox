"""Live test: a vanilla server with a world only for testing that stays on while the datapack is edited (no Qt).

Each save copies the datapack into the test world and reloads it; what Minecraft complained about comes back with file and line.
Like dptest: only this PC can reach it (127.0.0.1), it never uses a real world, and the EULA must be accepted first."""
import hashlib
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .i18n import _tr
from . import datapacks as dp, dphistory, dptest, paths, servers
from .core import NO_WINDOW

WORLDS = paths.DATA / "test-worlds"
OPEN = set()  # folders with a server on, so the cleaning leaves them alone
JOINED = re.compile(r"^\[[^\]]*\] \[Server thread/INFO\](?: \[[^\]]*\])?: (?:System chat: )?(\w{1,16})(?: \(formerly known as \w{1,16}\))? (joined|left) the game$")
END = "Unknown command or insufficient permissions"
# What /reload reads again. Everything else (enchantments, dialogs, biomes…) is read only when the world opens.
RELOADS = {"function", "functions", "recipe", "recipes", "advancement", "advancements", "loot_table", "loot_tables", "predicate", "predicates",
           "item_modifier", "item_modifiers", "structure", "structures", "tags"}


def world_dir(pack, mc):
    h = hashlib.sha1(str(Path(pack).resolve()).encode()).hexdigest()[:10]
    return WORLDS / f"{re.sub(r'[^A-Za-z0-9_.-]+', '_', Path(pack).name)[:30] or 'pack'}-{h}-{mc}"


def needs_restart(old, new):
    """old/new: {relative file: sum} of the datapack. True when something changed that /reload does not read."""
    for _status, f in dphistory.compare(old, new):
        parts = Path(f).parts
        if f == "pack.mcmeta" or (parts[0] == "data" and len(parts) > 3 and parts[2] not in RELOADS):
            return True
    return False


class Live:
    """on(kind, data) is called from another thread. kinds: state (starting, ready, reloading, failed, stopped), problems [Problem],
    answer (function, [lines]), player (name, joined)."""

    def __init__(self, pack, mc, java, jar, on):
        self.pack, self.mc, self.java, self.jar, self.on = Path(pack), mc, java, jar, on
        self.fmt = dp.read_format(pack) or 48
        self.dir = world_dir(pack, mc)
        self.state, self.proc, self.port, self.players, self.files = "stopped", None, 0, set(), {}
        self.log, self.took, self.restarted = [], 0.0, False
        self._todo, self._lines = queue.Queue(), None
        self._closing = threading.Event()
        self._worker = threading.Thread(target=self._work, daemon=True)

    # --- what the window calls
    def start(self):
        self._todo.put(("start", None))
        self._worker.start()

    def sync(self):
        """The datapack changed on disk."""
        self._todo.put(("sync", None))

    def run(self, function, args=""):
        self._todo.put(("run", (function, args)))

    def new_world(self):
        self._todo.put(("new", None))

    def close(self, wait=10):
        """Stop the server. Safe to call more than once."""
        self._closing.set()
        p = self.proc
        if p and p.poll() is None:
            try:
                p.stdin.write("stop\n")
                p.stdin.flush()
                p.wait(wait)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                p.kill()
                p.wait()
        self._todo.put(("end", None))
        OPEN.discard(self.dir)

    @property
    def address(self):
        return f"127.0.0.1:{self.port}"

    # --- the worker
    def _set(self, state):
        self.state = state
        self.on("state", state)

    def _work(self):
        while not self._closing.is_set():
            what, arg = self._todo.get()
            if what == "sync":  # several saves in a row become one reload
                while True:
                    try:
                        nxt = self._todo.get_nowait()
                    except queue.Empty:
                        break
                    if nxt[0] != "sync":
                        self._todo.queue.appendleft(nxt)
                        break
            if self._closing.is_set() or what == "end":
                break
            try:
                getattr(self, "_do_" + what)(*(arg or ()))
            except (OSError, RuntimeError) as e:
                if not self._closing.is_set():
                    self._kill()
                    self.on("problems", [dptest.Problem("error", "", 0, str(e))])
                    self._set("failed")
        self._kill()
        self._set("stopped")

    def _copy(self):
        """The datapack, as it is on disk now, goes to the test world."""
        self.files = dphistory.current(self.pack)
        dest = self.dir / "world" / "datapacks" / self.pack.name
        for n in [p for p in dphistory.pack_files(dest)] if dest.is_dir() else []:
            if n not in self.files:
                (dest / n).unlink()
        have = dphistory.current(dest) if dest.is_dir() else {}
        for n, h in self.files.items():
            if have.get(n) != h:
                (dest / n).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(self.pack / n, dest / n)

    def _do_start(self):
        self._kill()
        began = time.time()
        self._set("starting")
        OPEN.add(self.dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "eula.txt").write_text("eula=true\n")
        s = servers.socket.socket()
        try:
            s.bind(("127.0.0.1", self.port))  # the same address as before, when it is still free
        except OSError:
            s.close()
            s = servers.socket.socket()
            s.bind(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()
        servers.write_props(self.dir / "server.properties", {
            "server-ip": "127.0.0.1", "server-port": self.port, "online-mode": "false", "white-list": "false", "enforce-secure-profile": "false", "level-type": "minecraft\\:flat",
            "generate-structures": "false", "view-distance": 8, "simulation-distance": 6, "spawn-protection": 0, "max-tick-time": -1, "pause-when-empty-seconds": -1,
            "gamemode": "creative", "enable-rcon": "false", "enable-query": "false", "sync-chunk-writes": "false", "motd": f"Igor's Box - {self.pack.name}", "max-players": 8})
        self._copy()
        self.proc = subprocess.Popen([self.java, "-Xmx1536M", f"-DbundlerRepoDir={dptest.BASE / 'bundler'}", "-jar", str(self.jar), "nogui"], cwd=self.dir,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                     errors="replace", bufsize=1, creationflags=NO_WINDOW)
        self._lines = queue.Queue()
        threading.Thread(target=self._pump, args=(self.proc, self._lines), daemon=True).start()
        got, ok = self._wait(lambda l: re.search(r"\]: Done \(", l) is not None, 300)
        self.took = time.time() - began
        self._report(got)
        self._set("ready" if ok else "failed")
        if not ok:
            self._kill()

    def _do_sync(self):
        if self.state != "ready" or not self._alive():
            self.restarted = True
            return self._do_start()
        new = dphistory.current(self.pack)
        if new == self.files:
            return
        self.restarted = needs_restart(self.files, new)
        if self.restarted:
            return self._do_start()
        self._set("reloading")
        began = time.time()
        self._copy()
        got = self._send("reload")
        self.took = time.time() - began
        self._report(got)
        self._set("ready")

    def _do_run(self, function, args):
        if self.state != "ready" or not self._alive():
            return
        who = next(iter(sorted(self.players)), "")
        cmd = (f"execute as {who} at @s run " if who else "") + f"function {function}" + (f" {args}" if args else "")
        out = [re.sub(r"^(?:System chat: |\[Not Secure\] )", "", r[1]) for r in dptest.records(self._send(cmd))]
        self.on("answer", (function, [x for x in out if not x.startswith("Running function") and not dptest.NOISE.search(x)]))

    def _do_new(self):
        self._kill()
        shutil.rmtree(self.dir, ignore_errors=True)
        self._do_start()

    # --- the server
    def _alive(self):
        return self.proc is not None and self.proc.poll() is None

    def _pump(self, proc, q):
        for ln in proc.stdout:
            ln = ln.rstrip("\r\n")
            self.log.append(ln)
            del self.log[:-4000]
            m = JOINED.match(ln)
            if m:
                name, came = m.group(1), m.group(2) == "joined"
                (self.players.add if came else self.players.discard)(name)
                if came:  # it is a world for testing: who enters can use commands
                    try:
                        proc.stdin.write(f"op {name}\n")
                        proc.stdin.flush()
                    except (OSError, ValueError):
                        pass
                self.on("player", (name, came))
            q.put(ln)
        q.put(None)

    def _wait(self, test, limit):
        """-> (lines read, whether `test` was true for the last one)"""
        out, end = [], time.time() + limit
        while time.time() < end and not self._closing.is_set():
            try:
                ln = self._lines.get(timeout=0.2)
            except queue.Empty:
                continue
            if ln is None:
                return out, False
            out.append(ln)
            if test(ln):
                return out, True
        return out, False

    def _send(self, cmd):
        """Run a console command and return the lines that came out until it ended."""
        while not self._lines.empty():  # what happened between two commands is not an answer to this one
            if self._lines.get() is None:
                raise RuntimeError(_tr("The test server closed."))
        self.proc.stdin.write(f"{cmd}\nhelp igorsbox-end\n")  # help for a word that does not exist: the answer is seen only here, not in the chat
        self.proc.stdin.flush()
        got, ok = self._wait(lambda l: END in l, 120)
        if not ok:
            raise RuntimeError(_tr("The test server stopped answering."))
        return got[:-1]

    def _report(self, lines):
        self.on("problems", dptest.find_problems(lines, self.fmt, self.pack))

    def _kill(self):
        p, self.proc = self.proc, None
        self.players.clear()
        if p and p.poll() is None:
            try:
                p.stdin.write("stop\n")
                p.stdin.flush()
                p.wait(20)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                p.kill()
                p.wait()


def clear_worlds():
    shutil.rmtree(WORLDS, ignore_errors=True)
