"""Servidor HTTP de Hi Open Lab, con bind local y rutas de alcance fijo."""
import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import RLock

from hi_open_lab.boot import BootLab
from hi_open_lab.model import CFS, Monitor, Recovery, ROOT, reply_for
from simulator.cfs_status import Profile
from hi_open_lab.runner import Runner
from recovery.artifacts import local_path

STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/lab.css": ("lab.css", "text/css")}
MAX_BODY = 2_000_000


class Lab:
    def __init__(self, vault=None, history=ROOT / "local/hi-open-lab/history.json", boot=None):
        self.lock = RLock()
        self.cfs, self.monitor, self.recovery = CFS(), Monitor(), Recovery(vault)
        self.runner = Runner(history)
        self.boot = boot if boot is not None else BootLab()
        self.activity = []

    def overview(self):
        return {"installation": "Bloqueada", "official": "1.1.0.79", "cfs": "G32 1.5.2",
                "hardware": "Creality Hi Combo · F018", "family": "CR4NU200360C20",
                "revision": "Revisión física pendiente", "activity": self.activity[:],
                "tests": self.runner.snapshot()}

    def dispatch(self, route, data):
        if route in ("/api/image", "/api/backup"):
            result = self.recovery.image(data["name"]) if route == "/api/image" else self.recovery.verify()
            with self.lock:
                self.note("recovery", "Verificación de imagen" if route == "/api/image" else "Verificación de respaldo")
            return result
        with self.lock:
            action = data.get("action")
            if route == "/api/cfs":
                self.cfs.action(data)
                result = self.cfs.state()
            elif route == "/api/monitor":
                if action == "query":
                    self.monitor.query(data["function"], data["scenario"], data["profile"])
                elif action == "advance":
                    self.monitor.advance()
                elif action == "cancel-steer":
                    self.monitor.cancel_steer()
                elif action == "replay":
                    self.monitor.import_records(data["document"])
                elif action == "example":
                    self.monitor.import_records({"records": [
                        {"direction": direction, "time_local": f"2026-01-01 00:00:00,{index:03d}", key: value}
                        for index, (direction, key, value) in enumerate((
                            ("tx", "tx_caller", "0103ff0a"),
                            ("rx", "rx_frame", reply_for(10, Profile.G32_152).hex()),
                            ("rx", "rx_frame", reply_for(3, Profile.G32_152).hex()),
                        ))
                    ]})
                else:
                    raise ValueError("Operación de monitor desconocida")
                result = self.monitor.state()
            elif route == "/api/recovery":
                self.recovery.action(action)
                result = self.recovery.state()
            elif route == "/api/klippy":
                if action == "start" and set(data) in ({"action", "mode"}, {"action", "mode", "scenario"}):
                    self.boot.start(data["mode"], data.get("scenario"))
                elif action == "stop" and set(data) == {"action"}:
                    self.boot.stop()
                else:
                    raise ValueError("Operación Klippy Lab desconocida")
                result = self.boot.snapshot()
            elif route == "/api/tests":
                self.runner.start(data["suite"])
                result = self.runner.snapshot()
            else:
                raise KeyError("Ruta inválida")
            self.note(route.removeprefix("/api/"), action if route != "/api/tests" else data["suite"])
            return result

    def note(self, module, action):
        self.activity.insert(0, {"at": datetime.now(timezone.utc).isoformat(),
                                 "module": module, "action": action})
        del self.activity[25:]

    def close(self):
        self.boot.close()
        self.monitor.close()
        self.cfs.close()


class Handler(BaseHTTPRequestHandler):
    server_version = "HiOpenLab"
    protocol_version = "HTTP/1.0"

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def _reply(self, code, content, mime="application/json"):
        if mime == "application/json":
            content = json.dumps(content, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                         "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(content)

    def _origin_ok(self):
        host = f"127.0.0.1:{self.server.server_port}"
        origin = self.headers.get("Origin")
        if self.headers.get("Host") != host or origin not in (None, f"http://{host}"):
            self._reply(403, {"error": "Origen local requerido"})
            return False
        return True

    def do_GET(self):
        if not self._origin_ok():
            return
        lab = self.server.lab
        if self.path in STATIC:
            path, mime = STATIC[self.path]
            self._reply(200, (ROOT / "hi_open_lab/static" / path).read_bytes(), mime)
            return
        with lab.lock:
            getters = {"/api/overview": lab.overview, "/api/cfs": lab.cfs.state,
                       "/api/monitor": lab.monitor.state, "/api/recovery": lab.recovery.state,
                       "/api/tests": lab.runner.snapshot, "/api/klippy": lab.boot.snapshot}
            if self.path in getters:
                return self._reply(200, getters[self.path]())
        self._reply(404, {"error": "Ruta desconocida"})

    def do_POST(self):
        if not self._origin_ok():
            return
        if self.headers.get("X-Hi-Open-Lab") != "1" or self.headers.get_content_type() != "application/json":
            return self._reply(403, {"error": "Se requiere la interfaz local de Hi Open Lab"})
        if self.path not in ("/api/cfs", "/api/monitor", "/api/recovery", "/api/tests", "/api/image", "/api/backup",
                             "/api/klippy"):
            return self._reply(404, {"error": "Ruta desconocida"})
        try:
            size = int(self.headers.get("Content-Length", "-1"))
            if not 0 < size <= MAX_BODY:
                return self._reply(413, {"error": "Tamaño de entrada fuera de límite"})
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Se requiere un objeto JSON")
            result = self.server.lab.dispatch(self.path, data)
        except (IndexError, KeyError, TypeError, StopIteration):
            return self._reply(400, {"error": "Datos de entrada inválidos"})
        except (ValueError, RuntimeError, OSError) as error:
            return self._reply(400, {"error": str(error) if not isinstance(error, OSError)
                                     else "Archivo local ausente, inaccesible o fuera del catálogo"})
        self._reply(200, result)


def server_for(lab, port):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.lab = lab
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open", action="store_true", help="Abre el navegador local")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--vault", type=local_path, help="Carpeta local con backup/ y manifest.json")
    args = parser.parse_args()
    lab = Lab(args.vault)
    try:
        with server_for(lab, args.port) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            print(f"Hi Open Lab · {url}", flush=True)
            if args.open:
                import webbrowser
                webbrowser.open(url)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        lab.close()


if __name__ == "__main__":
    main()
