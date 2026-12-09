"""Operaciones de filamento en memoria. Las confirmaciones proceden de escenarios."""
from dataclasses import dataclass
from enum import StrEnum
from itertools import count

from simulator.cfs_actuation import inspect_exchange, project_feed_stage
from simulator.rs485_session import BusSession
from simulator.virtual_bus import BusState, VirtualBus


class Operation(StrEnum):
    LOAD = "load"
    UNLOAD = "unload"
    RETRACT = "retract"
    CHANGE = "change"


class Phase(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    DONE = "done"
    BLOCKED = "blocked"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STOPPED = "stopped"


class Step(StrEnum):
    SELECT = "select"
    CUT = "cut"
    RETRACT = "retract"
    FEED = "feed"
    PRIME = "prime"
    PURGE = "purge"


class Signal(StrEnum):
    SELECTED = "selected"
    CUT_COMPLETE = "cut-complete"
    PATH_CLEAR = "path-clear"
    AT_TOOLHEAD = "at-toolhead"
    PRIMED = "primed"
    PURGED = "purged"
    TIMEOUT = "timeout"
    JAM = "jam"
    INTERRUPTED = "interrupted"
    CONFLICT = "sensor-conflict"
    UNEXPECTED = "unexpected-response"


class Presence(StrEnum):
    PRESENT = "present"
    EMPTY = "empty"
    UNKNOWN = "unknown"


# Secuencias del modelo, con orden general derivado de las macros. La confirmación
# de cada paso es una entrada de prueba, sin codificación en el protocolo de caja.
LOAD_STEPS = (Step.SELECT, Step.FEED, Step.PRIME, Step.PURGE)
UNLOAD_STEPS = (Step.CUT, Step.RETRACT)
PLANS = {
    Operation.LOAD: LOAD_STEPS,
    Operation.UNLOAD: UNLOAD_STEPS,
    Operation.RETRACT: (Step.RETRACT,),
    Operation.CHANGE: UNLOAD_STEPS + LOAD_STEPS,
}
CONFIRMATION = {
    Step.SELECT: (Signal.SELECTED, Presence.EMPTY),
    Step.CUT: (Signal.CUT_COMPLETE, Presence.PRESENT),
    Step.RETRACT: (Signal.PATH_CLEAR, Presence.EMPTY),
    Step.FEED: (Signal.AT_TOOLHEAD, Presence.PRESENT),
    Step.PRIME: (Signal.PRIMED, Presence.PRESENT),
    Step.PURGE: (Signal.PURGED, Presence.PRESENT),
}
FAULTS = frozenset((Signal.TIMEOUT, Signal.JAM, Signal.INTERRUPTED, Signal.CONFLICT, Signal.UNEXPECTED))


@dataclass(frozen=True)
class Snapshot:
    slots: tuple[Presence, Presence, Presence, Presence]
    head: Presence
    thermal_ok: bool
    motion_ok: bool

    def __post_init__(self):
        if (type(self.slots) is not tuple or len(self.slots) != 4
                or any(type(value) is not Presence for value in (*self.slots, self.head))
                or type(self.thermal_ok) is not bool or type(self.motion_ok) is not bool):
            raise ValueError("La instantánea del escenario debe indicar el estado explícito de sus sensores")

    def slot(self, name: str) -> Presence:
        return self.slots["ABCD".index(name)]

    @property
    def safe(self) -> bool:
        return self.thermal_ok and self.motion_ok


@dataclass(frozen=True)
class Command:
    token: int
    step: Step
    slot: str


@dataclass(frozen=True)
class Diagnostic:
    phase: Phase
    reason: str
    command: Command | None


@dataclass(frozen=True)
class Plan:
    operation: Operation
    source: str
    target: str
    steps: tuple[Step, ...]


def plan(operation, slot, target=None) -> Plan:
    operation = Operation(operation)
    for name in (slot, target) if operation is Operation.CHANGE else (slot,):
        if name not in ("A", "B", "C", "D"):
            raise ValueError("Ranura virtual inválida")
    if operation is Operation.CHANGE:
        if slot == target:
            raise ValueError("El cambio necesita dos ranuras distintas")
    elif target is not None:
        raise ValueError("Solo el cambio acepta otra ranura")
    return Plan(operation, slot, target if target is not None else slot, PLANS[operation])


class VirtualActuators:
    """Registra intenciones y cierres con un único paso activo."""
    def __init__(self):
        self._ids = count(1)
        self.active = None
        self.trace = []

    def begin(self, step, slot):
        if self.active is not None:
            raise RuntimeError("Ya hay un paso virtual activo")
        self.active = Command(next(self._ids), step, slot)
        self.trace.append(self.active)

    def end(self):
        self.active = None


class VirtualFilamentController:
    """Ejecuta exclusivamente escenarios de G32 con señales explícitas del banco."""

    def __init__(self, session):
        if type(session) is not BusSession or type(session.transport) is not VirtualBus:
            raise TypeError("Los actuadores requieren una sesión con bus virtual")
        self._session = session
        self._bus = session.transport
        self._actuators = VirtualActuators()
        self._plan = None
        self._index = 0
        self._phase = Phase.IDLE
        self._diagnostics = []

    @property
    def phase(self):
        return self._phase

    @property
    def current(self):
        return self._actuators.active

    @property
    def trace(self):
        return tuple(self._actuators.trace)

    @property
    def diagnostics(self):
        return tuple(self._diagnostics)

    def _enter(self, phase, reason):
        self._diagnostics.append(Diagnostic(phase, reason, self.current))
        self._phase = phase
        return phase

    def _halt(self, phase, reason):
        self._enter(phase, reason)
        self._actuators.end()
        if phase is Phase.STOPPED:
            self._session.stop()
        elif self._bus.state is BusState.READY:
            self._bus.pause()
        return self.phase

    def poll(self):
        if self._session.status()["state"] == "closed":
            if self.phase is Phase.RUNNING:
                self._enter(Phase.FAILED, "closed")
                self._actuators.end()
            return self.phase
        if self._bus.state is BusState.SHUTDOWN and self.phase is not Phase.STOPPED:
            return self.emergency()
        if self.phase is Phase.RUNNING and self._bus.state is not BusState.READY:
            return self._halt(Phase.FAILED, self._bus.state.value)
        return self.phase

    def start(self, operation, slot, sample: Snapshot, *, target=None):
        proposed = plan(operation, slot, target)
        if type(sample) is not Snapshot:
            raise TypeError("Se requiere una instantánea del escenario")
        if self._session.status()["state"] == "closed":
            raise RuntimeError("La sesión virtual está cerrada")
        self.poll()
        if self.phase in (Phase.RUNNING, Phase.FAILED, Phase.CANCELLED, Phase.STOPPED):
            raise RuntimeError("La operación virtual no está habilitada")
        if not sample.safe:
            return self.emergency()
        if self._bus.state is not BusState.READY:
            return self._enter(Phase.BLOCKED, self._bus.state.value)
        for name in (proposed.source, proposed.target):
            state = sample.slot(name)
            if state is not Presence.PRESENT:
                return self._enter(Phase.BLOCKED, f"slot-{state.value}")
        expected = Presence.EMPTY if proposed.operation is Operation.LOAD else Presence.PRESENT
        if sample.head is not expected:
            return self._enter(Phase.BLOCKED, "unexpected-toolhead-state")
        self._plan = proposed
        self._index = 0
        self._enter(Phase.RUNNING, proposed.operation.value)
        self._begin_step()
        return self.phase

    def _begin_step(self):
        step = self._plan.steps[self._index]
        slot = self._plan.source if step in UNLOAD_STEPS else self._plan.target
        self._actuators.begin(step, slot)

    def observe(self, command: Command, signal: Signal, sample: Snapshot):
        self.poll()
        if self._session.status()["state"] == "closed":
            return self.phase
        if type(sample) is Snapshot and not sample.safe:
            return self.emergency()
        if self.phase is not Phase.RUNNING:
            return self.phase
        if type(sample) is not Snapshot or type(signal) is not Signal:
            return self._halt(Phase.FAILED, "invalid-scenario-evidence")
        if command is not self.current:
            return self._halt(Phase.FAILED, "unexpected-command")
        if signal in FAULTS:
            return self._halt(Phase.FAILED, signal.value)
        expected, head = CONFIRMATION[self.current.step]
        if signal is not expected or sample.head is not head:
            return self._halt(Phase.FAILED, "ambiguous-confirmation")
        if self.current.step in LOAD_STEPS and sample.slot(self.current.slot) is not Presence.PRESENT:
            return self._halt(Phase.FAILED, "target-slot-unconfirmed")

        self._enter(Phase.RUNNING, signal.value)
        self._actuators.end()
        self._index += 1
        if self._index == len(self._plan.steps):
            return self._enter(Phase.DONE, self._plan.operation.value)
        # Confirmar que el próximo paso dispone de sus precondiciones antes de emitirlo.
        if self._plan.steps[self._index] in LOAD_STEPS and sample.slot(self._plan.target) is not Presence.PRESENT:
            return self._halt(Phase.FAILED, "target-slot-unconfirmed")
        self._begin_step()
        return self.phase

    def inspect_feed_reply(self, command: Command, raw: bytes | None):
        """Inspector para una muestra sintética de la etapa predeterminada."""
        if (self.poll() is not Phase.RUNNING or command is not self.current
                or command.step is not Step.FEED):
            raise ValueError("La muestra requiere el paso de alimentación vigente")
        return inspect_exchange(project_feed_stage(command.slot), raw)

    def cancel(self):
        if self.poll() is Phase.RUNNING:
            return self._halt(Phase.CANCELLED, "cancelled")
        return self.phase

    def emergency(self):
        if self._session.status()["state"] == "closed":
            return self.poll()
        if self.phase is not Phase.STOPPED:
            return self._halt(Phase.STOPPED, "safety-stop")
        return self.phase

    def recover(self, sample: Snapshot):
        self.poll()
        if self.phase not in (Phase.FAILED, Phase.CANCELLED):
            raise RuntimeError("No hay una operación virtual recuperable")
        if type(sample) is not Snapshot or not sample.safe or sample.head is not Presence.EMPTY:
            raise ValueError("La recuperación virtual exige una ruta despejada y protecciones válidas")
        self._session.recover()
        return self._enter(Phase.IDLE, "recovered")
