"""Static check: self.X read in a class but never assigned/defined there (likely Qt inherited or a typo)."""
import ast, sys
from pathlib import Path
files = sys.argv[1:]
for f in files:
    tree = ast.parse(Path(f).read_text())
    for cls in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
        defined = {n.name for n in cls.body if isinstance(n, (ast.FunctionDef,))}
        defined |= {t.id for n in cls.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
        assigned, read = set(), {}
        for n in ast.walk(cls):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "self":
                if isinstance(n.ctx, ast.Store):
                    assigned.add(n.attr)
                else:
                    read.setdefault(n.attr, n.lineno)
        miss = {k: v for k, v in read.items() if k not in assigned and k not in defined}
        if miss:
            print(f"{Path(f).name}:{cls.name}: " + ", ".join(f"{k}@{v}" for k, v in sorted(miss.items())))
