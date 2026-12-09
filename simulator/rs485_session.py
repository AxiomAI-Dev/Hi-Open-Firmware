"""Planificador RS485 determinista sobre un medio virtual, sin temporizadores de pared."""
from collections import deque
from concurrent.futures import Future
from dataclasses import dataclass
from enum import Enum
from math import isfinite
from threading import Lock, RLock

from simulator.rs485_transport import BusState, Transport
from simulator.steer_protocol import REQUEST as STEER_REQUEST
from simulator.virtual_bus import VirtualBus
from tools.cfs_capture import Frame, scan

# Consultas operativas observadas en ambas capturas. Se excluyen operaciones de movimiento.
READ_ONLY_SHAPES = {0x08: 1, 0x0A: 0}


class Outcome(Enum):
    REPLY = "reply"
    SENT = "sent"
    TIMEOUT = "timeout"
    DISCONNECTED = "disconnected"
    CANCELLED = "cancelled"
    PAUSED = "paused"
    SHUTDOWN = "shutdown"
    CLOSED = "closed"
    REJECTED = "rejected"


INHIBITED = {
    BusState.PAUSED: Outcome.PAUSED,
    BusState.DISCONNECTED: Outcome.DISCONNECTED,
    BusState.SHUTDOWN: Outcome.SHUTDOWN,
}


class Ticket:
    def __init__(self, session):
        self._session = session
        self._future = Future()
        self._outcome = None

    @property
    def outcome(self):
        """Resultado operativo independiente de los bytes o None que recibe Klipper."""
        return self._outcome if self.done() else None

    def _settle(self, outcome, *, value=None, error=None):
        self._outcome = outcome
        if outcome is Outcome.CANCELLED:
            self._future.cancel()
        elif error is not None:
            self._future.set_exception(error)
        else:
            self._future.set_result(value)

    def cancel(self):
        return self._session.cancel(self)

    def done(self):
        return self._future.done()

    def cancelled(self):
        return self._future.cancelled()

    def result(self, timeout=0):
        return self._future.result(timeout)


def positive(value):
    if isinstance(value, bool) or not isfinite(value) or value <= 0:
        raise ValueError("El plazo debe ser positivo y finito")


def documented_read(frame):
    return (
        frame.address in range(1, 5) and frame.status == 0xFF
        and READ_ONLY_SHAPES.get(frame.function) == len(frame.payload)
    )


def native_table_read(frame):
    return (frame.address, frame.status, frame.function, frame.payload) == (1, 0, 0xA3, b"")


@dataclass
class Operation:
    frame: Frame
    timeout: float
    wait_for_reply: bool
    retries: int
    future: Ticket
    periodic: int | None = None


@dataclass
class Active:
    operation: Operation
    generation: int
    deadline: float
    responders: frozenset
    response_size: int | None

    def matches(self, frame):
        return (
            frame.address in self.responders
            and frame.function == self.operation.frame.function
            and frame.status == 0
            and (self.response_size is None or len(frame.payload) == self.response_size)
        )


@dataclass
class Periodic:
    frame: Frame
    interval: float
    timeout: float
    due: float
    callback: object = None


