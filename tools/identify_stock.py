"""Genera un inventario sobre una exportación local de la máquina de ensayo."""
import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import re

from tools.backup_manifest import is_indirect

PROPERTIES = (
    "firmware_version",
    "baseboard_revision",
    "architecture",
    "python_version",
    "klipper_version",
    "moonraker_version",
    "cfs_model",
    "cfs_version",
    "active_services",
    "backup_options",
    "recovery_options",
)
LIST_PROPERTIES = {"active_services", "backup_options", "recovery_options"}
GIT_VERSION = re.compile(r"^Git version: ['\x22]([A-Za-z0-9._+:/-]{1,120})['\x22]", re.M)
LOADED_MCU = re.compile(r"\bLoaded MCU '([A-Za-z0-9_]+)' \d+ commands \(([A-Za-z0-9._+-]{1,120})\s*/")


KLIPPY_PYTHON = re.compile(r"^Python: ['\x22]([0-9][A-Za-z0-9.+-]{0,31})(?:\s|['\x22])", re.M)
MOONRAKER_VERSION = re.compile(r"(?:^|\] - )software_version: ([A-Za-z0-9._+:/-]{1,120})\s*$", re.M)
MOONRAKER_PYTHON = re.compile(r"(?:^|\] - )python_version: ([0-9][A-Za-z0-9.+-]{0,31})(?:\s|$)", re.M)


def safe_path(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return path
    if is_indirect(info):
        raise ValueError(f"La exportación contiene un enlace o redirección: {path.name}")
    return path


def read_text(path):
    file = safe_path(path)
    if not file.exists():
        return None
    if not file.is_file():
        raise ValueError(f"Se esperaba un archivo: {file.name}")
    return file.read_text(encoding="utf-8")


def metadata(path):
    text = read_text(path)
    values = json.loads(text) if text is not None else {}
    if not isinstance(values, dict) or values.keys() - set(PROPERTIES):
        raise ValueError("metadata.json debe contener solo los campos de la ficha")
    result = {}
    for key in PROPERTIES:
        value = values.get(key)
        if value is not None:
            entries = value if key in LIST_PROPERTIES else [value]
            if not isinstance(entries, list) or any(
                not isinstance(item, str) or not 0 < len(item) <= 200
                or any(ord(char) < 32 for char in item) for item in entries
            ):
                raise ValueError(f"Campo inválido en metadata.json: {key}")
        result[key] = {
            "value": value,
            "source": "metadata.json (observación del operador)" if value is not None else None,
        }
    return result


def configuration(config_dir):
    if not safe_path(config_dir).exists():
        return []
    if not config_dir.is_dir():
        raise ValueError("config debe ser un directorio")
    result = []
    for folder, subdirs, files in config_dir.walk(on_error=propagate):
        for dirname in subdirs:
            safe_path(folder / dirname)
        for name in files:
            file = safe_path(folder / name)
            if file.suffix.lower() != ".cfg":
                continue
            if not file.is_file():
                raise ValueError(f"No es un archivo de configuración regular: {file.name}")
            with file.open("rb") as stream:
                digest = file_digest(stream, "sha256").hexdigest()
            result.append({"file": file.relative_to(config_dir).as_posix(), "sha256": digest})
    return sorted(result, key=lambda item: item["file"])


def propagate(error):
    raise error


def latest(pattern, text):
    matches = pattern.findall(text)
    return matches[-1] if matches else None


def record_from_log(identities, key, value, source):
    if value is None:
        return
    previous = identities[key]["value"]
    if previous is None:
        identities[key] = {"value": value, "source": source}
    elif previous != value:
        identities[key]["conflicting_log_version"] = value


def identify(root):
    root = Path(os.path.abspath(root))
    if root.parent == root or root.as_posix().startswith("//"):
        raise ValueError("Use una carpeta de exportación local específica")
    for directory in (*reversed(root.parents), root):
        safe_path(directory)
    if not root.is_dir():
        raise ValueError("Indique un directorio de exportación local existente")

    result = metadata(root / "metadata.json")
    text = read_text(root / "klippy.log") or ""
    versions = list(GIT_VERSION.finditer(text))
    session = text[versions[-1].end():] if versions else text
    kp_python = latest(KLIPPY_PYTHON, session)
    moonraker = read_text(root / "moonraker.log") or ""
    record_from_log(result, "klipper_version", versions[-1][1] if versions else None, "klippy.log")
    record_from_log(result, "python_version", kp_python, "klippy.log")
    record_from_log(result, "moonraker_version", latest(MOONRAKER_VERSION, moonraker), "moonraker.log")

    return {
        "identity": result,
        "runtime_python_by_service": {
            "klipper": kp_python,
            "moonraker": latest(MOONRAKER_PYTHON, moonraker),
        },
        "mcus_reported_in_log": {
            match[1]: match[2].strip() for match in LOADED_MCU.finditer(session)
        },
        "mcus_logged_before_version_marker": {
            match[1]: match[2] for match in LOADED_MCU.finditer(text[:versions[-1].start()])
        } if versions else {},
        "configuration": configuration(root / "config"),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export_directory", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(identify(args.export_directory), indent=2, ensure_ascii=True))
    except (ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")
