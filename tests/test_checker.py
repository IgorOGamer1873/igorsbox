"""The editor's checker against real Minecraft: tests/command_truth.json says which of ~590 commands each version
refused ("x") or accepted ("."), measured on the official servers. Needs the game data (downloaded once, then cached).
python3 tests/test_checker.py [versions]      VERBOSE=1 also prints the agreed errors"""
import json, os, sys, tempfile
from pathlib import Path
root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
home = os.environ.get("CHECKER_HOME") or tempfile.mkdtemp()
os.environ.update(HOME=home, XDG_DATA_HOME=home + "/d", XDG_CONFIG_HOME=home + "/c", XDG_CACHE_HOME=home + "/k", IGORSBOX_LANG="en")
from igorsbox import cmdtree, completions, paths  # noqa: E402
paths.ensure()
truth = json.loads((root / "tests" / "command_truth.json").read_text(encoding="utf-8"))
# Things the checker lets pass on purpose: ids of other namespaces (mods, other packs) and what depends on the item itself.
LENIENT = ("outro:", "a:b run say", "max_damage=10]", "nada", "nao_tem", "generic.", "hotbar.*")
vers = list(truth["versions"])
wrong = total = 0
for k, v in enumerate(vers):
    if sys.argv[1:] and v not in sys.argv[1:]:
        continue
    e = completions.Engine()
    e.apply(cmdtree.fetch_bundle(truth["versions"][v]))
    false_, missed = [], []
    for cmd, marks in truth["commands"].items():
        found = [x for x in e.lint(cmd) if x[3] == "error"]
        refused = marks[k] == "x"
        total += 1
        if found and not refused and cmd.startswith("$"):
            continue  # Minecraft only finds these when the macro is called; the editor says it while typing
        if found and not refused:
            false_.append((cmd, found[0][4]))
        elif refused and not found:
            missed.append(cmd)
        elif found and os.environ.get("VERBOSE"):
            print("   ", cmd, "->", found[0][4])
    known = [c for c in missed if any(x in c for x in LENIENT)]
    missed = [c for c in missed if c not in known]
    print(f"{v}: {len(truth['commands'])} commands, {len(false_)} false alarms, {len(missed)} missed, {len(known)} let pass on purpose")
    for c, m in false_:
        print("   FALSE ALARM", c, "->", m)
    for c in missed:
        print("   MISSED", c)
    for c in known if os.environ.get("VERBOSE") else []:
        print("   on purpose:", c)
    wrong += len(false_) + len(missed)
print("FAILED" if wrong else "ok", wrong, "of", total)
sys.exit(1 if wrong else 0)