class BusSession:
    def __init__(self, transport: Transport, capacity=16):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("La cola necesita una capacidad entera positiva")
        self.transport = transport
        self.capacity = capacity
        self._lock = RLock()
        self._pump = Lock()
        self._queue = deque()
        self._active = None
        self._partial = {}
        self._callbacks = {}
        self._schedules = {}
        self._serial = 0
        self._closed = False
        self.stale = 0
        self.callback_errors = 0
        self.scheduled_skips = 0
        self.transport.claim(self)

    def _require_open(self):
        if self._closed:
            raise RuntimeError("Sesión RS485 cerrada")

    def _check_space(self):
        if len(self._queue) + (self._active is not None) >= self.capacity:
            raise BufferError("Cola RS485 llena")

    def _token(self):
        self._serial += 1
        return self._serial

    def submit(self, data, timeout, *, wait_for_reply=True, retries=0):
        frame = Frame.from_caller(data)
        positive(timeout)
        maximum = 4 if native_table_read(frame) else int(documented_read(frame))
        if type(retries) is not int or not 0 <= retries <= maximum or (retries and not wait_for_reply):
            raise ValueError("El presupuesto de reintentos virtuales no está respaldado para esta consulta")
        future = Ticket(self)
        with self._lock:
            self._require_open()
            inhibited = INHIBITED.get(self.transport.state)
            if inhibited is not None:
                future._settle(inhibited)
                return future
            self._check_space()
            self._queue.append(Operation(frame, timeout, wait_for_reply, retries, future))
        return future

    def add_periodic(self, data, interval, timeout, callback=None):
        frame = Frame.from_caller(data)
        positive(interval)
        positive(timeout)
        steer_virtual = frame.caller_bytes == STEER_REQUEST and type(self.transport) is VirtualBus
        if not (documented_read(frame) or steer_virtual) or (callback is not None and not callable(callback)):
            raise ValueError("Consulta periódica o callback inválido")
        with self._lock:
            self._require_open()
            if len(self._schedules) >= self.capacity:
                raise BufferError("Tabla de consultas periódicas llena")
            token = self._token()
            self._schedules[token] = Periodic(frame, interval, timeout, self.transport.now + interval, callback)
            return token

    def remove_periodic(self, token):
        with self._lock:
            if self._schedules.pop(token, None) is None:
                return False
            for op in tuple(self._queue):
                if op.periodic == token:
                    self.cancel(op.future)
            if self._active is not None and self._active.operation.periodic == token:
                self.cancel(self._active.operation.future)
            return True

    def register(self, callback, function=None, address=None):
        if not callable(callback) or any(
            key is not None and (type(key) is not int or not 0 <= key < 256)
            for key in (function, address)
        ):
            raise ValueError("Callback o filtro RS485 inválido")
        with self._lock:
            self._require_open()
            token = self._token()
            self._callbacks[token] = (function, address, callback)
            return token

    def unregister(self, token):
        with self._lock:
            return self._callbacks.pop(token, None) is not None

    def cancel(self, future):
        with self._lock:
            active = self._active
            if active is not None and active.operation.future is future:
                self._clear_active()
                self.transport.pause()
                future._settle(Outcome.CANCELLED)
                self._finish_all()
                return True
            for op in self._queue:
                if op.future is future:
                    self._queue.remove(op)
                    future._settle(Outcome.CANCELLED)
                    return True
            return False

    def recover(self):
        with self._lock:
            self._require_open()
            if self._active is not None or self._queue or self.transport.state is BusState.READY:
                raise RuntimeError("La recuperación exige una sesión inhibida y vacía")
            self._partial.clear()
            self.transport.reset(self)
            for item in self._schedules.values():
                item.due = self.transport.now + item.interval

    def stop(self):
        with self._lock:
            self._require_open()
            self.transport.stop()
            self._finish_all()

    def close(self):
        with self._lock:
            if self._closed:
                return
            if self._active is not None:
                self.transport.pause()
            self._closed = True
            self._finish_all(Outcome.CLOSED)
            self._callbacks.clear()
            self._schedules.clear()
            self.transport.release(self)

    def status(self):
        with self._lock:
            return {
                "state": "closed" if self._closed else self.transport.state.value,
                "pending": len(self._queue),
                "active": self._active is not None,
                "periodic": len(self._schedules),
                "invalid_responses": self.transport.invalid_responses,
                "stale_responses": self.stale,
                "callback_errors": self.callback_errors,
                "scheduled_skips": self.scheduled_skips,
            }

    def _clear_active(self):
        active = self._active
        self._active = None
        if active is not None and self._partial.pop(active.generation, None):
            self.transport.invalid_responses += 1
        return active

    def _finish_all(self, reason=None):
        reason = reason or INHIBITED.get(self.transport.state, Outcome.PAUSED)
        operations = list(self._queue)
        self._queue.clear()
        if self._active is not None:
            operations.insert(0, self._clear_active().operation)
        self._partial.clear()
        for op in operations:
            if not op.future.done():
                op.future._settle(reason)

    def _start(self, op):
        if op.future.cancelled():
            return
        try:
            generation, responders, size = self.transport.send(self, op.frame.raw, expect_reply=op.wait_for_reply)
        except (ValueError, RuntimeError) as error:
            self._finish_all()
            if not op.future.done():
                reason = INHIBITED.get(self.transport.state)
                if isinstance(error, RuntimeError) and reason is not None:
                    op.future._settle(reason)
                else:
                    op.future._settle(Outcome.REJECTED, error=error)
            return
        if not op.wait_for_reply:
            op.future._settle(Outcome.SENT)
            return
        self._active = Active(
            op, generation, self.transport.now + op.timeout,
            responders or frozenset({op.frame.address}), size,
        )

    def _admit_due(self):
        now = self.transport.now
        for token, item in self._schedules.items():
            if item.due > now:
                continue
            item.due = now + item.interval
            if (
                len(self._queue) + (self._active is not None) >= self.capacity
                or any(op.periodic == token for op in self._queue)
                or (self._active is not None and self._active.operation.periodic == token)
            ):
                self.scheduled_skips += 1
                continue
            self._queue.append(Operation(item.frame, item.timeout, True, 0, Ticket(self), token))

    def _decode(self, event):
        data = self._partial.pop(event.generation, b"") + event.raw
        if not event.boundary:
            if len(data) > 258:
                self.transport.invalid_responses += 1
            else:
                self._partial[event.generation] = data
            return ()
        result = scan(data)
        self.transport.invalid_responses += sum(result.anomalies.values())
        if result.skipped_bytes and not result.anomalies:
            self.transport.invalid_responses += 1
        return (item.frame for item in result.frames)

    def _receive(self, event):
        if event.raw is None:
            self._finish_all()
            return []
        active = self._active
        if event.generation is not None and (active is None or event.generation != active.generation):
            self.stale += 1
            return []
        notifications = []
        for frame in self._decode(event):
            if active is not None and event.generation == active.generation and active.matches(frame):
                if self._active is active:
                    self._clear_active()
                    if not active.operation.future.done():
                        active.operation.future._settle(Outcome.REPLY, value=frame.raw)
                    periodic = active.operation.periodic
                    item = self._schedules.get(periodic)
                    if item is not None and item.callback is not None:
                        notifications.append((periodic, item.callback, frame.raw, self.transport.now, True))
                else:
                    self.stale += 1
                continue
            self.transport.unmatched.append(frame.raw)
            notifications.extend(
                (token, callback, frame.raw, self.transport.now, False)
                for token, (fn, addr, callback) in self._callbacks.items()
                if (fn is None or fn == frame.function) and (addr is None or addr == frame.address)
            )
        return notifications

    def _tick(self, limit):
        if self.transport.state is not BusState.READY:
            self._finish_all()
            return False, []
        self._admit_due()
        if self._active is None and self._queue:
            self._start(self._queue.popleft())
            return True, []
        active = self._active
        deadlines = [item.due for item in self._schedules.values()]
        if active is not None:
            deadlines.append(active.deadline)
        if limit is not None:
            deadlines.append(limit)
        if not deadlines:
            return False, []
        event = self.transport.poll(self, min(deadlines))
        if event is not None:
            return True, self._receive(event)
        if active is not None and self.transport.now >= active.deadline:
            op = self._clear_active().operation
            if op.retries and not op.future.cancelled():
                op.retries -= 1
                self._start(op)
            else:
                self.transport.pause()
                if not op.future.done():
                    op.future._settle(Outcome.TIMEOUT)
                self._finish_all()
            return True, []
        return limit is None or self.transport.now < limit, []

    def _drive(self, *, future=None, limit=None):
        while future is None or not future.done():
            with self._lock:
                if self._closed:
                    break
                progressed, callbacks = self._tick(limit)
            for token, callback, raw, eventtime, periodic in callbacks:
                with self._lock:
                    registry = self._schedules if periodic else self._callbacks
                    if self._closed or self.transport.state is not BusState.READY or token not in registry:
                        continue
                try:
                    callback(raw, eventtime)
                except Exception:
                    with self._lock:
                        self.callback_errors += 1
            if not progressed:
                break

    def _get_pump(self):
        if not self._pump.acquire(blocking=False):
            raise RuntimeError("El reloj del bus ya está siendo procesado")

    def tick(self, until):
        self._get_pump()
        try:
            if not isfinite(until) or until < self.transport.now:
                raise ValueError("El reloj virtual no retrocede")
            self._drive(limit=until)
        finally:
            self._pump.release()

    def wait(self, future):
        if not isinstance(future, Ticket) or future._session is not self:
            raise ValueError("La operación no pertenece a esta sesión")
        self._get_pump()
        try:
            self._drive(future=future)
            return future.result()
        finally:
            self._pump.release()

    def query(self, data, timeout, **kwargs):
        self._get_pump()
        try:
            future = self.submit(data, timeout, **kwargs)
            self._drive(future=future)
            return future.result()
        finally:
            self._pump.release()
