import os
import sys
from pathlib import Path

# MINEBOX_FORCE_OS=windows is a test hook; normally the platform decides
IS_WIN = (os.environ.get("MINEBOX_FORCE_OS") or sys.platform) in ("win32", "windows")
_home = Path.home()
if IS_WIN:
    _local = Path(os.environ.get("LOCALAPPDATA") or _home / "AppData" / "Local")
    DATA, CACHE, CONFIG = _local / "IgorsBox" / "data", _local / "IgorsBox" / "cache", _local / "IgorsBox" / "config"
    INSTALL_DIR = _local / "Programs" / "IgorsBox"
    LEGACY = [(_local / "MineBox", _local / "IgorsBox")]  # (old, new): one parent folder holds data/cache/config
else:
    _d, _c, _g = (Path(os.environ.get("XDG_DATA_HOME", _home / ".local/share")), Path(os.environ.get("XDG_CACHE_HOME", _home / ".cache")),
                  Path(os.environ.get("XDG_CONFIG_HOME", _home / ".config")))
    DATA, CACHE, CONFIG = _d / "igorsbox", _c / "igorsbox", _g / "igorsbox"
    INSTALL_DIR = _d / "igorsbox-app"
    LEGACY = [(_d / "minebox", DATA), (_g / "minebox", CONFIG), (_c / "minebox", CACHE)]
INSTANCES = DATA / "instances"
LIBS = DATA / "libraries"
ASSETS = DATA / "assets"
VERSIONS = DATA / "versions"
JAVA = DATA / "java"


def ensure():
    for p in (DATA, CACHE, CONFIG, INSTANCES, LIBS, ASSETS, VERSIONS, JAVA):
        p.mkdir(parents=True, exist_ok=True)
