"""The world seen from above (no Qt, only reads). A Tile is one region file: 512 x 512 columns with the block on top, its height and how deep the water is."""
import hashlib
import json
import math
import os
import zlib
from array import array
from pathlib import Path

from . import nbt, paths, world as W

CACHE = paths.CACHE / "world-maps"
FORMAT = 1  # change it when the tiles change, so the saved ones are made again
SIDE = 512
AIR = {"air", "cave_air", "void_air", "light", "barrier", "structure_void"}
WATER = {"water", "flowing_water", "seagrass", "tall_seagrass", "kelp", "kelp_plant", "bubble_column"}
ROOFED = {"minecraft:the_nether"}  # closed on top: the map shows the first floor under the roof
NOWHERE = -32768

# Until 1.12 blocks are numbers
OLD = ("air stone grass_block dirt cobblestone oak_planks oak_sapling bedrock water water lava lava sand gravel gold_ore iron_ore coal_ore oak_log oak_leaves sponge glass "
       "lapis_ore lapis_block dispenser sandstone note_block red_bed powered_rail detector_rail sticky_piston cobweb short_grass dead_bush piston piston_head white_wool moving_piston "
       "dandelion poppy brown_mushroom red_mushroom gold_block iron_block smooth_stone smooth_stone_slab bricks tnt bookshelf mossy_cobblestone obsidian torch fire spawner oak_stairs chest "
       "redstone_wire diamond_ore diamond_block crafting_table wheat farmland furnace furnace oak_sign oak_door ladder rail cobblestone_stairs oak_wall_sign lever stone_pressure_plate "
       "iron_door oak_pressure_plate redstone_ore redstone_ore redstone_torch redstone_torch stone_button snow ice snow_block cactus clay sugar_cane jukebox oak_fence pumpkin netherrack "
       "soul_sand glowstone nether_portal jack_o_lantern cake repeater repeater white_stained_glass oak_trapdoor infested_stone stone_bricks brown_mushroom_block red_mushroom_block iron_bars "
       "glass_pane melon pumpkin_stem melon_stem vine oak_fence_gate brick_stairs stone_brick_stairs mycelium lily_pad nether_bricks nether_brick_fence nether_brick_stairs nether_wart "
       "enchanting_table brewing_stand cauldron end_portal end_portal_frame end_stone dragon_egg redstone_lamp redstone_lamp oak_slab oak_slab cocoa sandstone_stairs emerald_ore ender_chest "
       "tripwire_hook tripwire emerald_block spruce_stairs birch_stairs jungle_stairs command_block beacon cobblestone_wall flower_pot carrots potatoes oak_button skeleton_skull anvil "
       "trapped_chest light_weighted_pressure_plate heavy_weighted_pressure_plate comparator comparator daylight_detector redstone_block nether_quartz_ore hopper quartz_block quartz_stairs "
       "activator_rail dropper white_terracotta white_stained_glass_pane acacia_leaves acacia_log acacia_stairs dark_oak_stairs slime_block barrier iron_trapdoor prismarine sea_lantern "
       "hay_block white_carpet terracotta coal_block packed_ice sunflower white_banner white_wall_banner daylight_detector red_sandstone red_sandstone_stairs red_sandstone_slab "
       "red_sandstone_slab spruce_fence_gate birch_fence_gate jungle_fence_gate dark_oak_fence_gate acacia_fence_gate spruce_fence birch_fence jungle_fence dark_oak_fence acacia_fence "
       "spruce_door birch_door jungle_door acacia_door dark_oak_door end_rod chorus_plant chorus_flower purpur_block purpur_pillar purpur_stairs purpur_slab purpur_slab end_stone_bricks "
       "beetroots dirt_path end_gateway repeating_command_block chain_command_block frosted_ice magma_block nether_wart_block red_nether_bricks bone_block structure_void observer "
       "white_shulker_box orange_shulker_box magenta_shulker_box light_blue_shulker_box yellow_shulker_box lime_shulker_box pink_shulker_box gray_shulker_box light_gray_shulker_box "
       "cyan_shulker_box purple_shulker_box blue_shulker_box brown_shulker_box green_shulker_box red_shulker_box black_shulker_box").split()
DYES = "white orange magenta light_blue yellow lime pink gray light_gray cyan purple blue brown green red black".split()
OLD += [d + "_glazed_terracotta" for d in DYES] + ["white_concrete", "white_concrete_powder"]
WOODS = "oak spruce birch jungle acacia dark_oak".split()
KINDS = {1: ["stone", "granite", "polished_granite", "diorite", "polished_diorite", "andesite", "polished_andesite"], 3: ["dirt", "coarse_dirt", "podzol"], 12: ["sand", "red_sand"],
         5: [w + "_planks" for w in WOODS], 17: [w + "_log" for w in WOODS[:4]], 18: [w + "_leaves" for w in WOODS[:4]], 161: ["acacia_leaves", "dark_oak_leaves"], 162: ["acacia_log", "dark_oak_log"],
         126: [w + "_slab" for w in WOODS], **{n: [f"{d}_{what}" for d in DYES] for n, what in ((35, "wool"), (95, "stained_glass"), (159, "terracotta"), (160, "stained_glass_pane"),
                                                                                                (171, "carpet"), (251, "concrete"), (252, "concrete_powder"))}}


