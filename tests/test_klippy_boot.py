"""Pruebas del ciclo de vida del banco aislado y las fixtures del anfitrión."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Timer
import unittest

from hi_open_lab.boot import BootLab, Cancelled, adapters, run_qemu, stock_status
from tools.compare_klippy_profile import F018, compare


def startup(output, cancel, progress):
    progress("running")
    return {"klippy_state": "startup", "config_loaded": True, "config_validated": True,
            "sections": ["mcu"], "objects": [{"name": "mcu", "owner": "mcu"}],
            "rootfs_sha256": "fixture", "events": [{"kind": "printer-event", "name": "klippy:mcu_identify"}]}


class BootTests(unittest.TestCase):
    def setUp(self):
        self.output = Path(self.enterContext(TemporaryDirectory()))

    def test_stock_startup_stays_blocked_in_both_modes_and_reports_reopen(self):
        lab = BootLab(self.output, execute=startup, exercise=lambda _: {"marker": "fixture"})
        self.addCleanup(lab.close)
        for mode in ("original", "hybrid"):
            lab.start(mode)
            lab.worker.join(3)
            self.assertFalse(lab.worker.is_alive())
        results = BootLab(self.output).snapshot()
        self.assertEqual(results["reports"]["original"]["status"], "blocked")
        self.assertEqual(results["reports"]["hybrid"]["status"], "blocked")
        self.assertEqual(results["reports"]["hybrid"]["open"], {"marker": "fixture"})
        self.assertTrue(all(results["comparison"].values()))

    def test_ready_requires_native_events_and_config_validation(self):
        native = startup(None, None, lambda _: None)
        native["klippy_state"] = "ready"
        self.assertEqual(stock_status(native), "blocked")
        native["events"].extend({"kind": "printer-event", "name": name}
                                for name in ("klippy:connect", "klippy:ready"))
        self.assertEqual(stock_status(native), "complete")

    def test_virtual_mcu_experiment_reaches_runner_without_touching_hybrid(self):
        def run_peer(output, cancel, progress, *, mcu_scenario):
            self.assertEqual(mcu_scenario, "shutdown")
            native = startup(output, cancel, progress)
            native["stock_shutdown"] = True
            native["virtual_mcu"] = {"scenario": mcu_scenario}
            return native

        lab = BootLab(self.output, execute=run_peer,
                      exercise=lambda _: self.fail("Un ensayo MCU no ejecuta adaptadores de Hybrid"))
        lab.start("mcu", "shutdown")
        lab.worker.join(3)
        self.assertFalse(lab.worker.is_alive())
        result = lab.snapshot()["reports"]["mcu"]
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["stock"]["virtual_mcu"]["scenario"], "shutdown")

    def test_import_and_missing_dependency_remain_errors(self):
        def failed_guest(output, cancel, progress):
            return {"error": {"type": "ModuleNotFoundError", "detail": "ply"}, "config_loaded": False}

        lab = BootLab(self.output, execute=failed_guest,
                      exercise=lambda _: self.fail("Fallo de importación no permite híbrido"))
        lab.start("hybrid")
        lab.worker.join(3)
        result = lab.snapshot()["reports"]["hybrid"]
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["stock"]["error"]["type"], "ModuleNotFoundError")

        def missing(output, cancel, progress):
            raise FileNotFoundError("Imagen de prueba ausente")

        lab.execute = missing
        lab.start("original")
        lab.worker.join(3)
        self.assertEqual(lab.snapshot()["reports"]["original"]["error"]["type"], "FileNotFoundError")

    def test_stop_cancels_active_run_and_allows_restart(self):
        entered = Event()

        def wait(output, cancel, progress):
            progress("running")
            entered.set()
            if cancel.wait(3):
                raise Cancelled()
            self.fail("Faltó cancelación")

        lab = BootLab(self.output, execute=wait)
        self.addCleanup(lab.close)
        lab.start("original")
        self.assertTrue(entered.wait(3))
        with self.assertRaises(RuntimeError):
            lab.start("hybrid")
        lab.stop()
        lab.worker.join(3)
        self.assertEqual(lab.snapshot()["current"]["status"], "cancelled")
        self.assertFalse((self.output / "original" / "report.json").exists())
        lab.execute = startup
        lab.start("original")
        lab.worker.join(3)
        self.assertEqual(lab.snapshot()["current"]["status"], "blocked")

    def test_host_deadline_and_cancellation_kill_child(self):
        command = [sys.executable, "-c", "import time; time.sleep(30)"]
        with self.assertRaises(TimeoutError):
            run_qemu(command, self.output / "timeout.log", Event(), deadline=.1)
        cancel = Event()
        stop = Timer(.25, cancel.set)
        stop.start()
        try:
            with self.assertRaises(Cancelled):
                run_qemu(command, self.output / "cancel.log", cancel)
        finally:
            stop.cancel()
            stop.join()

    def test_open_transport_g32_steer_rack_and_interlocks(self):
        result = adapters(Event())
        rs485, cfs, steer, rack = result["stages"]
        self.assertTrue(rs485["result"]["exact_reply"])
        self.assertEqual(cfs["result"]["state"], "finished")
        self.assertEqual(steer["companion"]["state"], "finished")
        self.assertEqual(rack["rack"]["read"]["transport"], "timeout")
        self.assertEqual(set(result["rejects"].values()), {"blocked", "stopped"})
        self.assertEqual(result["safety_transmissions"], 0)
        self.assertEqual(result["stop"], "BusState.SHUTDOWN")

    def test_profile_verifies_hashes_and_reports_only_structure(self):
        bundle = self.output
        (bundle / "config").mkdir()
        files = []
        for name in F018:
            member = "config/" + name
            data = b"[mcu]\nprivate_value: discarded\n[include box.cfg]\n#*# [probe]\n" if name == "printer.cfg" else b"# Comment\n"
            (bundle / member).write_bytes(data)
            files.append({"file": member, "status": "ok", "bytes": len(data), "sha256": sha256(data).hexdigest()})
        (bundle / "manifest.json").write_text(json.dumps({"complete": True, "files": files}), encoding="utf-8")
        original = startup(bundle, None, lambda _: None)
        self.assertEqual(compare(bundle, original), {"verified_files": 6, "included_files_in_catalog": 1,
                         "includes_outside_catalog": 0, "mcu_sections_in_both": ["mcu"],
                         "official_sections": 1, "recovered_sections": 1, "common_sections": 1,
                         "saved_section_count": 1})
        (bundle / "config/printer.cfg").write_bytes(data)
        with self.assertRaises(ValueError):
            compare(bundle, original)
