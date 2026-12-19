"""Explains Minecraft crashes in plain words (no Qt). Pure text rules: nothing is uploaded and no guess is presented as a fact."""
import re
from dataclasses import dataclass

from .i18n import _tr

CLASS_TO_JAVA = 44  # class file version 65 = Java 21


@dataclass
class Finding:
    title: str
    advice: str
    sure: bool = True  # False = only a suspicion
    action: str = ""  # "mods" | "settings" | "log": which tab helps


def _uniq(seq):
    return list(dict.fromkeys(x for x in seq if x))


def _missing(text):
    out = []
    # Fabric / Quilt: Mod 'X' (x) 1.0 requires version 0.5 or later of mod 'Fabric API' (fabric-api), which is missing!
    for who, ver, name, mid in re.findall(r"Mod '([^']+)' \([^)]+\) \S+ requires (.+?) of (?:mod '([^']+)' \()?([\w\-]+)\)?, which is missing", text):
        out.append((who, name or mid, ver))
    for who, name, ver in re.findall(r"Mod '([^']+)' \([^)]+\) \S+ requires mod '?([\w \-]+?)'?(?: \([\w\-]+\))? (.+?), which is missing", text):
        out.append((who, name, ver))
    # Forge / NeoForge: Mod ID: 'x', Requested by: 'y', Expected range: '[1,)', Actual version: '[MISSING]'
    for name, who, ver, actual in re.findall(r"Mod ID: '([^']+)', Requested by: '([^']+)', Expected range: '([^']*)', Actual version: '([^']*)'", text):
        if "MISSING" in actual:
            out.append((who, name, ver))
    for who, name, ver in re.findall(r"Mod §e(\S+?)§r requires §6(\S+?)§r §o(.+?)§r", text):
        out.append((who, name, ver))
    return _uniq(out)


def _wrong_version(text):
    out = []
    for who, ver, name, have in re.findall(r"Mod '([^']+)' \([^)]+\) \S+ requires (.+?) of (?:mod )?'?([\w \-.]+?)'?(?: \([\w\-]+\))?, but only the wrong version is present: ([^\s!]+)", text):
        out.append((who, name, ver, have))
    for name, who, ver, actual in re.findall(r"Mod ID: '([^']+)', Requested by: '([^']+)', Expected range: '([^']*)', Actual version: '([^']*)'", text):
        if "MISSING" not in actual:
            out.append((who, name, ver, actual))
    return _uniq(out)


def suspects(text):
    """Mod names/ids that the log itself points at (mixin owner, "from mod", Forge's suspected mods)."""
    text = text[-60000:]  # the end is where the crash is; earlier mixin warnings are normal and would blame innocent mods
    ids = re.findall(r"from mod ([\w\-]+)", text)
    ids += re.findall(r"([\w\-]+)\.mixins?\.json", text)
    ids += re.findall(r"provided by '([\w\-]+)'", text)
    m = re.search(r"Suspected Mods?:\s*(.+)", text)
    if m and "NONE" not in m.group(1).upper():
        ids += re.findall(r"([\w\- ]+?) \(", m.group(1))
    skip = {"minecraft", "java", "fabricloader", "fabric", "forge", "neoforge", "mixinextras", "unknown", "(unknown)"}
    return [x for x in _uniq(i.strip() for i in ids) if x.lower() not in skip][:6]


