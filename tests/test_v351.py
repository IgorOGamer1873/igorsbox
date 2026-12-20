"""3.5.1: NAME=value in the Java field, the soft memory limit of ZGC and FPS above the monitor."""
import hashlib, io, json, os, sys, tempfile, traceback, zipfile
from pathlib import Path
tmp = tempfile.mkdtemp(); T = Path(tmp)
os.environ.update(HOME=tmp, XDG_DATA_HOME=tmp + "/d", XDG_CONFIG_HOME=tmp + "/c", XDG_CACHE_HOME=tmp + "/k", LOCALAPPDATA=tmp + "/l", IGORSBOX_LANG="en")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from igorsbox import boost as B, modcheck as C, nbt, nbtedit as N, official as O, papermode as P, paths, servers, tune, videoopts as V, world as W, worldedit
from igorsbox.instances import Instance
paths.ensure(); fails = []


def step(name, fn):
    try:
        fn(); print("ok  ", name)
    except Exception:
        fails.append(name); print("FAIL", name); traceback.print_exc()



def v351():
    from igorsbox import installer
    assert installer.split_env("-Xss2M vblank_mode=0 'A_B=x y' -Dfoo=1") == (["-Xss2M", "-Dfoo=1"], {"vblank_mode": "0", "A_B": "x y"})
    assert installer.split_env("") == ([], {})
    assert [tune.soft_memory(m) for m in (2048, 4096, 8192)] == [1024, 1536, 3072]
    d = {"arguments": {"default-user-jvm": ["-XX:+UseZGC"]}}
    assert tune.java_args(d, 25, (), 4096)[-1] == "-XX:SoftMaxHeapSize=1536M"
    assert not any("SoftMax" in a for a in tune.java_args(d, 25, ["-XX:SoftMaxHeapSize=3G"], 4096))
    assert not any("SoftMax" in a for a in tune.java_args(d, 25, ["-XX:+UseG1GC"], 4096))
    assert not any("SoftMax" in a for a in tune.java_args(d, 25))
    if not tune.paths.IS_WIN:
        _b, add = tune.wrap({"unlock": True}, "java", env={})
        assert add["MESA_VK_WSI_PRESENT_MODE"] == "mailbox" and add["vblank_mode"] == "0"
        assert "MESA_VK_WSI_PRESENT_MODE" not in tune.wrap({"unlock": True}, "java", env={"MESA_VK_WSI_PRESENT_MODE": "fifo"})[1]
        assert "unlock" in [c[0] for c in tune.choices()]

for n, f in (("3.5.1", v351),):
    step(n, f)
print("FAILED:" if fails else "all ok", *fails); sys.exit(bool(fails))
