import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

from .i18n import _tr
from . import paths
from .core import ARM, NO_WINDOW, download

_cache = {}
EXE = "java.exe" if paths.IS_WIN else "java"


def java_major(path):
    if path in _cache:
        return _cache[path]
    try:
        out = subprocess.run([path, "-version"], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW).stderr
        m = re.search(r'version "(\d+)(?:\.(\d+))?', out)
        a = int(m.group(1))
        res = int(m.group(2) or 8) if a == 1 else a
    except Exception:  # noqa: BLE001
        res = None
    _cache[path] = res
    return res


def _system_roots():
    if not paths.IS_WIN:
        return [Path("/usr/lib/jvm")]
    roots = []
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            for sub in ("Java", "Eclipse Adoptium", "Microsoft", "Zulu", "Amazon Corretto", "BellSoft", "Programs/Eclipse Adoptium"):
                roots.append(Path(base) / sub)
    return roots


def candidates():
    found = []
    w = shutil.which("java")
    if w:
        found.append(w)
    if os.environ.get("JAVA_HOME") and (Path(os.environ["JAVA_HOME"]) / "bin" / EXE).exists():
        found.append(str(Path(os.environ["JAVA_HOME"]) / "bin" / EXE))
    for root in _system_roots() + [paths.JAVA]:
        if root.exists():
            found += [str(d / "bin" / EXE) for d in sorted(root.iterdir()) if (d / "bin" / EXE).exists()]
    seen, out = set(), []
    for c in found:
        r = str(Path(c).resolve())
        if r not in seen:
            seen.add(r)
            out.append(c)
    return out


def download_java(major, prog):
    major = 17 if major == 16 else major
    arch = "aarch64" if ARM else "x64"
    osname = "windows" if paths.IS_WIN else "linux"
    url = f"https://api.adoptium.net/v3/binary/latest/{major}/ga/{osname}/{arch}/jre/hotspot/normal/eclipse"
    tmp = paths.CACHE / (f"jre{major}.zip" if paths.IS_WIN else f"jre{major}.tar.gz")
    prog.status(_tr('Downloading Java {}…').format(major))
    tmp.unlink(missing_ok=True)
    download(url, tmp, prog=prog)
    prog.status(_tr('Unpacking Java {}…').format(major))
    dest = paths.JAVA / f"jre-{major}"
    shutil.rmtree(dest, ignore_errors=True)
    with tempfile.TemporaryDirectory(dir=paths.JAVA) as td:
        if paths.IS_WIN:
            with zipfile.ZipFile(tmp) as z:
                z.extractall(td)
        else:
            with tarfile.open(tmp) as t:
                try:
                    t.extractall(td, filter="data")
                except TypeError:
                    t.extractall(td)
        top = next(p for p in Path(td).iterdir() if p.is_dir())
        shutil.move(str(top), dest)
    tmp.unlink(missing_ok=True)
    return str(dest / "bin" / EXE)


def wanted_major(major):
    """The Java version to run a game that asks for `major` (Mojang's javaVersion). 16 does not exist as a download."""
    return 17 if major == 16 else (major or 8)


def best_installed(want, found):
    """Among (major, path) pairs: an exact match, else None. Newer Java is NOT used on purpose: Forge/NeoForge and old
    versions break on a Java that is too new (for example Forge 1.20.1 on Java 25)."""
    exact = [p for m, p in found if m == want]
    return exact[0] if exact else None


def ensure_java(custom, major, prog, auto=True):
    """The Java a game needs: the one set by the user, else an installed Java of exactly the required major,
    else a download (when `auto`). Without a network or with auto off, the closest newer Java is used as a last resort."""
    if custom and Path(custom).exists():
        return custom
    want = wanted_major(major)
    prog.status(_tr('Looking for Java…'))
    found = [(java_major(c), c) for c in candidates()]
    found = [(m, c) for m, c in found if m]
    hit = best_installed(want, found)
    if hit:
        return hit
    newer = sorted((m, c) for m, c in found if m > want)
    if auto:
        try:
            return download_java(want, prog)
        except Exception:  # noqa: BLE001  (offline, blocked, disk full...)
            if not newer:
                raise
    if newer:
        prog.status(_tr('Java {} not found; using Java {} instead.').format(want, newer[0][0]))
        return newer[0][1]
    raise RuntimeError(_tr('Java {} is needed but not installed, and automatic download is off. Turn it on in Settings or set a Java path.').format(want))
