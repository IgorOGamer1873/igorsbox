"""Igor's Box Versions: ready-made instance presets (Fabric + mods that use native Rust code or optimise the game).

Everything is resolved live from Modrinth, so a mod without a build for the preset's Minecraft version is skipped
and reported instead of failing. Nothing here replaces the game engine: these are normal Fabric instances."""
from dataclasses import dataclass, field

from .i18n import _tr
from . import modrinth, sources
from .instances import Instance


@dataclass
class Component:
    slug: str          # Modrinth project slug
    title: str
    note: str
    default: bool = True
    rust: bool = False  # contains native Rust code


@dataclass
class Preset:
    id: str
    name: str
    mc: str
    loader: str
    summary: str
    components: list = field(default_factory=list)
    jvm_flags: dict = field(default_factory=dict)  # slug -> JVM arguments needed when that component is installed
    warnings: list = field(default_factory=list)


PRESETS = [
    Preset(
        id="ultimate", name="Ultimate", mc="", loader="fabric",
        summary=_tr("The newest Minecraft with Fabric and everything of the Optimize page: performance mods, balanced video settings and the right memory. All of it can be changed or undone there.")),
    Preset(
        id="fabric-rust-26.3", name=_tr("Fabric + Rust boost"), mc="26.3", loader="fabric",
        summary=_tr("Fabric for Minecraft 26.3 with performance mods. Oxidizium runs some game code as native Rust."),
        components=[
            Component("fabric-api", "Fabric API", _tr("Library most Fabric mods need (Ferrite requires it). Keep it on.")),
            Component("sodium", "Sodium", _tr("Faster rendering engine.")),
            Component("lithium", "Lithium", _tr("Faster game logic (physics, AI, ticking).")),
            Component("ferrite-core", "FerriteCore", _tr("Lower memory use.")),
            Component("ferrite", _tr("Ferrite (Rust)"),
                      _tr("Native Rust for per-tick math: fewer mob-cramming ticks, hopper and block-entity savings, optional redstone "
                      "algorithm (off by default). Falls back to vanilla if the native part can't load. Needs Java 25."), True, True),
            Component("oxidizium", _tr("Oxidizium (Rust)"),
                      _tr("Replaces some vanilla math code with native Rust. Made for servers; the author warns about minor "
                      "rendering bugs on the client."), True, True),
        ],
        jvm_flags={"oxidizium": "--enable-preview --enable-native-access=ALL-UNNAMED"},
        warnings=[_tr("Oxidizium needs Java 22 or newer (Igor's Box picks the Java the game asks for)."),
                  _tr("mcRust (another Rust mod) is not installed automatically: it is at version 0.1.0, has no Modrinth page, uses a "
                  "restrictive licence and was only benchmarked on one machine. If you want it, add its jar yourself in the "
                  "instance's Mods tab.")],
    ),
]


def preset_by_id(pid):
    return next((p for p in PRESETS if p.id == pid), None)


def ultimate(name, prog=None):
    """The newest version that Fabric and the main performance mod already have. -> like create_from_preset"""
    from . import boost, tune, videoopts
    new = [v["id"] for v in sources.minecraft_versions() if v["type"] == "release"][:6]
    mc = next((v for v in new if boost.ready(v)), None)
    if not mc:
        raise RuntimeError(_tr("The performance mods are not ready for the newest versions yet, or Modrinth did not answer. Try again later."))
    vs = sources.loader_versions("fabric", mc)
    inst = Instance.create(name or f"Ultimate {mc}", mc, "fabric", next((v for v in vs if v["stable"]), vs[0])["id"])
    try:
        r = boost.install(inst, [p.key for p in boost.PARTS if p.on], prog)
        videoopts.apply(inst, "medium")
        inst.max_mem = tune.good_memory(len(r.added))
        inst.save()
    except BaseException:
        inst.delete()
        raise
    return inst, r.added, r.skipped


def create_from_preset(preset, chosen, name, prog=None):
    """Create the instance and install the chosen components. Returns (instance, installed, skipped).
    skipped is a list of (slug, reason) for components Modrinth has no compatible build for (or that failed)."""
    if preset.id == "ultimate":
        return ultimate(name, prog)
    vs = sources.loader_versions(preset.loader, preset.mc)
    if not vs:
        raise RuntimeError(_tr("{} has no loader for Minecraft {} yet, so this version can't be created right now.").format(preset.loader.capitalize(), preset.mc))
    lv = next((v for v in vs if v["stable"]), vs[0])["id"]
    inst = Instance.create(name or f"{preset.name} {preset.mc}", preset.mc, preset.loader, lv)
    installed, skipped, jvm = [], [], []
    for c in preset.components:
        if c.slug not in chosen:
            continue
        if prog:
            prog.status(_tr('Installing {}…').format(c.title))
        try:
            files = modrinth.install_project(c.slug, preset.mc, preset.loader, "mod", inst.game_dir)
        except RuntimeError as e:
            skipped.append((c.slug, str(e)))
            continue
        except Exception as e:  # noqa: BLE001  (network, hash mismatch...)
            skipped.append((c.slug, f"{type(e).__name__}: {e}"))
            continue
        installed.append((c.slug, files))
        if c.slug in preset.jvm_flags:
            jvm.append(preset.jvm_flags[c.slug])
    if jvm:
        inst.jvm_args = " ".join(jvm)
        inst.save()
    return inst, installed, skipped
