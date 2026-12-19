"""Minecraft colours: HEX for texts, decimal for dyed leather, the dye mixing of the crafting table and gradients."""
import functools
import itertools
import json
import re

TEXT = {"black": 0x000000, "dark_blue": 0x0000AA, "dark_green": 0x00AA00, "dark_aqua": 0x00AAAA, "dark_red": 0xAA0000,
        "dark_purple": 0xAA00AA, "gold": 0xFFAA00, "gray": 0xAAAAAA, "dark_gray": 0x555555, "blue": 0x5555FF, "green": 0x55FF55,
        "aqua": 0x55FFFF, "red": 0xFF5555, "light_purple": 0xFF55FF, "yellow": 0xFFFF55, "white": 0xFFFFFF}
DYES = {"white": 0xF9FFFE, "orange": 0xF9801D, "magenta": 0xC74EBD, "light_blue": 0x3AB3DA, "yellow": 0xFED83D, "lime": 0x80C71F,
        "pink": 0xF38BAA, "gray": 0x474F52, "light_gray": 0x9D9D97, "cyan": 0x169C9C, "purple": 0x8932B8, "blue": 0x3C44AA,
        "brown": 0x835432, "green": 0x5E7C16, "red": 0xB02E26, "black": 0x1D1D21}
PIECES = ["leather_helmet", "leather_chestplate", "leather_leggings", "leather_boots", "leather_horse_armor", "wolf_armor"]
MAX = 0xFFFFFF


def rgb(n):
    return n >> 16 & 255, n >> 8 & 255, n & 255


def number(r, g, b):
    return r << 16 | g << 8 | b


def hexa(n):
    return f"#{n:06X}"


def read(text):
    """'#FF8800', 'FF8800', '0xFF8800', '16746496', '255, 136, 0' or a colour name -> number, None when it is not a colour."""
    t = text.strip().strip("\"'").lower()
    if t.replace(" ", "_") in TEXT:
        return TEXT[t.replace(" ", "_")]
    m = re.fullmatch(r"(\d{1,3})[\s,;]+(\d{1,3})[\s,;]+(\d{1,3})", t)
    if m:
        c = [int(x) for x in m.groups()]
        return number(*c) if max(c) <= 255 else None
    m = re.fullmatch(r"(?:#|0x)([0-9a-f]{6})", t)
    if m:
        return int(m.group(1), 16)
    if re.fullmatch(r"#[0-9a-f]{3}", t):  # the web's short form (Minecraft would read it as #000F80)
        return int("".join(c * 2 for c in t[1:]), 16)
    if t.isdigit():
        return int(t) if int(t) <= MAX else None
    return int(t, 16) if re.fullmatch(r"[0-9a-f]{6}", t) else None


def at(line, col):
    """The colour written around a column of a line -> (start, end, number) or None."""
    for m in re.finditer(r"#[0-9a-fA-F]{6}\b|0x[0-9a-fA-F]{6}\b|(?<=dyed_color=)\d+|(?<=rgb:)\d+|(?<=color:)\d+", line):
        if m.start() <= col <= m.end():
            n = read(m.group(0))
            return None if n is None else (m.start(), m.end(), n)
    return None


def mix(colors):
    """The crafting table's formula (Java Edition): average, then brightened back to the average brightness."""
    if not colors:
        return None
    parts, n = [rgb(c) for c in colors], len(colors)
    avg = [sum(p[i] for p in parts) // n for i in range(3)]
    top = max(avg)
    if not top:
        return 0
    gain = sum(max(p) for p in parts) / n
    return number(*(int(a * gain / top) for a in avg))


def distance(a, b):
    """How different two colours look (weighted RGB), 0 = the same."""
    (r1, g1, b1), (r2, g2, b2) = rgb(a), rgb(b)
    m = (r1 + r2) / 2
    return ((2 + m / 256) * (r1 - r2) ** 2 + 4 * (g1 - g2) ** 2 + (2 + (255 - m) / 256) * (b1 - b2) ** 2) ** 0.5


@functools.lru_cache(maxsize=1)
def _recipes():
    out = {}
    for n in range(1, 5):
        for names in itertools.combinations_with_replacement(DYES, n):
            out.setdefault(mix([DYES[x] for x in names]), names)  # the shortest recipe of each colour stays
    return out


def recipe(target):
    """Closest colour reachable with 1 to 4 dyes on undyed leather -> (dye names, colour, difference)"""
    c = min(_recipes(), key=lambda x: distance(x, target))
    return _recipes()[c], c, distance(c, target)


def nearest_name(n):
    return min(TEXT, key=lambda k: distance(TEXT[k], n))


# ---------- what goes into the datapack ----------
def text_field(n, fmt, is_json=False):
    """color:"#RRGGBB" for commands since 1.21.5, "color":"#RRGGBB" where it is JSON."""
    return f'color:"{hexa(n)}"' if fmt >= 71 and not is_json else f'"color":"{hexa(n)}"'


def leather_field(n, fmt, is_json=False):
    if is_json:
        return f'"minecraft:dyed_color":{n}'
    return f"dyed_color={n}" if fmt >= 41 else f"display:{{color:{n}}}"


def leather_item(piece, n, fmt):
    f = leather_field(n, fmt)
    return f"{piece}[{f}]" if fmt >= 41 else f"{piece}{{{f}}}"


def steps(colors, n):
    """n colours going evenly through the given ones."""
    if n < 2 or len(colors) < 2:
        return list(colors[:1]) * n
    out = []
    for i in range(n):
        x = i * (len(colors) - 1) / (n - 1)
        k = min(int(x), len(colors) - 2)
        a, b, t = rgb(colors[k]), rgb(colors[k + 1]), x - k
        out.append(number(*(round(p + (q - p) * t) for p, q in zip(a, b))))
    return out


def gradient(text, colors, bold=False):
    """A text component (valid JSON, also valid since 1.21.5) with one colour per letter."""
    letters = [c for c in text if not c.isspace()]
    cs, out = iter(steps(colors, len(letters))), [""]
    for ch in text:
        if ch.isspace() and len(out) > 1:
            out[-1]["text"] += ch
        else:
            out.append({"text": ch, **({} if ch.isspace() else {"color": hexa(next(cs))}), **({"bold": True} if bold else {})})
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))
