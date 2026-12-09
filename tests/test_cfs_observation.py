"""Pruebas de integridad, ventanas y privacidad del análisis CFS."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_phase42 import peer
from tools.cfs_capture import Frame
from tools.cfs_observation import load_snapshot, report
from tools.collect_hi_moonraker import collect, LOG_ROUTES


def rx(payload, function=2):
    caller = bytes((1, len(payload) + 3, 0, function)) + payload
    return ("Serial_485: got " + repr({"#msg": Frame.from_caller(caller).raw}) + "\n").encode()


class ObservationTests(unittest.TestCase):
    def test_get_scope_and_integrity(self):
        route = LOG_ROUTES["klippy.log"]
        with TemporaryDirectory() as folder, peer({route: (200, b"fixture\n")}) as (connection, requests):
            bundle = Path(folder) / "sample"
            result = collect(connection, bundle, klippy_only=True)
            self.assertTrue(result["complete"])
            self.assertEqual(requests, [route])
            self.assertEqual(result["files"][0]["sha256"], sha256(b"fixture\n").hexdigest())
            self.assertEqual(load_snapshot(bundle), b"fixture\n")
            (bundle / "klippy.log").write_bytes(b"changed\n")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                load_snapshot(bundle)

    def test_delta_has_positional_counts_without_payloads(self):
        baseline = rx(b"PRIVATE-00001")
        after = baseline + rx(b"PRIVATE-00002") + rx(b"other", 0xA2)
        summary = report(baseline, after)
        row, notification = summary["delta"]
        self.assertEqual((notification["direction"], notification["function"]), ("rx", "a2"))
        self.assertEqual((row["function"], row["new_patterns"], row["changed_value_sets"]),
                         ("02", 1, [13]))
        self.assertNotIn("PRIVATE", json.dumps(summary))

    def test_rotation_and_partial_lines(self):
        first, second = rx(b"one"), rx(b"two")
        with self.assertRaisesRegex(ValueError, "rotación"):
            report(first, second)
        self.assertEqual(report(first, first)["delta"], [])
        summary = report(first[:-3], first + second + rx(b"three")[:-2])
        self.assertEqual(summary["baseline"], [])
        self.assertEqual(summary["delta"][0]["count"], 1)
        self.assertIsNone(summary["delta"][0]["changed_value_sets"])
