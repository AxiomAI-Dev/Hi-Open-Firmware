import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from simulator.change import CRITICAL, Event, State, transition
from tools.backup_manifest import differences, inventory
from tools.cfs_capture import crc8_smbus, summarize


class CaptureTests(unittest.TestCase):
    """Frame vector sourced from gitstonelabs/creality-cfs-klipper docs/protocol.md."""

    frame = bytes.fromhex("f7 01 03 00 a3 dd")

    def test_reference_crc_and_frame(self):
        self.assertEqual(crc8_smbus(b"123456789"), 0xF4)
        result = summarize(self.frame)
        self.assertEqual(result["valid_frame_candidates"], 1)
        self.assertEqual(result["by_address_function"], [
            {"address": "01", "function": "a3", "count": 1},
        ])

    def test_recovers_after_noise_bad_crc_and_bad_length(self):
        invalid_length = bytes.fromhex("f7 01 02")
        corrupted = self.frame[:-1] + b"\x00"
        result = summarize(b"\x00" + invalid_length + corrupted + self.frame)
        self.assertEqual(result["valid_frame_candidates"], 1)
        self.assertEqual(result["skipped_bytes"], 10)
        self.assertEqual(result["anomalies"], {
            "invalid_length_candidate": 1, "invalid_crc_candidate": 1,
        })

    def test_truncated_final_frame(self):
        result = summarize(self.frame + self.frame[:3])
        self.assertEqual(result["valid_frame_candidates"], 1)
        self.assertEqual(result["anomalies"], {"truncated_candidate": 1})

    def test_empty_capture(self):
        self.assertEqual(summarize(b"")["by_address_function"], [])


class ChangeTests(unittest.TestCase):
    phases = [
        (Event.START, State.AWAIT_CUT),
        (Event.cutter_confirmed, State.AWAIT_CLEAR),
        (Event.path_clear, State.AWAIT_FILAMENT),
        (Event.toolhead_filament, State.AWAIT_PURGE),
        (Event.purge_verified, State.COMPLETE),
    ]

    def test_complete_only_after_all_confirmations(self):
        state = State.IDLE
        for event, expected in self.phases:
            with self.subTest(event=event):
                state = transition(state, event)
                self.assertIs(state, expected)

    def test_faults_pause_and_do_not_resume_prematurely(self):
        for _, state in self.phases[:-1]:
            for event in (Event.timeout, Event.bus_lost, Event.sensor_conflict):
                with self.subTest(state=state, event=event):
                    self.assertIs(transition(state, event), State.PAUSED)
                    self.assertIs(transition(State.PAUSED, Event.purge_verified), State.PAUSED)

    def test_confirmation_out_of_order(self):
        self.assertIs(transition(State.AWAIT_CUT, Event.path_clear), State.PAUSED)
        self.assertIs(transition(State.AWAIT_FILAMENT, Event.purge_verified), State.PAUSED)

    def test_emergency_has_priority_everywhere(self):
        for state in State:
            for event in CRITICAL:
                with self.subTest(state=state, event=event):
                    self.assertIs(transition(state, event), State.SHUTDOWN)
        self.assertIs(transition(State.SHUTDOWN, Event.START), State.SHUTDOWN)


class BackupTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.copy = self.root / "copy"
        self.copy.mkdir()
        (self.copy / "printer.cfg").write_bytes(b"offline fixture")

    def test_detects_changed_missing_and_unexpected(self):
        (self.copy / "gone").write_bytes(b"here")
        expected = inventory(self.copy)
        (self.copy / "gone").unlink()
        (self.copy / "printer.cfg").write_bytes(b"updated fixture")
        (self.copy / "extra").write_bytes(b"additional")
        self.assertEqual(differences(expected, inventory(self.copy)), {
            "missing": ["gone"], "unexpected": ["extra"], "changed": ["printer.cfg"],
        })

    def cli(self, action, manifest):
        return subprocess.run(
            [sys.executable, "-m", "tools.backup_manifest", action, str(self.copy), str(manifest)],
            capture_output=True, text=True,
        )

    def test_manifest_lifecycle_and_exit_codes(self):
        manifest = self.root / "manifest.json"
        self.assertEqual(self.cli("create", manifest).returncode, 0)
        self.assertEqual(self.cli("create", manifest).returncode, 2)
        self.assertEqual(self.cli("verify", manifest).returncode, 0)
        (self.copy / "printer.cfg").write_bytes(b"edited")
        result = self.cli("verify", manifest)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["changed"], ["printer.cfg"])

    def test_restore_dry_run_preserves_files(self):
        manifest = self.root / "manifest.json"
        self.assertEqual(self.cli("create", manifest).returncode, 0)
        restored = self.root / "restored"
        shutil.copytree(self.copy, restored)
        result = subprocess.run(
            [sys.executable, "-m", "tools.backup_manifest", "verify", str(restored), str(manifest)],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_manifest_inside_copy(self):
        manifest = self.copy / "manifest.json"
        self.assertEqual(self.cli("create", manifest).returncode, 2)
        self.assertFalse(manifest.exists())
