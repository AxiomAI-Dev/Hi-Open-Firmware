import json
from io import StringIO
from pathlib import Path
import sys
from types import ModuleType
import unittest

from simulator.cfs_replay import CaptureReplay
from simulator.cfs_rig import ChangeRig, Sample
from simulator.change import State
from simulator.klipper_lab import EXTRAS, read_verified, select
from simulator.virtual_bus import Arrival, BusState, Exchange, VirtualBus
from tools.cfs_capture import Frame, scan, summarize
from tools.replay_cfs import run

ROOT = Path(__file__).resolve().parents[1]
CAPTURES = ROOT / "upstream/creality-cfs-klipper/captures"
QUERY = bytes.fromhex("01 03 ff 0a")


def frame(address=1, status=0, function=0x0A, payload=b"\x00\x01\x00\x02"):
    return Frame.from_caller(bytes([address, len(payload) + 3, status, function]) + payload)


def exchange(*arrivals):
    return Exchange(Frame.from_caller(QUERY).raw, arrivals, response_payload_size=4)


def query(selected, timeout=0.1):
    return selected.wrapper.cmd_send_data_with_response(QUERY, timeout, False)


class IntegratedWrapperTests(unittest.TestCase):
    def test_original_open_and_rollback_are_isolated(self):
        bus = VirtualBus([exchange(Arrival(0.02, frame().raw))])
        with select("original") as before:
            self.assertIsNone(before.wrapper)

        with select("open", bus) as opened:
            self.assertIsNotNone(opened.wrapper)
            self.assertEqual(query(opened), frame().raw)
            package = type(opened.wrapper).__module__.split(".")[0]
            self.assertIn(package + ".serial_485", sys.modules)
            with self.assertRaisesRegex(RuntimeError, "propietario"):
                with select("open", bus):
                    self.fail("two owners")
        self.assertNotIn(package, sys.modules)
        self.assertNotIn(package + ".serial_485", sys.modules)

        with select("original") as after:
            self.assertEqual(after, before)
        with select("open", bus):
            self.assertEqual(bus.state, BusState.READY)

    def test_rejects_out_of_scope_calls_without_transmission(self):
        bus = VirtualBus()
        with select("open", bus) as selected:
            with self.assertRaises(ValueError):
                selected.wrapper.cmd_send_data_with_response(b"\x01\x09\xff\x0a", 0.1)
            with self.assertRaises(ValueError):
                query(selected, float("nan"))
            with self.assertRaises(NotImplementedError):
                selected.wrapper.cmd_send_data_with_response(QUERY, 0.1, True)
            self.assertEqual(bus.transmitted, [])
            self.assertEqual(bus.state, BusState.READY)

    def test_interleaved_traffic_bad_crc_and_bad_shape(self):
        other_device = frame(address=0x81).raw
        other_function = frame(function=0x08).raw
        action_progress = frame(status=0x30).raw
        bad_shape = frame(payload=b"").raw
        valid = frame().raw
        bad_crc = valid[:-1] + bytes([valid[-1] ^ 1])
        replies = [other_device, other_function, action_progress, bad_shape, bad_crc, valid]
        bus = VirtualBus([exchange(*(Arrival(i / 100, reply) for i, reply in enumerate(replies)))])
        with select("open", bus) as opened:
            self.assertEqual(query(opened), valid)
        self.assertEqual(bus.unmatched, replies[:4])
        self.assertEqual(bus.invalid_responses, 1)
        self.assertAlmostEqual(bus.now, 0.05)

    def test_timeout_blocks_resend_and_late_same_key(self):
        bus = VirtualBus([
            exchange(Arrival(0.2, frame().raw)),
            exchange(Arrival(0.01, frame().raw)),
        ])
        with select("open", bus) as opened:
            self.assertIsNone(query(opened))
            self.assertEqual(bus.state, BusState.PAUSED)
            self.assertIsNone(query(opened))
        self.assertEqual(bus.transmitted, [Frame.from_caller(QUERY).raw])

    def test_disconnect_during_transaction_stops_processing(self):
        bus = VirtualBus([exchange(Arrival(0.01, None), Arrival(0.02, frame().raw))])
        with select("open", bus) as opened:
            self.assertIsNone(query(opened))
            self.assertEqual(bus.state, BusState.DISCONNECTED)
            self.assertIsNone(query(opened))
        self.assertAlmostEqual(bus.now, 0.01)

    def test_broadcast_requires_explicit_expected_responders(self):
        request = Frame.from_caller(bytes.fromhex("fe 03 00 a1"))
        servo = frame(address=0x81, function=0xA1).raw
        box = frame(function=0xA1).raw
        with self.assertRaises(ValueError):
            Exchange(request.raw, ())
        bus = VirtualBus([Exchange(request.raw, (Arrival(0.01, servo), Arrival(0.02, box)), frozenset({1}))])
        with select("open", bus) as opened:
            self.assertEqual(opened.wrapper.cmd_send_data_with_response(request.caller_bytes, 0.1), box)
        self.assertEqual(bus.unmatched, [servo])

    def test_unexpected_query_pauses_without_emitting(self):
        bus = VirtualBus()
        with select("open", bus) as opened:
            with self.assertRaises(ValueError):
                query(opened)
        self.assertEqual(bus.state, BusState.PAUSED)
        self.assertEqual(bus.transmitted, [])


    def test_public_fork_caller_accepts_recorded_a3_response(self):
        source = EXTRAS / "auto_addr_wrapper.py"
        data = read_verified(source, "0aad4b47b42ad248b843404253e98f99e8bd710728864388a6f82bed62e909c9")
        name = "_hi_open_test_auto_addr"
        module = ModuleType(name)
        sys.modules[name] = module
        self.addCleanup(sys.modules.pop, name, None)
        exec(compile(data, source, "exec"), module.__dict__)

        records = scan((CAPTURES / "cfs_toolchange_capture_20260520_013844.bin").read_bytes()).frames
        by_offset = {record.offset: record.frame for record in records}
        request = by_offset[22783]
        response = by_offset[22789]
        self.assertEqual(request.raw, bytes.fromhex("f7 01 03 00 a3 dd"))
        bus = VirtualBus([Exchange(request.raw, (Arrival(0.02, response.raw),))])
        received = []
        caller = object.__new__(module.AutoAddrWrapper)
        caller.dprintf = lambda message: None
        caller.print_buff = lambda raw: None
        caller.data_handler = received.append
        with select("open", bus) as opened:
            caller._serial = opened.wrapper
            caller.communication_get_addr_table(1)
        self.assertEqual(received, [response.raw])
        self.assertEqual(bus.transmitted, [request.raw])


