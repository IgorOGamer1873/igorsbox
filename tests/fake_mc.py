"""A pretend vanilla server for the tests of the live test: starts, reloads, runs functions and complains like the real one."""
import re, sys
from pathlib import Path
pack = next((Path("world/datapacks")).iterdir())


def say(t, level="INFO"):
    print(f"[12:00:00] [Server thread/{level}]: {t}", flush=True)


def load():
    ok = True
    for f in sorted(pack.rglob("*.mcfunction")):
        for n, ln in enumerate(f.read_text().split("\n"), 1):
            if ln.startswith("givee"):
                ns, rel = f.relative_to(pack / "data").parts[0], "/".join(f.relative_to(pack / "data").parts[2:])[:-11]
                say(f"Failed to load function {ns}:{rel}\njava.util.concurrent.CompletionException: java.lang.IllegalArgumentException: Whilst parsing command on line {n}: Unknown or incomplete command, see below for error at position 0: <--[HERE]", "ERROR")
    for f in sorted(pack.rglob("enchantment/*.json")):
        if "nada" in f.read_text():
            ns = f.relative_to(pack / "data").parts[0]
            say(f"Registry loading errors:\n> Errors in registry minecraft:enchantment:\n>> Errors in element {ns}:{f.stem}:\njava.lang.IllegalStateException: Failed to parse {ns}:enchantment/{f.stem}.json from pack file/x\nCaused by: java.lang.IllegalStateException: No key slots in MapLike", "ERROR")
            ok = False
    return ok


if not load():
    sys.exit(1)
say('Done (1.0s)! For help, type "help"')
for ln in sys.stdin:
    c = ln.strip()
    if c == "stop":
        break
    if c == "reload":
        say("Reloading!"); load()
    elif c == "help igorsbox-end":
        say("Unknown command or insufficient permissions")
    elif m := re.search(r"function (\S+)", c):
        say(f"Running function {m.group(1)}"); say(f"Function {m.group(1)} returned 7")
    elif c == "join":
        say("System chat: Igor joined the game")
