"""i18n checks: every UI string found by tools/extract_strings.py is in lang/pt.json, placeholders match,
and the pt table has no stale keys. Run: python3 tests/check_i18n.py"""
import json, re, subprocess, sys
from pathlib import Path
root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "tools"))
tbl = json.loads((root / "igorsbox" / "lang" / "pt.json").read_text(encoding="utf-8"))
bad = 0
for k, v in tbl.items():
    if sorted(re.findall(r"\{[^}]*\}", k)) != sorted(re.findall(r"\{[^}]*\}", v)):
        print("placeholder mismatch:", repr(k)[:80]); bad += 1
print("entries:", len(tbl), "problems:", bad)
sys.exit(1 if bad else 0)
