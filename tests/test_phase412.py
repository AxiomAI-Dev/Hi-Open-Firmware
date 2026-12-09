"""Integración de lectura Steer con la sesión RS485 en memoria."""
from types import SimpleNamespace
import unittest

from simulator.cfs_controller import STATUS_REQUEST, ReadState, VirtualCFSController
from simulator.cfs_status import DecodeError, Profile
from simulator.rs485_session import BusSession, Outcome
from simulator.steer import VirtualSteer
from simulator.steer_protocol import REQUEST, decode_reply
from simulator.virtual_bus import Arrival, Exchange, VirtualBus
from tools.cfs_capture import Frame
from tools.cfs_rollback_lab import dispatch_overlay, hashes

STEER = Frame.from_caller(REQUEST).raw
STATUS = Frame.from_caller(STATUS_REQUEST).raw


def ack(address=0x41, status=0, payload=b""):
    return Frame.from_caller(bytes((address, 3 + len(payload), status, 10)) + payload).raw


class VirtualSteerTests(unittest.TestCase):
    def bench(self, exchanges, *, capacity=16):
        bus = VirtualBus(exchanges)
        session = BusSession(bus, capacity)
        self.addCleanup(session.close)
        wrapper = SimpleNamespace(session=session)
        return bus, session, VirtualSteer(wrapper), VirtualCFSController(wrapper, profile=Profile.G32_152)

    def test_queries_share_bus_and_spontaneous_does_not_complete_pending(self):
        raw = ack(payload=b"\xF0\x21")
        bus, session, steer, cfs = self.bench([
            Exchange(STEER, (Arrival(.02, raw),)),
            Exchange(STATUS, (Arrival(.02, ack(address=1, payload=bytes(6))),)),
        ])
        observed = []
        observer = steer.subscribe(lambda reply, at: observed.append((reply, at)))
        s = steer.read(.1)
        c = cfs.read_state(.1)
        bus.inject(Arrival(.01, raw))
        session.tick(.01)
        self.assertIs(s.result().state, ReadState.PENDING)
        self.assertIs(c.result().state, ReadState.PENDING)
        self.assertEqual(len(observed), 1)
        session.tick(.05)
        self.assertEqual(s.result().value.opaque_payload, b"\xF0\x21")
        self.assertIs(c.result().state, ReadState.FINISHED)
        self.assertEqual(bus.transmitted, [STEER, STATUS])
        self.assertTrue(steer.unsubscribe(observer))

    def test_cfs_and_steer_periodic_requests_and_cancel(self):
        bus, session, steer, _ = self.bench([
            Exchange(STEER, (Arrival(.02, ack()),)),
            Exchange(STATUS, (Arrival(.02, ack(address=1, payload=bytes(6))),)),
        ])
        handle = steer.start_periodic(.05)
        cfs_handle = session.add_periodic(STATUS_REQUEST, 5., .05)
        session.tick(5.05)
        self.assertEqual(bus.transmitted, [STEER, STATUS])
        self.assertEqual(steer.get_status(), {"state": True, "enable": False})
        self.assertTrue(steer.cancel_periodic(handle))
        self.assertTrue(session.remove_periodic(cfs_handle))
        session.tick(11)
        self.assertEqual(bus.transmitted, [STEER, STATUS])
        bus.disconnect()
        session.recover()
        self.assertFalse(steer.get_status()["state"])

    def test_periodic_skips_saturation_and_emergency_stops_everything(self):
        bus, session, steer, cfs = self.bench([Exchange(STATUS, ())], capacity=1)
        steer.start_periodic(.2)
        busy = cfs.read_state(30)
        session.tick(5.1)
        self.assertEqual(session.status()["scheduled_skips"], 1)
        with self.assertRaises(BufferError):
            steer.read(.4)
        cfs.stop()
        session.tick(10)
        self.assertIs(busy.result().transport, Outcome.SHUTDOWN)
        self.assertIs(steer.read(.2).result().transport, Outcome.SHUTDOWN)
        self.assertEqual(bus.transmitted, [STATUS])

    def test_cancelling_active_steer_inhibits_shared_pending_read(self):
        bus, session, steer, cfs = self.bench([Exchange(STEER, (Arrival(.08, ack()),))])
        read = steer.read(.1)
        pending = cfs.read_state(.1)
        session.tick(0)
        self.assertTrue(read.cancel())
        session.tick(.3)
        self.assertIs(read.result().transport, Outcome.CANCELLED)
        self.assertIs(pending.result().transport, Outcome.PAUSED)
        self.assertEqual(bus.transmitted, [STEER])

    def test_disconnect_reports_typed_failure_without_blind_retry(self):
        bus, session, steer, _ = self.bench([Exchange(STEER, (Arrival(.02, None),))])
        ticket = steer.read(.1)
        session.tick(.2)
        self.assertIs(ticket.result().transport, Outcome.DISCONNECTED)
        self.assertFalse(steer.get_status()["state"])
        self.assertEqual(bus.transmitted, [STEER])

    def test_bad_crc_and_state_error_are_not_acks(self):
        good = ack()
        bad = good[:-1] + bytes((good[-1] ^ 1,))
        bus, session, steer, _ = self.bench([Exchange(STEER, (
            Arrival(.01, bad), Arrival(.02, ack(status=3)),
        ))])
        observed = []
        steer.subscribe(lambda reply, _: observed.append(reply.label))
        ticket = steer.read(.05)
        session.tick(.1)
        self.assertIs(ticket.result().transport, Outcome.TIMEOUT)
        self.assertEqual(observed, ["STATE_ERR"])
        self.assertEqual(session.status()["invalid_responses"], 1)
        self.assertEqual(bus.transmitted, [STEER])

    def test_protocol_rejects_invalid_envelopes_and_virtual_interface_rejects_other_transports(self):
        for raw in (ack(address=1), b"\xf7\x41\x03", ack()[:-1] + b"\x00"):
            with self.subTest(raw=raw), self.assertRaises(DecodeError):
                decode_reply(raw)
        with self.assertRaises(TypeError):
            VirtualSteer(SimpleNamespace(session=SimpleNamespace(transport=object())))

    def test_exact_reversal_after_interruption(self):
        files = {"steer.py": b"shim", "steer.pyc": b"cache", "steer.so": b"elf"}
        original = hashes(files)
        with self.assertRaises(InterruptedError), dispatch_overlay(files, original, "steer.py", b"test"):
            self.assertNotEqual(files["steer.py"], b"shim")
            raise InterruptedError
        self.assertEqual(hashes(files), original)
