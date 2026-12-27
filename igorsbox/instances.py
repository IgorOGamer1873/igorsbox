import json
import re
import shutil
from dataclasses import dataclass, asdict, fields

from . import paths


@dataclass
class Instance:
    id: str
    name: str
    mc: str
    loader: str = "vanilla"
    loader_version: str = ""
    version_id: str = ""
    java_path: str = ""
    min_mem: int = 0
    max_mem: int = 0
    jvm_args: str = ""
    last_played: float = 0.0
    group: str = ""
    notes: str = ""
    icon: str = ""
    play_seconds: int = 0
    join_server: str = ""
    join_world: str = ""
    win_w: int = 0
    win_h: int = 0
    fullscreen: bool = False
    game_args: str = ""

    @property
    def dir(self):
        return paths.INSTANCES / self.id

    @property
    def game_dir(self):
        return self.dir / "minecraft"

    def save(self):
        self.game_dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "instance.json").write_text(json.dumps(asdict(self), indent=2))

    def delete(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def duplicate(self, name):
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "instance"
        iid, n = base, 1
        while (paths.INSTANCES / iid).exists():
            n += 1
            iid = f"{base}-{n}"
        shutil.copytree(self.dir, paths.INSTANCES / iid,
                        ignore=shutil.ignore_patterns("natives", "*.part", "version-backups", "version-leftovers-*", ".version-tmp"))
        data = asdict(self)
        data.update(id=iid, name=name, play_seconds=0, last_played=0.0)
        new = Instance(**data)
        new.save()
        return new

    @staticmethod
    def create(name, mc, loader, loader_version):
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "instance"
        iid, n = base, 1
        while (paths.INSTANCES / iid).exists():
            n += 1
            iid = f"{base}-{n}"
        inst = Instance(iid, name, mc, loader, loader_version)
        inst.save()
        from . import feats
        feats.mark("first_instance")
        if len(list_instances()) >= 5:
            feats.mark("five_instances")
        return inst


def list_instances():
    out = []
    names = {f.name for f in fields(Instance)}
    if paths.INSTANCES.exists():
        for d in sorted(paths.INSTANCES.iterdir()):
            try:
                data = json.loads((d / "instance.json").read_text())
                # the folder is the instance: one renamed or copied by hand keeps its own files (the id saved
                # inside would point both at the old folder); save() writes the folder's name back as the id
                data["id"] = d.name
                out.append(Instance(**{k: v for k, v in data.items() if k in names}))
            except Exception:  # noqa: BLE001
                continue
    return out