def explain(text, code=None, max_mem=0):
    """-> [Finding], most useful first. Empty when nothing was recognised."""
    text = text or ""
    out = []

    def add(title, advice, sure=True, action=""):
        if all(f.title != title for f in out):
            out.append(Finding(title, advice, sure, action))

    for who, name, ver in _missing(text)[:8]:
        add(_tr("The mod “{}” is missing").format(name),
            _tr("“{}” needs it ({}). Install it in the Mods tab (Download from Modrinth), for the same Minecraft version.").format(who, ver), action="mods")
    for who, name, ver, have in _wrong_version(text)[:8]:
        add(_tr("“{}” is in the wrong version ({})").format(name, have),
            _tr("“{}” asks for {}. Update or change that version. If it is Minecraft or the loader, use another version of the mod.").format(who, ver), action="mods")
    for a, b in _uniq(re.findall(r"Mod '([^']+)' \([^)]+\) \S+ (?:is incompatible with|breaks) (?:any version of )?(?:mod )?'?([^'(,!\n]+)", text))[:5]:
        add(_tr("“{}” does not work together with “{}”").format(a, b.strip()), _tr("Disable one of the two in the Mods tab."), action="mods")
    dup = _uniq(re.findall(r"(?:Duplicate mod(?:s)? (?:ID|found)?[^\n]*?['\"]?([\w\-]+)['\"]?(?: in|:))", text))
    if re.search(r"DuplicateModsFoundException|Found duplicate mods|duplicate mod", text, re.I):
        add(_tr("The same mod is installed twice"), _tr("Keep only the newest copy in the Mods tab.") + (f" ({', '.join(dup[:4])})" if dup else ""), action="mods")

    m = re.search(r"class file version (\d+)\.\d+.*?up to (\d+)", text, re.S) if "UnsupportedClassVersionError" in text else None
    if m:
        need, have = int(m.group(1)) - CLASS_TO_JAVA, int(m.group(2)) - CLASS_TO_JAVA
        add(_tr("Wrong Java: it needs Java {} and ran on Java {}").format(need, have),
            _tr("Clear the Java path in Settings so Igor's Box picks the right one. If it already is automatic, that mod is for another Minecraft version."), action="settings")
    elif "UnsupportedClassVersionError" in text or re.search(r"requires .*java.*which is missing|Unsupported Java", text, re.I):
        add(_tr("Wrong Java version"), _tr("Clear the Java path in Settings so Igor's Box picks the right one."), action="settings")
    if re.search(r"Unrecognized (?:VM )?option|Could not create the Java Virtual Machine|Invalid maximum heap size", text):
        bad = re.search(r"Unrecognized (?:VM )?option:? '?([^'\n]+)", text)
        add(_tr("Java did not accept one of the launch options"),
            _tr("Check the JVM arguments and memory in Settings.") + (f" ({bad.group(1).strip()})" if bad else ""), action="settings")
    if re.search(r"Could not reserve enough space|insufficient memory for the Java|Cannot allocate memory|os::commit_memory", text):
        add(_tr("The computer did not have enough free memory"), _tr("Lower the max memory in Settings or close other programs."), action="settings")
    elif re.search(r"java\.lang\.OutOfMemoryError", text):
        add(_tr("Minecraft ran out of memory"), _tr("Raise the max memory in Settings (now: {} MB). Around 4096 to 8192 MB is enough for most modpacks.").format(max_mem or "?"), action="settings")
    if re.search(r"No space left on device|There is not enough space on the disk", text):
        add(_tr("The disk is full"), _tr("Free some space and try again. Check that your latest world opens fine."))
    if re.search(r"Pixel format not accelerated|GLFW error 6554\d|Failed to create (?:the )?(?:GLFW )?window|OpenGL .{0,40}not supported|No OpenGL context", text, re.I):
        add(_tr("The video card or its driver could not start the game"), _tr("Update the graphics driver and restart the computer. On Linux, check that the Mesa or NVIDIA packages were not updated without a restart."))
    if re.search(r"zip END header not found|ZipException|invalid LOC header|Unexpected end of ZLIB", text):
        jar = re.search(r"([\w\-.+ ]+\.jar)", text[max(0, text.find("Zip") - 400):text.find("Zip") + 400]) if "Zip" in text else None
        add(_tr("A downloaded file is damaged"), _tr("Remove the damaged mod and download it again.") + (f" ({jar.group(1).strip()})" if jar else ""), action="mods")
    if re.search(r"Failed to check session lock|session\.lock|DirectoryLock\$LockException|already locked \(possibly by other Minecraft", text):
        add(_tr("The world is already open somewhere else"), _tr("Close the other Minecraft or server that uses this world. If there is none, restart the computer."))
    if re.search(r"Failed to (?:load|read) (?:level|chunk)|Corrupted? (?:chunk|region)|RegionFile.*(?:corrupt|invalid)|Failed to load datapacks", text, re.I):
        add(_tr("A world or datapack could not be read"), _tr("Make a copy of the world first. Then restore a backup, or remove the last datapack you added."), False)
    if re.search(r"Missing or unsupported mandatory dependencies", text) and not out:
        add(_tr("A mod needs another mod that is not there"), _tr("Open the log and look for “Mod ID”: it lists what is missing."), action="log")

    sus = suspects(text)
    if re.search(r"MixinApplyError|MixinTransformerError|InvalidInjectionException|Mixin apply.*failed|Critical injection failure", text):
        add(_tr("A mod failed to change the game (mixin error)"),
            (_tr("The log points at: {}. ").format(", ".join(sus)) if sus else "") +
            _tr("It is usually a mod for another Minecraft version or two mods fighting. Update it or disable it and try again."), bool(sus), "mods")
    elif not out and re.search(r"NoSuchMethodError|NoSuchFieldError|NoClassDefFoundError|AbstractMethodError|ClassNotFoundException", text):
        add(_tr("Two pieces of the game do not match"),
            (_tr("The log points at: {}. ").format(", ".join(sus)) if sus else "") +
            _tr("It is almost always a mod made for another version of Minecraft or of its library. Update your mods."), False, "mods")
    elif not out and sus:
        add(_tr("These mods show up in the error"), ", ".join(sus) + ". " + _tr("Try again with them disabled, one at a time."), False, "mods")
    if not out and code in (137, 9, -9):
        add(_tr("The system closed the game"), _tr("It usually happens when the computer runs out of memory. Lower the max memory or close other programs."), False, "settings")
    if not out and (code == -1073741819 or re.search(r"EXCEPTION_ACCESS_VIOLATION|SIGSEGV", text)):
        lib = re.search(r"Problematic frame:\s*\n#\s*(.+)", text)
        add(_tr("Java itself crashed"), _tr("The usual causes are the graphics driver, overlays (Discord, recorders) or a mod with native code.") + (f" ({lib.group(1).strip()})" if lib else ""), False)
    return out
