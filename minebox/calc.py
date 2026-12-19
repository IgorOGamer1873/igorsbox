"""The sums behind the Calculators page (no Qt): Nether coordinates, anvil order, experience, circles and spheres, stacks."""
import math
from functools import lru_cache

# id: (highest level, anvil cost of one level, what it does not mix with). From the game's own data, 26.4 (data/minecraft/enchantment).
ENCH = {
    "aqua_affinity": (1, 4, ""),
    "bane_of_arthropods": (5, 2, "breach density impaling sharpness smite"),
    "binding_curse": (1, 8, ""),
    "blast_protection": (4, 4, "fire_protection projectile_protection protection"),
    "breach": (4, 4, "bane_of_arthropods density impaling sharpness smite"),
    "channeling": (1, 8, "riptide"),
    "density": (5, 2, "bane_of_arthropods breach impaling sharpness smite"),
    "depth_strider": (3, 4, "frost_walker"),
    "efficiency": (5, 1, ""),
    "feather_falling": (4, 2, ""),
    "fire_aspect": (2, 4, ""),
    "fire_protection": (4, 2, "blast_protection projectile_protection protection"),
    "flame": (1, 4, ""),
    "fortune": (3, 4, "silk_touch"),
    "frost_walker": (2, 4, "depth_strider"),
    "impaling": (5, 4, "bane_of_arthropods breach density sharpness smite"),
    "infinity": (1, 8, "mending"),
    "knockback": (2, 2, ""),
    "looting": (3, 4, ""),
    "loyalty": (3, 2, "riptide"),
    "luck_of_the_sea": (3, 4, ""),
    "lunge": (3, 2, ""),
    "lure": (3, 4, ""),
    "mending": (1, 4, "infinity"),
    "multishot": (1, 4, "piercing"),
    "piercing": (4, 1, "multishot"),
    "power": (5, 1, ""),
    "projectile_protection": (4, 2, "blast_protection fire_protection protection"),
    "protection": (4, 1, "blast_protection fire_protection projectile_protection"),
    "punch": (2, 4, ""),
    "quick_charge": (3, 2, ""),
    "respiration": (3, 4, ""),
    "riptide": (3, 4, "channeling loyalty"),
    "sharpness": (5, 1, "bane_of_arthropods breach density impaling smite"),
    "silk_touch": (1, 8, "fortune"),
    "smite": (5, 2, "bane_of_arthropods breach density impaling sharpness"),
    "soul_speed": (3, 8, ""),
    "sweeping_edge": (3, 4, ""),
    "swift_sneak": (3, 8, ""),
    "thorns": (3, 8, ""),
    "unbreaking": (3, 2, ""),
    "vanishing_curse": (1, 8, ""),
    "wind_burst": (3, 4, ""),
}
_ARMOR = "binding_curse blast_protection fire_protection mending projectile_protection protection thorns unbreaking vanishing_curse"
_TOOL = "efficiency fortune mending silk_touch unbreaking vanishing_curse"
_PLAIN = "mending unbreaking vanishing_curse"
ITEMS = {
    "sword": "bane_of_arthropods fire_aspect knockback looting mending sharpness smite sweeping_edge unbreaking vanishing_curse",
    "pickaxe": _TOOL, "axe": "bane_of_arthropods efficiency fortune mending sharpness silk_touch smite unbreaking vanishing_curse",
    "shovel": _TOOL, "hoe": _TOOL,
    "helmet": "aqua_affinity respiration " + _ARMOR, "chestplate": _ARMOR, "leggings": "swift_sneak " + _ARMOR,
    "boots": "depth_strider feather_falling frost_walker soul_speed " + _ARMOR,
    "bow": "flame infinity mending power punch unbreaking vanishing_curse",
    "crossbow": "mending multishot piercing quick_charge unbreaking vanishing_curse",
    "trident": "channeling impaling loyalty mending riptide unbreaking vanishing_curse",
    "mace": "bane_of_arthropods breach density fire_aspect mending smite unbreaking vanishing_curse wind_burst",
    "spear": "bane_of_arthropods fire_aspect knockback looting lunge mending sharpness smite unbreaking vanishing_curse",
    "fishing_rod": "luck_of_the_sea lure " + _PLAIN, "elytra": "binding_curse " + _PLAIN, "shears": "efficiency " + _PLAIN,
    "shield": _PLAIN, "flint_and_steel": _PLAIN, "brush": _PLAIN, "carrot_on_a_stick": _PLAIN,
}
TOO_EXPENSIVE = 40  # the anvil refuses from here on (outside Creative)
MAX_BOOKS = 10


# ---------- Nether ----------
def to_nether(x, z):
    return math.floor(x / 8), math.floor(z / 8)


def to_overworld(x, z):
    return math.floor(x) * 8, math.floor(z) * 8


# ---------- anvil ----------
def conflicts(names):
    """Pairs that the game does not allow together."""
    names = list(names)
    return [(a, b) for i, a in enumerate(names) for b in names[i + 1:] if b in ENCH[a][2].split()]


