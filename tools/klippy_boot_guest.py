"""Ejecuta Printer y Reactor de Klippy original en el huésped efímero."""
import functools
import json
import logging
import os
import socket
import sys
import traceback

ROOT = "/usr/share/klipper/klippy"
CONFIG = "/usr/share/klipper/config/F018_CR4NU200360C20/printer.cfg"
events = []
pty_device = None


def emit(kind, name, **detail):
    if len(events) < 4200:
        events.append({"kind": kind, "name": name, **detail})


def audit(event, args):
    if event.startswith(("socket.", "subprocess.")) or event in ("os.system", "os.exec", "os.fork"):
        emit("blocked-io", event)
        raise PermissionError("E/S externa bloqueada")
    if event == "open":
        path, _, flags = args
        if isinstance(path, (str, bytes)):
            path = os.fsdecode(path)
            if path != pty_device and (path.startswith(("/dev/", "/sys/")) or (
                flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT) and not path.startswith("/tmp/")
            )):
                emit("blocked-io", event, path=path)
                raise PermissionError("Ruta bloqueada en el huésped: " + path)


def instrument(reactor):
    def wrap(fn):
        @functools.wraps(fn)
        def call(*args, **kwargs):
            argument = args[0] if args else fn
            target = getattr(argument, "callback", argument)
            name = getattr(target, "__name__", type(target).__name__)
            details = {"target": name, "tick": round(reactor.monotonic(), 3)}
            if fn.__name__ in ("update_timer", "register_timer") and len(args) > 1:
                details["wake"] = args[1]
            if fn.__name__ == "pause" and args:
                details["wake"] = args[0]
            emit("reactor", fn.__name__, **details)
            if args and callable(argument) and fn.__name__ in (
                "register_callback", "register_async_callback", "register_timer"
            ):
                callback = args[0]

                @functools.wraps(callback)
                def observed(*values):
                    emit("callback", name, tick=round(reactor.monotonic(), 3))
                    try:
                        return callback(*values)
                    except Exception as error:
                        emit("callback-error", name, error=type(error).__name__, detail=str(error))
                        raise

                args = (observed, *args[1:])
            return fn(*args, **kwargs)
        return call

    for name in ("register_callback", "register_async_callback", "register_timer", "update_timer",
                 "unregister_timer", "register_fd", "unregister_fd", "pause", "end"):
        setattr(reactor, name, wrap(getattr(reactor, name)))


def probe(report, gcode_fd, link):
    sys.path.insert(0, ROOT)
    import klippy
    import configfile
    import reactor
    import util
    report["imports"] = sorted(name for name in sys.modules if name in (
        "klippy", "mcu", "reactor", "gcode", "webhooks", "chelper", "cffi", "greenlet", "serial"))
    emit("stage", "stock-imported")

    read_original = configfile.PrinterConfig.read_main_config

    def read_config(config):
        parsed = read_original(config)
        sections = [section.get_name() for section in parsed.get_prefix_sections("")]
        report["sections"] = sections
        report["config_loaded"] = True
        emit("stage", "stock-config-parsed", sections=len(sections))
        return parsed

    configfile.PrinterConfig.read_main_config = read_config

    class ObservedPrinter(klippy.Printer):
        def load_object(self, config, section, *args):
            emit("module", section, state="attempted")
            try:
                obj = super().load_object(config, section, *args)
            except Exception as error:
                emit("module-error", section, error=type(error).__name__, detail=str(error))
                raise
            if section in self.objects:
                emit("module", section, state="initialized", owner=type(obj).__module__)
            return obj

        def register_event_handler(self, event, method):
            emit("handler", event, target=getattr(method, "__name__", type(method).__name__))
            return super().register_event_handler(event, method)

        def send_event(self, event, *args):
            emit("printer-event", event)
            return super().send_event(event, *args)

        def _read_config(self):
            super()._read_config()
            report["config_validated"] = True
            emit("stage", "stock-config-validated")

        def _connect(self, eventtime):
            try:
                return super()._connect(eventtime)
            finally:
                # El estado se obtiene del código original. Solo se detiene el reactor.
                message, state = self.get_state_message()
                emit("state", state, message=message)
                report["klippy_state"] = state
                report["message"] = message
                self.reactor.end()

    engine = reactor.Reactor()
    emit("stage", "stock-reactor-constructed")
    instrument(engine)
    if link is not None:
        import serial
        import mcu
        link.install(engine, serial, mcu, emit)
    report["services"] = []
    try:
        args = {"config_file": CONFIG, "apiserver": None, "gcode_fd": gcode_fd,
                "software_version": util.get_git_version(), "cpu_info": "QEMU ARM32",
                "start_reason": "startup"}
        printer = ObservedPrinter(engine, None, args)
        report["services"] = list(printer.objects)
        emit("stage", "stock-printer-constructed")
        def deadline(now):
            emit("stage", "guest-deadline")
            engine.end()
            return engine.NEVER

        engine.register_timer(deadline, engine.monotonic() + (60. if link is not None else 16.))
        printer.run()
        report["stock_shutdown"] = printer.in_shutdown_state
        message, state = printer.get_state_message()
        report.update(klippy_state=state, message=message, objects=[
            {"name": name, "owner": type(obj).__module__} for name, obj in printer.objects.items()
        ], extras_imported=sorted(name for name in sys.modules if name.startswith("extras.")))
    finally:
        engine.finalize()


def main():
    with open("/proc/net/dev", encoding="utf-8") as stream:
        interfaces = [row.split(":")[0].strip() for row in stream if ":" in row]
    if interfaces != ["lo"]:
        raise RuntimeError("El huésped exige solo loopback")
    report = {"machine": os.uname().machine, "python": ".".join(map(str, sys.version_info[:3])),
              "interfaces": interfaces, "events": events, "config_loaded": False, "config_validated": False}
    emit("stage", "guest-start")
    # Par local sin conexión de red ni comandos. El extremo par queda abierto.
    class TraceLogs(logging.Handler):
        def emit(self, record):
            emit("stock-log", record.levelname, message=record.getMessage())

    logging.basicConfig()
    logging.getLogger().addHandler(TraceLogs(logging.WARNING))
    link = None
    if len(sys.argv) > 2:
        global pty_device
        sys.path.insert(0, ROOT)
        from klippy_mcu_guest import GuestLink
        link = GuestLink(sys.argv[2])
        pty_device = link.device
    stock, peer = socket.socketpair()
    with stock, peer:
        sys.addaudithook(audit)
        try:
            probe(report, stock.fileno(), link)
        except Exception as error:
            report["error"] = {"type": type(error).__name__, "detail": str(error)}
            traceback.print_exc()
    if link is not None:
        report["virtual_mcu"] = link.model.report()
        link.close()
    report["event_limit_reached"] = len(events) == 4200
    print("ARM32_RESULT " + json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
