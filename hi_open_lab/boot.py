"""Ejecutor de Klippy de fábrica y comparación de contratos en memoria."""
from copy import deepcopy
from pathlib import Path
import json
import subprocess
import sys
from threading import Event, Lock, Thread
import time

from hi_open_lab.model import Monitor, ROOT, reply_for
from simulator.cfs_filament import Presence, Snapshot
from simulator.cfs_controller import STATUS_REQUEST
from simulator.cfs_status import Profile
from simulator.klipper_lab import select
from simulator.virtual_bus import Arrival, Exchange, VirtualBus
from simulator.virtual_mcu import SCENARIOS
from tools.cfs_capture import Frame

MODES = ("original", "hybrid", "mcu")
BASE = ROOT / "local/phase414"
FIRMWARE = "1.1.0.79"
STOCK = ROOT / "upstream/official-images/rootfs-v1.1.0.79.squashfs"
QEMU = ROOT / "local/phase3/qemu-stable/qemu-system-arm.exe"
KERNEL = ROOT / "local/phase3/vmlinuz"


class Cancelled(Exception):
    pass


def run_qemu(argv, log, cancel, deadline=90):
    if cancel.is_set():
        raise Cancelled()
    end = time.monotonic() + deadline
    with log.open("wb") as stream, subprocess.Popen(
        argv, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
    ) as process:
        try:
            while process.poll() is None:
                if cancel.wait(.15):
                    raise Cancelled()
                if time.monotonic() >= end:
                    raise TimeoutError("QEMU excedió el plazo del anfitrión")
            if process.returncode:
                raise RuntimeError(f"QEMU terminó con código {process.returncode}")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


def original(output, cancel, progress, *, mcu_scenario=None):
    # Dependencias opcionales del banco existente, sin instalar ni descargar.
    vendor = str(ROOT / "upstream/.analysis-deps")
    if vendor not in sys.path:
        sys.path.append(vendor)
    from tools.arm32_bench import KERNEL_HASH, KLIPPY_PROBE, PROFILES, build, qemu_arguments, read_result

    for path in (STOCK, QEMU, KERNEL):
        if not path.is_file():
            raise FileNotFoundError(f"Artefacto local ausente: {path.name}")
    initramfs = output / "guest.cpio.gz"
    log = output / "qemu-attempt.log"
    count = build(STOCK, initramfs, FIRMWARE, KLIPPY_PROBE, mcu_scenario=mcu_scenario)
    if cancel.is_set():
        raise Cancelled()
    progress("running")
    run_qemu(qemu_arguments(QEMU, KERNEL, initramfs), log, cancel)
    result = read_result(log)
    log.replace(output / "qemu.log")
    result.update(initramfs_entries=count, rootfs_sha256=PROFILES[FIRMWARE][0], kernel_sha256=KERNEL_HASH)
    return result


def adapters(cancel):
    """Mismo transporte que Monitor RS485. Los casos se ejecutan en el anfitrión."""
    monitor = Monitor()
    try:
        if cancel.is_set():
            raise Cancelled()
        wire = Frame.from_caller(STATUS_REQUEST).raw
        expected = reply_for(10, Profile.G32_152)
        bus = VirtualBus((Exchange(wire, (Arrival(.02, expected),)),), trace=True)
        with select("open", bus) as selection:
            raw = selection.wrapper.cmd_send_data_with_response(STATUS_REQUEST, .05, retry=False)
        stages = [{"component": "Hi Open RS485", "scope": "fixture sintética · anfitrión",
                   "frames": len(bus.trace), "result": {"exact_reply": raw == expected}}]
        for component, query, advances in (
            ("Hi Open CFS Controller + G32 1.5.2", "0A", 2),
            ("Hi Open Steer", "shared", 4),
            ("Hi Open Filament Rack", "rack-shared", 8),
        ):
            if cancel.is_set():
                raise Cancelled()
            monitor.query(query, "normal", Profile.G32_152)
            for _ in range(advances):
                if cancel.is_set():
                    raise Cancelled()
                monitor.advance()
            result = monitor.state()
            stages.append({"component": component, "scope": "fixture sintética · anfitrión",
                           "frames": len(result["rows"]), "result": result["state"],
                           "companion": result["companion"], "rack": result["rack"]})
        # Sensores ambiguos y fallo térmico en la máquina de estados de CFS.
        snapshots = {
            "sensor ambiguo": Snapshot((Presence.PRESENT,) * 4, Presence.UNKNOWN, True, True),
            "condición térmica rechazada": Snapshot((Presence.PRESENT,) * 4, Presence.EMPTY, False, True),
        }
        rejects = {}
        monitor.open_bus(VirtualBus(), Profile.G32_152)
        flow = monitor.controller.filament
        for case, sample in snapshots.items():
            flow.start("load", "A", sample)
            rejects[case] = str(flow.phase)
        monitor.controller.stop()
        return {"stages": stages, "rejects": rejects, "stop": str(monitor.bus.state),
                "safety_transmissions": len(monitor.bus.transmitted)}
    finally:
        monitor.close()


