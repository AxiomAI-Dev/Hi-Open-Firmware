"""Recopilación SSH de solo lectura para HI-LAB-01. Ejecutar desde Windows 11."""
import argparse
import base64
from dataclasses import dataclass
from datetime import datetime, timezone
from getpass import GetPassWarning, getpass
from hashlib import sha256
from hmac import compare_digest
from ipaddress import ip_address
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import socket
from threading import Timer
from time import monotonic, sleep
import warnings

DEVICE = "HI-LAB-01"
CONFIG = "/mnt/UDISK/printer_data/config"
LOGS = "/mnt/UDISK/printer_data/logs"
APP_LOGS = "/mnt/UDISK/creality/userdata/log"
EXTRAS = "/usr/share/klipper/klippy/extras"
WRAPPERS = ("box", "filament_rack", "motor_control", "prtouch_v2", "prtouch_v3", "serial_485", "steer")
SMALL = 256 * 1024
LOG_LIMIT = 4 * 1024 * 1024
MAX_DISCOVERED = 40
TIMEOUT = 12
COMPONENT = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}"
CFS_NAME = re.compile(r"(?:cfs|box)[A-Za-z0-9_.-]*\.log(?:\.[1-9][0-9]?)?", re.IGNORECASE)


@dataclass(frozen=True)
class Operation:
    name: str
    command: str
    source: str
    limit: int = SMALL
    mode: str = "full"


def file_operation(name, path, limit=SMALL, mode="full", validate_parent=False):
    quoted = shlex.quote(path)
    command = f"[ -f {quoted} ] && [ ! -L {quoted} ]"
    if validate_parent:
        parent = shlex.quote(str(PurePosixPath(path).parent))
        command = f'{command} && [ "$(readlink -f {parent})" = {parent} ]'
    reader = {"full": "cat", "tail": f"tail -c {limit}", "hash": "sha256sum"}[mode]
    return Operation(name, f"{command} || exit 44; {reader} {quoted}", path, limit, mode)


def inventory(name, root):
    return Operation(name, f'[ -d {root} ] && [ "$(readlink -f {root})" = {root} ] '
                    f'|| exit 44; find {root} -maxdepth 3 -type f', root, mode="inventory")


BASE = (
    Operation("kernel-architecture", "uname -srm", "uname"),
    file_operation("os-release", "/etc/openwrt_release"),
    file_operation("board-model", "/sys/firmware/devicetree/base/model"),
    file_operation("board-compatible", "/sys/firmware/devicetree/base/compatible"),
    file_operation("kernel-command-line", "/proc/cmdline"),
    file_operation("partitions", "/proc/partitions"),
    Operation("partition-names", "ls -l /dev/by-name", "/dev/by-name"),
    file_operation("mounts", "/proc/self/mountinfo"),
    file_operation("boot-env-layout", "/etc/fw_env.config"),
    Operation("processes", "ps", "ps"),
    Operation("services", "ubus call service list", "ubus/procd"),
    *(file_operation(package, f"/usr/lib/opkg/info/{package}.control")
      for package in ("klipper", "python3", "python3-base", "moonraker")),
    file_operation("klippy-log", LOGS + "/klippy.log", LOG_LIMIT, "tail", True),
    file_operation("moonraker-log", LOGS + "/moonraker.log", LOG_LIMIT, "tail", True),
    file_operation("mcu-update-log", "/tmp/mcu_update.log", LOG_LIMIT, "tail"),
    *(file_operation(f"{name}-wrapper", f"{EXTRAS}/{name}_wrapper.cpython-39.so", SMALL, "hash", True)
      for name in WRAPPERS),
    inventory("config-inventory", CONFIG),
    inventory("klipper-log-inventory", LOGS),
    inventory("application-log-inventory", APP_LOGS),
)


# Esta variante usa rutas fijas para que el propietario pueda aprobar cada exec.
PHASE44_SECONDS = 180
PHASE44_LOG_LIMIT = 1024 * 1024
PHASE44_CONFIGS = ("printer.cfg", "printer.cfg.1", "sensorless.cfg", "gcode_macro.cfg",
                   "printer_params.cfg", "box.cfg", "motor_control.cfg")
