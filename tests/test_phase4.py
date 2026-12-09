import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipInfo

from simulator.rs485_session import BusSession, Outcome
from simulator.virtual_bus import Arrival, BusState, Exchange, VirtualBus
from tools.cfs_capture import Frame
from tools.ingest_hi_evidence import archive_header, photo_members

ROOT = Path(__file__).resolve().parents[1]
BODY = bytes.fromhex("01 03 00 a3")
REQUEST = Frame.from_caller(BODY).raw
REPLY = bytes.fromhex("f7011100a301004f4930201030330e4734383767")


class Phase4SessionTests(unittest.TestCase):
    def test_timeout_distinguishes_initiator_and_queued_work(self):
        bus = VirtualBus([Exchange(REQUEST, ())])
        session = BusSession(bus)
        self.addCleanup(session.close)
        initiator = session.submit(BODY, 0.05)
        queued = session.submit(BODY, 0.1)
        self.assertIsNone(session.wait(initiator))
        self.assertIsNone(queued.result())
        self.assertIs(initiator.outcome, Outcome.TIMEOUT)
        self.assertIs(queued.outcome, Outcome.PAUSED)
        self.assertEqual(session.status()["pending"], 0)
        self.assertEqual(bus.transmitted, [REQUEST])

    def test_disconnected_preserves_none_and_typed_outcome(self):
        bus = VirtualBus([Exchange(REQUEST, (Arrival(0.01, None),)),
                          Exchange(REQUEST, (Arrival(0.01, REPLY),))])
        session = BusSession(bus)
        self.addCleanup(session.close)
        lost = session.submit(BODY, 0.05)
        self.assertIsNone(session.wait(lost))
        self.assertIs(lost.outcome, Outcome.DISCONNECTED)
        suppressed = session.submit(BODY, 0.05)
        self.assertIsNone(suppressed.result())
        self.assertIs(suppressed.outcome, Outcome.DISCONNECTED)
        session.recover()
        again = session.submit(BODY, 0.05)
        self.assertEqual(session.wait(again), REPLY)
        self.assertIs(again.outcome, Outcome.REPLY)

    def test_disconnect_between_admission_and_send_is_not_an_exception(self):
        class DisconnectBeforeSend(VirtualBus):
            def send(self, *args, **kwargs):
                self.disconnect()
                return super().send(*args, **kwargs)

        bus = DisconnectBeforeSend()
        session = BusSession(bus)
        self.addCleanup(session.close)
        request = session.submit(BODY, 0.05)
        self.assertIsNone(session.wait(request))
        self.assertIs(request.outcome, Outcome.DISCONNECTED)
        self.assertEqual(bus.transmitted, [])

    def test_stop_on_old_owner_cannot_stop_the_new_owner(self):
        bus = VirtualBus()
        original = BusSession(bus)
        original.close()
        replacement = BusSession(bus)
        self.addCleanup(replacement.close)
        with self.assertRaisesRegex(RuntimeError, "cerrada"):
            original.stop()
        self.assertEqual(original.status()["state"], "closed")
        self.assertEqual(bus.state, BusState.READY)

    def test_invalid_length_raises_before_request_is_enqueued(self):
        bus = VirtualBus()
        session = BusSession(bus)
        self.addCleanup(session.close)
        with self.assertRaises(ValueError):
            session.submit(bytes.fromhex("010900a3"), 0.05)
        self.assertEqual((session.status()["pending"], bus.transmitted), (0, []))

    def test_cancel_and_close_keep_distinct_outcomes(self):
        session = BusSession(VirtualBus())
        cancelled = session.submit(BODY, 0.1)
        closed = session.submit(BODY, 0.1)
        self.assertTrue(cancelled.cancel())
        session.close()
        self.assertIs(cancelled.outcome, Outcome.CANCELLED)
        self.assertIs(closed.outcome, Outcome.CLOSED)


class ArchiveValidationTests(unittest.TestCase):
    def test_unsafe_zip_members_are_rejected_before_opening(self):
        for name in ("../escape.jpg", "C:/escape.jpg", "/escape.jpg", "x/../y.jpg", "a\\b.jpg"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                photo_members([ZipInfo(name)])
        indirect = ZipInfo("folder/link.jpg")
        indirect.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaises(ValueError):
            photo_members([indirect])

    def test_invalid_7z_header_is_not_treated_as_password_problem(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "invalid.7z"
            path.write_bytes(b"7z\xbc\xaf\x27\x1c" + b"\0" * 26)
            with self.assertRaisesRegex(ValueError, "inicio"):
                archive_header(path)


class PublicEvidenceTests(unittest.TestCase):
    def test_both_native_queue_orders_match_the_open_bench(self):
        report = json.loads((ROOT / "research/rs485-fase4.json").read_text(encoding="utf-8"))
        for profile, evidence in report["profiles"].items():
            with self.subTest(profile=profile):
                self.assertEqual(evidence["interfaces"], ["lo"])
                self.assertEqual(evidence["a3_then_0a"]["native_queue_lengths"], [2, 0, 0])
                self.assertTrue(evidence["a3_then_0a"]["match_open_order_and_bytes"])
                self.assertEqual(set(evidence["cfs_reads"]), {"cfs_state_0a", "cfs_hardware_08"})
                self.assertTrue(all(row["same_return"] for row in evidence["cfs_reads"].values()))
                self.assertEqual(evidence["probes_reused"]["disconnect_pending"]["native"], {"exception": "KeyError"})
                self.assertFalse(evidence["probes_reused"]["invalid_length"]["same_send_bodies"])
