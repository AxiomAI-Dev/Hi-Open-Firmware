"""Contrato de lectura F018 cotejado en ARM32 y con prospección pasiva."""
from dataclasses import dataclass

from simulator.cfs_status import DecodeError
from tools.cfs_capture import Frame

ADDRESS = 0x41
FUNCTION = 0x0A
REQUEST = bytes((ADDRESS, 3, 0xFF, FUNCTION))
NATIVE_BUDGET = 3600
POLL_INTERVAL = 5.0
MISSES_TO_OFFLINE = 5
LABELS = {0: "OK", 1: "PARAMS_ERR", 2: "CRC_ERR", 3: "STATE_ERR"}


@dataclass(frozen=True)
class SteerReply:
    raw: bytes
    status: int
    label: str | None
    opaque_payload: bytes


def decode_reply(raw: bytes) -> SteerReply:
    try:
        frame = Frame.decode(raw)
    except ValueError as error:
        raise DecodeError("invalid-steer-frame", raw) from error
    if (frame.address, frame.function) != (ADDRESS, FUNCTION):
        raise DecodeError("unrelated-steer-frame", raw)
    return SteerReply(frame.raw, frame.status, LABELS.get(frame.status), frame.payload)


@dataclass
class LinkHealth:
    """Proyección del sondeo válido. Rechazos ambiguos conservan el historial previo."""

    reachable: bool = False
    consecutive_misses: int = 0

    def observe(self, reply: SteerReply | None):
        if reply is None:
            self.consecutive_misses = min(MISSES_TO_OFFLINE, self.consecutive_misses + 1)
            if self.consecutive_misses == MISSES_TO_OFFLINE:
                self.reachable = False
        elif reply.status == 0:
            self.reachable = True
            self.consecutive_misses = 0
