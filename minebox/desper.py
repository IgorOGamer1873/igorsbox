"""Desper: task manager and "awakener" (no Qt). Uses psutil.

Safety rules (they are the point of this module):
- Nothing is ended without the caller asking for a specific process; `suggestions()` only suggests, it never acts.
- Processes of other users, the system, the desktop session, shells, this program and its parents are never suggested,
  and `end()` refuses the ones that cannot be ended safely (`check_end`).
- A process is identified by (pid, create_time): if the pid was reused by another program, `end()` does nothing.
"""
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import _tr
from . import paths

try:
    import psutil
except ImportError:  # the UI shows a hint instead of crashing
    psutil = None

AVAILABLE = psutil is not None

# Never suggested, and ending them needs an extra warning in the UI.
CRITICAL_NAMES = {
    "systemd", "init", "dbus-daemon", "dbus-broker", "dbus-broker-launch", "xorg", "xwayland", "gnome-shell", "plasmashell",
    "kwin_x11", "kwin_wayland", "mutter", "sway", "hyprland", "gdm", "sddm", "lightdm", "pipewire", "pipewire-pulse",
    "wireplumber", "pulseaudio", "networkmanager", "sshd", "login", "polkitd", "udevd", "systemd-logind", "bash", "zsh",
    "fish", "sh", "dash", "tmux", "screen", "explorer.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe",
    "lsass.exe", "svchost.exe", "dwm.exe", "system", "smss.exe", "registry", "fontdrvhost.exe", "taskhostw.exe",
    "sihost.exe", "ctfmon.exe", "searchhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe",
}
CRITICAL_PREFIXES = ("gnome-", "kde", "plasma", "xdg-", "at-spi", "gvfs", "ibus", "fcitx", "xfce", "polkit", "gsd-",
                     "systemd", "kwin", "ksmserver", "kded", "mate-", "cinnamon", "budgie", "lxqt", "lxsession")


@dataclass
class Proc:
    pid: int
    ppid: int
    name: str
    user: str
    cpu: float  # percent of the WHOLE machine (0-100), not of one core
    rss: int
    threads: int
    status: str
    cmd: str
    exe: str
    created: float
    mine: bool
    kind: str = ""  # "Minecraft", "Server", "Game", "Igor's Box", "System" or ""
    critical: bool = False
    nice: int = 0


@dataclass
class Stats:
    cpu: float = 0.0
    cores: list = field(default_factory=list)
    mem_total: int = 0
    mem_used: int = 0
    swap_total: int = 0
    swap_used: int = 0
    load: tuple = (0.0, 0.0, 0.0)
    uptime: float = 0.0
    net_down: float = 0.0
    net_up: float = 0.0
    disk_read: float = 0.0
    disk_write: float = 0.0
    procs: int = 0
    temp: float = 0.0  # 0 = unknown

    @property
    def mem_percent(self):
        return 100.0 * self.mem_used / self.mem_total if self.mem_total else 0.0


@dataclass
class Suggestion:
    proc: Proc
    reason: str
    saves: int  # bytes of memory that would be given back (upper bound)


