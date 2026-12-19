"""Keeps your data (worlds, instances, accounts) working across Igor's Box updates."""
import json
import re
import shutil
import time

from . import DATA_VERSION, __version__, paths

META = paths.DATA / "meta.json"


def _v2():
    (paths.DATA / "datapacks").mkdir(parents=True, exist_ok=True)  # datapack editor workspace
    (paths.DATA / "skins").mkdir(parents=True, exist_ok=True)


def _v3():
    (paths.DATA / "servers").mkdir(parents=True, exist_ok=True)  # Server Manager


def _v4():
    """Igor's Box: the brand colour is red now; people who had the old default green get the new default."""
    f = paths.CONFIG / "settings.json"
    try:
        d = json.loads(f.read_text())
    except Exception:  # noqa: BLE001
        return
    if d.get("accent") == "green":
        d["accent"] = "red"
        f.write_text(json.dumps(d, indent=2))


def _v5():
    """The app had another name before: its file in each server, and the sentence it wrote in the list of servers."""
    s = paths.DATA / "servers"
    for d in [p for pat in ("*", "*/version-backups/*", "*/version-backups/*/software") for p in s.glob(pat)]:
        old, new = d / "minebox-server.json", d / "igorsbox-server.json"
        if old.is_file() and not new.exists():
            old.rename(new)
    for f in s.glob("*/server.properties"):
        b = f.read_bytes()
        n = re.sub(rb"(?m)^(motd=.* - (?:made with|feito com o)) MineBox(?=\r?$)", rb"\1 Igor's Box", b)
        if n != b:
            f.write_bytes(n)


MIGRATIONS = {2: _v2, 3: _v3, 4: _v4, 5: _v5}  # step N upgrades data from version N-1 to N; add new steps here in future releases


def _snapshot():
    """Copy the small config files before migrating (worlds are never moved or rewritten)."""
    dest = paths.DATA / "backups" / time.strftime("%Y%m%d-%H%M%S")
    dest.mkdir(parents=True, exist_ok=True)
    for f in (paths.CONFIG / "settings.json", paths.CONFIG / "accounts.json"):
        if f.exists():
            shutil.copy2(f, dest / f.name)
    for f in paths.INSTANCES.glob("*/instance.json"):
        (dest / "instances" / f.parent.name).mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest / "instances" / f.parent.name / f.name)
    old = sorted((paths.DATA / "backups").iterdir())
    for d in old[:-5]:  # keep the last five snapshots
        shutil.rmtree(d, ignore_errors=True)


def run():
    try:
        cur = json.loads(META.read_text()).get("data_version", 1)
    except Exception:  # noqa: BLE001
        cur = 1 if any(paths.INSTANCES.glob("*")) else 0  # existing install without meta.json = version 1
    if cur < DATA_VERSION:
        if cur >= 1:
            _snapshot()
        for n in range(cur + 1, DATA_VERSION + 1):
            MIGRATIONS.get(n, lambda: None)()
    META.write_text(json.dumps({"data_version": DATA_VERSION, "app_version": __version__}))
