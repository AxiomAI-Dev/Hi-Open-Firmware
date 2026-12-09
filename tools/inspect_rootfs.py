"""Inventaría componentes del SquashFS oficial comparando sus hashes con Git."""
import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re

from PySquashfsImage import SquashFsImage

from analisis_binarios import inspect_elf

KLIPPER = "/usr/share/klipper/"
SCRIPT_NAMES = (
    "klipper", "klipper_mcu", "moonraker", "app", "boot", "mcu_update",
    "device_manager", "wipe_data", "S99swupdate_autorun",
)
OTHER_COMPONENTS = {
    "/usr/bin/klipper_mcu", "/usr/bin/mcu_util", "/usr/bin/mcu_util_485",
    "/usr/bin/device_manager", "/usr/bin/wipe_data",
    "/sbin/swupdate", "/usr/lib/opkg/info/moonraker.control",
    "/usr/lib/opkg/info/swupdate.control", "/usr/lib/libpython3.9.so.1.0",
}


def relevant(path):
    if path.startswith(KLIPPER):
        rest = path.removeprefix(KLIPPER)
        return (
            rest.endswith((".so", ".bin"))
            or rest in ("klippy/klippy.py", "klippy/mcu.py", "COPYING", "fw/cfs/version.json")
            or rest.startswith("config/F018_")
        )
    return path in OTHER_COMPONENTS or path in {
        f"/etc/init.d/{name}" for name in SCRIPT_NAMES
    }


def inspect(rootfs, git_inventory):
    git_hashes = {item["path"]: item["sha256"] for item in git_inventory["artifacts"]}
    with rootfs.open("rb") as stream:
        rootfs_hash = file_digest(stream, "sha256").hexdigest()
    files = []
    count = 0
    with SquashFsImage.from_file(str(rootfs)) as image:
        for entry in image:
            count += 1
            if not entry.is_file or not relevant(entry.path):
                continue
            data = entry.read_bytes()
            digest = sha256(data).hexdigest()
            git_hash = git_hashes.get(entry.path.removeprefix(KLIPPER))
            item = {"path": entry.path, "size": len(data), "sha256": digest}
            if git_hash is not None:
                item["matches_git_artifact"] = digest == git_hash
            if entry.path in OTHER_COMPONENTS and data.startswith(b"\x7fELF"):
                elf = inspect_elf(data)
                item["elf"] = {key: elf[key] for key in ("class", "machine", "type", "needed")}
            if entry.path.endswith(".control"):
                item["packaged_version"] = next(
                    (line.removeprefix("Version:").strip() for line in data.decode().splitlines()
                     if line.startswith("Version:")), None
                )
            if entry.path.startswith("/etc/init.d/"):
                item["referenced_paths"] = sorted(set(re.findall(
                    r"/(?:usr/(?:share|bin)|sbin|etc|mnt|tmp|dev)(?:/[\w.-]+)+",
                    data.decode(errors="replace"),
                )))
            files.append(item)
    return {
        "sha256": rootfs_hash,
        "filesystem_entries": count,
        "git_artifact_commit": git_inventory["commit"],
        "selected_files": sorted(files, key=lambda item: item["path"]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rootfs", type=Path)
    parser.add_argument("git_inventory", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    inventory = json.loads(args.git_inventory.read_text(encoding="utf-8"))
    report = inspect(args.rootfs, inventory)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