PHASE44_PYTHON = (
    "/usr/share/klipper/klippy/klippy.py",
    "/usr/share/klipper/klippy/mcu.py",
    "/usr/share/moonraker/moonraker.py",
    *(f"{EXTRAS}/{name}.py" for name in
      (*WRAPPERS, "auto_addr", "auto_addr_wrapper", "steer_wrapper")),
)


def phase44_file(name, path, *, mode="full", check_parent=False):
    file = shlex.quote(path)
    parent = shlex.quote(str(PurePosixPath(path).parent))
    conditions = []
    if check_parent:
        conditions.append(f'[ "$(readlink -f {parent})" = {parent} ] || exit 45')
    conditions.extend((f"[ ! -L {file} ] || exit 45", f"[ -e {file} ] || exit 44",
                       f"[ -f {file} ] || exit 45"))
    size = PHASE44_LOG_LIMIT if mode == "tail" else SMALL
    reader = {"full": f"head -c {size + 1}", "tail": f"tail -c {size}", "hash": "sha256sum"}[mode]
    return Operation(name, "; ".join([*conditions, f"{reader} {file}"]), path, size, mode)


PHASE44 = (
    Operation("kernel-architecture", "uname -srm", "uname"),
    Operation("cpu-model", r"awk -F: '/^(model name|Processor|Hardware|CPU architecture|CPU part)[[:space:]]*:/ {print}' /proc/cpuinfo",
              "/proc/cpuinfo"),
    phase44_file("os-release", "/etc/openwrt_release"),
    phase44_file("os-version", "/etc/openwrt_version"),
    phase44_file("board-model", "/sys/firmware/devicetree/base/model"),
    phase44_file("board-compatible", "/sys/firmware/devicetree/base/compatible"),
    phase44_file("kernel-command-line", "/proc/cmdline"),
    phase44_file("partitions", "/proc/partitions"),
    Operation("partition-names", "ls -l /dev/by-name", "/dev/by-name"),
    phase44_file("mounts", "/proc/self/mountinfo"),
    phase44_file("boot-env-layout", "/etc/fw_env.config"),
    phase44_file("fstab", "/etc/config/fstab"),
    Operation("processes", "ps -o pid,comm", "ps"),
    Operation("services", "ubus call service list", "ubus/procd"),
    *(phase44_file(package, f"/usr/lib/opkg/info/{package}.control", check_parent=True)
      for package in ("klipper", "python3", "python3-base", "moonraker")),
    *(phase44_file(f"{name}-wrapper", f"{EXTRAS}/{name}_wrapper.cpython-39.so",
                   mode="hash", check_parent=True) for name in WRAPPERS),
    *(phase44_file("python-" + PurePosixPath(path).stem, path, check_parent=True) for path in PHASE44_PYTHON),
    *(phase44_file("printer-config", f"{CONFIG}/{name}", check_parent=True) for name in PHASE44_CONFIGS),
    phase44_file("klippy-log", LOGS + "/klippy.log", mode="tail", check_parent=True),
    phase44_file("moonraker-log", LOGS + "/moonraker.log", mode="tail", check_parent=True),
    phase44_file("mcu-update-log", "/tmp/mcu_update.log", mode="tail"),
)
PHASE44_OPTIONAL = {
    "/sys/firmware/devicetree/base/model", "/sys/firmware/devicetree/base/compatible",
    CONFIG + "/printer.cfg.1", "/tmp/mcu_update.log",
}


def discovered(op, data):
    """Convertir listados remotos en un conjunto acotado de lecturas permitidas."""
    paths = set()
    for line in data.decode("ascii", errors="replace").split("\n"):
        if not line.startswith(op.source + "/"):
            continue
        relative = line[len(op.source) + 1:]
        parts = relative.split("/")
        if len(parts) > 3 or any(not re.fullmatch(COMPONENT, part) for part in parts):
            continue
        filename = parts[-1]
        allowed = (filename.endswith(".cfg") if op.source == CONFIG
                   else CFS_NAME.fullmatch(filename))
        if allowed:
            paths.add(line)
    config = op.source == CONFIG
    mode = "full" if config else "tail"
    limit = SMALL if config else LOG_LIMIT
    name = "printer-config" if config else "cfs-candidate-log"
    ops = sorted(paths, key=lambda path: (path != CONFIG + "/printer.cfg", path))
    return [file_operation(name, path, limit, mode, True) for path in ops[:MAX_DISCOVERED]], len(ops)


