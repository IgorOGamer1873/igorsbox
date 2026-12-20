"""How the game is opened: the memory, the arguments of Java, the graphics card and the power of this computer (no Qt).

Nothing here needs an administrator. What changes outside Igor's Box is written down first and goes back."""
import json
import os
import re
import shutil
import subprocess

from .i18n import _tr
from . import paths
from .core import NO_WINDOW

G1 = ["-XX:+UnlockExperimentalVMOptions", "-XX:+UseG1GC", "-XX:G1NewSizePercent=20", "-XX:G1ReservePercent=20", "-XX:MaxGCPauseMillis=50", "-XX:G1HeapRegionSize=32M"]
SERVER = ["-XX:+UnlockExperimentalVMOptions", "-XX:+UseG1GC", "-XX:+ParallelRefProcEnabled", "-XX:MaxGCPauseMillis=200", "-XX:+DisableExplicitGC", "-XX:G1NewSizePercent=30", "-XX:G1MaxNewSizePercent=40",
          "-XX:G1HeapRegionSize=8M", "-XX:G1ReservePercent=20", "-XX:G1HeapWastePercent=5", "-XX:G1MixedGCCountTarget=4", "-XX:InitiatingHeapOccupancyPercent=15", "-XX:G1MixedGCLiveThresholdPercent=90",
          "-XX:SurvivorRatio=32", "-XX:MaxTenuringThreshold=1", "-XX:+PerfDisableSharedMem"]
HEAP = re.compile(r"-Xm[sxn]|-XX:(?:ErgoHeapSizeLimit|MaxRAMPercentage|InitialRAMPercentage|MaxRAM|MaxHeapSize|InitialHeapSize)\b")
COLLECTOR = re.compile(r"-XX:\+Use(?:G1|Z|Shenandoah|Parallel|Serial|ParallelOld|ConcMarkSweep|Epsilon)GC$")
POWER = paths.DATA / "power-before.json"


