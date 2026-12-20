#!/usr/bin/env python3
"""Makes the two files that work with one click, from the last commit: dist/IgorsBox-x86_64.AppImage and dist/IgorsBox-setup.exe.

Everything that goes inside comes from the official places, with the version and the SHA-256 written in tools/bundle/lock.json.
Runs on Linux. The .exe needs wine (for the NSIS compiler), in a prefix of its own.   tools/make_bundles.py [appimage] [exe]"""
import concurrent.futures
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / "tools/bundle/lock.json").read_text())
KIT = Path(os.environ.get("KIT") or Path.home() / ".cache/igorsbox-build")
DIST = ROOT / "dist"
# what Igor's Box uses of Qt; the libraries these need are found by reading the files
MODULES = ("QtCore", "QtGui", "QtWidgets", "QtSvg", "QtNetwork", "QtMultimedia")
PLUGINS = {"linux": ("platforms/libq(xcb|wayland|offscreen|minimal)", "imageformats/", "iconengines/", "platformthemes/", "platforminputcontexts/", "xcbglintegrations/", "multimedia/", "tls/",
                     "wayland-(shell-integration|decoration-client|graphics-integration-client)/"),
           "win": ("platforms/q(windows|offscreen|minimal)", "imageformats/", "iconengines/", "styles/", "multimedia/", "tls/")}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def get(url, want):
    f = KIT / want[:12] / url.rsplit("/", 1)[1].replace("%2B", "+")
    if not f.is_file() or sha(f) != want:
        f.parent.mkdir(parents=True, exist_ok=True)
        print("downloading", f.name, flush=True)
        with urllib.request.urlopen(url, timeout=120) as r, open(f, "wb") as o:
            shutil.copyfileobj(r, o)
        if sha(f) != want:
            f.unlink()
            sys.exit(f"{url}: the file is not the one in lock.json")
    return f


def wheels(system):
    d = KIT / ("wheels-" + system + "-" + hashlib.sha256(json.dumps(LOCK["wheels-" + system]).encode()).hexdigest()[:10])
    if not (d / "ok").exists():
        d.mkdir(parents=True, exist_ok=True)
        req = d / "requirements.txt"
        req.write_text("".join(f"{n} --hash=sha256:{h}\n" for n, h in LOCK["wheels-" + system].items()))
        tags = ["win_amd64"] if system == "win" else ["manylinux_2_34_x86_64", "manylinux_2_28_x86_64", "manylinux_2_17_x86_64", "manylinux_2_12_x86_64", "manylinux2014_x86_64"]
        subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--require-hashes", "--only-binary=:all:", "--python-version", "3.13", *sum((["--platform", t] for t in tags), []),
                        "-d", d, "-r", req], check=True)
        (d / "ok").touch()
    return sorted(d.glob("*.whl"))


def needs(f):
    """Names of the libraries a file asks for."""
    env = {**os.environ, "LC_ALL": "C"}
    if f.suffix in (".dll", ".pyd", ".exe"):
        out = subprocess.run(["objdump", "-p", f], capture_output=True, text=True, env=env).stdout
        return {x.lower() for x in re.findall(r"DLL Name: (\S+)", out)}
    out = subprocess.run(["readelf", "-d", f], capture_output=True, text=True, env=env).stdout
    return set(re.findall(r"\(NEEDED\).*\[(.+?)\]", out))


def python(system, where):
    """Python with the libraries, without what is never used."""
    with tarfile.open(get(*LOCK["files"]["python-" + system])) as t:
        t.extractall(where, filter="tar")
    py = where / "python"
    lib = py / "Lib" if system == "win" else py / "lib/python3.13"
    for n in ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "pydoc_data", "site-packages"):
        shutil.rmtree(lib / n, ignore_errors=True)
    for n in ("include", "libs", "share", "tcl", "Scripts"):
        shutil.rmtree(py / n, ignore_errors=True)
    for pat in ("lib/tcl*", "lib/tk*", "lib/itcl*", "lib/thread*", "lib/libtcl*", "lib/libtk*", "lib/pkgconfig", "lib/python3.13/config-*", "lib/python3.13/lib-dynload/_tkinter*", "DLLs/tcl*", "DLLs/tk*", "DLLs/_tkinter*", "DLLs/_test*", "bin/idle*", "bin/pip*", "bin/pydoc*", "bin/2to3*", "bin/*config"):
        for p in py.glob(pat):
            shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
    site = lib / "site-packages"
    site.mkdir()
    for w in wheels(system):
        with zipfile.ZipFile(w) as z:
            z.extractall(site)
    slim_qt(site, system)
    return py


