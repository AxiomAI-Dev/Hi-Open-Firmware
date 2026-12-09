"""Contratos y límites del rack de lectura en el banco F018."""
from types import SimpleNamespace
import unittest

from simulator.cfs_controller import STATUS_REQUEST, ReadState, VirtualCFSController
from simulator.cfs_status import Profile
from simulator.filament_rack import REQUEST, VirtualFilamentRack
from simulator.rack_model import fallback_targets, plan_purge, project_status
from simulator.rs485_session import BusSession, Outcome
from simulator.steer import VirtualSteer
from simulator.steer_protocol import REQUEST as STEER_REQUEST
from simulator.virtual_bus import Arrival, Exchange, VirtualBus
from tools.cfs_capture import Frame


class RackModelTests(unittest.TestCase):
    def test_projected_status_preserves_unknown_fields_and_is_detached(self):
        original = {"vender": "-1", "material_type": None, "extra": 3}
        observed = project_status(original)
        self.assertEqual(observed, original)
        observed["extra"] = 4
        self.assertEqual(original["extra"], 3)

    def test_plan_matches_cotejo_at_boundaries_without_exceeding_length(self):
        for length, parts in ((0, ()), (63, (63,)), (126, (126,)), (127, (63, 64)),
                              (140, (63, 77)), (189, (63, 126)), (190, (63, 63, 64)),
                              (300, (63, 63, 63, 111))):
            with self.subTest(length=length):
                plan = plan_purge(length)
                self.assertEqual(plan.segments, parts)
                self.assertEqual(sum(plan.segments), length)
                self.assertEqual(plan.clean_calls, len(parts))
        for invalid in (-1, 301, float("nan"), 140.5, True, "140"):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                plan_purge(invalid)

    def test_fallback_keeps_configured_values_and_bounds(self):
        self.assertEqual(fallback_targets(190, 240).temperature, 190)
        self.assertEqual(fallback_targets(235, 300).velocity, 300)
        with self.assertRaises(ValueError):
            fallback_targets(351, 360)

    def test_transport_requires_a_virtual_session(self):
        with self.assertRaises(TypeError):
            VirtualFilamentRack(SimpleNamespace(session=SimpleNamespace(transport=object())))

    def test_auto_address_event_is_required_and_recovery_invalidates_it(self):
        bus = VirtualBus()
        session = BusSession(bus)
        self.addCleanup(session.close)
        rack = VirtualFilamentRack(SimpleNamespace(session=session))
        with self.assertRaisesRegex(RuntimeError, "auto_addr:start"):
            rack.read_rfid(.05)
        rack.on_auto_address_start()
        self.assertTrue(rack.address_ready)
        bus.disconnect()
        session.recover()
        with self.assertRaises(RuntimeError):
            rack.read_rfid(.05)
        self.assertFalse(bus.transmitted)

    def test_even_a_correlated_synthetic_reply_keeps_the_rfid_opaque(self):
        wire = Frame.from_caller(REQUEST).raw
        synthetic = Frame.from_caller(bytes.fromhex("110500020102")).raw
        bus = VirtualBus([Exchange(wire, (Arrival(.01, synthetic),))])
        session = BusSession(bus)
        self.addCleanup(session.close)
        rack = VirtualFilamentRack(SimpleNamespace(session=session))
        rack.on_auto_address_start()
        operation = rack.read_rfid(.05)
        session.tick(.02)
        result = operation.result()
        self.assertEqual((result.state, result.reason, result.raw),
                         (ReadState.UNKNOWN, "rack-rfid-response-unverified", synthetic))
        self.assertIsNone(result.value)
        self.assertEqual(rack.get_status()["material_type"], "-1")
        self.assertEqual(bus.transmitted, [wire])

    def test_rack_timeout_in_shared_queue_does_not_change_completed_cfs_steer(self):
        tx_steer, tx_cfs, tx_rack = [Frame.from_caller(value).raw for value in (STEER_REQUEST, STATUS_REQUEST, REQUEST)]
        steer_raw = Frame.from_caller(bytes.fromhex("4103000a")).raw
        cfs_raw = Frame.from_caller(bytes.fromhex("0109000a000000000000")).raw
        bus = VirtualBus([Exchange(tx_steer, (Arrival(.01, steer_raw),)),
                          Exchange(tx_cfs, (Arrival(.01, cfs_raw),)), Exchange(tx_rack, ())])
        session = BusSession(bus)
        self.addCleanup(session.close)
        wrapper = SimpleNamespace(session=session)
        steer = VirtualSteer(wrapper).read(.05)
        cfs = VirtualCFSController(wrapper, profile=Profile.G32_152).read_state(.05)
        rack_device = VirtualFilamentRack(wrapper)
        rack_device.on_auto_address_start()
        rack = rack_device.read_rfid(.05)
        session.tick(.08)
        self.assertIs(steer.result().state, ReadState.FINISHED)
        self.assertIs(cfs.result().state, ReadState.FINISHED)
        self.assertIs(rack.result().transport, Outcome.TIMEOUT)
        self.assertEqual(bus.transmitted, [tx_steer, tx_cfs, tx_rack])
