"""Controlador de lecturas CFS con estados explícitos para el banco."""
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from simulator.cfs_filament import Phase, VirtualFilamentController
from simulator.cfs_remaining import FUNCTION as REMAINING_FUNCTION, decode_remaining
from simulator.cfs_status import FUNCTION as STATUS_FUNCTION, DecodeError, Profile, decode_status
from simulator.community_cfs import legacy_status_projection
from simulator.recorded_rs485 import recorded_arrivals
from simulator.rs485_session import Outcome, Ticket
from simulator.virtual_bus import VirtualBus

STATUS_REQUEST = bytes.fromhex("0103ff0a")
REMAINING_REQUEST = bytes.fromhex("0104ff030f")


class ReadState(StrEnum):
    PENDING = "pending"
    FINISHED = "finished"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"
    FAILED = "failed"


@dataclass(frozen=True)
class ReadResult:
    state: ReadState
    transport: Outcome | None
    raw: bytes | None = None
    value: object | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Observation:
    raw: bytes
    value: object | None = None
    reason: str | None = None


@dataclass(frozen=True)
class ReadOperation:
    _ticket: Ticket
    _project: Callable[[bytes], object]

    def cancel(self) -> bool:
        return self._ticket.cancel()

    def result(self) -> ReadResult:
        outcome = self._ticket.outcome
        if outcome is None:
            return ReadResult(ReadState.PENDING, None)
        if outcome is Outcome.CANCELLED:
            return ReadResult(ReadState.CANCELLED, outcome)
        if outcome is not Outcome.REPLY:
            return ReadResult(ReadState.FAILED, outcome, reason=outcome.value)
        raw = self._ticket.result()
        try:
            value = self._project(raw)
        except DecodeError as error:
            return ReadResult(ReadState.UNKNOWN, outcome, raw, reason=error.reason)
        return ReadResult(ReadState.FINISHED, outcome, raw, value)


class VirtualCFSController:
    """Programa lecturas demostradas y expone un escenario de actuación en G32."""

    def __init__(self, wrapper, *, profile: Profile):
        self._session = wrapper.session
        if type(self._session.transport) is not VirtualBus:
            raise TypeError("El controlador CFS exige el bus estrictamente virtual")
        self._profile = Profile(profile)
        self._filament = (VirtualFilamentController(self._session)
                          if self._profile == Profile.G32_152 else None)
        self._project_state = (self._decode_state if self._profile == Profile.G32_152
                               else legacy_status_projection())

    @property
    def filament(self):
        if self._filament is None:
            raise NotImplementedError("El escenario de actuación solo se ofrece para G32 1.5.2")
        return self._filament

    def _decode_state(self, raw):
        return decode_status(raw, self._profile)

    def read_state(self, timeout, *, retries=0) -> ReadOperation:
        ticket = self._session.submit(STATUS_REQUEST, timeout, retries=retries)
        return ReadOperation(ticket, self._project_state)

    def read_remaining(self, timeout) -> ReadOperation:
        if self._profile != Profile.G32_152:
            raise NotImplementedError("El cotejo posicional solo se ofrece para G32 1.5.2")
        ticket = self._session.submit(REMAINING_REQUEST, timeout)
        return ReadOperation(ticket, lambda raw: decode_remaining(raw, REMAINING_REQUEST[-1]))

    def _observe(self, raw):
        # Alimentado por tramas completas ya verificadas por RS485 o por el reproductor.
        if raw[1] != 1:
            return None
        if raw[4] == STATUS_FUNCTION:
            try:
                return Observation(raw, self._decode_state(raw))
            except DecodeError as error:
                return Observation(raw, reason=error.reason)
        if raw[4] == REMAINING_FUNCTION and self._profile == Profile.G32_152:
            return Observation(raw, reason="remaining-without-request")
        return None

    def subscribe(self, callback):
        if not callable(callback):
            raise TypeError("Se requiere un observador")

        def receive(raw, at):
            observation = self._observe(raw)
            if observation is not None:
                callback(observation, at)

        return self._session.register(receive, address=1)

    def unsubscribe(self, token) -> bool:
        return self._session.unregister(token)

    def replay(self, records):
        """Publicar observaciones temporizadas sin asociar RX a TX ni mutar el bus."""
        for arrival in recorded_arrivals(records):
            observation = self._observe(arrival.raw)
            if observation is not None:
                yield arrival.delay, observation

    def tick(self, until):
        self._session.tick(until)
        if self._filament is not None:
            self._filament.poll()

    def stop(self):
        if self._filament is not None:
            self._filament.emergency()
        else:
            self._session.stop()

    def recover(self):
        if self._filament is not None and self._filament.poll() in (Phase.RUNNING, Phase.FAILED, Phase.CANCELLED):
            raise RuntimeError("La operación de filamento exige resolver su propio estado virtual")
        self._session.recover()
