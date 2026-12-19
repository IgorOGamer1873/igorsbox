"""Pure line-editing helpers used by the editor shortcuts (no Qt, so they can be tested)."""


def _split(line):
    s = line.lstrip()
    return line[:len(line) - len(s)], s


def toggle_comment(lines, prefix="# "):
    body = [l for l in lines if l.strip()]
    if body and all(l.lstrip().startswith("#") for l in body):
        out = []
        for l in lines:
            ind, s = _split(l)
            out.append(ind + (s[2:] if s.startswith("# ") else s[1:]) if s.startswith("#") else l)
        return out
    pad = min((len(_split(l)[0]) for l in body), default=0)
    return [l[:pad] + prefix + l[pad:] if l.strip() else l for l in lines]


def indent(lines, unit="  "):
    return [unit + l if l.strip() else l for l in lines]


def outdent(lines, unit="  "):
    out = []
    for l in lines:
        if l.startswith("\t"):
            out.append(l[1:])
        else:
            n = min(len(unit), len(l) - len(l.lstrip(" ")))
            out.append(l[n:])
    return out


def duplicate(lines):
    return lines + lines, (len(lines), 2 * len(lines) - 1)


def move_up(lines):
    """lines[0] is the neighbour above the selection."""
    return lines[1:] + lines[:1], (0, len(lines) - 2)


def move_down(lines):
    """lines[-1] is the neighbour below the selection."""
    return lines[-1:] + lines[:-1], (1, len(lines) - 1)
