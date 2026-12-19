"""Skin library + Minecraft Services skin API."""
import base64
import json
import shutil
import struct
import uuid

from .i18n import _tr
from . import paths
from .core import S, download

API = "https://api.minecraftservices.com"
LIB = paths.DATA / "skins"
INDEX = LIB / "library.json"


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(_tr('That is not a PNG image.'))
    return struct.unpack(">II", head[16:24])


def check_skin(path):
    size = png_size(path)
    if size not in ((64, 64), (64, 32)):
        raise ValueError(_tr('Skins must be 64x64 or 64x32 pixels (this one is {}x{}).').format(size[0], size[1]))


def load():
    try:
        return json.loads(INDEX.read_text())
    except Exception:  # noqa: BLE001
        return []


def save(items):
    LIB.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(items, indent=2))


def path(item):
    return LIB / item["file"]


def add(png_path, name, variant="classic"):
    check_skin(png_path)
    sid = uuid.uuid4().hex[:8]
    LIB.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(png_path, LIB / f"{sid}.png")
    item = {"id": sid, "name": name, "file": f"{sid}.png", "variant": variant}
    save(load() + [item])
    return item


def remove(sid):
    items = load()
    for it in items:
        if it["id"] == sid:
            path(it).unlink(missing_ok=True)
    save([it for it in items if it["id"] != sid])


def parts(slim, legacy):
    """Front view on a 16x32 canvas: (src_x, src_y, w, h, dst_x, dst_y, mirror)."""
    aw = 3 if slim else 4
    out = [(8, 8, 8, 8, 4, 0, False),            # head
           (20, 20, 8, 12, 4, 8, False),         # body
           (44, 20, aw, 12, 4 - aw, 8, False),   # right arm (viewer's left)
           (4, 20, 4, 12, 4, 20, False)]         # right leg
    if legacy:  # 64x32 skins reuse the right limbs, mirrored
        out += [(44, 20, aw, 12, 12, 8, True), (4, 20, 4, 12, 8, 20, True)]
    else:
        out += [(36, 52, aw, 12, 12, 8, False), (20, 52, 4, 12, 8, 20, False)]
    out.append((40, 8, 8, 8, 4, 0, False))       # hat layer
    if not legacy:
        out += [(20, 36, 8, 12, 4, 8, False),            # jacket
                (44, 36, aw, 12, 4 - aw, 8, False),      # right sleeve
                (52, 52, aw, 12, 12, 8, False),          # left sleeve
                (4, 36, 4, 12, 4, 20, False),            # right pants
                (4, 52, 4, 12, 8, 20, False)]            # left pants
    return out


def _hdr(acct):
    return {"Authorization": f"Bearer {acct.access}", "Accept": "application/json"}


def _fail(r):
    if r.status_code == 401:
        return RuntimeError(_tr('Your Microsoft session expired. Sign in again from the Account menu.'))
    try:
        j = r.json()
        msg = j.get("errorMessage") or j.get("error") or ""
    except ValueError:
        msg = ""
    return RuntimeError(msg or _tr('Minecraft services returned HTTP {}.').format(r.status_code))


def current(acct):
    r = S.get(f"{API}/minecraft/profile", headers=_hdr(acct), timeout=20)
    if r.status_code != 200:
        raise _fail(r)
    return next((s for s in r.json().get("skins", []) if s.get("state") == "ACTIVE"), None)


def apply(acct, png_path, variant):
    check_skin(png_path)
    with open(png_path, "rb") as f:
        r = S.post(f"{API}/minecraft/profile/skins", headers=_hdr(acct), data={"variant": variant},
                   files={"file": ("skin.png", f, "image/png")}, timeout=60)
    if r.status_code >= 400:
        raise _fail(r)


def import_current(acct):
    skin = current(acct)
    if not skin:
        raise RuntimeError(_tr('This account has no custom skin set.'))
    tmp = paths.CACHE / "skin_tmp.png"
    tmp.unlink(missing_ok=True)
    download(skin["url"], tmp)
    return add(tmp, _tr('{} (current)').format(acct.name), skin.get("variant", "CLASSIC").lower())


def import_username(name):
    name = name.strip()
    r = S.get(f"{API}/minecraft/profile/lookup/name/{name}", timeout=20)
    if r.status_code not in (200, 404):
        r = S.get(f"https://api.mojang.com/users/profiles/minecraft/{name}", timeout=20)
    if r.status_code in (204, 404):
        raise RuntimeError(_tr('Player “{}” was not found.').format(name))
    r.raise_for_status()
    p = S.get(f"https://sessionserver.mojang.com/session/minecraft/profile/{r.json()['id']}", timeout=20)
    p.raise_for_status()
    prop = next(x for x in p.json()["properties"] if x["name"] == "textures")
    skin = json.loads(base64.b64decode(prop["value"])).get("textures", {}).get("SKIN")
    if not skin:
        raise RuntimeError(_tr('This player has no custom skin.'))
    slim = (skin.get("metadata") or {}).get("model") == "slim"
    tmp = paths.CACHE / "skin_tmp.png"
    tmp.unlink(missing_ok=True)
    download(skin["url"], tmp)
    return add(tmp, name, "slim" if slim else "classic")
