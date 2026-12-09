"""Compara archivos de dos imágenes oficiales de Hi sin ejecutar su contenido."""
import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re

from PySquashfsImage import SquashFsImage

from analisis_binarios import inspect_elf

KLIPPER = "/usr/share/klipper/"
PACKAGE_DIR = "/usr/lib/opkg/info/"
FIELDS = {"Version", "Depends", "Architecture"}


def hash_file(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def relevant(path):
    if path.startswith(KLIPPER):
        prefix = path.removeprefix(KLIPPER)
        return (
            prefix.startswith(("config/F018_", "fw/F018/", "fw/cfs/", "fw/rfid/", "fw/rfd/", "fw/ccl/"))
            or prefix in ("klippy/msgproto.py", "klippy/serialhdl.py", "klippy/mcu.py",
                          "klippy/klippy.py", "klippy/chelper/c_helper.so")
            or prefix.endswith("_wrapper.cpython-39.so")
        )
    return (
        path.startswith(PACKAGE_DIR) and path.removeprefix(PACKAGE_DIR) in {
            "klipper.control", "moonraker.control", "python3.control",
            "python3-base.control", "swupdate.control",
        }
        or path in {
            "/usr/bin/python3.9", "/usr/lib/libpython3.9.so.1.0",
            "/usr/bin/display-server", "/usr/bin/7z", "/usr/bin/mcu_util", "/usr/bin/mcu_util_485",
            "/etc/init.d/boot", "/etc/init.d/mcu_update", "/etc/init.d/klipper",
            "/etc/init.d/moonraker", "/etc/init.d/app", "/etc/init.d/log",
            "/etc/init.d/S99swupdate_autorun", "/sbin/swupdate_cmd.sh",
        }
    )


def selected(rootfs):
    hashes = {}
    data = {}
    with SquashFsImage.from_file(str(rootfs)) as image:
        for item in image:
            if item.is_file and relevant(item.path):
                blob = item.read_bytes()
                hashes[item.path] = sha256(blob).hexdigest()
                data[item.path] = blob
    return hashes, data


def sections(blob):
    parsed = {}
    current = ""
    for raw in blob.decode(errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and "]" in line:
            current = line[1:line.index("]")]
            parsed.setdefault(current, [])
        else:
            parsed.setdefault(current, []).append(line)
    return parsed


def metadata(data):
    packages = {}
    for name, blob in data.items():
        if name.startswith(PACKAGE_DIR):
            fields = (line.split(":", 1) for line in blob.decode(errors="replace").splitlines() if ":" in line)
            packages[Path(name).stem] = {key.lower(): value.strip() for key, value in fields if key in FIELDS}
    return {
        "packages": packages,
        "cfs_manifest": json.loads(data[KLIPPER + "fw/cfs/version.json"]),
    }


def status(a, b):
    if a is None:
        return "added"
    if b is None:
        return "removed"
    return "identical" if a == b else "changed"


def compare(old, new, ota50, ota79):
    a, raw_a = selected(old)
    b, raw_b = selected(new)
    if (hash_file(old), hash_file(new)) != tuple(
        item["members"]["rootfs"]["sha256"] for item in (ota50, ota79)
    ):
        raise ValueError("Una raíz no coincide con el miembro del OTA inventariado")
    by_path = {
        path: {"old_sha256": a.get(path), "new_sha256": b.get(path), "status": status(a.get(path), b.get(path))}
        for path in sorted(a.keys() | b.keys())
    }
    roots = [ota50["members"], ota79["members"]]
    return {
        "images": {
            "1.1.0.50": {"sha256": ota50["image_sha256"], **metadata(raw_a)},
            "1.1.0.79": {"sha256": ota79["image_sha256"], **metadata(raw_b)},
        },
        "ota_members": {
            name: {
                "status": status(*(table.get(name, {}).get("sha256") for table in roots)),
                "1.1.0.50": roots[0].get(name),
                "1.1.0.79": roots[1].get(name),
            } for name in sorted(roots[0].keys() | roots[1].keys())
        },
        "ota_descriptor_differs_only_in_version": (
            ota50["sw_description"].replace("1.1.0.50", "<version>")
            == ota79["sw_description"].replace("1.1.0.79", "<version>")
        ),
        "files": by_path,
        "updated_config_sections": {
            path: sorted(key for key in oa.keys() | nb.keys() if oa.get(key) != nb.get(key))
            for path, item in by_path.items() if path.startswith(KLIPPER + "config/F018_")
            and path.endswith(".cfg") and item["status"] == "changed"
            for oa, nb in [(sections(raw_a[path]), sections(raw_b[path]))]
        },
        "dynamic_wrappers": {
            path: {
                version: {key: elf[key] for key in ("class", "machine", "flags", "needed", "exports")}
                for version, raw in (("1.1.0.50", raw_a), ("1.1.0.79", raw_b)) if path in raw
                for elf in [inspect_elf(raw[path])]
            }
            for path in by_path if path.endswith("_wrapper.cpython-39.so")
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old-rootfs", "new-rootfs", "old-ota-report", "new-ota-report", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    load = lambda path: json.loads(path.read_text(encoding="utf-8"))
    evidence = compare(args.old_rootfs, args.new_rootfs, load(args.old_ota_report), load(args.new_ota_report))
    args.output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8", newline="\n")