class ReplayTests(unittest.TestCase):
    def test_noise_between_frames_is_not_an_exchange(self):
        packet = Frame.from_caller(QUERY).raw
        data = packet + b"\x00" + frame().raw
        replay = CaptureReplay(data)
        seen = []
        replay.play(lambda seq, item: seen.append((seq, item.offset)))
        self.assertEqual(seen, [(0, 0), (1, len(packet) + 1)])
        self.assertEqual(replay.exchanges(), ())

    def test_transcript_replays_bytes_and_original_offsets(self):
        packet = Frame.from_caller(QUERY).raw
        sink = StringIO()
        result = run(packet + frame().raw, sink)
        rows = [json.loads(line) for line in sink.getvalue().splitlines()]
        self.assertEqual([row["offset"] for row in rows], [0, len(packet)])
        self.assertEqual(bytes.fromhex(rows[1]["frame_hex"]), frame().raw)
        self.assertEqual(result["exchanges_by_function"], {"0a": 1})

    def test_public_captures_match_phase_one_and_caller_contract(self):
        baseline = json.loads((ROOT / "research/capturas-cfs.json").read_text(encoding="utf-8"))
        replay_counts = {
            "buffer_test_20260520_022430.bin": {"04": 1, "08": 2, "0a": 42, "11": 1},
            "cfs_toolchange_capture_20260520_013844.bin": {
                "04": 9, "08": 9, "0a": 640, "0d": 6, "0f": 3, "10": 12, "11": 5,
            },
        }
        for name, expected in baseline.items():
            with self.subTest(name=name):
                data = (CAPTURES / name).read_bytes()
                self.assertEqual(summarize(data), expected)
                self.assertEqual(run(data)["exchanges_by_function"], replay_counts[name])
                for item in scan(data).frames:
                    self.assertEqual(item.frame.raw, data[item.offset:item.offset + len(item.frame.raw)])


class RigTests(unittest.TestCase):
    def start(self, bus=None):
        rig = ChangeRig(bus or VirtualBus())
        self.assertEqual(rig.start(), State.AWAIT_CUT)
        return rig

    def test_sensor_sequence_reaches_complete(self):
        rig = self.start()
        for sample, state in (
            (Sample(), State.AWAIT_CUT),
            (Sample(cutter_pressed=False), State.AWAIT_CUT),
            (Sample(cutter_pressed=True), State.AWAIT_CUT),
            (Sample(cutter_pressed=False), State.AWAIT_CLEAR),
            (Sample(toolhead_filament=True), State.AWAIT_CLEAR),
            (Sample(toolhead_filament=False), State.AWAIT_FILAMENT),
            (Sample(toolhead_filament=True), State.AWAIT_PURGE),
            (Sample(purge_verified=True), State.AWAIT_PURGE),
            (Sample(toolhead_filament=True, purge_verified=True), State.COMPLETE),
        ):
            self.assertEqual(rig.sample(sample), state)

    def test_jam_pauses_wrapper_and_cutter_conflict_is_detected(self):
        for observation in (Sample(jammed=True), Sample(cutter_pressed=True), Sample(sensor_conflict=True)):
            with self.subTest(observation=observation):
                bus = VirtualBus([exchange(Arrival(0.01, frame().raw))])
                rig = self.start(bus)
                self.assertEqual(rig.sample(observation), State.PAUSED)
                self.assertEqual(rig.sample(), State.PAUSED)
                with select("open", bus) as opened:
                    self.assertIsNone(query(opened))
                self.assertEqual(bus.transmitted, [])

    def test_bus_failures_and_emergency_latch(self):
        for signal in (None, frame().raw):
            bus = VirtualBus([exchange(Arrival(0.02 if signal is None else 0.2, signal))])
            rig = self.start(bus)
            with select("open", bus) as opened:
                self.assertIsNone(query(opened))
                self.assertEqual(rig.sample(), State.PAUSED)
                self.assertEqual(rig.sample(Sample(emergency=True)), State.SHUTDOWN)
                bus.disconnect()
                self.assertEqual(bus.state, BusState.SHUTDOWN)
                self.assertIsNone(query(opened))
            self.assertEqual(rig.start(), State.SHUTDOWN)

    def test_thermal_fault_stops_even_before_change(self):
        bus = VirtualBus()
        rig = ChangeRig(bus)
        self.assertEqual(rig.sample(Sample(thermal_fault=True)), State.SHUTDOWN)
        self.assertEqual(bus.state, BusState.SHUTDOWN)
