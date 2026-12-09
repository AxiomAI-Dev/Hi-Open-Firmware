"""Límite del transporte para el banco RS485. Sin acceso a puertos ni a red."""
from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class BusState(Enum):
    READY = "ready"
    PAUSED = "paused"
    DISCONNECTED = "disconnected"
    SHUTDOWN = "shutdown"


@dataclass(frozen=True)
class Reception:
    generation: int | None
    raw: bytes | None
    boundary: bool


class Transport(Protocol):
    state: BusState
    now: float
    unmatched: list
    invalid_responses: int

    def claim(self, owner): ...
    def release(self, owner): ...
    def pause(self): ...
    def stop(self): ...
    def reset(self, owner): ...
    def send(self, owner, raw, *, expect_reply): ...
    def poll(self, owner, deadline): ...
