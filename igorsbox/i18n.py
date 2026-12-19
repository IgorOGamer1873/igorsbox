"""Tiny translation layer. English text is the key; lang/<code>.json maps it to another language.
Untranslated strings simply stay in English, so adding a language never breaks anything."""
import json
from pathlib import Path

_LANG_DIR = Path(__file__).parent / "lang"
_table = {}
LANGUAGES = {"en": "English", "pt": "Português (Brasil)"}


def set_language(code):
    global _table
    _table = {}
    f = _LANG_DIR / f"{code}.json"
    if code != "en" and f.exists():
        try:
            _table = json.loads(f.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _table = {}


def T(text):
    return _table.get(text, text)
_tr = T  # alias used by the generated call sites (T can be shadowed by other modules)



def detect_language():
    """Language to use at start-up: IGORSBOX_LANG, then the saved setting, then the system language."""
    import os
    env = os.environ.get("IGORSBOX_LANG")
    if env in LANGUAGES:
        return env
    try:
        from . import paths
        saved = json.loads((paths.CONFIG / "settings.json").read_text()).get("language")
        if saved in LANGUAGES:
            return saved
    except Exception:  # noqa: BLE001
        pass
    import locale
    try:
        loc = (locale.getlocale()[0] or os.environ.get("LANG", "")).lower()
    except Exception:  # noqa: BLE001
        loc = ""
    return "pt" if loc.startswith("pt") else "en"


set_language(detect_language())  # before any other module builds import-time texts