def stock_status(native):
    if (native.get("error") or native.get("stock_shutdown")
            or native.get("klippy_state") in ("error", "shutdown")):
        return "failed"
    events = {event["name"] for event in native["events"] if event["kind"] == "printer-event"}
    if (native.get("klippy_state") == "ready" and native.get("config_validated")
            and {"klippy:mcu_identify", "klippy:connect", "klippy:ready"} <= events):
        return "complete"
    return "blocked"


def compare_stocks(reports):
    original = reports.get("original", {}).get("stock")
    hybrid = reports.get("hybrid", {}).get("stock")
    if not original or not hybrid or not original.get("rootfs_sha256") or not hybrid.get("rootfs_sha256"):
        return None

    def projection(stock):
        return {
            "rootfs": stock["rootfs_sha256"], "state": stock.get("klippy_state"),
            "validated": stock.get("config_validated"), "sections": stock.get("sections"),
            "objects": stock.get("objects"),
            "milestones": [(event["kind"], event["name"]) for event in stock["events"]
                           if event["kind"] in ("stage", "printer-event")],
        }

    left, right = projection(original), projection(hybrid)
    return {key: left[key] == right[key] for key in left}


class BootLab:
    def __init__(self, output=BASE, execute=original, exercise=adapters):
        self.output = output
        self.execute, self.exercise = execute, exercise
        self.lock = Lock()
        self.worker = self.cancel = None
        self.latest = {"mode": None, "status": "idle"}
        self.reports = {}
        for mode in MODES:
            try:
                report = json.loads((output / mode / "report.json").read_text(encoding="utf-8"))
                if report["mode"] == mode and report["status"] in ("blocked", "failed", "complete"):
                    self.reports[mode] = report
            except (OSError, ValueError, KeyError, TypeError):
                continue

    def snapshot(self):
        with self.lock:
            return deepcopy({"current": self.latest, "reports": self.reports, "mcu_scenarios": SCENARIOS,
                             "comparison": compare_stocks(self.reports)})

    def start(self, mode, scenario=None):
        if mode not in MODES:
            raise ValueError("Modo de Klippy Lab desconocido")
        if (mode == "mcu" and scenario not in SCENARIOS) or (mode != "mcu" and scenario is not None):
            raise ValueError("Escenario fuera del catálogo del modo seleccionado")
        with self.lock:
            if self.worker and self.worker.is_alive():
                raise RuntimeError("Ya hay una ejecución activa")
            self.latest = {"mode": mode, "status": "preparing"}
            self.cancel = Event()
            self.worker = Thread(target=self._work, args=(mode, scenario, self.cancel), daemon=True)
            self.worker.start()

    def stop(self):
        with self.lock:
            if self.latest["status"] in ("preparing", "running", "adapters"):
                self.cancel.set()
                self.latest["status"] = "stopping"

    def close(self):
        self.stop()
        if self.worker:
            self.worker.join(5)

    def _work(self, mode, scenario, cancel):
        def progress(status):
            with self.lock:
                if cancel.is_set():
                    raise Cancelled()
                self.latest["status"] = status

        output = self.output / mode
        report = {"mode": mode}
        try:
            output.mkdir(parents=True, exist_ok=True)
            options = {"mcu_scenario": scenario} if mode == "mcu" else {}
            native = self.execute(output, cancel, progress, **options)
            report["stock"] = native
            if mode == "hybrid" and not native.get("error"):
                progress("adapters")
                report["open"] = self.exercise(cancel)
            report["status"] = stock_status(native)
        except Cancelled:
            report = {"mode": mode, "status": "cancelled"}
        except Exception as error:
            report.update(status="failed", error={"type": type(error).__name__, "detail": str(error)})
        with self.lock:
            if cancel.is_set():
                report = {"mode": mode, "status": "cancelled"}
            else:
                try:
                    temporary = output / "report.tmp"
                    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                    temporary.replace(output / "report.json")
                except OSError as error:
                    report.update(status="failed", error={"type": type(error).__name__, "detail": str(error)})
                self.reports[mode] = report
            self.latest = {"mode": mode, "status": report["status"]}
