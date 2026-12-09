"""Regresiones sintéticas de fase 4.3, sin archivos privados."""
import unittest

from simulator.klipper_lab import select
from simulator.recorded_rs485 import passive_replay
from simulator.rs485_session import Outcome
from simulator.virtual_bus import Arrival, Exchange, VirtualBus
from tools.analyze_hi_rs485_log import summarize
from tools.cfs_capture import Frame


class TraceReplayTests(unittest.TestCase):
    def setUp(self):
        self.reply = Frame.from_caller(bytes.fromhex("0109000a112233445566"))
        self.other = Frame.from_caller(bytes.fromhex("4103000a"))

    def test_timing_history_and_diagnostics_are_not_pairings(self):
        details = []
        lines = [
            "[WARNING] 2026-01-01 00:00:00,001 [root] [reactor:invoke:99] data_send: 0x41 0x3 0xff 0xa",
            "[WARNING] 2026-01-01 00:00:05,002 [root] [reactor:invoke:99] data_send: 0x41 0x3 0xff 0xa",
            "[WARNING] 2026-01-01 00:00:05,003 [root] [reactor:invoke:99] cmd timeout: 1",
            "[WARNING] 2026-01-01 00:00:05,004 [root] [reactor:invoke:99] state: OK [0x0]",
            "Serial_485: got " + repr({"#msg": self.reply.raw}),
        ]
        report = summarize(lines, details)
        self.assertEqual(report["cadence"]["tx:41/0a"]["median_s"], 5.001)
        self.assertEqual(report["diagnostics"], {"timeout_text_without_outcome": 1})
        self.assertEqual(report["logged_state_labels"], {"OK": 1})
        self.assertNotIn("112233445566", repr(report))
        self.assertIn("112233445566", details[-1]["rx_frame"])

    def test_passive_replay_delivers_order_without_transmitting(self):
        records = [
            {"direction": "tx", "time_local": "2026-01-01 00:00:01,001", "tx_caller": "4103ff0a"},
            {"direction": "rx", "time_local": "2026-01-01 00:00:01,002", "rx_frame": self.other.raw.hex()},
            {"direction": "rx", "time_local": "2026-01-01 00:00:02,003", "rx_frame": self.reply.raw.hex()},
        ]
        bus, end = passive_replay(records)
        seen = []
        with select("open", bus) as opened:
            opened.wrapper.session.register(lambda raw, at: seen.append((raw, at)))
            opened.wrapper.session.tick(end)
        self.assertEqual(seen, [(self.other.raw, 0.), (self.reply.raw, 1.001)])
        self.assertFalse(bus.transmitted)
        with self.assertRaisesRegex(ValueError, "reloj"):
            passive_replay(list(reversed(records)))

    def test_periodic_box_read_after_unanswered_competing_destination(self):
        camera = Frame.from_caller(bytes.fromhex("4103ff0a"))
        box = Frame.from_caller(bytes.fromhex("0103ff0a"))
        bus = VirtualBus([
            Exchange(camera.raw, ()),
            Exchange(box.raw, (Arrival(0.005, self.reply.raw),), response_payload_size=6),
        ])
        periodic_results = []
        with select("open", bus) as opened:
            session = opened.wrapper.session
            competing = session.submit(camera.caller_bytes, 0.02)
            token = session.add_periodic(box.caller_bytes, 0.015, 0.02,
                                         callback=lambda raw, _: periodic_results.append(raw))
            session.tick(0.029)
            self.assertEqual(bus.transmitted, [camera.raw])
            session.recover()
            session.tick(0.041)
            session.remove_periodic(token)
        self.assertEqual(competing.outcome, Outcome.TIMEOUT)
        self.assertEqual(periodic_results, [self.reply.raw])
        self.assertEqual(bus.transmitted, [camera.raw, box.raw])
