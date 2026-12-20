"""Runs a datapack in a throw-away vanilla server and reads what Minecraft itself says about it (no Qt).

The server listens only on 127.0.0.1, uses a new flat world every time and is deleted afterwards. Nothing here touches real worlds.
The Minecraft EULA must be accepted by the person first (`eula=True`)."""
import json
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import _tr
from . import datapacks as dp, installer, java as javamod, paths, servers
from .core import NO_WINDOW, download

BASE = paths.CACHE / "dptest"
REC = re.compile(r"^\[[^\]]*\] \[([^\]]*)/(TRACE|DEBUG|INFO|WARN|ERROR|FATAL)\](?: \[[^\]]*\])?: (.*)$")
NOISE = re.compile(r"OFFLINE/INSECURE|Display entityNot a string|The server will make no attempt|While this makes the game possible|To change this, set|Ambiguity between arguments"
                   r"|Can't keep up|Failed to (?:get|retrieve) .*(?:processor|system|graphics)|hardware info|advanced terminal|sun\.misc\.Unsafe|"
                   r"restricted method|native access|server\.properties|Failed to load properties|server icon|NVIDIA|spark|No key layers|Server overloaded", re.I)


@dataclass
class Problem:
    level: str  # error | warn
    file: str   # path inside the datapack, "" when unknown
    line: int
    message: str


@dataclass
class Result:
    started: bool = False
    problems: list = field(default_factory=list)
    log: str = ""
    outputs: list = field(default_factory=list)  # [(function, [answers])]
    mc: str = ""
    blocked: bool = False  # 26.3+: a broken JSON keeps the world from opening, so the functions were never checked


def records(lines):
    """Log lines -> [(level, text with its continuation lines)]."""
    out = []
    for ln in lines:
        m = REC.match(ln)
        if m:
            out.append([m.group(2), m.group(3)])
        elif out:
            out[-1][1] += "\n" + ln
    return out


def _file_of(text, fmt, root):
    """The datapack file a message talks about."""
    m = re.search(r"from '?([a-z0-9_.\-]+):([a-z0-9_./\-]+\.(?:json|mcfunction))", text)
    if m:
        return f"data/{m.group(1)}/{m.group(2)}"
    head = text.split("\n")[0]
    m = re.search(r"element (?:minecraft:)?(\w+)[:/]([a-z0-9_.\-]+):([a-z0-9_./\-]+)", head)  # up to 1.21.1
    if m and m.group(1).rstrip("s") in REG_KIND:
        return dp.rel_path(REG_KIND[m.group(1).rstrip("s")], m.group(2), m.group(3), fmt)
    m = re.search(r"(?:function|tag|recipe|advancement|table|predicate|modifier|file|element|entry) '?#?([a-z0-9_.\-]+):([a-z0-9_./\-]+)", head)
    if not m:
        return ""
    ns, name = m.groups()
    low = head.lower()
    order = [k[0] for k in dp.KINDS]
    for word, kinds in (("function", ["function"]), ("tag", ["tag_function", "tag_item", "tag_block"]), ("recipe", ["recipe"]), ("advancement", ["advancement"]),
                        ("table", ["loot_table"]), ("predicate", ["predicate"]), ("modifier", ["item_modifier"])):
        if word in low:
            order = kinds + order
    for k in order:
        rel = dp.rel_path(k, ns, name, fmt)
        if (Path(root) / rel).exists():
            return rel
    return ""


def _reason(rows):
    """The most useful line of a Java error: the last "Caused by", without exception class names."""
    causes = [r for r in rows if r.strip() and not re.match(r"\s+(at |\.\.\. )", r)]
    detail = next((c for c in reversed(causes) if "Exception" in c or "Error" in c), causes[-1] if causes else "")
    return re.sub(r"^(?:Caused by: )?(?:[\w.$]+(?:Exception|Error): )+", "", detail.strip())


REG_KIND = {"advancement": "advancement", "recipe": "recipe", "loot_table": "loot_table", "predicate": "predicate", "item_modifier": "item_modifier"}


