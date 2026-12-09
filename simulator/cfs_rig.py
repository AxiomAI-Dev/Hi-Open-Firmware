"""Sensores simulados y adaptación de fallos del bus al modelo de la fase 1."""
from dataclasses import dataclass

from simulator.change import Event, State, transition
from simulator.virtual_bus import BusState


@dataclass(frozen=True)
class Sample:
    cutter_pressed: bool | None = None
    toolhead_filament: bool | None = None
    purge_verified: bool = False
    jammed: bool = False
    sensor_conflict: bool = False
    thermal_fault: bool = False
    emergency: bool = False


class ChangeRig:
    def __init__(self, bus):
        self.bus = bus
        self.state = State.IDLE
        self._cutter = []

    def start(self):
        self.state = transition(self.state, Event.START)
        return self.sample()

    def sample(self, observation=Sample()):
        event = self._event(observation)
        if event is not None:
            self.state = transition(self.state, event)
        if self.state is State.PAUSED:
            self.bus.pause()
        return self.state

    def _event(self, sample):
        if sample.emergency or self.bus.state is BusState.SHUTDOWN:
            self.bus.stop()
            return Event.emergency
        if sample.thermal_fault:
            self.bus.stop()
            return Event.unsafe_temperature
        if self.bus.state is BusState.DISCONNECTED:
            return Event.bus_lost
        if self.bus.state is BusState.PAUSED:
            return Event.timeout
        if sample.sensor_conflict or sample.jammed:
            return Event.sensor_conflict

        if self.state is State.AWAIT_CUT and sample.cutter_pressed is not None:
            sequence = self._cutter
            if not sequence and sample.cutter_pressed:
                return Event.sensor_conflict
            if not sequence or sequence[-1] != sample.cutter_pressed:
                sequence.append(sample.cutter_pressed)
            if sequence == [False, True, False]:
                return Event.cutter_confirmed
        if self.state is State.AWAIT_CLEAR and sample.toolhead_filament is False:
            return Event.path_clear
        if self.state is State.AWAIT_FILAMENT and sample.toolhead_filament is True:
            return Event.toolhead_filament
        if self.state is State.AWAIT_PURGE:
            if sample.toolhead_filament is False:
                return Event.sensor_conflict
            if sample.purge_verified and sample.toolhead_filament is True:
                return Event.purge_verified
        return None
