"""Microsoft (device-code) and offline accounts."""
import hashlib
import json
import os
import re
import time
import uuid as uuidlib
from urllib.parse import urlencode, unquote

from . import paths
from .i18n import _tr
from .core import S, Cancelled

# Leave empty to use the plain Microsoft sign-in below. Set an Azure app ID only if you registered your own.
DEFAULT_CLIENT_ID = ""
# Plain Microsoft sign-in (no Azure app needed by the user): the same public client the official
# Minecraft launcher uses. Sign in on login.live.com, then paste the address you land on.
LEGACY_ID = "00000000402b5328"
LEGACY_REDIRECT = "https://login.live.com/oauth20_desktop.srf"
LEGACY_SCOPE = "service::user.auth.xboxlive.com::MBI_SSL"
LEGACY_TOKEN = "https://login.live.com/oauth20_token.srf"
MS = "https://login.microsoftonline.com/consumers/oauth2/v2.0"
SCOPE = "XboxLive.signin offline_access"
XERR = {2148916233: _tr("This Microsoft account has no Xbox profile. Sign in at xbox.com once to create one."),
        2148916235: _tr("Xbox Live is not available in your country."),
        2148916236: _tr("This account needs adult verification on Xbox."),
        2148916237: _tr("This account needs adult verification on Xbox."),
        2148916238: _tr("This is a child account. Add it to a Microsoft family to play.")}


def client_id(settings):
    return settings["ms_client_id"] or DEFAULT_CLIENT_ID


class Account:
    def __init__(self, kind, name, uuid, access="", refresh="", expires=0.0, auth="azure"):
        self.kind, self.name, self.uuid = kind, name, uuid
        self.access, self.refresh, self.expires, self.auth = access, refresh, expires, auth

    @property
    def label(self):
        return (_tr('{} (Microsoft)') if self.kind == "msa" else _tr('{} (Offline)')).format(self.name)