def old_name(i, data):
    k = KINDS.get(i)
    if k:
        return k[(data & 3 if i in (17, 18, 161, 162) else data) % len(k)]
    return OLD[i] if i < len(OLD) else f"#{i}"


def block_id(p):
    """A block in a palette: {Name, Properties}, and since 26.4 also {id, …} or only the text. In a list with both, the text comes as {"": text}."""
    if isinstance(p, dict):
        return str(next(p[k] for k in ("Name", "name", "id", "") if k in p))
    return str(p)


class Section:
    """16 x 16 x 16 blocks. at(i) -> name, i = y*256 + z*16 + x"""
    __slots__ = ("names", "bits", "per", "longs", "blocks", "data", "more", "empty")

    def __init__(self, s):
        self.longs = self.blocks = None
        pal = None
        if "block_states" in s:  # since 1.18
            pal, longs = s["block_states"].get("palette"), s["block_states"].get("data")
        elif "Palette" in s:  # since 1.13
            pal, longs = s["Palette"], s.get("BlockStates")
        elif "Blocks" in s:
            self.blocks, self.data, self.more = s["Blocks"], s["Data"], s.get("Add")
        self.names = [block_id(p).removeprefix("minecraft:") for p in pal] if pal else ["air"]
        if pal and len(pal) > 1 and isinstance(longs, nbt.Longs):
            self.bits = max(4, (len(pal) - 1).bit_length())
            self.per = 64 // self.bits if len(longs) != 64 * self.bits or 64 % self.bits == 0 else 0  # until 1.15 one number could be in two longs
            self.longs = longs.values()
        self.empty = not self.blocks and all(n in AIR for n in self.names)

    def at(self, i):
        if self.blocks is not None:
            n = self.blocks[i]
            if self.more:
                n |= (self.more[i >> 1] >> (4 * (i & 1)) & 15) << 8
            return old_name(n, self.data[i >> 1] >> (4 * (i & 1)) & 15)
        if self.longs is None:
            return self.names[0]
        return self.names[unpack(self.longs, self.bits, self.per, i)]


