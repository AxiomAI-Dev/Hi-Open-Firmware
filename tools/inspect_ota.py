"""Lee y verifica en memoria el contenedor OTA CPIO oficial con tar (bsdtar)."""
import argparse
from hashlib import md5, sha256
import json
from pathlib import Path
import subprocess

MEMBERS = {"sw-description", "uboot", "kernel", "rootfs", "cpio_item_md5"}


def run_tar(image, *args):
    return subprocess.check_output(["tar", args[0], str(image.resolve()), *args[1:]])


def inspect(image, export_rootfs=None):
    listed = run_tar(image, "-tf").decode("ascii").splitlines()
    if len(listed) != len(MEMBERS) or set(listed) != MEMBERS:
        raise ValueError("El archivo no tiene la estructura OTA esperada")
    md5_text = run_tar(image, "-xOf", "cpio_item_md5").decode("ascii")
    expected = {}
    for line in md5_text.splitlines():
        digest, name = line.split()
        if name in expected:
            raise ValueError(f"Entrada repetida en cpio_item_md5: {name}")
        expected[name] = digest
    if set(expected) != MEMBERS - {"cpio_item_md5"}:
        raise ValueError("Inventario MD5 OTA incompleto")
    files = {}
    for name in listed:
        data = run_tar(image, "-xOf", name)
        if name in expected and md5(data, usedforsecurity=False).hexdigest() != expected[name]:
            raise ValueError(f"MD5 interno incorrecto para {name}")
        files[name] = {
            "bytes": len(data),
            "magic_hex": data[:16].hex(),
            "sha256": sha256(data).hexdigest(),
            "embedded_md5_verified": name in expected,
        }
        if name == "sw-description":
            description = data.decode("utf-8")
    if export_rootfs:
        with export_rootfs.open("xb") as handle:
            handle.write(run_tar(image, "-xOf", "rootfs"))
    return {
        "image": image.name,
        "image_sha256": sha256(image.read_bytes()).hexdigest(),
        "members": files,
        "sw_description": description,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--export-rootfs", type=Path)
    args = parser.parse_args()
    report = inspect(args.image, args.export_rootfs)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