def _registry_errors(text, fmt):
    """26.3+ reports every broken JSON in one block: "> Errors in registry X:" / ">> Errors in element a:b:"."""
    out, reg = [], ""
    for part in re.split(r"(?m)^(?=>)", text):
        m = re.match(r"> Errors in registry ([\w:./\-]+):", part)
        if m:
            reg = m.group(1).removeprefix("minecraft:")
            continue
        m = re.match(r">> Errors in element ([a-z0-9_.\-]+):([a-z0-9_./\-]+):", part)
        if not m:
            continue
        kind = REG_KIND.get(reg)
        rel = dp.rel_path(kind, m.group(1), m.group(2), fmt) if kind else f"data/{m.group(1)}/{reg}/{m.group(2)}.json"
        ln = re.search(r"at line (\d+) column", part)
        out.append(Problem("error", rel, int(ln.group(1)) if ln else 0, _reason(part.split("\n")[1:])[:1500]))
    return out


def find_problems(lines, fmt, root):
    ns = set(dp.namespaces(root))
    out, seen = [], set()
    for level, text in records(lines):
        if level not in ("ERROR", "WARN", "FATAL") or NOISE.search(text.split("\n")[0]):
            continue
        if "> Errors in registry" in text:
            found = _registry_errors(text, fmt)
            if found:
                out += found
                continue
        rows = text.split("\n")
        msg, detail = rows[0], _reason(rows[1:])
        rel = _file_of(text, fmt, root)
        mine = bool(rel) or any(f"{n}:" in text for n in ns - {"minecraft"})
        if level == "WARN" and not mine:
            continue
        ln = re.search(r"on line (\d+)", text)
        full = msg + (f"\n{detail}" if detail and detail not in msg else "")
        key = (rel, ln.group(1) if ln else "", full)
        if key not in seen:
            seen.add(key)
            out.append(Problem("warn" if level == "WARN" else "error", rel, int(ln.group(1)) if ln else 0, full[:1500]))
    return out


def versions_for(fmt):
    """Minecraft releases that use this pack format, newest first (then every other known release)."""
    from . import cmdtree
    try:
        rel = [(v["id"], v["format"]) for v in cmdtree.fetch_versions() if v["type"] == "release" and v["format"]]
    except Exception:  # noqa: BLE001
        rel = [(v, dp.table_format(v)) for v in dp.COMMON_VERSIONS]
    rel = [(v, f) for v, f in rel if f and f >= 4]
    return [v for v, f in rel if f == fmt], [v for v, f in rel if f != fmt]


def function_ids(root, fmt):
    """Functions of the pack that can be run by hand (macros need arguments, so they are left out)."""
    out = []
    for ns in dp.namespaces(root):
        base = Path(root) / "data" / ns / dp.folder("function", fmt)
        for f in sorted(base.rglob("*.mcfunction")) if base.is_dir() else []:
            try:
                if any(x.lstrip().startswith("$") for x in f.read_text(encoding="utf-8").splitlines()):
                    continue
            except (OSError, UnicodeDecodeError):
                continue
            out.append(f"{ns}:{f.relative_to(base).with_suffix('').as_posix()}")
    return out


def prepare(mc, custom_java, prog, auto=True):
    """Download the official server (kept for next time) and find the right Java. -> (java, jar)"""
    prog.status(_tr("Reading version data…"))
    base = installer.load_version_json(mc)
    dl = (base.get("downloads") or {}).get("server")
    if not dl:
        raise RuntimeError(_tr("Minecraft {} has no official server download.").format(mc))
    jar = BASE / "jars" / f"{mc}.jar"
    prog.status(_tr("Downloading Minecraft {} server…").format(mc))
    download(dl["url"], jar, dl.get("sha1"), dl.get("size"), prog)
    java = javamod.ensure_java(custom_java, (base.get("javaVersion") or {}).get("majorVersion", 8), prog, auto=auto)
    return java, jar


