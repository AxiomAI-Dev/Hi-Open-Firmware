import json
from pathlib import Path
import unittest

from tools.compare_rs485 import compare

RESEARCH = Path(__file__).resolve().parents[1] / "research"


class DifferentialEvidenceTests(unittest.TestCase):
    def test_comparison_is_reproducible_and_preserves_differences(self):
        def read(name):
            return json.loads((RESEARCH / name).read_text(encoding="utf-8"))

        result = compare(read("rs485-arm32.json"))
        self.assertEqual(result, read("rs485-diferencial.json"))
        probes = result["probes"]
        self.assertTrue(probes["a3_reply"]["same_result_or_exception_type"])
        self.assertEqual(len(probes["a3_default_retry"]["open_send_bodies"]), 5)
        self.assertFalse(probes["invalid_length"]["same_send_bodies"])
        self.assertEqual(probes["disconnect_pending"]["native"], {"exception": "KeyError"})
        self.assertEqual(probes["disconnect_pending"]["open_link_state_after_call"], "disconnected")
