"""Recopila los archivos expuestos por los GET documentados de Moonraker."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from ipaddress import IPv4Address
import json
import re
from pathlib import Path, PureWindowsPath
from urllib.parse import quote

from tools.collect_hi_readonly import DEVICE, private_destination

FILE_LIST = "/server/files/list?root=config"
CONFIG_ROUTE = "/server/files/config/"
LOG_ROUTES = {name: "/server/files/" + name for name in ("klippy.log", "moonraker.log")}
MAX_LOG = 64 * 1024 * 1024
MAX_CONFIG = 2 * 1024 * 1024
MAX_FILES = 250
WINDOWS_DEVICE = re.compile(r"^(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)", re.I)


def configuration_paths(document):
    result = document["result"]
    if not isinstance(result, list):
        raise ValueError("Inventario Moonraker inválido")
    paths = {}
    for entry in result:
        name = entry["path"]
        if not isinstance(name, str) or len(name) > 220:
            raise ValueError("Ruta inválida en inventario")
        parts = name.split("/")
        if any(not part or part in (".", "..") or part.endswith((".", " "))
               or WINDOWS_DEVICE.match(part) or any(c in '\\:%?#<>"|*' or ord(c) < 32 for c in part)
               or PureWindowsPath(part).name != part for part in parts):
            raise ValueError("Ruta no segura en inventario")
        key = name.casefold()
        if key in paths:
            raise ValueError("Rutas indistinguibles en Windows")
        paths[key] = name
    if len(paths) > MAX_FILES:
        raise ValueError("Inventario supera el máximo de archivos")
    return sorted(paths.values(), key=lambda name: (name != "printer.cfg", name))


def get(connection, route, limit):
    connection.request("GET", route, headers={"Accept-Encoding": "identity"})
    with connection.getresponse() as reply:
        status = reply.status
        if status != 200:
            return status, "http-error", b""
        size = reply.getheader("Content-Length")
        if size is not None and int(size) > limit:
            return status, "size-limit", b""
        data = reply.read(limit + 1)
        if len(data) > limit:
            return status, "size-limit", b""
        if size is not None and len(data) != int(size):
            return status, "incomplete-transfer", b""
        content = (reply.getheader("Content-Type") or "").lower()
        if "text/html" in content:
            return status, "unexpected-html", b""
        return status, "ok", data


def collect(connection, destination, *, klippy_only=False):
    destination.mkdir(parents=True, exist_ok=False)
    manifest = {"schema": 1, "device": DEVICE, "transport": "Moonraker GET",
                "started_utc": datetime.now(timezone.utc).isoformat(), "complete": False, "files": []}

    def copy(route, name, limit):
        result = {"route": route, "file": name}
        manifest["files"].append(result)
        status, state, data = get(connection, route, limit)
        result.update(http=status, status=state)
        if state != "ok":
            connection.close()
            if status in (401, 403) or 300 <= status < 400 or state == "unexpected-html":
                raise ValueError("Respuesta fuera del perfil autorizado")
            return None
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
        result.update(bytes=len(data), sha256=sha256(data).hexdigest())
        return data

    try:
        if klippy_only:
            copy(LOG_ROUTES["klippy.log"], "klippy.log", MAX_LOG)
        else:
            listing = copy(FILE_LIST, "inventory.json", MAX_CONFIG)
            if listing is None:
                return manifest
            paths = configuration_paths(json.loads(listing))
            for name, route in LOG_ROUTES.items():
                copy(route, name, MAX_LOG)
            for name in paths:
                copy(CONFIG_ROUTE + quote(name, safe="/"), "config/" + name, MAX_CONFIG)
        manifest["complete"] = all(item["status"] == "ok" for item in manifest["files"])
    except (HTTPException, OSError, ValueError, KeyError, TypeError) as error:
        manifest["error"] = type(error).__name__
    finally:
        manifest["finished_utc"] = datetime.now(timezone.utc).isoformat()
        temporary = destination / "manifest.tmp"
        temporary.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        temporary.replace(destination / "manifest.json")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authorize", required=True, choices=[DEVICE])
    parser.add_argument("--host", required=True, type=IPv4Address)
    parser.add_argument("--output", required=True)
    parser.add_argument("--klippy-only", action="store_true", help="Pide exclusivamente klippy.log")
    args = parser.parse_args()
    if not args.host.is_private or args.host.is_unspecified or args.host.is_multicast:
        parser.error("Indique la IPv4 privada confirmada de la impresora")
    destination = private_destination(args.output)
    connection = HTTPConnection(str(args.host), 4408, timeout=12)
    try:
        manifest = collect(connection, destination, klippy_only=args.klippy_only)
    finally:
        connection.close()
    saved = sum("sha256" in item for item in manifest["files"])
    print(f"Archivos conservados: {saved}/{len(manifest['files'])}. Perfil completo: {manifest['complete']}.")
    if manifest.get("error"):
        print(f"Interrupción: {manifest['error']}.")
    return 0 if manifest["complete"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
