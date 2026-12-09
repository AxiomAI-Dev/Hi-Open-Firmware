"""Medio en memoria. La marca de envío pertenece a la simulación, no al protocolo."""
from collections import deque
from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import count
from math import isfinite
from threading import RLock

from simulator.rs485_transport import BusState, Reception
from tools.cfs_capture import Frame


@dataclass(frozen=True)
class Arrival:
    delay: float
    raw: bytes | None  # None simula pérdida de enlace.
    boundary: bool = True


@dataclass(frozen=True)
class Exchange:
    request: bytes
    arrivals: tuple[Arrival, ...]
    responders: frozenset[int] = frozenset()
    response_payload_size: int | None = None

    def __post_init__(self):
        frame = Frame.decode(self.request)
        broadcast = frame.address in range(0xFC, 0x100)
        if broadcast != bool(self.responders) or any(not 0 <= addr < 0xFC for addr in self.responders):
            raise ValueError("Declare los respondedores virtuales de un broadcast")
        delays = [reply.delay for reply in self.arrivals]
        if any(not isfinite(delay) or delay < 0 for delay in delays) or delays != sorted(delays):
            raise ValueError("Las llegadas necesitan plazos finitos, positivos y ordenados")


class VirtualBus:
    def __init__(self, exchanges=(), *, trace=False):
        self._exchanges = deque(exchanges)
        self._wire = []
        self._sequence = count()
        self._generation = count(1)
        self._owner = None
        self._lock = RLock()
        self.state = BusState.READY
        self.now = 0.0
        self.epoch = 0
        self.transmitted = []
        self.trace = [] if trace else None
        self.unmatched = []
        self.invalid_responses = 0

    def claim(self, owner):
        with self._lock:
            if self._owner is not None:
                raise RuntimeError("El bus virtual ya tiene propietario")
            self._owner = owner

    def release(self, owner):
        with self._lock:
            self._check_owner(owner)
            if self._wire and self.state is BusState.READY:
                self.state = BusState.PAUSED
            self._wire.clear()
            self._owner = None

    def _check_owner(self, owner):
        if self._owner is not owner:
            raise RuntimeError("El cliente no posee el bus virtual")

    def pause(self):
        with self._lock:
            if self.state is BusState.READY:
                self.state = BusState.PAUSED

    def stop(self):
        with self._lock:
            self.state = BusState.SHUTDOWN

    def disconnect(self):
        with self._lock:
            if self.state is not BusState.SHUTDOWN:
                self.state = BusState.DISCONNECTED

    def reset(self, owner):
        with self._lock:
            self._check_owner(owner)
            if self.state is BusState.SHUTDOWN:
                raise RuntimeError("Un paro enclavado requiere una sesión nueva")
            self._wire.clear()
            self.epoch += 1
            self.state = BusState.READY

    def inject(self, arrival):
        """Inserta un evento espontáneo en la simulación, ajeno a cualquier envío."""
        with self._lock:
            self._schedule(None, arrival)

    def _schedule(self, generation, arrival):
        if not isfinite(arrival.delay) or arrival.delay < 0:
            raise ValueError("El retraso virtual debe ser finito y no negativo")
        event = Reception(generation, arrival.raw, arrival.boundary)
        heappush(self._wire, (self.now + arrival.delay, next(self._sequence), event))

    def send(self, owner, raw, *, expect_reply=True):
        with self._lock:
            self._check_owner(owner)
            if self.state is not BusState.READY:
                raise RuntimeError("El bus virtual está inhibido")
            if not self._exchanges or self._exchanges[0].request != raw:
                self.state = BusState.PAUSED
                raise ValueError("La solicitud difiere del escenario virtual")
            exchange = self._exchanges.popleft()
            generation = next(self._generation)
            self.transmitted.append(raw)
            if self.trace is not None:
                self.trace.append((self.now, "TX", raw))
            for arrival in exchange.arrivals:
                self._schedule(generation if expect_reply else None, arrival)
            return generation, exchange.responders, exchange.response_payload_size

    def poll(self, owner, deadline):
        with self._lock:
            self._check_owner(owner)
            if self.state is not BusState.READY:
                return None
            if self._wire and self._wire[0][0] <= deadline:
                then, _, event = heappop(self._wire)
                self.now = max(self.now, then)
                if self.trace is not None:
                    self.trace.append((self.now, "RX", event.raw))
                if event.raw is None:
                    self.disconnect()
                return event
            self.now = max(self.now, deadline)
            return None
