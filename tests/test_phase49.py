"""Escenarios sintéticos G32. Las señales representan un guion del banco."""
from dataclasses import replace
import unittest

from simulator.cfs_actuation import FEED, FEED_MODEL2, RETRACT, inspect_exchange, project_call, project_feed_stage, response_label
from simulator.cfs_controller import STATUS_REQUEST, VirtualCFSController
from simulator.cfs_filament import Operation, Phase, Presence, Signal, Snapshot, Step
from simulator.cfs_status import DecodeError, Profile
from simulator.klipper_lab import select
from simulator.rs485_session import Outcome
from simulator.virtual_bus import Arrival, BusState, Exchange, VirtualBus
from tools.cfs_capture import Frame

P, E, U = Presence.PRESENT, Presence.EMPTY, Presence.UNKNOWN
CLEAR = Snapshot((P, E, P, P), E, True, True)
LOADED = replace(CLEAR, head=P)
STATUS_WIRE = Frame.from_caller(STATUS_REQUEST).raw


class FilamentScenarios(unittest.TestCase):
    def setUp(self):
        self.bus = VirtualBus()
        self.lab = self.enterContext(select("open", self.bus))
        self.controller = VirtualCFSController(self.lab.wrapper, profile=Profile.G32_152)
        self.filament = self.controller.filament

    def confirm(self, step, slot, signal, sample):
        active = self.filament.current
        self.assertEqual((active.step, active.slot), (step, slot))
        return self.filament.observe(active, signal, sample)

    def test_load_from_selected_slot(self):
        self.assertIs(self.filament.start(Operation.LOAD, "C", CLEAR), Phase.RUNNING)
        self.confirm(Step.SELECT, "C", Signal.SELECTED, CLEAR)
        self.confirm(Step.FEED, "C", Signal.AT_TOOLHEAD, LOADED)
        self.confirm(Step.PRIME, "C", Signal.PRIMED, LOADED)
        self.assertIs(self.confirm(Step.PURGE, "C", Signal.PURGED, LOADED), Phase.DONE)
        self.assertIsNone(self.filament.current)
        self.assertFalse(self.bus.transmitted)

    def test_unload_and_retract_are_distinct_scenarios(self):
        self.filament.start(Operation.UNLOAD, "A", LOADED)
        self.confirm(Step.CUT, "A", Signal.CUT_COMPLETE, LOADED)
        self.assertIs(self.confirm(Step.RETRACT, "A", Signal.PATH_CLEAR, CLEAR), Phase.DONE)
        self.filament.start(Operation.RETRACT, "D", LOADED)
        self.assertIs(self.confirm(Step.RETRACT, "D", Signal.PATH_CLEAR, CLEAR), Phase.DONE)
        self.assertEqual([item.step for item in self.filament.trace], [Step.CUT, Step.RETRACT, Step.RETRACT])
        self.assertFalse(self.bus.transmitted)

    def test_change_separates_source_and_target(self):
        self.filament.start(Operation.CHANGE, "A", LOADED, target="D")
        self.confirm(Step.CUT, "A", Signal.CUT_COMPLETE, LOADED)
        self.confirm(Step.RETRACT, "A", Signal.PATH_CLEAR, CLEAR)
        self.confirm(Step.SELECT, "D", Signal.SELECTED, CLEAR)
        self.confirm(Step.FEED, "D", Signal.AT_TOOLHEAD, LOADED)
        self.confirm(Step.PRIME, "D", Signal.PRIMED, LOADED)
        self.assertIs(self.confirm(Step.PURGE, "D", Signal.PURGED, LOADED), Phase.DONE)
        self.assertFalse(self.bus.transmitted)

    def test_empty_and_unknown_slots_and_toolhead_block_without_actuation(self):
        self.assertIs(self.filament.start(Operation.LOAD, "B", CLEAR), Phase.BLOCKED)
        self.assertEqual(self.filament.diagnostics[-1].reason, "slot-empty")
        self.assertIs(self.filament.start(Operation.LOAD, "A", replace(CLEAR, slots=(U, E, P, P))), Phase.BLOCKED)
        self.assertEqual(self.filament.diagnostics[-1].reason, "slot-unknown")
        self.assertIs(self.filament.start(Operation.RETRACT, "A", replace(CLEAR, head=U)), Phase.BLOCKED)
        self.assertEqual(self.filament.diagnostics[-1].reason, "unexpected-toolhead-state")
        with self.assertRaises(ValueError):
            self.filament.start(Operation.CHANGE, "A", LOADED, target="A")
        self.assertFalse(self.filament.trace)
        self.assertFalse(self.bus.transmitted)

    def test_target_disappearing_during_change_prevents_selection(self):
        self.filament.start(Operation.CHANGE, "A", LOADED, target="D")
        self.confirm(Step.CUT, "A", Signal.CUT_COMPLETE, LOADED)
        empty_target = replace(CLEAR, slots=(P, E, P, E))
        self.assertIs(self.confirm(Step.RETRACT, "A", Signal.PATH_CLEAR, empty_target), Phase.FAILED)
        self.assertEqual(self.filament.diagnostics[-1].reason, "target-slot-unconfirmed")
        self.assertEqual([item.step for item in self.filament.trace], [Step.CUT, Step.RETRACT])

    def test_conflicting_read_is_diagnostic_and_not_a_sensor_confirmation(self):
        reply = Frame.from_caller(bytes.fromhex("0107300a00000000")).raw
        self.bus.inject(Arrival(.01, reply))
        self.filament.start(Operation.LOAD, "A", CLEAR)
        command = self.filament.current
        observed = []
        self.controller.subscribe(lambda obs, at: observed.append(obs))
        self.controller.tick(.02)
        self.assertEqual(len(observed), 1)
        self.assertIs(self.filament.current, command)
        self.assertIs(self.filament.phase, Phase.RUNNING)
        self.assertIs(self.filament.observe(command, Signal.SELECTED, LOADED), Phase.FAILED)
        self.assertIs(self.bus.state, BusState.PAUSED)
        self.assertFalse(self.bus.transmitted)

    def test_simulated_jam_timeout_interruption_and_unexpected_response(self):
        for fault in (Signal.JAM, Signal.TIMEOUT, Signal.INTERRUPTED, Signal.UNEXPECTED, Signal.CONFLICT):
            with self.subTest(fault=fault):
                self.filament.start(Operation.LOAD, "A", CLEAR)
                self.assertIs(self.confirm(Step.SELECT, "A", fault, CLEAR), Phase.FAILED)
                self.assertEqual(self.filament.diagnostics[-1].reason, fault.value)
                self.assertIsNone(self.filament.current)
                with self.assertRaises(ValueError):
                    self.filament.recover(LOADED)
                self.assertIs(self.filament.recover(CLEAR), Phase.IDLE)
        self.assertFalse(self.bus.transmitted)

    def test_disconnect_during_read_and_operation(self):
        bus = VirtualBus([Exchange(STATUS_WIRE, (Arrival(.02, None),))])
        with select("open", bus) as lab:
            controller = VirtualCFSController(lab.wrapper, profile=Profile.G32_152)
            read = controller.read_state(.1)
            controller.filament.start(Operation.LOAD, "A", CLEAR)
            controller.tick(.1)
            self.assertIs(read.result().transport, Outcome.DISCONNECTED)
            self.assertIs(controller.filament.phase, Phase.FAILED)
            self.assertIsNone(controller.filament.current)
            self.assertEqual(bus.transmitted, [STATUS_WIRE])
            with self.assertRaises(RuntimeError):
                controller.recover()
            self.assertIs(controller.filament.recover(CLEAR), Phase.IDLE)

    def test_cancel_refuses_late_confirmation_and_recovery_is_explicit(self):
        self.filament.start(Operation.LOAD, "A", CLEAR)
        old = self.filament.current
        with self.assertRaises(RuntimeError):
            self.filament.start(Operation.LOAD, "D", CLEAR)
        self.assertIs(self.filament.cancel(), Phase.CANCELLED)
        self.assertIs(self.filament.observe(old, Signal.SELECTED, CLEAR), Phase.CANCELLED)
        self.assertIs(self.filament.recover(CLEAR), Phase.IDLE)
        self.filament.start(Operation.LOAD, "A", CLEAR)
        self.assertGreater(self.filament.current.token, old.token)
        self.assertIs(self.filament.observe(old, Signal.SELECTED, CLEAR), Phase.FAILED)
        self.assertEqual(self.filament.diagnostics[-1].reason, "unexpected-command")

    def test_stop_preempts_matching_step_and_remains_latched(self):
        self.filament.start(Operation.LOAD, "A", CLEAR)
        queued = self.controller.read_state(.5)
        unsafe = replace(CLEAR, thermal_ok=False)
        self.assertIs(self.filament.observe(self.filament.current, Signal.SELECTED, unsafe), Phase.STOPPED)
        self.assertIs(queued.result().transport, Outcome.SHUTDOWN)
        self.assertEqual(len(self.filament.trace), 1)
        self.assertIs(self.bus.state, BusState.SHUTDOWN)
        with self.assertRaises(RuntimeError):
            self.filament.recover(CLEAR)
        with self.assertRaises(RuntimeError):
            self.filament.start(Operation.LOAD, "A", CLEAR)
        self.assertFalse(self.bus.transmitted)

    def test_untyped_evidence_cannot_complete_an_active_step(self):
        self.filament.start(Operation.LOAD, "A", CLEAR)
        self.assertIs(self.filament.observe(self.filament.current, "jam", CLEAR), Phase.FAILED)
        self.assertEqual(self.filament.diagnostics[-1].reason, "invalid-scenario-evidence")
        self.assertIsNone(self.filament.current)

    def test_closed_session_interrupts_operation_without_touching_replacement(self):
        self.filament.start(Operation.LOAD, "A", CLEAR)
        self.lab.wrapper.session.close()
        with select("open", self.bus) as replacement:
            self.assertIs(self.filament.poll(), Phase.FAILED)
            self.controller.stop()
            self.assertIs(self.bus.state, BusState.READY)
            self.assertEqual(replacement.wrapper.session.status()["state"], "ready")

    def test_legacy_profile_cannot_enter_g32_scenarios(self):
        legacy = VirtualCFSController(self.lab.wrapper, profile=Profile.COMMUNITY_FOUR_BYTES)
        with self.assertRaises(NotImplementedError):
            _ = legacy.filament


