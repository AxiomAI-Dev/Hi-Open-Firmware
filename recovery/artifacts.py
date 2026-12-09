"""Verificación y planificación local de Hi Open Recovery."""
from hashlib import file_digest
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat

from tools.backup_manifest import differences, inventory, is_indirect

PROFILE = "F018"
FAMILY = "CR4NU200360C20"
# La captura /proc/partitions expresa tamaños en KiB truncados.
EMMC_BYTES = 7_636_800 * 1024
PARTITION_BYTES = {name: kib * 1024 for name, kib in {
    "boot-resource": 8192, "env": 1024, "env-redund": 1024,
    "bootA": 16384, "bootB": 16384, "rootfsA": 307200, "rootfsB": 307200,
    "dsp0": 1024, "private": 16384, "rootfs_data": 262144, "UDISK": 6662959,
}.items()}
ARTIFACTS = {
    "CR4NU200360C20_ota_img_V1.1.0.79.img": (
        "ota", "1.1.0.79", 125784576, "7064aca7080ac94c5021836431fcd80e16bebe80ed05ea39e5e5e3557455bf9d",
    ),
    "CR4NU200360C20_ota_img_V1.1.0.50.img": (
        "ota", "1.1.0.50", 125915648, "1bbc46da6bcc26f8152f278dd546f97339a843b63b584a6b78fd3f227391a89d",
    ),
    "t113_i_linux_CR4NU200360C20_uart0_V1.1.0.50.img": (
        "referencia-rescate", "1.1.0.50", 253291520, "192e415a32ef9c03c6f94895ec6f8a49c5048eb94dba00baa95be8df02a3efe5",
    ),
}
OTA79_MEMBERS = {"kernel": 4964352, "rootfs": 119537664, "uboot": 1277952}
USER_DATA = ("config", "calibrations", "factory", "mcu/main", "mcu/bed", "mcu/toolhead", "cfs")
WINDOWS_RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)", re.I)
SHA256 = re.compile(r"[a-f0-9]{64}")
MANIFEST_LIMIT = 8 * 1024 * 1024


def local_path(path):
    """Rechazar referencias a red, dispositivos y rutas redirigidas."""
    path = Path(path).absolute()
    if path.drive.startswith("\\\\") or path.as_posix().startswith("//"):
        raise ValueError("Use archivos locales ordinarios")
    if os.name == "nt":
        from ctypes import windll

        if windll.kernel32.GetDriveTypeW(path.anchor) == 4:  # DRIVE_REMOTE
            raise ValueError("Use una unidad local, no una unidad de red")
    for component in (*reversed(path.parents), path):
        try:
            info = component.lstat()
        except FileNotFoundError:
            continue
        if is_indirect(info) or not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
            raise ValueError("Ruta indirecta o dispositivo fuera del alcance local")
    return path.resolve()


def regular_file(path):
    path = local_path(path)
    if not path.is_file():
        raise ValueError("Se requiere un archivo local regular")
    return path


def safe_relative(name):
    path = PurePosixPath(name)
    windows = PureWindowsPath(name)
    return (bool(name) and not path.is_absolute() and not windows.drive
            and all(part and not part.endswith((".", " ")) and not WINDOWS_RESERVED.match(part)
                    for part in name.split("/"))
            and all(char not in name for char in '\\:*?"<>|') and not any(ord(c) < 32 for c in name))


def image_info(path, expected=None):
    path = regular_file(path)
    if expected is not None and expected not in ARTIFACTS:
        raise ValueError("Referencia de imagen no catalogada")
    before = path.stat()
    with path.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("La imagen cambió durante la lectura")
    candidate = expected or (path.name if path.name in ARTIFACTS else None)
    match = next((name for name, (_, _, size, expected_digest) in ARTIFACTS.items()
                  if (before.st_size, digest) == (size, expected_digest)), None)
    if candidate is not None and match != candidate:
        status = "reference-mismatch"
        match = None
    else:
        status = "verified" if match else "unrecognized"
    result = {"status": status, "bytes": before.st_size, "sha256": digest}
    if match:
        kind, version, _, _ = ARTIFACTS[match]
        result.update(reference=match, kind=kind, version=version, profile=PROFILE, family=FAMILY)
    return result


def manifest_for(root):
    files = inventory(local_path(root))
    if not files:
        raise ValueError("El respaldo está vacío")
    validate_structure({"schema": 1, "profile": PROFILE, "files": files})
    return {"schema": 1, "profile": PROFILE, "files": files}


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Campo repetido en el manifiesto")
        result[key] = value
    return result


