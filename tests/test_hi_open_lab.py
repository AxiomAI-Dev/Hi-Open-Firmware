"""Pruebas HTTP de Hi Open Lab con servidor loopback y archivos de prueba."""
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from hi_open_lab.__main__ import Lab, server_for
from hi_open_lab.boot import BootLab
from hi_open_lab.model import ROOT
from hi_open_lab.runner import counts
from recovery.artifacts import manifest_for


class LabHTTPTests(unittest.TestCase):
    def setUp(self):
        self.vault = Path(self.enterContext(TemporaryDirectory()))
        backup = self.vault / "backup"
        backup.mkdir()
        (backup / "printer.cfg").write_text("synthetic", encoding="utf-8")
        (self.vault / "manifest.json").write_text(json.dumps(manifest_for(backup)), encoding="utf-8")
        self.lab = Lab(self.vault, self.vault / "history.json", boot=BootLab(self.vault / "boot"))
        self.addCleanup(self.lab.close)
        self.server = self.enterContext(server_for(self.lab, 0))
        thread = Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def http(self, path, data=None, headers=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        method = "GET" if data is None else "POST"
        default = {"Content-Type": "application/json", "X-Hi-Open-Lab": "1"}
        try:
            connection.request(method, path, json.dumps(data) if data is not None else None,
                               default if headers is None else headers)
            response = connection.getresponse()
            body = response.read()
            return response.status, json.loads(body) if response.headers["Content-Type"].startswith("application/json") else body
        finally:
            connection.close()

    def call(self, path, **data):
        status, result = self.http("/api/" + path, data or None)
        self.assertEqual(status, 200, result)
        return result

    def test_origin_header_endpoints_and_capabilities(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertIn(b"Hi Open Lab", self.http("/")[1])
        self.assertEqual(self.call("overview")["installation"], "Bloqueada")
        for headers in ({"Host":"printer.local"},
                        {"Origin":"https://example.invalid","X-Hi-Open-Lab":"1","Content-Type":"application/json"},
                        {"Content-Type":"application/json"}):
            self.assertEqual(self.http("/api/cfs", {"action":"reset"}, headers)[0], 403)
        for path in ("/api/ssh","/api/moonraker","/api/uart","/api/gcode","/api/partitions/write","/api/discover","/../.git/config"):
            self.assertEqual(self.http(path, {})[0], 404)
        for route, data in (("cfs", {"action":"gcode"}), ("monitor", {"action":"send","frame":"ff"}),
                            ("recovery", {"action":"write","path":r"\\.\PhysicalDrive0"}),
                            ("tests", {"suite":"cmd.exe"}), ("image", {"name":"//server/remote.img"})):
            self.assertEqual(self.http("/api/"+route,data)[0], 400)

    def test_klippy_uses_a_fixed_catalog(self):
        self.assertIn(b"Klippy Lab", self.http("/")[1])
        self.assertEqual(self.call("klippy")["current"]["status"], "idle")
        for data in ({"action": "start", "mode": "hybrid", "target": "remote"},
                     {"action": "start", "mode": "bash"},
                     {"action": "start", "mode": "mcu"},
                     {"action": "start", "mode": "mcu", "scenario": "identify", "port": "COM1"},
                     {"action": "start", "mode": "mcu", "scenario": "custom-bytes"},
                     {"action": "start", "mode": "original", "scenario": "identify"},
                     {"action": "run", "command": "whoami"}):
            self.assertEqual(self.http("/api/klippy", data)[0], 400)
        self.assertEqual(self.call("klippy", action="stop")["current"]["status"], "idle")

    def test_cfs_actions_are_simulated_and_bound_to_session(self):
        state = self.call("cfs", action="start", operation="load")
        self.assertEqual(state["phase"],"blocked")
        self.call("cfs", action="insert", slot="D")
        previous = self.call("cfs", action="start", operation="load")
        self.call("cfs", action="reset")
        self.call("cfs", action="insert", slot="D")
        state = self.call("cfs", action="start", operation="load")
        self.assertEqual(previous["command"]["token"], state["command"]["token"])
        rejected = self.http("/api/cfs", {"action":"signal","signal":"selected","head":"empty",
                             "token":1,"epoch":previous["epoch"]})
        self.assertEqual(rejected[0], 400)
        for signal, head in (("selected","empty"),("at-toolhead","present"),
                             ("primed","present"),("purged","present")):
            if signal == "at-toolhead":
                self.assertTrue(state["sample_available"])
                expected = (("ack", True), ("state-error", None), ("missing", False))
                for sample, ack in expected:
                    checked = self.call("cfs", action="native-sample", sample=sample,
                                        token=state["command"]["token"], epoch=state["epoch"])
                    self.assertEqual(checked["command"], state["command"])
                    self.assertEqual(checked["head"], state["head"])
                    self.assertIs(checked["sample_feedback"]["ack"], ack)
                self.assertIn("Observación física", {row[1] for row in checked["evidence"]})
            state = self.call("cfs", action="signal", signal=signal, head=head,
                              token=state["command"]["token"], epoch=state["epoch"])
        self.assertEqual(state["phase"],"done")
        self.assertFalse(self.lab.cfs.bus.transmitted)
        self.assertEqual(self.call("cfs", action="stop")["phase"],"stopped")

    def test_monitor_real_session_replay_crc_retry_and_legacy(self):
        def query(function="0A", scenario="normal", profile="g32-1.5.2"):
            return self.call("monitor", action="query", function=function, scenario=scenario, profile=profile)
        def tick():
            return self.call("monitor", action="advance")
        self.assertEqual(query("03")["state"]["state"],"pending")
        status = tick()
        self.assertEqual(status["rows"][-1]["fields"][3]["name"],"D")
        query(scenario="retry")
        for _ in range(4):
            status = tick()
        self.assertEqual(status["retries"],1)
        self.assertEqual(status["state"]["state"],"finished")
        query(scenario="crc")
        self.assertIn("CRC",tick()["rows"][-1]["error"])
        query(scenario="spontaneous")
        self.assertEqual([r["kind"] for r in tick()["rows"]],["Consulta","Espontánea","Correlacionada"])
        query(profile="cfs-open-four-bytes")
        self.assertIn("loaded",tick()["state"]["value"])
        replay = self.call("monitor", action="example")["replay"]
        self.assertEqual([r["direction"] for r in replay],["TX","RX","RX"])
        self.assertEqual(replay[-1]["observation"],"remaining-without-request")

    def test_recovery_executes_failures_and_reads_authorized_files(self):
        original = self.call("recovery")
        self.assertEqual(len(original["partitions"]),11)
        self.assertEqual(self.call("recovery",action="install")["active"],"A")
        self.assertEqual(self.call("recovery",action="restore")["hashes"],original["hashes"])
        for action in ("boot-fail","power-cut","corrupt","bad-image","restore-cut"):
            self.assertFalse(self.call("recovery",action=action)["last"]["ok"])
            state = self.call("recovery",action="restore")
            self.assertTrue(state["matches"] and state["calibrations"])
        self.assertTrue(self.http("/api/backup", {})[1]["integrity"])
        self.assertFalse(self.http("/api/backup", {})[1]["inventory_complete"])
        source = self.vault / "backup/printer.cfg"
        self.assertEqual(source.read_text(encoding="utf-8"),"synthetic")
        source.write_text("changed",encoding="utf-8")
        self.assertFalse(self.http("/api/backup", {})[1]["integrity"])
        self.assertEqual(self.call("tests")["runs"],[])

    def test_steer_monitor_shares_bus_and_cancels_periodic_read(self):
        shared = self.call("monitor", action="query", function="shared", scenario="normal", profile="g32-1.5.2")
        self.assertEqual(shared["state"]["state"], "pending")
        self.call("monitor", action="advance")
        done = self.call("monitor", action="advance")
        self.assertEqual(done["companion"]["state"], "finished")
        self.assertEqual([row["address"] for row in done["rows"]], ["41", "41", "01", "01"])
        state = self.call("monitor", action="query", function="periodic", scenario="normal", profile="g32-1.5.2")
        self.assertTrue(state["steer_periodic"])
        active = self.call("monitor", action="advance")
        self.assertTrue(active["steer"]["state"])
        self.assertEqual(active["rows"][-1]["kind"], "Correlacionada")
        cancelled = self.call("monitor", action="cancel-steer")
        self.assertFalse(cancelled["steer_periodic"])
        self.assertEqual(cancelled["rows"][-1]["kind"], "Correlacionada")

    def test_rack_monitor_reports_plan_and_shared_timeout_without_actuation(self):
        initial = self.call("monitor", action="query", function="rack-shared", scenario="normal", profile="g32-1.5.2")
        self.assertEqual(initial["rack"]["plan"], {"segments": [63, 77], "clean_calls": 2})
        for _ in range(4):
            result = self.call("monitor", action="advance")
        self.assertEqual(result["rack"]["read"]["transport"], "timeout")
        self.assertEqual(result["companion"]["state"], "finished")
        self.assertEqual([r["address"] for r in result["rows"] if r["direction"]=="TX"], ["41", "01", "11"])
        denied, _ = self.http("/api/monitor", {"action":"rack-purge"})
        self.assertEqual(denied, 400)

    def test_counts_distinguish_success_failure_and_differential(self):
        self.assertEqual(counts("Ran 4 tests in 0.4s\n\nFAILED (failures=1, errors=1, skipped=1)",1),
                         {"passed":1,"failed":2})
        self.assertEqual(counts("468 passed in 3 seconds",0),{"passed":468,"failed":0})
        self.assertEqual(counts('{"matching_call_cases":30}',0),{"passed":None,"failed":None})