class ActuationScopeTests(unittest.TestCase):
    def test_projected_calls_keep_observed_masks_and_evidence_limits(self):
        self.assertEqual(project_call(FEED, "D").data, bytes((8, 2, 0)))
        self.assertEqual(project_call(RETRACT, "B", "MATERIAL").data, bytes((2, 1)))
        self.assertEqual(project_call(FEED_MODEL2, "C", "BUFFER").data, bytes((4, 1)))
        for params in ((FEED, "T1A"), (FEED, "A", "STOP"), (RETRACT, "A")):
            with self.subTest(params=params), self.assertRaises(ValueError):
                project_call(*params)

    def test_response_requires_bound_address_function_and_shape(self):
        intent = project_call(FEED, "A")
        raw = Frame.from_caller(bytes((1, 3, 0, 0x10))).raw
        self.assertEqual(response_label(intent, raw), "OK")
        for caller in (bytes((2, 3, 0, 0x10)), bytes((1, 3, 0, 0x11)),
                       bytes((1, 4, 0, 0x10, 0)), bytes((1, 3, 255, 0x10))):
            with self.subTest(caller=caller), self.assertRaises(DecodeError):
                response_label(intent, Frame.from_caller(caller).raw)
        with self.assertRaisesRegex(DecodeError, "invalid-frame"):
            response_label(intent, raw[:-1] + bytes((raw[-1] ^ 1,)))


    def test_stage_and_extrusion_arguments_are_opaque_unsigned_bytes(self):
        intent = project_feed_stage("D", 255, extrude=127, report_err=False)
        self.assertEqual(intent.caller_bytes, bytes.fromhex("0106ff1008ff7f"))
        self.assertIs(intent.report_err, False)
        self.assertEqual(project_feed_stage("D"), project_call(FEED, "D"))
        for stage, extrude in ((-1, 0), (256, 0), (2, -1), (2, 256), (True, None)):
            with self.subTest(stage=stage, extrude=extrude), self.assertRaises(ValueError):
                project_feed_stage("D", stage, extrude=extrude)

    def test_transport_ack_does_not_promote_state_err_or_invalid_reply(self):
        intent = project_feed_stage("A")
        ok = Frame.from_caller(bytes.fromhex("01030010")).raw
        state_error = Frame.from_caller(bytes.fromhex("01030310")).raw
        self.assertIs(inspect_exchange(intent, ok).ack, True)
        self.assertIs(inspect_exchange(intent, None).ack, False)
        self.assertEqual(inspect_exchange(intent, state_error).reason, "STATE_ERR")
        self.assertIsNone(inspect_exchange(intent, state_error).ack)
        corrupt = ok[:-1] + bytes((ok[-1] ^ 1,))
        self.assertIsNone(inspect_exchange(intent, corrupt).ack)