def fmt_bytes(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def fmt_uptime(sec):
    sec = int(sec)
    d, r = divmod(sec, 86400)
    h, r = divmod(r, 3600)
    m = r // 60
    if d:
        return _tr("{}d {}h {}m").format(d, h, m)
    return _tr("{}h {}m").format(h, m)


def _ancestors(pid):
    out = set()
    try:
        p = psutil.Process(pid)
        for a in p.parents():
            out.add(a.pid)
    except Exception:  # noqa: BLE001
        pass
    return out


def _kind(name, cmd, exe, mine):
    low, c = name.lower(), cmd.lower()
    if "igorsbox" in c or "minebox" in c:
        return "Igor's Box"
    if low.startswith(("java", "javaw")):
        if str(paths.DATA / "servers").lower() in c or "nogui" in c or "server.jar" in c:
            return "Server"
        if "minecraft" in c or "net.fabricmc" in c or "--gamedir" in c or str(paths.INSTANCES).lower() in c:
            return "Minecraft"
    if "steamapps" in exe.lower() and "common" in exe.lower():
        return "Game"
    return ""


class Sampler:
    """Takes snapshots. CPU % needs two snapshots, so the first one shows 0 for everybody."""

    ATTRS = ["pid", "ppid", "name", "username", "cpu_percent", "memory_info", "num_threads", "status", "nice", "exe",
             "cmdline", "create_time"]

    def __init__(self):
        self.me = os.getpid()
        self.mine_user = ""
        try:
            self.mine_user = psutil.Process(self.me).username()
        except Exception:  # noqa: BLE001
            pass
        self.cpus = (psutil.cpu_count() or 1) if psutil else 1
        self.guard = _ancestors(self.me) | {self.me, 0, 1}
        self.hot = {}  # pid -> consecutive snapshots with high cpu
        self._net = self._dio = None
        self._t = None
        if psutil:
            psutil.cpu_percent(percpu=True)

    def snapshot(self):
        now = time.time()
        procs = []
        seen = set()
        for p in psutil.process_iter(self.ATTRS):
            i = p.info
            try:
                pid = i["pid"]
                name = i.get("name") or "?"
                cmd = " ".join(i.get("cmdline") or []) or name
                exe = i.get("exe") or ""
                mi = i.get("memory_info")
                user = i.get("username") or ""
                mine = user == self.mine_user and bool(user)
                low = name.lower()
                critical = (low in CRITICAL_NAMES or low.startswith(CRITICAL_PREFIXES) or pid in self.guard
                            or i.get("ppid") == 2 or (os.name == "posix" and not i.get("cmdline") and not exe))
                kind = _kind(name, cmd, exe, mine)
                if not mine or (critical and not kind):
                    kind = kind or "System"
                cpu = (i.get("cpu_percent") or 0.0) / self.cpus
                procs.append(Proc(pid, i.get("ppid") or 0, name, user.split("\\")[-1], cpu, mi.rss if mi else 0,
                                  i.get("num_threads") or 0, i.get("status") or "", cmd, exe, i.get("create_time") or 0.0,
                                  mine, kind, critical, i.get("nice") if isinstance(i.get("nice"), int) else 0))
                seen.add(pid)
            except Exception:  # noqa: BLE001  (a process vanished while reading it)
                continue
        for pid in list(self.hot):
            if pid not in seen:
                del self.hot[pid]
        for pr in procs:
            self.hot[pr.pid] = self.hot.get(pr.pid, 0) + 1 if pr.cpu >= 15.0 else 0
        return procs, self._stats(len(procs), now)

    def _stats(self, nprocs, now):
        s = Stats(procs=nprocs)
        try:
            s.cores = psutil.cpu_percent(percpu=True)
            s.cpu = sum(s.cores) / len(s.cores) if s.cores else 0.0
            vm = psutil.virtual_memory()
            s.mem_total, s.mem_used = vm.total, vm.total - vm.available
            sw = psutil.swap_memory()
            s.swap_total, s.swap_used = sw.total, sw.used
            s.uptime = now - psutil.boot_time()
            try:
                s.load = tuple(psutil.getloadavg())
            except Exception:  # noqa: BLE001
                pass
            net, dio = psutil.net_io_counters(), None
            try:
                dio = psutil.disk_io_counters()
            except Exception:  # noqa: BLE001
                pass
            if self._t and now > self._t:
                dt = now - self._t
                if self._net and net:
                    s.net_down = max(0.0, (net.bytes_recv - self._net.bytes_recv) / dt)
                    s.net_up = max(0.0, (net.bytes_sent - self._net.bytes_sent) / dt)
                if self._dio and dio:
                    s.disk_read = max(0.0, (dio.read_bytes - self._dio.read_bytes) / dt)
                    s.disk_write = max(0.0, (dio.write_bytes - self._dio.write_bytes) / dt)
            self._net, self._dio, self._t = net, dio, now
            if hasattr(psutil, "sensors_temperatures"):
                temps = [t.current for lst in (psutil.sensors_temperatures() or {}).values() for t in lst if t.current]
                s.temp = max(temps) if temps else 0.0
        except Exception:  # noqa: BLE001
            pass
        return s


# ---------- suggestions ("awaken") ----------
def game_running(procs):
    return any(p.kind in ("Minecraft", "Game", "Server") for p in procs)


def suggestions(procs, sampler=None, limit=15):
    """Processes of yours that look like deadweight. Only a list: the user decides."""
    gaming = game_running(procs)
    ram_min = (250 if gaming else 400) * 1024 * 1024
    cpu_min = 15.0 if gaming else 25.0
    out = []
    for p in procs:
        if not p.mine or p.critical or p.kind or p.status == "zombie":
            continue
        hot = sampler.hot.get(p.pid, 0) if sampler else 0
        if p.cpu >= cpu_min and hot >= 3:
            out.append(Suggestion(p, _tr("Using {:.0f}% of the CPU for a while").format(p.cpu), p.rss))
        elif p.rss >= ram_min and p.cpu < 2.0:
            out.append(Suggestion(p, _tr("Holding {} of memory while doing almost nothing").format(fmt_bytes(p.rss)), p.rss))
    out.sort(key=lambda s: -s.saves)
    return out[:limit]


# ---------- actions ----------
def check_end(proc):
    """'' when the process may be ended, otherwise the reason it may not."""
    if proc.pid in (0, 1) or proc.pid == os.getpid():
        return _tr("This is Igor's Box itself or the system's first process.")
    if not proc.mine:
        return _tr("This process belongs to another user or to the system.")
    if proc.kind == "System" and proc.critical and proc.ppid == 2:
        return _tr("This is a kernel task.")
    return ""


def _same(proc):
    """The live process, or None when the pid now belongs to something else."""
    try:
        p = psutil.Process(proc.pid)
        if abs(p.create_time() - proc.created) > 1.0:
            return None
        return p
    except Exception:  # noqa: BLE001
        return None


def end(proc, force=False, tree=False):
    """Ask a process to close (or kill it with force). Returns (ok, message)."""
    why = check_end(proc)
    if why:
        return False, why
    p = _same(proc)
    if p is None:
        return True, _tr("It was already gone.")
    try:
        victims = [p]
        if tree:
            victims = p.children(recursive=True)[::-1] + [p]
        for v in victims:
            try:
                v.kill() if force else v.terminate()
            except psutil.NoSuchProcess:
                pass
        _gone, alive = psutil.wait_procs(victims, timeout=3)
        if alive:
            return False, _tr("It did not close yet. Try Force end.")
        return True, ""
    except psutil.AccessDenied:
        return False, _tr("Not allowed to end this process.")
    except Exception as e:  # noqa: BLE001
        return False, str(e) or e.__class__.__name__


def pause(proc, resume=False):
    why = check_end(proc)
    if why:
        return False, why
    p = _same(proc)
    if p is None:
        return True, ""
    try:
        p.resume() if resume else p.suspend()
        return True, ""
    except psutil.AccessDenied:
        return False, _tr("Not allowed to change this process.")
    except Exception as e:  # noqa: BLE001
        return False, str(e) or e.__class__.__name__


def set_priority(proc, level):
    """level: 'low' | 'normal' | 'high'. Linux only lets you LOWER priority without root, so raising can fail."""
    why = check_end(proc)
    if why:
        return False, why
    p = _same(proc)
    if p is None:
        return True, ""
    try:
        if os.name == "nt":
            p.nice({"low": psutil.BELOW_NORMAL_PRIORITY_CLASS, "normal": psutil.NORMAL_PRIORITY_CLASS,
                    "high": psutil.ABOVE_NORMAL_PRIORITY_CLASS}[level])
        else:
            p.nice({"low": 10, "normal": 0, "high": -5}[level])
        return True, ""
    except psutil.AccessDenied:
        return False, _tr("Linux only lets you lower a priority without root, so it cannot be raised again.")
    except Exception as e:  # noqa: BLE001
        return False, str(e) or e.__class__.__name__


def sort_procs(procs, key, reverse=None):
    keys = {"cpu": lambda p: p.cpu, "ram": lambda p: p.rss, "name": lambda p: p.name.lower(), "pid": lambda p: p.pid}
    rev = (key in ("cpu", "ram")) if reverse is None else reverse
    return sorted(procs, key=keys.get(key, keys["cpu"]), reverse=rev)
