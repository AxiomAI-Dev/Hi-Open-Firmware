import ast
from concurrent.futures import CancelledError, ThreadPoolExecutor
import logging
from pathlib import Path
from threading import Barrier, Event
from types import SimpleNamespace
import unittest

from simulator.cfs_replay import CaptureReplay
from simulator.community_cfs import connect_virtual
from simulator.klipper_lab import EXTRAS, read_verified, select
from simulator.rs485_session import BusSession
from simulator.virtual_bus import Arrival, BusState, Exchange, VirtualBus
from tools.cfs_capture import Frame

ROOT = Path(__file__).resolve().parents[1]
QUERY = bytes.fromhex("01 03 ff 0a")


def frame(address=1, function=0x0A, status=0, payload=b"\x01\x02\x00\x02"):
    return Frame.from_caller(bytes([address, len(payload) + 3, status, function]) + payload).raw


def scenario(*arrivals):
    return Exchange(Frame.from_caller(QUERY).raw, arrivals, response_payload_size=4)


class SessionTests(unittest.TestCase):
    def session(self, exchanges=(), capacity=16):
        bus = VirtualBus(exchanges)
        session = BusSession(bus, capacity)
        self.addCleanup(session.close)
        return bus, session

    def test_fragmented_bad_crc_and_out_of_order_input(self):
        valid = frame()
        broken = valid[:-1] + bytes([valid[-1] ^ 1])
        bus, session = self.session([scenario(
            Arrival(0.01, frame(address=0x81)),
            Arrival(0.02, frame(function=0x08)),
            Arrival(0.03, broken),
            Arrival(0.04, valid[:3], boundary=False),
            Arrival(0.05, valid[3:]),
        )])
        self.assertEqual(session.query(QUERY, 0.1), valid)
        self.assertEqual(bus.invalid_responses, 1)
        self.assertEqual(bus.unmatched, [frame(address=0x81), frame(function=0x08)])

    def test_incomplete_input_timeout_clears_buffer_before_recovery(self):
        valid = frame()
        bus, session = self.session([
            scenario(Arrival(0.01, valid[:5], boundary=False)),
            scenario(Arrival(0.01, valid)),
        ])
        self.assertIsNone(session.query(QUERY, 0.05))
        self.assertEqual(bus.invalid_responses, 1)
        self.assertEqual(bus.state, BusState.PAUSED)
        session.recover()
        self.assertEqual(session.query(QUERY, 0.05), valid)

    def test_late_duplicate_does_not_complete_next_identical_query(self):
        valid = frame()
        new = frame(payload=b"\x03\x04\x00\x00")
        bus, session = self.session([
            scenario(Arrival(0.01, valid), Arrival(0.03, valid)),
            scenario(Arrival(0.04, new)),
        ])
        first = session.submit(QUERY, 1)
        second = session.submit(QUERY, 1)
        session.tick(0.04)
        self.assertEqual(first.result(), valid)
        self.assertFalse(second.done())
        self.assertEqual(session.stale, 1)
        self.assertEqual(session.wait(second), new)
        self.assertEqual(len(bus.transmitted), 2)

    def test_observer_order_filters_and_exception_isolation(self):
        bus, session = self.session()
        called = []

        def error(raw, timestamp):
            called.append("error")
            raise ValueError("synthetic handler fault")

        session.register(error, 0x0A, 1)
        token = session.register(lambda raw, timestamp: called.append("matched"), 0x0A, 1)
        session.register(lambda raw, timestamp: called.append("wildcard"))
        bus.inject(Arrival(0, frame()))
        bus.inject(Arrival(0, frame(address=2)))
        session.tick(0)
        self.assertEqual(called, ["error", "matched", "wildcard", "wildcard"])
        self.assertTrue(session.unregister(token))
        self.assertEqual(session.callback_errors, 1)

    def test_one_explicit_virtual_retry_and_stale_first_attempt(self):
        valid = frame()
        latest = frame(payload=b"\x22\x34\x00\x02")
        bus, session = self.session([
            scenario(Arrival(0.12, valid)),
            scenario(Arrival(0.04, latest)),
        ])
        self.assertEqual(session.query(QUERY, 0.1, retries=1), latest)
        self.assertEqual(len(bus.transmitted), 2)
        self.assertEqual(session.stale, 1)
        with self.assertRaises(ValueError):
            session.submit(bytes.fromhex("01 05 ff 04 00 01"), 0.1, retries=1)

    def test_periodic_is_bounded_while_waiting_for_one_reply(self):
        valid = frame()
        bus, session = self.session([scenario(Arrival(0.25, valid))], capacity=1)
        received = []
        token = session.add_periodic(QUERY, 0.1, 0.5, lambda raw, now: received.append(raw))
        session.tick(0.36)
        self.assertEqual(received, [valid])
        self.assertEqual(len(bus.transmitted), 1)
        self.assertEqual(session.scheduled_skips, 2)
        self.assertTrue(session.remove_periodic(token))
        session.tick(3)
        self.assertEqual(len(bus.transmitted), 1)

    def test_send_without_wait_and_async_event(self):
        packet = frame(payload=b"")
        bus, session = self.session([scenario(Arrival(0.05, packet))])
        heard = []
        session.register(lambda raw, now: heard.append(raw))
        result = session.submit(QUERY, 1, wait_for_reply=False)
        session.tick(0.06)
        self.assertIsNone(result.result())
        self.assertEqual(heard, [packet])
        self.assertEqual(bus.state, BusState.READY)

    def test_cancel_queued_and_in_flight_are_distinct(self):
        valid = frame()
        bus, session = self.session([
            scenario(Arrival(0.2, valid)),
            scenario(Arrival(0.01, valid)),
        ])
        active = session.submit(QUERY, 1)
        queued = session.submit(QUERY, 1)
        self.assertTrue(queued.cancel())
        session.tick(0.01)
        self.assertTrue(active.cancel())
        with self.assertRaises(CancelledError):
            active.result()
        self.assertEqual(bus.state, BusState.PAUSED)
        self.assertEqual(len(bus.transmitted), 1)
        session.recover()
        self.assertEqual(session.query(QUERY, 0.1), valid)

    def test_disconnect_and_shutdown_resolve_all_pending(self):
        bus, session = self.session([scenario(Arrival(0.02, None))])
        first = session.submit(QUERY, 1)
        second = session.submit(QUERY, 1)
        session.tick(0.1)
        self.assertIsNone(first.result())
        self.assertIsNone(second.result())
        self.assertEqual(bus.state, BusState.DISCONNECTED)
        session.recover()
        waiting = session.submit(QUERY, 1)
        session.stop()
        self.assertIsNone(waiting.result())
        self.assertEqual(bus.state, BusState.SHUTDOWN)
        with self.assertRaisesRegex(RuntimeError, "enclavado"):
            session.recover()

    def test_pool_saturation_and_single_fifo_pump(self):
        packet = frame()
        bus, session = self.session([scenario(Arrival(0.01, packet))] * 4, capacity=4)
        gate = Barrier(8, timeout=5)

        def producer(index):
            gate.wait()
            try:
                return session.submit(QUERY, 1)
            except BufferError:
                return None

        with ThreadPoolExecutor(max_workers=8) as executor:
            pending = list(executor.map(producer, range(8)))
        accepted = [ticket for ticket in pending if ticket is not None]
        self.assertEqual(len(accepted), 4)
        session.tick(1)
        self.assertEqual([ticket.result() for ticket in accepted], [packet] * 4)
        self.assertEqual(len(bus.transmitted), 4)

    def test_distinct_waiters_keep_submission_order(self):
        request_a = Frame.from_caller(QUERY)
        request_b = Frame.from_caller(bytes.fromhex("02 03 ff 0a"))
        r1, r2 = frame(address=1), frame(address=2)
        bus, session = self.session([
            Exchange(request_a.raw, (Arrival(0.02, r1),)),
            Exchange(request_b.raw, (Arrival(0.01, r2),)),
        ])
        first = session.submit(request_a.caller_bytes, 0.3)
        second = session.submit(request_b.caller_bytes, 0.3)
        self.assertEqual(session.wait(second), r2)
        self.assertEqual(first.result(), r1)
        self.assertEqual(bus.transmitted, [request_a.raw, request_b.raw])

    def test_cancellation_can_finish_while_an_observer_is_running(self):
        bus, session = self.session([scenario(Arrival(0.01, frame(address=2)), Arrival(0.06, frame()))])
        started, resume = Event(), Event()

        def callback(raw, timestamp):
            started.set()
            resume.wait(5)

        session.register(callback)
        ticket = session.submit(QUERY, 1)
        with ThreadPoolExecutor(max_workers=1) as executor:
            processing = executor.submit(session.tick, 0.2)
            try:
                self.assertTrue(started.wait(5))
                self.assertTrue(ticket.cancel())
            finally:
                resume.set()
            processing.result(5)
        self.assertTrue(ticket.cancelled())
        self.assertEqual(bus.state, BusState.PAUSED)

    def test_close_is_idempotent_and_clears_pending(self):
        bus, session = self.session([scenario(Arrival(0.2, frame()))])
        active = session.submit(QUERY, 1)
        session.tick(0.01)
        session.close()
        session.close()
        self.assertIsNone(active.result())
        with self.assertRaises(RuntimeError):
            session.submit(QUERY, 1)
        next_owner = BusSession(bus)
        next_owner.close()