class Accounts:
    def __init__(self):
        self.file = paths.CONFIG / "accounts.json"
        self.list, self.selected_id = [], ""
        try:
            d = json.loads(self.file.read_text())
            self.list = [Account(**a) for a in d.get("accounts", [])]
            self.selected_id = d.get("selected", "")
        except Exception:  # noqa: BLE001
            pass

    def save(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        data = {"selected": self.selected_id, "accounts": [a.__dict__ for a in self.list]}
        self.file.write_text(json.dumps(data, indent=2))
        os.chmod(self.file, 0o600)

    def selected(self):
        return next((a for a in self.list if a.uuid == self.selected_id), self.list[0] if self.list else None)

    def add(self, acct):
        self.list = [a for a in self.list if a.uuid != acct.uuid] + [acct]
        self.selected_id = acct.uuid
        self.save()

    def remove(self, acct):
        self.list = [a for a in self.list if a.uuid != acct.uuid]
        self.save()


def offline_account(name):
    if not re.fullmatch(r"\w{3,16}", name):
        raise ValueError(_tr('Use 3-16 letters, numbers or underscores.'))
    h = bytearray(hashlib.md5(f"OfflinePlayer:{name}".encode()).digest())
    h[6] = (h[6] & 0x0F) | 0x30
    h[8] = (h[8] & 0x3F) | 0x80
    return Account("offline", name, str(uuidlib.UUID(bytes=bytes(h))), access="0")


T = (10, 25)  # connect / read timeouts, so nothing can hang forever
LIVE_CONNECT = "https://login.live.com/oauth20_connect.srf"


def _noop(_text):
    pass


def _json(r):
    try:
        return r.json()
    except ValueError:
        return {}


def _check(r, what):
    if r.status_code >= 400:
        j = _json(r)
        detail = j.get("error_description") or j.get("errorMessage") or j.get("error") or j.get("Message") \
            or r.text[:120].strip()
        raise RuntimeError(_tr('{} failed (HTTP {})').format(what, r.status_code) + (f": {detail}" if detail else ""))
    return r


def _xbl(ms_token, prefixes, hdr):
    last = None
    for pre in prefixes:  # the ticket prefix differs between sign-in flavours, so try both
        last = S.post("https://user.auth.xboxlive.com/user/authenticate", headers=hdr, timeout=T, json={
            "Properties": {"AuthMethod": "RPS", "SiteName": "user.auth.xboxlive.com", "RpsTicket": pre + ms_token},
            "RelyingParty": "http://auth.xboxlive.com", "TokenType": "JWT"})
        if last.status_code == 200:
            return last.json()
    return _check(last, _tr('Xbox Live sign-in')).json()


def _chain(ms_token, auth="azure", say=_noop):
    hdr = {"Accept": "application/json"}
    say(_tr('Signing in to Xbox Live…'))
    xbl = _xbl(ms_token, ("t=", "d=") if auth == "legacy" else ("d=", "t="), hdr)
    uhs = xbl["DisplayClaims"]["xui"][0]["uhs"]
    say(_tr('Getting the Xbox security token…'))
    r = S.post("https://xsts.auth.xboxlive.com/xsts/authorize", headers=hdr, timeout=T, json={
        "Properties": {"SandboxId": "RETAIL", "UserTokens": [xbl["Token"]]},
        "RelyingParty": "rp://api.minecraftservices.com/", "TokenType": "JWT"})
    if r.status_code == 401:
        code = _json(r).get("XErr")
        raise RuntimeError(XERR.get(code, _tr('Xbox authentication failed (XErr {}).').format(code)))
    xsts = _check(r, _tr('Xbox security token')).json()["Token"]
    say(_tr('Signing in to Minecraft…'))
    r = S.post("https://api.minecraftservices.com/authentication/login_with_xbox", headers=hdr, timeout=T,
               json={"identityToken": f"XBL3.0 x={uhs};{xsts}"})
    if r.status_code == 403:
        raise RuntimeError(_tr('Minecraft rejected the login (403). If you set your own Azure app ID in Settings, it must be approved by Mojang first; clear it to use the normal Microsoft sign-in.'))
    mc = _check(r, _tr('Minecraft sign-in')).json()
    bearer = {"Authorization": "Bearer " + mc["access_token"], "Accept": "application/json"}
    say(_tr('Checking that you own Minecraft…'))
    ent = _check(S.get("https://api.minecraftservices.com/entitlements/mcstore", headers=bearer, timeout=T),
                 _tr('Ownership check')).json()
    if not any(i.get("name") in ("product_minecraft", "game_minecraft") for i in ent.get("items", [])):
        raise RuntimeError(_tr('This Microsoft account does not own Minecraft: Java Edition.'))
    say(_tr('Reading your Minecraft profile…'))
    p = S.get("https://api.minecraftservices.com/minecraft/profile", headers=bearer, timeout=T)
    if p.status_code == 404:
        raise RuntimeError(_tr('No Minecraft profile found. Create one in the official launcher first.'))
    prof = _check(p, _tr('Profile lookup')).json()
    return prof["name"], prof["id"], mc["access_token"], time.time() + mc.get("expires_in", 86400) - 60


def _finish(tok, auth="azure", say=_noop):
    name, uid, access, exp = _chain(tok["access_token"], auth, say)
    return Account("msa", name, uid, access, tok.get("refresh_token", ""), exp, auth)


def legacy_url():
    return "https://login.live.com/oauth20_authorize.srf?" + urlencode({
        "client_id": LEGACY_ID, "response_type": "code", "redirect_uri": LEGACY_REDIRECT,
        "scope": LEGACY_SCOPE, "prompt": "select_account"})


def parse_code(text):
    text = text.strip()
    m = re.search(r"[?&#]code=([^&#\s]+)", text)
    if m:
        return unquote(m.group(1))
    if text and not re.search(r"[/=?]", text):
        return text  # a bare code
    raise ValueError(_tr('Paste the full address from the browser (it starts with https://login.live.com/oauth20_desktop.srf and contains “code=”).'))


def login_legacy(code, say=_noop):
    say(_tr('Exchanging the code with Microsoft…'))
    t = _json(S.post(LEGACY_TOKEN, timeout=T, data={
        "client_id": LEGACY_ID, "code": code, "grant_type": "authorization_code",
        "redirect_uri": LEGACY_REDIRECT, "scope": LEGACY_SCOPE}))
    if "access_token" not in t:
        raise RuntimeError(t.get("error_description") or _tr('Microsoft did not accept the code. Sign in again and copy the address right after the blank page appears.'))
    return _finish(t, "legacy", say)


def login_device_live(on_code, cancel, say=_noop):
    """Automatic sign-in: show a short code, the user enters it on microsoft.com, we poll."""
    say(_tr('Asking Microsoft for a sign-in code…'))
    r = S.post(LIVE_CONNECT, timeout=T, data={"client_id": LEGACY_ID, "scope": LEGACY_SCOPE,
                                              "response_type": "device_code"})
    j = _json(r)
    if "device_code" not in j:
        raise RuntimeError(j.get("error_description") or _tr('Microsoft refused the code request (HTTP {}).').format(r.status_code))
    on_code(j["user_code"], j.get("verification_uri") or "https://www.microsoft.com/link")
    say(_tr('Waiting for you to enter the code…'))
    end, wait = time.time() + j.get("expires_in", 900), max(int(j.get("interval", 5)), 2)
    grants = ["urn:ietf:params:oauth:grant-type:device_code", "device_code"]
    while time.time() < end:
        if cancel.is_set():
            raise Cancelled()
        time.sleep(wait)
        if cancel.is_set():
            raise Cancelled()
        t = _json(S.post(LEGACY_TOKEN, timeout=T, data={
            "client_id": LEGACY_ID, "grant_type": grants[0], "device_code": j["device_code"], "code": j["device_code"]}))
        if "access_token" in t:
            return _finish(t, "legacy", say)
        err = t.get("error")
        if err == "unsupported_grant_type" and len(grants) > 1:
            grants.pop(0)
        elif err == "slow_down":
            wait += 5
        elif err != "authorization_pending":
            raise RuntimeError(t.get("error_description") or err or _tr('Microsoft rejected the sign-in code.'))
    raise RuntimeError(_tr('The sign-in code expired. Try again.'))


def login_device(client_id, on_code, cancel):
    j = S.post(f"{MS}/devicecode", data={"client_id": client_id, "scope": SCOPE}, timeout=20).json()
    if "device_code" not in j:
        raise RuntimeError(j.get("error_description") or str(j))
    on_code(j["user_code"], j["verification_uri"])
    end, wait = time.time() + j.get("expires_in", 900), j.get("interval", 5)
    while time.time() < end:
        if cancel.is_set():
            raise Cancelled()
        time.sleep(wait)
        t = S.post(f"{MS}/token", timeout=20, data={
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
            "client_id": client_id, "device_code": j["device_code"]}).json()
        if "access_token" in t:
            return _finish(t)
        err = t.get("error")
        if err == "slow_down":
            wait += 5
        elif err != "authorization_pending":
            raise RuntimeError(t.get("error_description") or err)
    raise RuntimeError(_tr('Sign-in timed out.'))


def ensure_fresh(acct, client_id):
    """Refresh a Microsoft account's Minecraft token if it is about to expire."""
    if acct.kind != "msa" or acct.expires > time.time() + 60:
        return acct
    if acct.auth == "legacy":
        t = S.post(LEGACY_TOKEN, timeout=20, data={
            "client_id": LEGACY_ID, "refresh_token": acct.refresh, "grant_type": "refresh_token",
            "redirect_uri": LEGACY_REDIRECT, "scope": LEGACY_SCOPE}).json()
    else:
        t = S.post(f"{MS}/token", timeout=20, data={"grant_type": "refresh_token", "client_id": client_id,
                                                     "refresh_token": acct.refresh, "scope": SCOPE}).json()
    if "access_token" not in t:
        raise RuntimeError(_tr('Your Microsoft session expired. Please sign in again from the Account menu.'))
    new = _finish(t, acct.auth)
    acct.name, acct.access, acct.expires = new.name, new.access, new.expires
    acct.refresh = new.refresh or acct.refresh
    return acct
