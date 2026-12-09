"""Integración CFS en memoria: lecturas comprobadas y fallos sintéticos."""
from types import SimpleNamespace
import unittest

from simulator.cfs_controller import REMAINING_REQUEST, STATUS_REQUEST, ReadState, VirtualCFSController
from simulator.cfs_remaining import decode_remaining
from simulator.cfs_rig import ChangeRig, Sample
from simulator.cfs_status import DecodeError, Profile
from simulator.change import State
from simulator.klipper_lab import select
from simulator.rs485_session import Outcome
from simulator.virtual_bus import Arrival, BusState, Exchange, VirtualBus
from tools.cfs_capture import Frame
from tools.cfs_rollback_lab import BOX_SHIM, FILES, box_overlay, hashes

STATUS = Frame.from_caller(STATUS_REQUEST).raw
REMAINING = Frame.from_caller(REMAINING_REQUEST).raw
STEER = Frame.from_caller(bytes.fromhex("4103ff0a")).raw
G32 = Profile.G32_152
LEGACY = Profile.COMMUNITY_FOUR_BYTES


def reply(payload=bytes(6), *, function=10, status=0, address=1):
    return Frame.from_caller(bytes((address, len(payload) + 3, status, function)) + payload).raw


class PositionalTests(unittest.TestCase):
    def test_remaining_projection_keeps_unsigned_values_and_slots(self):
        raw = reply(bytes((0, 128, 255, 3)), function=3)
        self.assertEqual(decode_remaining(raw, 15).values, (("A", 0), ("B", 128), ("C", 255), ("D", 3)))
        self.assertEqual(decode_remaining(raw, 4).values, (("C", 255),))
        with self.assertRaisesRegex(DecodeError, "remaining-length"):
            decode_remaining(reply(bytes(3), function=3), 15)
        with self.assertRaisesRegex(ValueError, "Máscara"):
            decode_remaining(raw, 3)