def run(pack, mc, java, jar, prog, functions=(), eula=False, start_timeout=300, settle=3.0, extra=()):
    """Start the server with the datapack, run `functions`, stop it and return a Result."""
    if not eula:
        raise RuntimeError(_tr("The Minecraft EULA was not accepted."))
    pack, fmt = Path(pack), dp.read_format(pack) or 48
    BASE.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="run-", dir=BASE))
    res, proc, lines = Result(mc=mc), None, []
    q = queue.Queue()
    try:
        (work / "eula.txt").write_text("eula=true\n")
        s = servers.socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        servers.write_props(work / "server.properties", {
            "server-ip": "127.0.0.1", "server-port": port, "online-mode": "false", "white-list": "false", "level-type": "minecraft\\:flat", "generate-structures": "false",
            "view-distance": 3, "simulation-distance": 3, "spawn-protection": 0, "max-tick-time": -1, "pause-when-empty-seconds": -1,
            "enable-rcon": "false", "enable-query": "false", "sync-chunk-writes": "false", "motd": "datapack test", "max-players": 1})
        (work / "world" / "datapacks").mkdir(parents=True)
        dp.install(pack, work / "world")
        prog.status(_tr("Starting a test server ({})…").format(mc))
        proc = subprocess.Popen([java, "-Xmx1536M", f"-DbundlerRepoDir={BASE / 'bundler'}", "-jar", str(jar), "nogui"], cwd=work,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                errors="replace", bufsize=1, creationflags=NO_WINDOW)

        def pump():
            for ln in proc.stdout:
                q.put(ln.rstrip("\r\n"))
            q.put(None)

        threading.Thread(target=pump, daemon=True).start()

        def wait(test, limit):
            """Collect lines until `test(line)`; False when the server ended or time ran out."""
            end = time.time() + limit
            while time.time() < end:
                prog.check()
                try:
                    ln = q.get(timeout=0.2)
                except queue.Empty:
                    continue
                if ln is None:
                    return False
                lines.append(ln)
                if test(ln):
                    return True
            return False

        n = 0

        def send(cmd):
            """Run a console command and return what the server answered."""
            nonlocal n
            n += 1
            mark, at = f"igorsbox-mark-{n}", len(lines)
            proc.stdin.write(f"{cmd}\nsay {mark}\n")
            proc.stdin.flush()
            if not wait(lambda l: mark in l, 60):
                raise RuntimeError(_tr("The test server stopped answering."))
            return [r[1] for r in records(lines[at:]) if mark not in r[1]]

        res.started = wait(lambda l: re.search(r"\]: Done \(", l) is not None, start_timeout)
        if res.started:
            for c in extra:  # a pair (command, regex) is asked again until the answer matches, for up to 30 seconds
                cmd, want = c if isinstance(c, tuple) else (c, None)
                end = time.time() + 30
                while not re.search(want or "", "\n".join(send(cmd))) and time.time() < end:
                    time.sleep(0.1)
            for f in functions:
                prog.status(_tr("Running {}…").format(f))
                res.outputs.append((f, send(f"function {f}")))
            prog.status(_tr("Letting the datapack run for a moment…"))
            wait(lambda l: False, settle)
            if proc.poll() is None:
                proc.stdin.write("stop\n")
                proc.stdin.flush()
                wait(lambda l: False if l is not None else True, 60)
    except (BrokenPipeError, OSError) as e:
        if proc is None:
            raise
        lines.append(f"[igorsbox] {e}")
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            while not q.empty():
                x = q.get_nowait()
                if x is not None:
                    lines.append(x)
        shutil.rmtree(work, ignore_errors=True)
    res.log = "\n".join(lines)
    res.problems = find_problems(lines, fmt, pack)
    res.blocked = not res.started and "> Errors in registry" in res.log
    if not res.started and not any(p.level == "error" for p in res.problems):
        res.problems.append(Problem("error", "", 0, _tr("The test server did not start. See the log below.")))
    return res


def unzip_if_needed(path, tmp):
    """A .zip datapack can be tested too (extracted with path checks)."""
    path = Path(path)
    if path.is_dir():
        return path
    out = (Path(tmp) / path.stem).resolve()
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            t = (out / n).resolve()
            if t != out and out not in t.parents:
                raise ValueError(_tr("Unsafe path in zip: ") + n)
        z.extractall(out)
    return out


def clear_cache():
    shutil.rmtree(BASE, ignore_errors=True)