def public_send(file, digest, cls):
    source = EXTRAS / file
    tree = ast.parse(read_verified(source, digest))
    body = next(node.body for node in tree.body if isinstance(node, ast.ClassDef) and node.name == cls)
    send = next(node for node in body if isinstance(node, ast.FunctionDef) and node.name == "send_data")
    namespace = {"logging": logging}
    exec(compile(ast.Module(body=[send], type_ignores=[]), source, "exec"), namespace)
    return namespace["send_data"]


class CallerIntegrationTests(unittest.TestCase):
    def test_rfid_public_caller_uses_same_sync_adapter(self):
        send = public_send(
            "external_material_wrapper.py",
            "fe80f502b3306100d2e59cc4e7f0fc0aae8ee83ef87150c150095f207b06b0a4",
            "ExternalMaterialWrapper",
        )
        payload = b"0" * 11 + b"PLA123" + b"0000ff0" + b"0" * 16
        reply = frame(address=0x11, function=2, payload=payload)
        request = Frame.from_caller(bytes.fromhex("11 03 ff 02")).raw
        with select("open", VirtualBus([Exchange(request, (Arrival(0.01, reply),))])) as opened:
            caller = SimpleNamespace(_serial=opened.wrapper, external_material_data={})
            send(caller, 0)
        self.assertEqual(caller.external_material_data["material_type"], "PLA123")

    def test_belt_public_caller_slices_request_envelope(self):
        send = public_send(
            "belt_mdl.py",
            "3716827e298427317452876d3e62101a981af4ba3fe572a0eef51fb7c6454845",
            "BELT_MDL",
        )
        wire = frame(address=0x21, function=0, payload=b"")
        reply = frame(address=0x21, function=0, payload=b"\x01")
        with select("open", VirtualBus([Exchange(wire, (Arrival(0.01, reply),))])) as opened:
            self.assertEqual(send(SimpleNamespace(_serial=opened.wrapper), wire), reply)

    def test_community_driver_decodes_two_actual_cfs_reads(self):
        capture = ROOT / "upstream/creality-cfs-klipper/captures/buffer_test_20260520_022430.bin"
        pairs = CaptureReplay(capture.read_bytes()).exchanges()
        box = next(pair for pair in pairs if pair.query.frame.function == 0x0A)
        flags = next(pair for pair in pairs if pair.query.frame.function == 0x08)
        bus = VirtualBus([pair.exchange(0.01) for pair in (box, flags)])
        with select("open", bus) as opened:
            get_state, get_hw = connect_virtual(opened.wrapper)
            actual = get_state(box.query.frame.address)
            expected = box.response.frame.payload
            self.assertEqual(actual["loaded"], expected[3] == 2)
            self.assertEqual(actual["fw_base"], int.from_bytes(expected[:2], "big"))
            self.assertEqual(get_hw(flags.query.frame.address, flags.query.frame.payload[0]), flags.response.frame.payload[0])
        self.assertEqual(len(bus.transmitted), 2)

    def test_community_missing_reply_remains_visible_without_physical_connection(self):
        bus = VirtualBus([scenario()])
        with select("open", bus) as opened:
            get_state, _ = connect_virtual(opened.wrapper)
            self.assertIsNone(get_state(1, timeout=0.05))
        self.assertEqual(bus.state, BusState.PAUSED)
