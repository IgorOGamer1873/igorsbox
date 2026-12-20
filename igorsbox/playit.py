"""playit.gg: lets friends on the internet join a server on this PC without opening ports on the router.

Igor's Box is only a client: the person approves it once on playit.gg with their own account and gets a key for
this computer's own agent. The agent is playit's official program, downloaded from their GitHub releases and
checked against the sums below. It talks to us through stdin/stdout (`--ipc stdio`) and ends when Igor's Box ends.
A playit that is already installed on the system is never touched."""
import hashlib
import json
import os
import platform
import re
import secrets
import stat

from . import __version__, paths
from .core import S
from .i18n import _tr

API = os.environ.get("IGORSBOX_PLAYIT_API", "https://api.playit.gg")
SITE = "https://playit.gg"
VERSION, IPC = "2.1.1", 3
RELEASE = f"https://github.com/playit-cloud/playit-agent/releases/download/v{VERSION}/"
FILES = {  # (system, cpu) -> (file of the release, sha256); only this version was tested
    ("linux", "x86_64"): ("playit-linux-amd64", "b7ec3d5894257881b47b0955f67c5e23961338c934e5fdbbabfe44ad9330eb09"),
    ("linux", "aarch64"): ("playit-linux-aarch64", "99e3ad83e8c84976be530cd16f08edf952319cb4f3a3e84d2a2117e689c6373f"),
    ("linux", "armv7l"): ("playit-linux-armv7", "0ecfa2fb75d829ee25a1f75a488fd45bb1d4828cd7b3a99092ea1257235be843"),
    ("linux", "i686"): ("playit-linux-i686", "78dd23b3b40c1367d92768a477b7a6c4f4c1bfd79bf02a7bbd009094e9ad6c7e"),
    ("windows", "x86_64"): ("playitd-windows-x86_64-signed.exe", "7b39d362b045b929e93c52a389172bfc0f323c4e0578255854391a9478d0b636"),
    ("windows", "i686"): ("playitd-windows-x86-signed.exe", "958bd822893f122de645c238a2e0fffa9917ab276f2df18e443b6ea4d28b206c"),
}
# what can be shared: key -> (label, "ports" of the request, usual port)
KINDS = {
    "minecraft-java": (_tr("Minecraft Java"), {"type": "tunnel-type", "details": "minecraft-java"}, 25565),
    "minecraft-bedrock": (_tr("Minecraft Bedrock (Geyser)"), {"type": "tunnel-type", "details": "minecraft-bedrock"}, 19132),
    "udp": (_tr("Other, UDP (for example Simple Voice Chat)"), {"type": "raw-ports", "details": {"port_type": "udp", "port_count": 1, "software_description": "Minecraft mod"}}, 24454),
    "tcp": (_tr("Other, TCP (needs playit Premium)"), {"type": "raw-ports", "details": {"port_type": "tcp", "port_count": 1, "software_description": "Minecraft mod"}}, 8080),
}
ERRORS = {
    "RequiresVerifiedAccount": _tr("playit.gg asks for an account with a confirmed e-mail to do this."),
    "RequiresPlayitPremium": _tr("This needs playit Premium."),
    "RegionRequiresPlayitPremium": _tr("This needs playit Premium."),
    "PublicPortRequiresPlayitPremium": _tr("This needs playit Premium."),
    "AgentVersionTooOld": _tr("This version of the playit program is too old. Update Igor's Box."),
    "AgentNotFound": _tr("playit.gg no longer knows this computer. Disconnect and connect again."),
    "InvalidAgentId": _tr("playit.gg no longer knows this computer. Disconnect and connect again."),
    "TunnelNotFound": _tr("This address no longer exists on playit.gg."),
    "CodeExpired": _tr("The request expired. Try again."),
    "UserRejected": _tr("The request was refused on the playit.gg page."),
}


class PlayitError(RuntimeError):
    def __init__(self, code, text=None):
        super().__init__(text or ERRORS.get(code) or _tr("playit.gg answered: {}").format(code))
        self.code = code


class KeyRefused(PlayitError):
    """The key of this computer no longer works (the agent was removed on the site, for example)."""


def folder():
    return paths.DATA / "playit"


# ---------- key of this computer's agent ----------
def secret_file():
    return folder() / "playit.toml"


def secret():
    try:
        m = re.search(r'^\s*secret_key\s*=\s*"([0-9a-fA-F]+)"', secret_file().read_text(), re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""


def save_secret(key):
    if not re.fullmatch(r"[0-9a-fA-F]{16,}", key or ""):
        raise PlayitError("key", _tr("playit.gg sent a key in a format Igor's Box does not know."))
    f = secret_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".new")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
        out.write(f'secret_key = "{key}"\n')
    os.replace(tmp, f)


def forget():
    """Disconnect this computer. The addresses stay in the person's playit account."""
    secret_file().unlink(missing_ok=True)
    (folder() / "servers.json").unlink(missing_ok=True)


