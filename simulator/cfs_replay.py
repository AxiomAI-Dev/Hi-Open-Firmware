"""Replay pasivo y reproducción virtual de pares contiguos con forma documentada."""
from dataclasses import dataclass
from hashlib import sha256

from simulator.virtual_bus import Arrival, Exchange
from tools.cfs_capture import FrameAt, scan

# Longitud exacta de payload de consulta y respuesta para las formas cubiertas.
# Para 0x10 solo se reproduce el ACK vacío. Los push con datos se conservan en el replay pasivo.
EXCHANGE_SHAPES = {
    0x04: (2, 0),
    0x08: (1, 1),
    0x0A: (0, 4),
    0x0D: (2, 0),
    0x0F: (1, 0),
    0x10: (3, 0),
    0x11: (2, 0),
}


@dataclass(frozen=True)
class RecordedExchange:
    query: FrameAt
    response: FrameAt

    def exchange(self, synthetic_delay):
        return Exchange(
            self.query.frame.raw,
            (Arrival(synthetic_delay, self.response.frame.raw),),
            response_payload_size=len(self.response.frame.payload),
        )


def adjacent_exchanges(records):
    """Selecciona pares candidatos contiguos sin atribuir causalidad ni intención física."""
    for query, response in zip(records, records[1:]):
        a = query.frame
        b = response.frame
        if (
            query.offset + len(a.raw) == response.offset
            and a.address in range(1, 5)
            and a.status == 0xFF
            and (b.address, b.status, b.function) == (a.address, 0, a.function)
            and EXCHANGE_SHAPES.get(a.function) == (len(a.payload), len(b.payload))
        ):
            yield RecordedExchange(query, response)


class CaptureReplay:
    def __init__(self, data):
        self.source_sha256 = sha256(data).hexdigest()
        self.result = scan(data)

    def play(self, receive):
        digest = sha256()
        for sequence, record in enumerate(self.result.frames):
            receive(sequence, record)
            digest.update(record.frame.raw)
        return digest.hexdigest()

    def exchanges(self):
        return tuple(adjacent_exchanges(self.result.frames))