def fingerprint(key):
    return "SHA256:" + base64.b64encode(sha256(key.asbytes()).digest()).decode().rstrip("=")


def password_login(paramiko, host, port, expected, password):
    class PinnedKey(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self, client, hostname, key):
            if not compare_digest(fingerprint(key), expected):
                raise paramiko.SSHException("Host key mismatch")

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(PinnedKey())
    try:
        client.connect(host, port=port, username="root", password=password, look_for_keys=False,
                       allow_agent=False, timeout=TIMEOUT, banner_timeout=TIMEOUT,
                       auth_timeout=TIMEOUT, channel_timeout=TIMEOUT)
    except Exception:
        client.close()
        raise
    return client


def show_key(paramiko, host, port):
    with socket.create_connection((host, port), timeout=TIMEOUT) as connection:
        with paramiko.Transport(connection) as transport:
            transport.start_client(timeout=TIMEOUT)
            return fingerprint(transport.get_remote_server_key())


def run(transport, operation, timeout=None, *, reject_stderr=False):
    timeout = TIMEOUT if timeout is None else timeout
    deadline = monotonic() + timeout
    with transport.open_session(timeout=timeout) as channel:
        # Cierra también la espera por confirmación de exec. No se solicita PTY ni stdin.
        abort = Timer(max(0, deadline - monotonic()), channel.close)
        abort.daemon = True
        abort.start()
        try:
            channel.exec_command(operation.command)
            data = bytearray()
            while True:
                if monotonic() >= deadline:
                    return "timeout", b""
                if channel.recv_ready():
                    data.extend(channel.recv(min(65536, operation.limit + 1 - len(data))))
                    if len(data) > operation.limit:
                        return "limit", b""
                elif channel.recv_stderr_ready():
                    if reject_stderr:
                        return "unexpected-stderr", b""
                    channel.recv_stderr(65536)
                elif channel.exit_status_ready():
                    code = channel.recv_exit_status()
                    status = {0: "ok", 44: "missing-or-unsafe"}.get(code, "remote-error")
                    return status, bytes(data) if status == "ok" else b""
                else:
                    sleep(0.01)
        finally:
            abort.cancel()


def collect(client, destination, expected, *, strict=False):
    """Escribir los resultados crudos solo en el directorio privado ya validado."""
    destination.mkdir(parents=True, exist_ok=False)
    manifest = {"device": DEVICE, "schema": 1, "host_key": expected, "complete": False,
                "started_utc": datetime.now(timezone.utc).isoformat(), "items": []}
    queue = list(PHASE44 if strict else BASE)
    deadline = monotonic() + PHASE44_SECONDS
    if strict:
        manifest["profile"] = "phase44"
    try:
        for operation in queue:
            remaining = deadline - monotonic()
            if strict and remaining <= 0:
                manifest["interrupted"] = "session-time-limit"
                break
            status, data = run(client.get_transport(), operation, min(TIMEOUT, remaining) if strict else None,
                               reject_stderr=strict)
            item = {"name": operation.name, "source": operation.source, "status": status,
                    "mode": operation.mode}
            manifest["items"].append(item)
            if status != "ok":
                if strict:
                    if status == "missing-or-unsafe" and operation.source in PHASE44_OPTIONAL:
                        item["status"] = "optional-missing"
                    else:
                        manifest["interrupted"] = status
                        break
                continue
            if operation.mode == "inventory":
                allowed, count = discovered(operation, data)
                queue.extend(allowed)
                item.update(allowed=count, selected=len(allowed))
                continue
            if operation.mode == "hash":
                digest = data.partition(b" ")[0]
                if data != digest + b"  " + operation.source.encode() + b"\n" or not re.fullmatch(
                    b"[0-9a-fA-F]{64}", digest
                ):
                    item["status"] = "invalid-hash"
                    if strict:
                        manifest["interrupted"] = "invalid-hash"
                        break
                    continue
                item["remote_file_sha256"] = digest.decode().lower()
                continue
            name = f"{len(manifest['items']):03d}-{operation.name}.bin"
            (destination / name).write_bytes(data)
            item.update(file=name, bytes=len(data), sha256=sha256(data).hexdigest())
        manifest["complete"] = len(manifest["items"]) == len(queue) and all(
            item["status"] in ("ok", "optional-missing") and item.get("allowed") == item.get("selected")
            for item in manifest["items"]
        )
    finally:
        manifest["finished_utc"] = datetime.now(timezone.utc).isoformat()
        temporary = destination / "manifest.tmp"
        temporary.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        temporary.replace(destination / "manifest.json")
    return manifest