def book_value(name, level):
    """Levels the anvil asks for this enchantment when it comes from a book."""
    return max(1, ENCH[name][1] // 2) * level


def anvil(books, prior=0):
    """The cheapest order to put one-enchantment books on an item that was in an anvil `prior` times.

    books: [(name, level)]. Returns {"total", "steps": [(left, right, cost)], "uses", "ok"}; left/right are tuples of book numbers, left starting
    with -1 when it is the item. ok is False when every order has a step of 40 levels or more."""
    n = len(books)
    if not n or n > MAX_BOOKS:
        raise ValueError("1 to 10 books")
    value = [book_value(*b) for b in books]
    worth = [sum(value[i] for i in range(n) if m >> i & 1) for m in range(1 << n)]

    def penalty(w):
        return (1 << w) - 1

    def solve(limit):
        @lru_cache(None)
        def book(mask):
            """{uses: (cost, (left, left uses, right, right uses))} for one book holding this set."""
            if mask & (mask - 1) == 0:
                return {0: (0, None)}
            out, sub = {}, (mask - 1) & mask
            while sub:
                rest = mask ^ sub
                for wl, (cl, _) in book(rest).items():
                    for wr, (cr, _) in book(sub).items():
                        step = worth[sub] + penalty(wl) + penalty(wr)
                        w, total = max(wl, wr) + 1, cl + cr + step
                        if step < limit and (w not in out or total < out[w][0]):
                            out[w] = (total, (rest, wl, sub, wr))
                sub = (sub - 1) & mask
            return _trim(out)

        @lru_cache(None)
        def item(mask):
            if not mask:
                return {prior: (0, None)}
            out, sub = {}, mask
            while sub:
                rest = mask ^ sub
                for wl, (cl, _) in item(rest).items():
                    for wr, (cr, _) in book(sub).items():
                        step = worth[sub] + penalty(wl) + penalty(wr)
                        w, total = max(wl, wr) + 1, cl + cr + step
                        if step < limit and (w not in out or total < out[w][0]):
                            out[w] = (total, (rest, wl, sub, wr))
                sub = (sub - 1) & mask
            return _trim(out)

        end = item((1 << n) - 1)
        if not end:
            return None
        uses = min(end, key=lambda w: (end[w][0], w))
        steps = []

        def names(mask):
            return tuple(i for i in range(n) if mask >> i & 1)

        def walk(table, mask, w, is_item):
            how = table(mask)[w][1]
            if not how:
                return
            rest, wl, sub, wr = how
            walk(table, rest, wl, is_item)
            walk(book, sub, wr, False)
            steps.append(((-1,) * is_item + names(rest), names(sub), worth[sub] + penalty(wl) + penalty(wr)))

        walk(item, (1 << n) - 1, uses, True)
        return {"total": end[uses][0], "steps": steps, "uses": uses}

    best = solve(TOO_EXPENSIVE)
    if best:
        return {**best, "ok": True}
    return {**solve(math.inf), "ok": False}


def _trim(table):
    """Drop what costs more and was also used more times."""
    out, best = {}, math.inf
    for w in sorted(table):
        if table[w][0] < best:
            best = table[w][0]
            out[w] = table[w]
    return out


# ---------- experience ----------
def xp_at(level):
    """Points needed to go from 0 to this level."""
    if level <= 16:
        return level * level + 6 * level
    if level <= 31:
        return (5 * level * level - 81 * level + 720) // 2
    return (9 * level * level - 325 * level + 4440) // 2


def level_at(points):
    """(level, points left over)."""
    lo, hi = 0, 1
    while xp_at(hi) <= points:
        hi *= 2
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if xp_at(mid) <= points else (lo, mid)
    return lo, points - xp_at(lo)


# ---------- circles and spheres ----------
def ellipse(w, h, filled=False):
    """Rows of booleans. A block counts when its centre is inside; the outline keeps the blocks that touch the outside by a side."""
    def inside(x, y):
        return 0 <= x < w and 0 <= y < h and ((2 * x + 1 - w) / w) ** 2 + ((2 * y + 1 - h) / h) ** 2 <= 1 + 1e-9

    full = [[inside(x, y) for x in range(w)] for y in range(h)]
    if filled:
        return full
    return [[full[y][x] and not all(inside(x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))) for x in range(w)] for y in range(h)]


def sphere(d, layer, filled=False):
    """One horizontal layer (0 = bottom) of a sphere with diameter d."""
    def inside(x, y, z):
        return (2 * x + 1 - d) ** 2 + (2 * y + 1 - d) ** 2 + (2 * z + 1 - d) ** 2 <= d * d

    side = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
    return [[inside(x, layer, z) and (filled or not all(inside(x + a, layer + b, z + c) for a, b, c in side)) for x in range(d)] for z in range(d)]


def runs(row):
    """[(first, length)] of the blocks in a row."""
    out, start = [], None
    for i, v in enumerate([*row, False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i - start))
            start = None
    return out


# ---------- stacks ----------
def stacks(count, size=64):
    """How an amount is stored: whole stacks, the rest, and how many containers it fills."""
    slots = -(-count // size)
    return {"stacks": count // size, "rest": count % size, "slots": slots, "chest": -(-slots // 27), "double": -(-slots // 54),
            "shulker": -(-slots // 27), "double_of_shulkers": -(-(-(-slots // 27)) // 54)}