class VirtualControllerTests(unittest.TestCase):
    def test_two_pending_reads_ordered_with_steer(self):
        rem = reply(bytes((200, 0, 255, 4)), function=3)
        bus = VirtualBus([Exchange(STATUS, (Arrival(.01, reply()),)),
                          Exchange(STEER, (Arrival(.01, reply(address=65)),)),
                          Exchange(REMAINING, (Arrival(.01, rem),))])
        with select("open", bus) as lab:
            controller = VirtualCFSController(lab.wrapper, profile=G32)
            a = controller.read_state(.1)
            steer = lab.wrapper.session.submit(Frame.decode(STEER).caller_bytes, .1)
            b = controller.read_remaining(.1)
            self.assertEqual(a.result().state, ReadState.PENDING)
            self.assertEqual(b.result().state, ReadState.PENDING)
            controller.tick(.2)
            self.assertEqual((a.result().state, b.result().state), (ReadState.FINISHED, ReadState.FINISHED))
            self.assertEqual(steer.outcome, Outcome.REPLY)
            self.assertEqual(b.result().value.values, (("A", 200), ("B", 0), ("C", 255), ("D", 4)))
            self.assertEqual(bus.transmitted, [STATUS, STEER, REMAINING])

    def test_unsolicited_conflicting_observations_do_not_complete_a_read(self):
        expected = reply(bytes((1, 9, 0, 2, 0, 5)))
        unsolicited = reply(bytes((1, 9, 0, 0, 0, 10)))
        change = reply(status=0x30)
        bus = VirtualBus([Exchange(STATUS, (Arrival(.08, expected),))])
        bus.inject(Arrival(.02, unsolicited))
        bus.inject(Arrival(.03, change))
        with select("open", bus) as lab:
            controller = VirtualCFSController(lab.wrapper, profile=G32)
            seen = []
            token = controller.subscribe(lambda observation, _: seen.append(observation))
            operation = controller.read_state(.1)
            controller.tick(.04)
            self.assertEqual(operation.result().state, ReadState.PENDING)
            self.assertEqual([item.raw for item in seen], [unsolicited, change])
            self.assertIsNone(seen[1].value.telemetry)
            controller.tick(.12)
            result = operation.result()
            self.assertEqual(result.state, ReadState.FINISHED)
            self.assertEqual(result.value.telemetry.slot_rfid_scrap, 5)
            self.assertFalse(hasattr(result.value, "loaded"))
            self.assertTrue(controller.unsubscribe(token))
            self.assertEqual(bus.transmitted, [STATUS])

    def test_unknown_shape_preserves_raw_and_valid_status_changes(self):
        wrong = reply(bytes(4))
        later = reply(bytes((21, 48, 77, 3, 12, 64)))
        bus = VirtualBus([Exchange(STATUS, (Arrival(.01, wrong),)),
                          Exchange(STATUS, (Arrival(.01, later),))])
        with select("open", bus) as lab:
            controller = VirtualCFSController(lab.wrapper, profile=G32)
            a, b = controller.read_state(.1), controller.read_state(.1)
            controller.tick(.2)
            self.assertEqual((a.result().state, a.result().reason, a.result().raw),
                             (ReadState.UNKNOWN, "g32-status-length", wrong))
            self.assertIsNone(a.result().value)
            self.assertEqual(b.result().value.telemetry.unknown_byte3, 77)
            self.assertEqual(b.result().value.telemetry.mode, 3)

    def test_cancellation_in_queue_and_in_flight_preserves_abort(self):
        bus = VirtualBus([Exchange(STATUS, (Arrival(.05, reply()),)),
                          Exchange(STATUS, (Arrival(.01, reply()),))])
        with select("open", bus) as lab:
            controller = VirtualCFSController(lab.wrapper, profile=G32)
            active, pending = controller.read_state(.1), controller.read_state(.1)
            self.assertTrue(pending.cancel())
            self.assertEqual(pending.result().state, ReadState.CANCELLED)
            controller.tick(.01)
            self.assertTrue(active.cancel())
            self.assertEqual((active.result().state, bus.state), (ReadState.CANCELLED, BusState.PAUSED))
            self.assertEqual(bus.transmitted, [STATUS])
            controller.recover()
            replacement = controller.read_state(.1)
            controller.tick(.2)
            self.assertEqual(replacement.result().state, ReadState.FINISHED)

    def test_disconnect_fails_waiters_and_recovers_only_explicitly(self):
        bus = VirtualBus([Exchange(STATUS, (Arrival(.02, None),)),
                          Exchange(STATUS, (Arrival(.01, reply()),))])
        with select("open", bus) as lab:
            controller = VirtualCFSController(lab.wrapper, profile=G32)
            active, waiting = controller.read_state(.1), controller.read_remaining(.1)
            controller.tick(.1)
            for operation in (active, waiting, controller.read_state(.1)):
                self.assertEqual((operation.result().state, operation.result().transport),
                                 (ReadState.FAILED, Outcome.DISCONNECTED))
            self.assertEqual(bus.transmitted, [STATUS])
            controller.recover()
            again = controller.read_state(.1)
            controller.tick(.2)
            self.assertEqual(again.result().state, ReadState.FINISHED)

    def test_one_explicit_virtual_retry_and_timeout(self):
        bus = VirtualBus([Exchange(STATUS, ()), Exchange(STATUS, (Arrival(.01, reply()),)),
                          Exchange(STATUS, ())])
        with select("open", bus) as lab:
            controller = VirtualCFSController(lab.wrapper, profile=G32)
            with self.assertRaises(ValueError):
                controller.read_state(.05, retries=2)
            operation = controller.read_state(.05, retries=1)
            controller.tick(.07)
            self.assertEqual(operation.result().state, ReadState.FINISHED)
            self.assertEqual(bus.transmitted, [STATUS, STATUS])
            final = controller.read_state(.05)
            controller.tick(.2)
            self.assertEqual((final.result().state, final.result().transport), (ReadState.FAILED, Outcome.TIMEOUT))
            self.assertIs(bus.state, BusState.PAUSED)

    def test_simulated_sensor_faults_and_jam_pause_and_separate_stop(self):
        for sample in (Sample(sensor_conflict=True), Sample(jammed=True)):
            with self.subTest(sample=sample):
                bus = VirtualBus()
                rig = ChangeRig(bus)
                with select("open", bus) as lab:
                    controller = VirtualCFSController(lab.wrapper, profile=G32)
                    queued = controller.read_remaining(.1)
                    self.assertEqual(rig.start(), State.AWAIT_CUT)
                    self.assertEqual(rig.sample(sample), State.PAUSED)
                    controller.tick(.05)
                    self.assertEqual(queued.result().transport, Outcome.PAUSED)
                    self.assertFalse(bus.transmitted)
                    controller.recover()
                    self.assertEqual(rig.state, State.PAUSED)
                    queued = controller.read_state(.1)
                    controller.stop()
                    self.assertEqual(queued.result().transport, Outcome.SHUTDOWN)
                    with self.assertRaisesRegex(RuntimeError, "enclavado"):
                        controller.recover()
                    self.assertFalse(bus.transmitted)

    def test_simulated_thermal_fault_latches_active_and_pending_traffic(self):
        bus = VirtualBus([Exchange(STATUS, (Arrival(.08, reply()),))])
        with select("open", bus) as lab:
            controller = VirtualCFSController(lab.wrapper, profile=G32)
            rig = ChangeRig(bus)
            active = controller.read_state(.1)
            pending = controller.read_remaining(.1)
            controller.tick(.01)
            self.assertEqual(rig.sample(Sample(thermal_fault=True)), State.SHUTDOWN)
            controller.tick(.02)
            self.assertEqual([op.result().transport for op in (active, pending)],
                             [Outcome.SHUTDOWN, Outcome.SHUTDOWN])
            self.assertEqual(bus.transmitted, [STATUS])

    def test_read_only_legacy_cfs_open_still_projects_four_bytes(self):
        bus = VirtualBus([Exchange(STATUS, (Arrival(.01, reply(bytes((17, 30, 0, 2)))),))])
        with select("open", bus) as lab:
            controller = VirtualCFSController(lab.wrapper, profile=LEGACY)
            with self.assertRaises(NotImplementedError):
                controller.read_remaining(.1)
            ticket = controller.read_state(.1)
            controller.tick(.12)
            self.assertEqual(ticket.result().state, ReadState.FINISHED)
            self.assertTrue(ticket.result().value["loaded"])

    def test_recorded_remaining_is_not_projected_without_request(self):
        frames = (reply(address=65), reply(), reply(bytes((0, 1, 2, 3)), function=3))
        data = [{"direction": "rx", "time_local": f"2026-01-01 00:00:0{i},000", "rx_frame": raw.hex()}
                for i, raw in enumerate(frames)]
        bus = VirtualBus()
        with select("open", bus) as lab:
            controller = VirtualCFSController(lab.wrapper, profile=G32)
            samples = list(controller.replay(data))
        self.assertEqual([at for at, _ in samples], [1., 2.])
        self.assertEqual(samples[1][1].reason, "remaining-without-request")
        self.assertIsNone(samples[1][1].value)
        self.assertEqual(samples[1][1].raw, frames[-1])
        self.assertFalse(bus.transmitted)

    def test_transport_must_be_virtual(self):
        with self.assertRaisesRegex(TypeError, "estrictamente virtual"):
            VirtualCFSController(SimpleNamespace(session=SimpleNamespace(transport=object())), profile=G32)


class ReversalTests(unittest.TestCase):
    def test_restore_after_success_and_interruption(self):
        files = {name: name.encode() for name in FILES}
        original = hashes(files)
        with box_overlay(files, original, b"replacement"):
            self.assertNotEqual(hashes(files)[BOX_SHIM], original[BOX_SHIM])
        self.assertEqual(hashes(files), original)
        with self.assertRaises(InterruptedError), box_overlay(files, original, b"replacement"):
            raise InterruptedError
        self.assertEqual(hashes(files), original)

    def test_hash_mismatch_refuses_overlay(self):
        files = {name: name.encode() for name in FILES}
        original = hashes(files)
        files[BOX_SHIM] = b"corrupted baseline"
        with self.assertRaises(ValueError), box_overlay(files, original, b"replacement"):
            self.fail("No debe aplicarse el candidato")
        self.assertEqual(files[BOX_SHIM], b"corrupted baseline")
