"""Decodificación pasiva de estados CFS documentados para el perfil F018."""
from dataclasses import dataclass
from enum import StrEnum

from tools.cfs_capture import Frame

FUNCTION = 0x0A
LABELS = {
    0x00: "OK", 0x01: "PARAMS_ERR", 0x02: "CRC_ERR", 0x03: "STATE_ERR", 0x04: "LENGTH_ERR",
    0x05: "EXTRUDE_ERR1", 0x08: "EXTRUDE_ERR4", 0x09: "EXTRUDE_ERR5", 0x0A: "EXTRUDE_ERR6",
    0x0B: "EXTRUDE_ERR7", 0x0C: "EXTRUDE_ERR8", 0x0D: "EXTRUDE_ERR10", 0x0E: "EXTRUDE_ERR9",
    0x13: "RETRUDE_ERR1", 0x14: "RETRUDE_ERR2", 0x15: "RETRUDE_ERR3", 0x16: "RETRUDE_ERR4",
    0x17: "RETRUDE_ERR5", 0x19: "RETRUDE_ERR6", 0x1A: "RETRUDE_ERR7",
    0x22: "MOTOR_LOAD_ERR", 0x30: "UPDATE_STATE", 0x50: "FILAMENT_ERR", 0x51: "SPEED_ERR",
    0x52: "ENWIND_ERR",
}


class Profile(StrEnum):
    G32_152 = "g32-1.5.2"
    COMMUNITY_FOUR_BYTES = "cfs-open-four-bytes"


class DecodeError(ValueError):
    def __init__(self, reason, raw):
        super().__init__(reason)
        self.reason = reason
        self.raw = raw


@dataclass(frozen=True)
class TelemetryG32:
    temperature: int
    dry_and_humidity: int
    mode: int
    slot_rfid_scrap: int
    unknown_byte3: int
    unknown_byte5: int

    @property
    def diagnostics(self) -> tuple[str, ...]:
        return () if 0 <= self.dry_and_humidity <= 100 else ("key853",)


@dataclass(frozen=True)
class BoxStatusReply:
    profile: Profile
    raw: bytes
    address: int
    status: int
    payload: bytes
    status_label: str | None
    telemetry: TelemetryG32 | None


def decode_status(raw: bytes, profile: Profile) -> BoxStatusReply:
    """Validar envoltura y aplicar solo la interpretación escogida por el llamador."""
    profile = Profile(profile)
    try:
        frame = Frame.decode(raw)
    except ValueError as error:
        raise DecodeError("invalid-frame", raw) from error

    if frame.function != FUNCTION:
        raise DecodeError("wrong-function", raw)
    addresses = (1,) if profile == Profile.G32_152 else range(1, 5)
    if frame.address not in addresses:
        raise DecodeError("unsupported-address", raw)

    payload = frame.payload
    telemetry = None
    label = None
    if profile == Profile.G32_152:
        label = LABELS.get(frame.status)
        if frame.status == 0:
            if len(payload) != 6:
                raise DecodeError("g32-status-length", raw)
            temperature, humidity = (int.from_bytes(bytes((value,)), signed=True) for value in payload[:2])
            telemetry = TelemetryG32(temperature, humidity, payload[3], payload[5], payload[2], payload[4])
    elif len(payload) != 4:
        raise DecodeError("legacy-status-length", raw)
    return BoxStatusReply(profile, frame.raw, frame.address, frame.status, payload, label, telemetry)
