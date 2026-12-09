"""Cruza, sin ejecutar, los encabezados de F018 de un respaldo Moonraker validado."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from recovery.artifacts import MANIFEST_LIMIT, regular_file

F018 = ("printer.cfg", "box.cfg", "gcode_macro.cfg", "motor_control.cfg", "printer_params.cfg", "sensorless.cfg")
HEADER = re.compile(r"(?m)^\s*\[([^\]\r\n]+)\]")
SAVED = re.compile(r"(?m)^#\*#\s*\[([^\]\r\n]+)\]")
MCUS = ("mcu", "mcu nozzle_mcu", "mcu bed_mcu", "mcu rpi")


def compare(bundle, stock):
    manifest = regular_file(bundle / "manifest.json")
    if manifest.stat().st_size > MANIFEST_LIMIT or not stock.get("config_loaded"):
        raise ValueError("Se requiere un manifiesto acotado y una lectura original completada")
    document = json.loads(manifest.read_bytes())
    if document["complete"] is not True:
        raise ValueError("La captura de configuraciones está incompleta")
    observed = set()
    saved = set()
    includes = []
    for name in F018:
        member = f"config/{name}"
        matches = [row for row in document["files"] if row.get("file") == member and row.get("status") == "ok"]
        if len(matches) != 1:
            raise ValueError(f"No hay una entrada única y verificada para {member}")
        entry = matches[0]
        path = regular_file(bundle / member)
        if not 0 < entry["bytes"] <= 512_000 or path.stat().st_size != entry["bytes"]:
            raise ValueError(f"Tamaño inesperado de {member}")
        data = path.read_bytes()
        if sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError(f"Hash inesperado para {member}")
        text = data.decode("utf-8-sig")
        for section in HEADER.findall(text):
            if section.startswith("include "):
                includes.append(section.removeprefix("include ").strip())
            else:
                observed.add(section)
        saved.update(SAVED.findall(text))
    official = set(stock["sections"])
    return {
        "verified_files": len(F018),
        "included_files_in_catalog": sum(name in F018 for name in includes),
        "includes_outside_catalog": sum(name not in F018 for name in includes),
        "mcu_sections_in_both": [name for name in MCUS if name in official and name in observed],
        "official_sections": len(official),
        "recovered_sections": len(observed),
        "common_sections": len(official & observed),
        "saved_section_count": len(saved),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("boot_json", type=regular_file)
    args = parser.parse_args()
    result = json.loads(args.boot_json.read_text(encoding="utf-8"))
    print(json.dumps(compare(args.bundle, result.get("stock", result)), indent=2))