# ---------- Java ----------
def soft_memory(max_mem):
    """Where ZGC tries to stay below. Without it ZGC fills almost all of -Xmx before cleaning; measured with 26.4.1 and the
    Ultimate pack (4096 MB): 1536 MB kept the same FPS and took the peak from 3.8 GB to 1.4 GB. ZGC still goes past it when the game needs."""
    return max(1024, int(max_mem) * 3 // 8 // 256 * 256)


def java_args(version, major, own=(), max_mem=0):
    """The arguments Mojang's own launcher uses for this version, without the ones about memory. `own`: what the person wrote, which wins."""
    from .installer import rule_ok
    out = []
    for it in (version.get("arguments") or {}).get("default-user-jvm") or []:
        if isinstance(it, str):
            it = {"value": [it]}
        rules = [r for r in it.get("rules") or [] if not _old_windows(r)]
        if it.get("rules") and (not rules or not rule_ok(rules)):
            continue
        v = it.get("value")
        out += v if isinstance(v, list) else [v]
    if not out:
        out = list(G1)
    out = [a for a in out if isinstance(a, str) and not HEAP.match(a)]
    if major and major < 25:
        out = [a for a in out if "CompactObjectHeaders" not in a]
    if major and major < 17 and any("ZGC" in a for a in out):
        out = list(G1)
    if any(COLLECTOR.match(a) for a in own):
        out = [a for a in out if not COLLECTOR.match(a) and not a.startswith("-XX:G1")]
    if max_mem and "-XX:+UseZGC" in out and not any(a.startswith("-XX:SoftMaxHeapSize") for a in own):
        out.append(f"-XX:SoftMaxHeapSize={soft_memory(max_mem)}M")
    return out


def _old_windows(rule):
    """Rules for a Windows older than the ones Igor's Box runs on."""
    r = (rule.get("os") or {}).get("versionRange") or {}
    return "max" in r and "min" not in r


def total_mb():
    import psutil
    return psutil.virtual_memory().total // 1048576


def good_memory(mods=0, total=None):
    """How much memory the game should have: what it needs, and never more than half of the computer. More than that makes it freeze, not run."""
    total = total or total_mb()
    need = 3072 if mods == 0 else 4096 if mods <= 60 else 6144 if mods <= 150 else 8192
    return max(2048, min(need, total // 2 // 512 * 512))


def server_args(max_mem, major):
    """The well-known arguments for servers, when there is memory enough for them."""
    if max_mem < 2048 or (major or 8) < 8:
        return []
    big = max_mem >= 12288
    swap = {"-XX:G1NewSizePercent=30": "-XX:G1NewSizePercent=40", "-XX:G1MaxNewSizePercent=40": "-XX:G1MaxNewSizePercent=50", "-XX:G1HeapRegionSize=8M": "-XX:G1HeapRegionSize=16M",
            "-XX:G1ReservePercent=20": "-XX:G1ReservePercent=15", "-XX:InitiatingHeapOccupancyPercent=15": "-XX:InitiatingHeapOccupancyPercent=20"}
    return [swap.get(a, a) if big else a for a in SERVER]


# ---------- this computer ----------
def run(args):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW, errors="replace")
        return r.returncode, r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def cards(root="/sys/class/drm"):
    """[(maker, the one the screen starts on)] of the graphics cards, on Linux."""
    out = []
    try:
        names = sorted(n for n in os.listdir(root) if re.fullmatch(r"card\d+", n))
    except OSError:
        return out
    for n in names:
        d = os.path.join(root, n, "device")
        try:
            with open(os.path.join(d, "vendor")) as f:
                maker = {"0x10de": "nvidia", "0x1002": "amd", "0x8086": "intel"}.get(f.read().strip(), "other")
        except OSError:
            continue
        try:
            with open(os.path.join(d, "boot_vga")) as f:
                first = f.read().strip() == "1"
        except OSError:
            first = False
        out.append((maker, first))
    return out


def package_line(name):
    for tool, how in (("pacman", "sudo pacman -S "), ("apt", "sudo apt install "), ("dnf", "sudo dnf install "), ("zypper", "sudo zypper install ")):
        if shutil.which(tool):
            return how + name
    return ""


def choices():
    """What can be turned on in this computer: [(key, title, what it does, why it can't or "")]"""
    if paths.IS_WIN:
        return [("gpu", _tr("Use the strong graphics card"), _tr("In laptops with two cards, Windows sometimes opens Minecraft on the weak one."), ""),
                ("power", _tr("Full power while you play"), _tr("The power plan goes to high performance when the game opens, and back to yours when it closes."), ""),
                ("priority", _tr("Minecraft before other programs"), _tr("Windows gives the processor to the game first."), ""),
                ("record", _tr("No recording in the background"), _tr("Turns off the Xbox Game Bar recording, which takes FPS even when you don't use it."), "")]
    two = cards()
    nvidia = any(m == "nvidia" for m, _f in two) and os.path.isdir("/proc/driver/nvidia")
    prof = run(["powerprofilesctl", "list"])[1] if shutil.which("powerprofilesctl") else ""
    how = package_line("gamemode")
    return [("gamemode", "GameMode", _tr("Asks the system for full power while the game is open, and gives it back when it closes."),
             "" if shutil.which("gamemoderun") else _tr("It is not installed.") + (" " + _tr("In a terminal: {}").format(how) if how else "")),
            ("gpu", _tr("Use the strong graphics card"), _tr("For computers with two cards. Only Minecraft changes."), "" if len(two) > 1 else _tr("This computer has only one card, so there is nothing to choose.")),
            ("glthread", _tr("Graphics in more than one core"), _tr("The driver of AMD and Intel cards divides its work. With Sodium the difference is small."),
             _tr("It is for AMD and Intel cards.") if nvidia and len(two) < 2 else ""),
            ("power", _tr("Full power while you play"), _tr("The power profile goes to performance when the game opens, and back to yours when it closes."),
             "" if "performance" in prof else _tr("This computer has no performance profile to turn on.")),
            ("unlock", _tr("FPS above the monitor"), _tr("On Linux the game can stop at the monitor's Hz (like 60 or 144) even with VSync off. This lets it go further, "
             "without tearing the picture. The card works more."), "")]

UNLOCK = {"MESA_VK_WSI_PRESENT_MODE": "mailbox", "vblank_mode": "0", "__GL_SYNC_TO_VBLANK": "0"}  # Vulkan (26.x) on Mesa; OpenGL on Mesa and NVIDIA


def wrap(on, java, env=None):
    """(what goes before the command, what changes in the environment) to open the game."""
    if paths.IS_WIN:
        return [], {}
    before, add = [], {}
    if on.get("gamemode") and shutil.which("gamemoderun"):
        before.append(shutil.which("gamemoderun"))
    two = cards()
    if on.get("gpu") and len(two) > 1:
        if any(m == "nvidia" for m, _f in two) and os.path.isdir("/proc/driver/nvidia"):
            add.update({"__NV_PRIME_RENDER_OFFLOAD": "1", "__GLX_VENDOR_LIBRARY_NAME": "nvidia", "__VK_LAYER_NV_optimus": "NVIDIA_only"})
        else:
            add["DRI_PRIME"] = "1"
    if on.get("glthread") and "__GLX_VENDOR_LIBRARY_NAME" not in add:
        add["mesa_glthread"] = "true"
    if on.get("unlock"):
        add.update(UNLOCK)
    env = os.environ if env is None else env
    return before, {k: v for k, v in add.items() if k not in env}  # what the person chose for the whole system wins


# ---------- power, only while a game is open ----------
PLANS = ("e9a42b02-d5df-448d-aa00-03f14749eb61", "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c")  # ultimate, high performance


def _power_now():
    if paths.IS_WIN:
        m = re.search(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", run(["powercfg", "/getactivescheme"])[1], re.I)
        return m.group(0).lower() if m else ""
    return run(["powerprofilesctl", "get"])[1] if shutil.which("powerprofilesctl") else ""


def _power_set(v):
    return run(["powercfg", "/setactive", v] if paths.IS_WIN else ["powerprofilesctl", "set", v])[0] == 0


def power_on():
    """-> True when it changed. What was there is written down before, so it goes back even if the computer turns off in the middle."""
    if POWER.exists():
        return False
    now = _power_now()
    wants = PLANS if paths.IS_WIN else ("performance",)
    if not now or now in wants:
        return False
    POWER.parent.mkdir(parents=True, exist_ok=True)
    POWER.write_text(json.dumps({"before": now}))
    if any(_power_set(w) for w in wants):
        return True
    POWER.unlink(missing_ok=True)
    return False


def power_back():
    try:
        before = json.loads(POWER.read_text())["before"]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    wants = PLANS if paths.IS_WIN else ("performance",)
    if _power_now() in wants:  # if the person changed it meanwhile, that is what they want
        _power_set(before)
    POWER.unlink(missing_ok=True)
    return True


# ---------- Windows: two settings of the person's own account ----------
GPU_KEY = r"Software\Microsoft\DirectX\UserGpuPreferences"
REC = ((r"Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled"), (r"System\GameConfigStore", "GameDVR_Enabled"))
REG = paths.DATA / "windows-before.json"


def _registry():
    import winreg
    return winreg


def _reg_read(key, name):
    w = _registry()
    try:
        with w.OpenKey(w.HKEY_CURRENT_USER, key) as k:
            return list(w.QueryValueEx(k, name))
    except OSError:
        return None


def _reg_write(key, name, v):
    w = _registry()
    with w.CreateKeyEx(w.HKEY_CURRENT_USER, key, 0, w.KEY_SET_VALUE) as k:
        if v is None:
            try:
                w.DeleteValue(k, name)
            except OSError:
                pass
        else:
            w.SetValueEx(k, name, 0, v[1], v[0])


def _reg_load():
    try:
        d = json.loads(REG.read_text())
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _reg_put(group, key, name, v):
    """Changes one value, after writing down what was there."""
    now, kept = _reg_read(key, name), _reg_load()
    if now == v:
        return
    if not any(x["key"] == key and x["name"] == name for x in kept):
        kept.append({"group": group, "key": key, "name": name, "before": now, "put": v})
        REG.parent.mkdir(parents=True, exist_ok=True)
        REG.write_text(json.dumps(kept))
    _reg_write(key, name, v)


def windows_apply(on, java):
    """Called when the game opens on Windows. Turned off choices go back to what they were."""
    if not paths.IS_WIN:
        return
    if on.get("gpu") and java:
        for exe in {java, str(java).replace("javaw.exe", "java.exe"), str(java).replace("java.exe", "javaw.exe")}:
            if os.path.isfile(exe):
                _reg_put("gpu", GPU_KEY, str(exe), ["GpuPreference=2;", 1])
    if on.get("record"):
        for key, name in REC:
            _reg_put("record", key, name, [0, 4])
    windows_back([g for g in ("gpu", "record") if not on.get(g)])


def windows_back(groups):
    if not paths.IS_WIN:
        return 0
    kept, n = _reg_load(), 0
    for x in [x for x in kept if x["group"] in groups]:
        if _reg_read(x["key"], x["name"]) == x["put"]:
            _reg_write(x["key"], x["name"], x["before"])
            n += 1
        kept.remove(x)
    REG.write_text(json.dumps(kept)) if kept else REG.unlink(missing_ok=True)
    return n


def first(pid):
    """Windows: the game before other programs (one step above normal, which does not freeze the rest)."""
    import psutil
    try:
        psutil.Process(pid).nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)
    except (psutil.Error, AttributeError, OSError):
        pass