def slim_qt(site, system):
    ps = site / "PySide6"
    qt = ps if system == "win" else ps / "Qt"
    libs = ps if system == "win" else qt / "lib"
    keep = {p for p in ps.iterdir() if p.is_file() and (p.suffix == ".py" or re.match(r"(msvcp|vcruntime|concrt).*\.dll", p.name, re.I))}
    keep |= {p for m in MODULES for p in (ps / f"{m}.abi3.so", ps / f"{m}.pyd") if p.is_file()}
    keep |= {p for p in (qt / "plugins").rglob("*") if p.is_file() and any(re.match(x, p.relative_to(qt / "plugins").as_posix()) for x in PLUGINS[system])}
    keep = {p for p in keep if not re.search(r"^(lib)?qpdf|virtualkeyboard", p.name)}
    byname = {p.name.lower() if system == "win" else p.name: p for d in {libs, ps} for p in d.iterdir() if p.is_file() or p.is_symlink()}
    todo = [p for p in keep if p.suffix != ".py"]
    while todo:
        for n in needs(todo.pop()):
            p = byname.get(n)
            if p and p not in keep:
                keep.add(p)
                todo.append(p)
    if not any(p.name in ("Qt6Core.dll", "libQt6Core.so.6") for p in keep):
        sys.exit("the libraries of Qt were not found")
    keep |= {p for p in (qt / "translations").glob("qt*_pt_BR.qm")} | {p for p in (qt / "translations").glob("qtbase_en.qm")}
    if system == "win":
        keep |= set((ps / "resources").glob("icudtl.dat")) if any("icu" in p.name.lower() for p in keep) else set()
    for p in sorted(ps.rglob("*"), reverse=True):
        if p.is_dir() and not p.is_symlink():
            if not any(p.iterdir()):
                p.rmdir()
        elif p not in keep:
            p.unlink()
    for d in ("shiboken6", "psutil"):
        for p in (site / d).rglob("*"):
            if p.suffix in (".pyi", ".h", ".hpp", ".lib") or "/tests/" in p.as_posix():
                p.unlink()


def app(where, kind):
    """The program, from the last commit."""
    a = where / "app"
    a.mkdir(parents=True)
    raw = subprocess.run(["git", "archive", "HEAD", "igorsbox", "LICENSE"], cwd=ROOT, check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(raw)) as t:
        t.extractall(a, filter="data")
    shutil.copy(ROOT / "tools/bundle/start.py", a)
    (a / "bundle.txt").write_text(kind)
    (a / "THIRD-PARTY.txt").write_text(
        "Igor's Box is free software (GPL-3.0, see LICENSE). This copy brings, unchanged and as separate files:\n"
        "- Python (PSF license) from github.com/astral-sh/python-build-standalone\n- Qt and PySide6 (LGPL-3.0), source at https://download.qt.io and https://code.qt.io/cgit/pyside/pyside-setup.git\n"
        "- FFmpeg libraries of Qt Multimedia (LGPL-2.1)\n- requests (Apache-2.0), urllib3 (MIT), certifi (MPL-2.0), idna (BSD), charset-normalizer (MIT), psutil (BSD), python-xlib (LGPL-2.1), six (MIT)\n"
        + ("- xcb and xkbcommon libraries of Ubuntu (MIT)\n" if kind == "appimage" else "") + "Their license texts are in the *.dist-info folders of the Python that comes along.\n")
    return a


def compile_all(folder):
    """The files inside an AppImage cannot be written, so Python must find them ready. The 3.13 that comes along makes them."""
    py = folder / "python/bin/python3.13"
    subprocess.run([py, "-s", "-E", "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", folder / "python/lib/python3.13", folder / "app"], check=True, stdout=subprocess.DEVNULL)