def private_destination(value):
    path = Path(value).expanduser()
    unc_prefix = "\\\\"
    if not path.is_absolute() or path.drive.startswith(unc_prefix):
        raise ValueError("Use una ruta local absoluta fuera de Git y OneDrive")
    resolved = path.resolve()
    workspace = Path(__file__).resolve().parents[1]
    cloud_roots = [Path(os.environ[name]).resolve() for name in ("OneDrive", "OneDriveConsumer",
                                                                  "OneDriveCommercial") if os.environ.get(name)]
    if (
        resolved.drive.startswith(unc_prefix)
        or resolved.exists()
        or any(resolved.is_relative_to(root) for root in [workspace, *cloud_roots])
        or any(part.casefold().startswith("onedrive") for part in (*path.parts, *resolved.parts))
        or any((parent / ".git").exists() for parent in resolved.parents)
    ):
        raise ValueError("Use una ruta absoluta nueva, privada, fuera de Git y OneDrive")
    return resolved


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="Muestra el alcance sin red")
    mode.add_argument("--show-host-key", action="store_true", help="Observa la huella por SSH sin autenticar")
    mode.add_argument("--collect", action="store_true")
    parser.add_argument("--phase44", action="store_true", help="Perfil fijo con detención ante anomalías")
    parser.add_argument("--authorize", choices=[DEVICE])
    parser.add_argument("--host", type=ip_address, help="IP numérica indicada por el propietario")
    parser.add_argument("--host-key", help="Huella SHA256 de la clave pública SSH verificada")
    parser.add_argument("--output", help="Directorio privado absoluto y nuevo")
    args = parser.parse_args(argv)
    if args.plan:
        if args.phase44:
            for index, op in enumerate(PHASE44, 1):
                optional = " · ausencia contemplada" if op.source in PHASE44_OPTIONAL else ""
                print(f"{index:02}. {op.name} [{op.mode}, máximo {op.limit} bytes{optional}]")
                print(op.command)
        else:
            for operation in BASE:
                print(f"{operation.name} [{operation.mode}] {operation.source}")
            print("Selección desde inventarios: *.cfg y nombres de registro CFS/box; límites locales.")
        return 0
    if args.authorize != DEVICE or args.host is None:
        parser.error(f"Indique --authorize {DEVICE} y la IP de esa unidad")
    if args.host.is_unspecified or args.host.is_multicast or getattr(args.host, "scope_id", None):
        parser.error("Indique la IP unicast de la unidad sin zona")
    if args.collect or args.phase44:
        if not args.host_key or not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", args.host_key):
            parser.error("Indique --host-key con una huella SHA256 verificada")
    if args.collect:
        if not args.output:
            parser.error("Indique --output con un directorio privado nuevo")
        try:
            destination = private_destination(args.output)
        except (ValueError, OSError) as exc:
            parser.error(str(exc))

    try:
        import paramiko
    except ImportError:
        parser.error("Instale las dependencias locales de requirements-hi-readonly.txt")
    host = str(args.host)
    try:
        if args.show_host_key:
            observed = show_key(paramiko, host, 22)
            if args.phase44:
                if not compare_digest(observed, args.host_key):
                    print("La huella observada difiere de la referencia. Sesión detenida.")
                    return 2
                print("Huella SSH comprobada contra la referencia suministrada.")
            else:
                print(observed)
            return 0
        # Evita el modo de entrada visible cuando getpass no puede ocultar la contraseña.
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass("Contraseña root de HI-LAB-01: ")
        if not password:
            parser.error("La contraseña está vacía")
        with password_login(paramiko, host, 22, args.host_key, password) as client:
            del password
            result = collect(client, destination, args.host_key, strict=args.phase44)
    except (OSError, EOFError, GetPassWarning, paramiko.SSHException) as exc:
        print(f"Recopilación interrumpida ({type(exc).__name__}). Compruebe identidad y manifiesto local.")
        return 2
    captured = sum(item["status"] == "ok" for item in result["items"])
    print(f"Manifiesto privado guardado. Operaciones correctas: {captured}/{len(result['items'])}.")
    return 0 if result["complete"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
