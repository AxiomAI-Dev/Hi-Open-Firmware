"""Contratos lógicos cotejados en ARM32. Estas funciones no emiten tramas."""
from dataclasses import dataclass

from simulator.cfs_status import DecodeError, LABELS
from tools.cfs_capture import Frame

FEED = "communication_extrude_process"
RETRACT = "communication_retrude_process"
FEED_MODEL2 = "communication_extrude2_process"

# Perfil F018 version=1, dirección de caja 1. Solo los parámetros probados.
INTENTS = {
    (FEED, ""): (0x10, 15, bytes((2, 0)), True),
    (RETRACT, "MATERIAL"): (0x11, 150, bytes((1,)), True),
    (RETRACT, "BUFFER"): (0x11, 150, bytes((0,)), True),
    (FEED_MODEL2, "CONNECTION"): (0x13, 150, bytes((0,)), None),
    (FEED_MODEL2, "BUFFER"): (0x13, 150, bytes((1,)), None),
}
SYNTHETIC_STATUS_CODES = frozenset((0, 1, 3, 5, 0x13, 0x30))


@dataclass(frozen=True)
class CallIntent:
    address: int
    function: int
    timeout_arg: int
    data: bytes
    report_err: bool | None

    @property
    def caller_bytes(self) -> bytes:
        return bytes((self.address, len(self.data) + 3, 255, self.function)) + self.data


def project_feed_stage(slot, stage=2, *, extrude=None, report_err=True) -> CallIntent:
    """Proyectar el formato F018, con los parámetros como bytes opacos."""
    if slot not in ("A", "B", "C", "D"):
        raise ValueError("Ranura fuera del contrato diferencial")
    extrude_byte = 0 if extrude is None else extrude
    if (any(type(value) is not int or not 0 <= value <= 255 for value in (stage, extrude_byte))
            or type(report_err) is not bool):
        raise ValueError("Parámetro fuera del formato cotejado")
    return CallIntent(1, 0x10, 15, bytes((1 << "ABCD".index(slot), stage, extrude_byte)), report_err)


def project_call(method, slot, trigger="") -> CallIntent:
    if slot not in ("A", "B", "C", "D") or (method, trigger) not in INTENTS:
        raise ValueError("Llamada de actuación fuera del contrato diferencial")
    if method == FEED:
        return project_feed_stage(slot)
    function, timeout_arg, arguments, report_err = INTENTS[method, trigger]
    return CallIntent(1, function, timeout_arg, bytes((1 << "ABCD".index(slot),)) + arguments, report_err)


def response_label(intent: CallIntent, raw: bytes) -> str:
    """Interpreta el conjunto sintético de respuestas vacías como diagnóstico."""
    try:
        frame = Frame.decode(raw)
    except ValueError as error:
        raise DecodeError("invalid-frame", raw) from error
    if (frame.address, frame.function) != (intent.address, intent.function) or frame.payload:
        raise DecodeError("unsupported-actuation-response", raw)
    if frame.status not in SYNTHETIC_STATUS_CODES:
        raise DecodeError("unverified-actuation-status", raw)
    return LABELS[frame.status]

@dataclass(frozen=True)
class ExchangeDiagnostic:
    caller: bytes
    ack: bool | None
    reason: str


def inspect_exchange(intent: CallIntent, raw: bytes | None) -> ExchangeDiagnostic:
    """Prioriza correlación e integridad. El ACK no confirma una operación."""
    if raw is None:
        return ExchangeDiagnostic(intent.caller_bytes, False, "native-no-reply")
    try:
        label = response_label(intent, raw)
    except DecodeError as error:
        return ExchangeDiagnostic(intent.caller_bytes, None, error.reason)
    return ExchangeDiagnostic(intent.caller_bytes, True if label == "OK" else None, label)