def xcb(a):
    """libxcb-cursor and its friends: Qt needs them and not every distro installs them. start.py loads the ones that are missing."""
    d = a / "xcb"
    d.mkdir()
    for url, h in LOCK["debs"]:
        raw, at = get(url, h).read_bytes(), 8
        while at < len(raw):  # a .deb is an "ar" file with a tar inside
            name, size = raw[at:at + 16].decode().strip(), int(raw[at + 48:at + 58])
            body = raw[at + 60:at + 60 + size]
            at += 60 + size + size % 2
            if name.startswith("data.tar"):
                if name.endswith(".zst"):
                    body = subprocess.run(["zstd", "-dc"], input=body, capture_output=True, check=True).stdout
                with tarfile.open(fileobj=io.BytesIO(body)) as t:
                    for m in t.getmembers():
                        if m.isfile() and re.search(r"/lib[\w-]+\.so[\d.]+$", m.name):
                            p = d / Path(m.name).name
                            p.write_bytes(t.extractfile(m).read())
                            soname = re.search(r"\(SONAME\).*\[(.+?)\]", subprocess.run(["readelf", "-d", p], capture_output=True, text=True).stdout).group(1)
                            p.rename(d / soname)
    have, order = {p.name: needs(p) for p in d.iterdir()}, []
    while len(order) < len(have):
        order += sorted(n for n, w in have.items() if n not in order and not (w & set(have)) - set(order))
    (d / "order.txt").write_text("\n".join(order) + "\n")


def make_appimage(tmp, version):
    d = tmp / "AppDir"
    d.mkdir(parents=True)
    python("linux", d)
    a = app(d, "appimage")
    xcb(a)
    compile_all(d)
    icon = (ROOT / "igorsbox/assets/igorsbox.svg").read_bytes()
    (d / "igorsbox.svg").write_bytes(icon)
    (d / ".DirIcon").write_bytes((ROOT / "igorsbox/assets/igorsbox.png").read_bytes())
    (d / "igorsbox.desktop").write_text("[Desktop Entry]\nType=Application\nName=Igor's Box\nComment=Minecraft tools and your games\nExec=igorsbox %f\nIcon=igorsbox\nTerminal=false\nCategories=Game;\nStartupWMClass=igorsbox\nX-AppImage-Version=" + version + "\n")
    (d / "AppRun").write_text('#!/bin/sh\nhere="$(dirname "$(readlink -f "$0")")"\nexec "$here/python/bin/python3.13" -s -E "$here/app/start.py" "$@"\n')
    (d / "AppRun").chmod(0o755)
    tool = get(*LOCK["files"]["appimagetool"])
    tool.chmod(0o755)
    runtime = get(*LOCK["files"]["appimage-runtime"])
    subprocess.run([tool, "--appimage-extract"], cwd=tmp, check=True, stdout=subprocess.DEVNULL)
    out = DIST / "IgorsBox-x86_64.AppImage"
    subprocess.run([tmp / "squashfs-root/AppRun", "--no-appstream", "--runtime-file", runtime, d, out], check=True, env={**os.environ, "ARCH": "x86_64", "VERSION": version}, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return out


def make_exe(tmp, version):
    d = tmp / "win"
    d.mkdir(parents=True)
    python("win", d)
    app(d, "exe")
    nsis = tmp / "nsis"
    with zipfile.ZipFile(get(*LOCK["files"]["nsis"])) as z:
        z.extractall(nsis)
    size = sum(p.stat().st_size for p in d.rglob("*") if p.is_file()) // 1024
    out = DIST / "IgorsBox-setup.exe"
    env = {**os.environ, "WINEPREFIX": str(KIT / "wine"), "WINEDEBUG": "-all", "WINEDLLOVERRIDES": "mscoree,mshtml,winemenubuilder.exe="}
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)

    def z(p):
        return "Z:" + str(p).replace("/", "\\")
    r = subprocess.run(["wine", next(nsis.glob("*/Bin/makensis.exe")), "/V2", "/INPUTCHARSET", "UTF8", f"/DSRC={z(d)}", f"/DOUT={z(out)}", f"/DVERSION={version}", f"/DSIZE={size}", z(ROOT / "tools/bundle/setup.nsi")],
                       env=env, capture_output=True, text=True, errors="replace")
    if r.returncode or not out.is_file():
        sys.exit(r.stdout[-3000:] + r.stderr[-2000:])
    print(r.stdout[-1500:].strip())
    return out


def main():
    want = sys.argv[1:] or ["appimage", "exe"]
    version = re.search(r'"(.+?)"', subprocess.run(["git", "show", "HEAD:igorsbox/__init__.py"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.split("__version__")[1]).group(1)
    DIST.mkdir(exist_ok=True)
    tmp = Path(os.environ.get("WORK") or KIT / "work")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with concurrent.futures.ThreadPoolExecutor(2) as ex:
        jobs = [ex.submit({"appimage": make_appimage, "exe": make_exe}[w], tmp / w, version) for w in want]
        for j in jobs:
            f = j.result()
            print(f.relative_to(ROOT), f.stat().st_size >> 20, "MB", sha(f))
    if not os.environ.get("WORK"):
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