# ---------- API ----------
def call(path, body=None, key=""):
    try:
        r = S.post(API + path, json=body or {}, timeout=20, headers={"Authorization": f"Agent-Key {key}"} if key else {})
    except Exception as e:  # noqa: BLE001
        raise PlayitError("offline", _tr("Could not reach playit.gg. Check your internet connection.")) from e
    if r.status_code == 429:
        raise PlayitError("busy", _tr("playit.gg asked to slow down. Wait a minute and try again."))
    try:
        d = r.json()
        state, data = d["status"], d.get("data")
    except (ValueError, KeyError, TypeError) as e:
        raise PlayitError("answer", _tr("playit.gg sent an answer Igor's Box does not understand (HTTP {}).").format(r.status_code)) from e
    if state == "success":
        return data
    if state == "error" and isinstance(data, dict) and data.get("type") == "auth":
        raise KeyRefused(str(data.get("message")), _tr("playit.gg did not accept the key of this computer. Disconnect and connect again.") if key else None)
    if isinstance(data, dict):
        data = data.get("error") or data.get("message") or data.get("type")
    raise PlayitError(str(data))


class Claim:
    """The approval: open `url` in the browser, then call step() every couple of seconds until it returns True."""

    def __init__(self):
        self.code = secrets.token_hex(5)
        self.url = f"{SITE}/claim/{self.code}"
        self.seen = False  # the page was opened

    def step(self):
        st = call("/claim/setup", {"code": self.code, "agent_type": "self-managed", "version": f"Igor's Box {__version__}"})
        self.seen = st != "WaitingForUserVisit"
        if st == "UserRejected":
            raise PlayitError("UserRejected")
        if st != "UserAccepted":
            return False
        try:
            save_secret(call("/claim/exchange", {"code": self.code})["secret_key"])
        except PlayitError as e:
            if e.code in ("NotAccepted", "NotSetup"):
                return False
            raise
        return True


def rundata():
    """What this computer shares: {"agent_id", "tunnels", "pending", "notices", "permissions"}."""
    return call("/v1/agents/rundata", key=secret())


def field(tunnel, name):
    return next((f["value"] for f in (tunnel.get("agent_config") or {}).get("fields", []) if f["name"] == name), None)


def _config(port):
    return {"fields": [{"name": "local_ip", "value": "127.0.0.1"}, {"name": "local_port", "value": str(int(port))}]}


def clean_name(name):
    """playit only takes short ASCII names."""
    import unicodedata
    t = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 _.-]+", "", t)).strip()[:30].strip() or "Igors Box"


def create(name, port, kind="minecraft-java", agent=None):
    """New public address for a port of this computer. Returns its id; the address shows up in rundata() a moment later."""
    agent = agent or rundata()["agent_id"]
    # this is the body of playit's Minecraft plugin; the one in the source of their agent ("ports", "alloc") is old and refused
    return call("/v1/tunnels/create", {"name": clean_name(name), "protocol": KINDS[kind][1], "origin": {"type": "agent", "data": {"agent_id": agent, "config": _config(port)}},
                                       "endpoint": {"type": "region", "details": {"region": "global", "port": None}}, "enabled": True, "firewall_id": None}, secret())["id"]


def set_port(tunnel, port):
    """Keep the other choices made on the site (proxy protocol, for example)."""
    fields = [f for f in (tunnel.get("agent_config") or {}).get("fields", []) if f["name"] != "local_port"]
    call("/v1/tunnels/config", {"tunnel_id": tunnel["id"], "new_agent_id": None, "new_config": {"fields": fields + [{"name": "local_port", "value": str(int(port))}]}}, secret())


def delete(tid):
    call("/tunnels/delete", {"tunnel_id": tid}, secret())


