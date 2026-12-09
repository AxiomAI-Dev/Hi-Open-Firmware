"""Ensayo en memoria de reversión del despacho de caja .79."""
import argparse
from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
from pathlib import Path

from tools.compare_cfs_decoder import BOX_SHA256, ROOTFS_SHA256

DEVICE_EXTRAS = "/usr/share/klipper/klippy/extras/"
BOX_SHIM = DEVICE_EXTRAS + "box.py"
BOX_BINARY = DEVICE_EXTRAS + "box_wrapper.cpython-39.so"
BOX_SHIM_SHA256 = "6d7486e1a15cde03f3152eef0d771d0bdd4a90df9b5ef7ecb88bc5d944f20ac4"
CONFIG = "/usr/share/klipper/config/F018_CR4NU200360C20/"
FILES = (BOX_SHIM, BOX_BINARY, DEVICE_EXTRAS + "serial_485.py",
         DEVICE_EXTRAS + "serial_485_wrapper.cpython-39.so", CONFIG + "box.cfg", CONFIG + "printer.cfg")


def hashes(files):
    return {name: sha256(data).hexdigest() for name, data in files.items()}


@contextmanager
def box_overlay(files, expected, candidate):
    """Simular un único cambio de despacho y restaurar incluso al salir por fallo."""
    if set(files) != set(FILES):
        raise ValueError("Los originales del ensayo no coinciden con el inventario esperado")
    with dispatch_overlay(files, expected, BOX_SHIM, candidate):
        yield


@contextmanager
def dispatch_overlay(files, expected, dispatch, candidate):
    if dispatch not in files or hashes(files) != expected:
        raise ValueError("Los originales del ensayo no coinciden con el inventario esperado")
    backup = files.copy()
    try:
        files[dispatch] = candidate
        yield
    finally:
        files.clear()
        files.update(backup)
        if hashes(files) != expected:
            raise RuntimeError("La reversión virtual no conservó el inventario original")


def rehearse_dispatch(rootfs, expected, shim):
    from PySquashfsImage import SquashFsImage

    with rootfs.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != ROOTFS_SHA256:
            raise ValueError("Rootfs .79 fuera de la referencia fijada")
    with SquashFsImage.from_file(str(rootfs)) as image:
        files = {name: image.select(name).read_bytes() for name in expected}

    replacement = b"# simulated component dispatch\n"
    with dispatch_overlay(files, expected, shim, replacement):
        changed = [name for name, digest in hashes(files).items() if digest != expected[name]]
        if changed != [shim]:
            raise ValueError("El ensayo debía modificar solo el despacho")
    try:
        with dispatch_overlay(files, expected, shim, replacement):
            raise InterruptedError("Interrupción sintética del despacho")
    except InterruptedError:
        pass
    return {"scope": "memory", "restored": hashes(files) == expected, "originals": len(expected),
            "changed_in_overlay": changed, "interrupted_reversal_verified": True}



def rehearse(rootfs, candidate):
    from PySquashfsImage import SquashFsImage

    with rootfs.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != ROOTFS_SHA256:
            raise ValueError("Rootfs .79 fuera de la referencia fijada")
    with SquashFsImage.from_file(str(rootfs)) as image:
        files = {name: image.select(name).read_bytes() for name in FILES}
    expected = hashes(files)
    if (expected[BOX_SHIM], expected[BOX_BINARY]) != (BOX_SHIM_SHA256, BOX_SHA256):
        raise ValueError("El shim o el binario oficial de caja no coincide")

    with box_overlay(files, expected, candidate):
        changed = sorted(name for name, digest in hashes(files).items() if digest != expected[name])
        if changed != [BOX_SHIM]:
            raise ValueError("La muestra debe representar un único cambio de despacho")
    try:
        with box_overlay(files, expected, candidate):
            raise InterruptedError("fallo simulado tras cambiar el despacho virtual")
    except InterruptedError:
        pass
    return {"restored": hashes(files) == expected, "original_hashes": expected,
            "changed_in_overlay": changed, "interrupted_reversal_verified": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rootfs", type=Path)
    args = parser.parse_args()
    print(json.dumps(rehearse(args.rootfs, b"# simulated CFS dispatch\n"), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