def read_manifest(path):
    with regular_file(path).open("rb") as stream:
        raw = stream.read(MANIFEST_LIMIT + 1)
    if len(raw) > MANIFEST_LIMIT:
        raise ValueError("Manifiesto demasiado grande")
    return json.loads(raw, object_pairs_hook=strict_object)


def validate_structure(manifest):
    if (not isinstance(manifest, dict) or set(manifest) != {"schema", "profile", "files"}
            or type(manifest["schema"]) is not int or manifest["schema"] != 1
            or manifest["profile"] != PROFILE or not isinstance(manifest["files"], dict)
            or not manifest["files"]):
        raise ValueError("Manifiesto de respaldo incompatible")
    seen = set()
    for name, metadata in manifest["files"].items():
        if not isinstance(name, str):
            raise ValueError("Clave de manifiesto inválida")
        folded = name.casefold()
        if (not safe_relative(name) or folded in seen or not isinstance(metadata, dict)
                or set(metadata) != {"size", "sha256"}
                or type(metadata["size"]) is not int or metadata["size"] < 0
                or not isinstance(metadata["sha256"], str) or not SHA256.fullmatch(metadata["sha256"])):
            raise ValueError("Entrada de manifiesto inválida o ambigua")
        seen.add(folded)


def verify_backup(root, manifest):
    validate_structure(manifest)
    actual = inventory(local_path(root))
    expected = manifest["files"]
    delta = differences(expected, actual)
    verified = {name: metadata["size"] for name, metadata in actual.items() if expected.get(name) == metadata}
    size_errors = {}
    for name, size in verified.items():
        required_size = None
        if name == "images/emmc-user.bin":
            required_size = EMMC_BYTES
        elif name.startswith("partitions/") and name.endswith(".bin"):
            required_size = PARTITION_BYTES.get(name.removeprefix("partitions/").removesuffix(".bin"))
        if required_size is not None and not required_size <= size < required_size + 1024:
            size_errors[name] = {"observed": size, "minimum": required_size, "maximum": required_size + 1023}
    evidence = {name for name, size in verified.items() if size and name not in size_errors}
    missing = []
    if "images/emmc-user.bin" not in evidence:
        if "metadata/partition-table.json" not in evidence:
            missing.append("partition-table")
        missing.extend(name for name in PARTITION_BYTES if f"partitions/{name}.bin" not in evidence)
    for name in ("boot-regions", *USER_DATA):
        if not any(path.startswith(name + "/") for path in evidence):
            missing.append(name)
    return dict(delta, verified_count=len(verified), size_errors=size_errors, missing_categories=missing,
                integrity=not any(delta.values()) and not size_errors,
                inventory_complete=not missing and not any(delta.values()) and not size_errors)


def restoration_plan(image, backup, profile, family, revision=None):
    blockers = []
    compatible = (profile, family) == (PROFILE, FAMILY)
    verified_ota = image["status"] == "verified" and (image.get("kind"), image.get("version")) == ("ota", "1.1.0.79")
    if not compatible:
        blockers.append("familia o perfil incompatibles con el mapa observado")
    if not revision:
        blockers.append("revisión física sin identificar")
    if not verified_ota:
        blockers.append("imagen oficial .79 no verificada para este análisis")
    if not backup["inventory_complete"]:
        blockers.append("respaldo con categorías ausentes o problemas de integridad")
    blockers.extend(("consistencia y procedencia del respaldo físico sin validar",
                     "arranque del lado A y restauración física sobre revisión compatible sin validar"))
    targets = []
    shared = None
    if compatible and verified_ota:
        shared = {"member": "uboot", "payload_bytes": OTA79_MEMBERS["uboot"], "limit_verified": False}
        for slot in ("A", "B"):
            for payload, target in (("kernel", "boot"), ("rootfs", "rootfs")):
                name = target + slot
                size = OTA79_MEMBERS[payload]
                capacity = PARTITION_BYTES[name]
                targets.append({"side": slot, "member": payload, "region": name, "payload_bytes": size,
                                "capacity_lower_bound_bytes": capacity, "fits": size <= capacity})
    return {
        "mode": "plan-local", "physical_installation": "blocked",
        "target": {"profile": profile, "family": family, "revision_claimed": revision},
        "image": image, "backup": backup, "blockers": blockers, "size_checks": targets,
        "shared_component": shared,
        "stages": ["verificar imagen y respaldo", "confirmar captura consistente y mapa físico",
                   "ensayar restauración y fallo en banco independiente", "contrastar calibraciones y protecciones"],
    }
