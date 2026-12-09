"""Modelo abstracto offline para ensayar invariantes de cambio de filamento."""
from enum import Enum, auto


class State(Enum):
    IDLE = auto()
    AWAIT_CUT = auto()
    AWAIT_CLEAR = auto()
    AWAIT_FILAMENT = auto()
    AWAIT_PURGE = auto()
    COMPLETE = auto()
    PAUSED = auto()
    SHUTDOWN = auto()


class Event(Enum):
    START = auto()
    cutter_confirmed = auto()
    path_clear = auto()
    toolhead_filament = auto()
    purge_verified = auto()
    timeout = auto()
    sensor_conflict = auto()
    bus_lost = auto()
    unsafe_temperature = auto()
    emergency = auto()


NEXT = {
    (State.IDLE, Event.START): State.AWAIT_CUT,
    (State.AWAIT_CUT, Event.cutter_confirmed): State.AWAIT_CLEAR,
    (State.AWAIT_CLEAR, Event.path_clear): State.AWAIT_FILAMENT,
    (State.AWAIT_FILAMENT, Event.toolhead_filament): State.AWAIT_PURGE,
    (State.AWAIT_PURGE, Event.purge_verified): State.COMPLETE,
}
TERMINAL = {State.PAUSED, State.SHUTDOWN, State.COMPLETE}
CRITICAL = {Event.unsafe_temperature, Event.emergency}


def transition(state: State, event: Event) -> State:
    if event in CRITICAL:
        return State.SHUTDOWN
    if state in TERMINAL:
        return state
    return NEXT.get((state, event), State.PAUSED)
