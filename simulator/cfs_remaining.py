"""Proyección posicional del estado 0x03 cotejada en el parser ARM32."""
from dataclasses import dataclass

from simulator.cfs_status import DecodeError
from tools.cfs_capture import Frame

FUNCTION = 0x03
MASKS = (1, 2, 4, 8, 15)


@dataclass(frozen=True)
class RemainingReply:
    raw: bytes
    mask: int
    values: tuple[tuple[str, int], ...]


def decode_remaining(raw: bytes, mask: int) -> RemainingReply:
    if type(mask) is not int or mask not in MASKS:
        raise ValueError("Máscara de lectura fuera del perfil comprobado")
    try:
        frame = Frame.decode(raw)
    except ValueError as error:
        raise DecodeError("invalid-frame", raw) from error
    if (frame.address, frame.function, frame.status) != (1, FUNCTION, 0):
        raise DecodeError("unexpected-remaining-reply", raw)
    if len(frame.payload) != 4:
        raise DecodeError("remaining-length", raw)
    columns = tuple((slot, value) for index, (slot, value) in enumerate(zip("ABCD", frame.payload))
                    if mask & (1 << index))
    return RemainingReply(frame.raw, mask, columns)