# ---------- which server uses which address ----------
def links():
    try:
        d = json.loads((folder() / "servers.json").read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_links(d):
    folder().mkdir(parents=True, exist_ok=True)
    tmp = folder() / "servers.json.new"
    tmp.write_text(json.dumps(d, indent=1))
    os.replace(tmp, folder() / "servers.json")


def shared(sid):
    return bool(links().get(sid, {}).get("on"))


def set_shared(sid, on):
    d = links()
    d.setdefault(sid, {})["on"] = bool(on)
    save_links(d)
    if on:
        from . import feats
        feats.mark("playit")


def drop_server(sid):
    """The server was deleted here. Returns the id of the address it had."""
    d = links()
    old = d.pop(sid, {})
    save_links(d)
    return old.get("tunnel")


def ensure(sid, name, port, data=None):
    """Make sure a server has its address and that the address leads to its port. Returns (rundata, id)."""
    data, d = data or rundata(), links()
    tid = d.get(sid, {}).get("tunnel")
    have = {t["id"]: t for t in data["tunnels"]}
    if tid in have:
        if field(have[tid], "local_port") != str(port):
            set_port(have[tid], port)
            data = rundata()
        return data, tid
    if tid in {p["id"] for p in data["pending"]}:
        return data, tid
    # an address of this agent that already leads to this port and belongs to no other server is reused, not duplicated
    taken = {v.get("tunnel") for v in d.values()}
    tid = next((t["id"] for t in data["tunnels"] if t["id"] not in taken and t.get("tunnel_type") == "minecraft-java" and field(t, "local_port") == str(port)), None)
    if not tid:
        tid = create(name, port, agent=data["agent_id"])
        data = rundata()
    d.setdefault(sid, {})["tunnel"] = tid
    save_links(d)
    return data, tid


def address(data, tid):
    """Public address of a tunnel, or "" while playit is still preparing it."""
    return next((t["display_address"] for t in (data or {}).get("tunnels", []) if t["id"] == tid), "")


# ---------- the official program ----------
def _cpu():
    m = platform.machine().lower()
    return {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "aarch64", "aarch64": "aarch64", "armv7l": "armv7l", "armv8l": "armv7l"}.get(m, "i686" if re.fullmatch(r"i\d86|x86", m) else m)


def agent_file():
    spec = FILES.get(("windows" if paths.IS_WIN else "linux", _cpu()))
    if not spec:
        raise PlayitError("cpu", _tr("playit has no program for this kind of computer ({}).").format(platform.machine()))
    return folder() / "bin" / f"{VERSION}-{spec[0]}", spec


def _sum(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def prepare(prog=None):
    """Path of the checked program; downloads it the first time."""
    dst, (name, want) = agent_file()
    if dst.is_file() and _sum(dst) == want:
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    try:
        with S.get(RELEASE + name, stream=True, timeout=30) as r:
            r.raise_for_status()
            total, got = int(r.headers.get("content-length") or 0), 0
            with open(tmp, "wb") as f:
                for part in r.iter_content(1 << 16):
                    f.write(part)
                    got += len(part)
                    if prog:
                        prog.status(_tr("Downloading playit…"), got / total if total else -1)
        if _sum(tmp) != want:
            raise PlayitError("sum", _tr("The playit program arrived damaged, so it was not used. Try again."))
        tmp.chmod(tmp.stat().st_mode | stat.S_IXUSR)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)
    for old in dst.parent.iterdir():  # programs of older versions of Igor's Box
        if old != dst:
            old.unlink(missing_ok=True)
    return dst


def command(prog_path):
    return [str(prog_path), "--ipc", "stdio", "--secret-path", str(secret_file()), "--cert-dir", str(folder() / "certs")]


class Link:
    """Reads what the program says (one JSON per line) and keeps its state. No Qt and no threads here."""
    STATES = ("starting", "online", "bad_key", "over_limit", "error", "stopping")

    def __init__(self):
        self.state, self.error, self.stats, self.log, self.notices, self.ready = "starting", "", {}, [], [], False

    def subscribe(self):
        return json.dumps({"ipc_version": IPC, "request_id": 1, "request": {"type": "subscribe"}}) + "\n"

    def feed(self, line):
        """Returns "hello" when it is time to subscribe, "state" when something worth showing changed, or ""."""
        try:
            d = json.loads(line)
            kind, data = d["message_kind"], d["data"]
        except (ValueError, KeyError, TypeError):
            if line.strip():
                self._note(line.strip())
            return ""
        if kind == "hello":
            v = data.get("protocol", {}).get("ipc_version")
            if v != IPC:
                self.state, self.error = "error", _tr("The playit program speaks another version ({}) than Igor's Box knows.").format(v)
                return "state"
            return "hello"
        if kind == "response":
            r = data.get("response", {})
            if r.get("type") == "subscribe":
                snap = r["data"]["snapshot"]
                self.stats, self.ready = snap.get("stats") or {}, True
                self._life(snap.get("lifecycle") or {})
                return "state"
            if r.get("type") == "error":
                self.state, self.error = "error", r.get("data", {}).get("message", "")
                return "state"
        if kind == "event":
            e = data.get("event", {})
            if e.get("type") == "lifecycle":
                old = (self.state, self.error, self.notices)
                self._life(e["data"])
                return "state" if old != (self.state, self.error, self.notices) else ""
            if e.get("type") == "stats":
                self.stats = e["data"]
                return "stats"
            if e.get("type") == "log":
                self._note(e["data"].get("message", ""))
                return "log"
        return ""

    def _note(self, text):
        self.log = self.log[-499:] + [re.sub(r"\b[0-9a-f]{32,}\b", "…", text)]  # never show a key

    def _life(self, d):
        s, x = d.get("state"), d.get("data") or {}
        self.error = "" if s in ("running", "starting") else x.get("message", "")
        self.notices = x.get("notices", []) if s == "running" else []
        self.state = {"running": "online", "waiting_for_secret": "bad_key", "has_invalid_secret": "bad_key", "disabled_over_limit": "over_limit",
                      "stopping": "stopping", "error": "error"}.get(s, "starting")
