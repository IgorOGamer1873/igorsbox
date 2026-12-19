"""List every user-visible-looking English string in the package (for translation coverage).
Static: AST string constants and f-strings (as templates with {} for each hole)."""
import ast
import re
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent / "igorsbox"
SKIP_FILES = {"i18n.py", "cmdtree.py", "json_hints.py", "completions.py"}  # editor vocab: Minecraft terms, not UI text
SKIP_DIRS = {"lang", "assets"}


def looks_human(s):
    t = s.strip()
    if len(t) < 2 or not re.search(r"[A-Za-z]{2}", t):
        return False
    if re.fullmatch(r"[\w.\-/\\:%{}\[\]()#@+*,;=<>!?'\"~ ]*", t) and " " not in t and not t[0].isupper():
        return False  # identifiers, paths, flags, css-ish single tokens
    if t.startswith(("/", ".", "#", "http", "--", "-", "%", "$", "<?", "{", "[")) and " " not in t:
        return False
    if re.fullmatch(r"[a-z_][a-z0-9_.\-]*", t):
        return False
    if re.fullmatch(r"[A-Z0-9_]+", t) and " " not in t:
        return False
    if any(c in t for c in ("\n}", "background:", "color:", "padding:", "border", "QWidget", "font-size", "margin")):
        return False
    return True


def template(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        out = []
        for v in node.values:
            if isinstance(v, ast.Constant):
                out.append(v.value)
            else:
                out.append("{}")
        return "".join(out)
    return None


def collect():
    found = {}
    for f in sorted(PKG.rglob("*.py")):
        if f.name in SKIP_FILES or any(p in SKIP_DIRS for p in f.relative_to(PKG).parts):
            continue
        tree = ast.parse(f.read_text(encoding="utf-8"))
        docstrings = set()
        for n in ast.walk(tree):
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body and isinstance(n.body[0], ast.Expr):
                docstrings.add(id(n.body[0].value))
        inside_f = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.JoinedStr):
                inside_f.update(id(v) for v in n.values)
        for n in ast.walk(tree):
            s = template(n)
            if s is None or id(n) in docstrings or id(n) in inside_f:
                continue
            if looks_human(s):
                found.setdefault(s, set()).add(f.name)
    return found


if __name__ == "__main__":
    d = collect()
    if "--count" in sys.argv:
        print(len(d))
    else:
        for s in sorted(d):
            print(repr(s), "|", ",".join(sorted(d[s])))