def unpack(longs, bits, per, i):
    if per:
        return longs[i // per] >> (i % per * bits) & ((1 << bits) - 1)
    at = i * bits
    k, off = at >> 6, at & 63
    v = (longs[k] & 0xFFFFFFFFFFFFFFFF) >> off
    if off + bits > 64:
        v |= longs[k + 1] << (64 - off)
    return v & ((1 << bits) - 1)


def heights(v):
    """256 numbers out of a Heightmap: how many blocks above the bottom of the world the top is."""
    vals, n = v.values(), len(v)
    if n == 36:
        return [unpack(vals, 9, 0, i) for i in range(256)]
    bits = next((b for b in (9, 8, 10, 7, 11, 12, 13, 6, 5) if math.ceil(256 / (64 // b)) == n), 0)
    if not bits:
        return None
    per = 64 // bits
    return [vals[i // per] >> (i % per * bits) & ((1 << bits) - 1) for i in range(256)]


def columns(root, roofed=False):
    """-> 256 x (name, y, depth of the water), in the order z*16 + x, or None when the chunk is not finished."""
    c = root.get("Level") if isinstance(root.get("Level"), dict) else root
    status = str(c.get("Status", c.get("status", "full")))
    if "full" not in status and "postprocessed" not in status:
        return None
    secs = {}
    for s in c.get("sections") or c.get("Sections") or []:
        sec = Section(s)
        if not sec.empty:
            secs[int(s.get("Y", 0))] = sec
    if not secs:
        return None
    low, high = min(secs), max(secs)
    bottom = int(c["yPos"]) * 16 if "yPos" in c else 0
    maps = c.get("Heightmaps") if isinstance(c.get("Heightmaps"), dict) else {}
    top = floor = None
    if not roofed:
        if isinstance(maps.get("WORLD_SURFACE"), nbt.Longs):
            top = heights(maps["WORLD_SURFACE"])
            floor = heights(maps["OCEAN_FLOOR"]) if isinstance(maps.get("OCEAN_FLOOR"), nbt.Longs) else None
    out = []
    for i in range(256):
        name = None
        y = high * 16 + 15
        if top:
            y = min(y, bottom + top[i] - 1)
        under = not roofed  # in the Nether first comes the roof, then the air, and then the floor
        while y >= low * 16:
            sec = secs.get(y >> 4)
            if sec is None:
                under = True
                y = (y >> 4) * 16 - 1
                continue
            name = sec.at((y & 15) << 8 | i)
            if name in AIR:
                under = True
            elif under:
                break
            y -= 1
        else:
            out.append(None)
            continue
        depth = 0
        if name in WATER:
            name = "water"
            if floor:
                depth = min(255, max(1, y + 1 - bottom - floor[i]))
            else:
                depth, q = 1, y - 1
                while depth < 40 and q >= low * 16 and (sec := secs.get(q >> 4)) and sec.at((q & 15) << 8 | i) in WATER:
                    depth, q = depth + 1, q - 1
        out.append((name, y, depth))
    return out


class Tile:
    def __init__(self):
        self.names = [""]  # 0: nothing there
        self.block = array("H", bytes(2 * SIDE * SIDE))
        self.height = array("h", [NOWHERE]) * (SIDE * SIDE)
        self.depth = bytearray(SIDE * SIDE)
        self.damaged = 0

    def at(self, x, z):
        """-> (name of the block, y) of a column of this region (0 to 511), or None"""
        i = z * SIDE + x
        return (self.names[self.block[i]], self.height[i]) if self.block[i] else None

    def dump(self):
        head = json.dumps(self.names).encode()
        return zlib.compress(len(head).to_bytes(4, "big") + head + self.block.tobytes() + self.height.tobytes() + bytes(self.depth), 1)

    @classmethod
    def load(cls, raw):
        t, raw = cls(), zlib.decompress(raw)
        n, size = int.from_bytes(raw[:4], "big"), SIDE * SIDE
        t.names, at = json.loads(raw[4:4 + n]), 4 + n
        if len(raw) != at + 5 * size:
            raise ValueError("tile")
        t.block = array("H", raw[at:at + 2 * size])
        t.height = array("h", raw[at + 2 * size:at + 4 * size])
        t.depth = bytearray(raw[at + 4 * size:])
        return t


def build(path, roofed=False, stop=lambda: False):
    """Reads a region file. -> Tile, or None when stop() said to leave it."""
    t, index = Tile(), {"": 0}
    for x, z, raw in W.chunks(path):
        if stop():
            return None
        if raw is None:
            t.damaged += 1
            continue
        try:
            cols = columns(nbt.loads(raw)[1], roofed)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            t.damaged += 1
            continue
        if not cols:
            continue
        base = ((z & 31) * 16) * SIDE + (x & 31) * 16
        for i, c in enumerate(cols):
            if c:
                name, y, depth = c
                at = base + (i >> 4) * SIDE + (i & 15)
                k = index.get(name)
                if k is None:
                    k = index[name] = len(t.names)
                    t.names.append(name)
                t.block[at], t.height[at], t.depth[at] = k, y, depth
    return t


def tile(path, dim, stop=lambda: False):
    """The tile of a region file, from the saved ones when the file has not changed."""
    st = os.stat(path)
    key = hashlib.sha1(f"{FORMAT}|{Path(path).resolve()}|{st.st_mtime_ns}|{st.st_size}|{dim}".encode()).hexdigest()
    name = hashlib.sha1(str(Path(path).resolve()).encode()).hexdigest()[:16]
    f = CACHE / f"{name}-{key[:16]}.tile"
    try:
        return Tile.load(f.read_bytes())
    except (OSError, ValueError, zlib.error):
        pass
    t = build(path, dim in ROOFED, stop)
    if t:
        CACHE.mkdir(parents=True, exist_ok=True)
        for old in CACHE.glob(name + "-*"):  # the same region before it changed
            old.unlink(missing_ok=True)
        tmp = f.with_suffix(f".{os.getpid()}.{id(t)}.part")
        tmp.write_bytes(t.dump())
        tmp.replace(f)
    return t


# ---------- colours ----------
_colors = {}
RENAMED = {"grass": "short_grass", "grass_path": "dirt_path", "sign": "oak_sign", "wall_sign": "oak_wall_sign", "chain": "iron_chain", "scute": "turtle_scute"}


def color(name):
    """(r, g, b) of a block. Blocks of mods that are not known get a quiet colour of their own."""
    if not _colors:
        raw = json.loads((Path(__file__).parent / "assets" / "blockcolors.json").read_text())
        _colors.update({k: tuple(bytes.fromhex(v)) for k, v in raw.items()})
    c = _colors.get(name) or _colors.get(RENAMED.get(name, ""))
    if not c:
        h = zlib.crc32(name.encode())
        c = _colors[name] = (90 + h % 90, 90 + (h >> 8) % 90, 90 + (h >> 16) % 90)
    return c


def paint(t):
    """The picture of a tile: 512 x 512 x 4 bytes (blue, green, red, alpha), lighter where the ground goes up, like the maps of the game."""
    table = {}
    out = array("I", bytes(4 * SIDE * SIDE))
    block, height, depth = t.block, t.height, t.depth
    cols = [color(n) if n else (0, 0, 0) for n in t.names]
    for i, b in enumerate(block):
        if not b:
            continue
        d = depth[i]
        if d:
            shade = 10 - min(5, d // 3) + 10
        else:
            north = height[i - SIDE] if i >= SIDE else height[i]
            diff = height[i] - north if north != NOWHERE else 0
            shade = 20 if not diff else min(24, 21 + diff) if diff > 0 else max(14, 18 + diff)
        k = b << 5 | shade
        v = table.get(k)
        if v is None:
            r, g, bl = (min(255, c * shade // 20) for c in cols[b])
            v = table[k] = 0xFF000000 | r << 16 | g << 8 | bl
        out[i] = v
    return out.tobytes()
