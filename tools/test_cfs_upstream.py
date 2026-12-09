"""Ejecuta los tests del CFS fijado con un bloqueo de E/S física para la prueba."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def block_device_access(event, args):
    if event.startswith(("socket.", "subprocess.")):
        raise RuntimeError(f"Salida bloqueada durante pruebas offline: {event}")
    if event == "open" and isinstance(args[0], (str, bytes)):
        path = os.fsdecode(args[0]).replace(chr(92), "/").lower()
        if path.startswith(("/dev/tty", "/dev/serial")) or re.fullmatch(r"(//[.?]/)?com\d+", path):
            raise RuntimeError("Acceso a puerto bloqueado durante pruebas offline")


def main():
    lock = json.loads((ROOT / "research/upstream-lock.json").read_text(encoding="utf-8"))
    cfs = next(item for item in lock if item["name"] == "creality-cfs-klipper")
    checkout = ROOT / "upstream" / cfs["name"]
    git = ["git", "-C", str(checkout)]
    commit = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    dirty = subprocess.check_output([*git, "status", "--porcelain"], text=True).strip()
    if commit != cfs["commit"] or dirty:
        raise SystemExit("Se requiere el checkout exacto y limpio de creality-cfs-klipper.")
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    import pytest

    os.chdir(checkout)
    sys.addaudithook(block_device_access)
    return pytest.main(["-o", "addopts=", "-q"])


if __name__ == "__main__":
    raise SystemExit(main())
