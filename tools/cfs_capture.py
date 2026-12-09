"""Resume tramas candidatas con CRC válido en una captura local de Creality Hi."""
import argparse
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

SYNC = 0xF7


def crc8_smbus(payload):
    crc = 0
    for value in payload:
        crc ^= value
        for _ in range(8):
            crc = ((crc << 1) ^ (0x07 if crc & 0x80 else 0)) & 0xFF
    return crc


@dataclass(frozen=True)
class Frame:
    raw: bytes

    @classmethod
    def decode(cls, raw):
        if len(raw) < 6 or raw[0] != SYNC or raw[2] != len(raw) - 3:
            raise ValueError("cabecera o longitud RS485 inválida")
        if crc8_smbus(raw[2:-1]) != raw[-1]:
            raise ValueError("CRC RS485 inválido")
        return cls(bytes(raw))

    @classmethod
    def from_caller(cls, data):
        # Contrato del shim: dirección, longitud, estado, función, datos.
        if not isinstance(data, bytes) or len(data) < 4 or data[1] != len(data) - 1:
            raise ValueError("se esperan bytes del llamador con longitud coherente")
        return cls(bytes([SYNC]) + data + bytes([crc8_smbus(data[1:])]))

    @property
    def address(self):
        return self.raw[1]

    @property
    def status(self):
        return self.raw[3]

    @property
    def function(self):
        return self.raw[4]

    @property
    def payload(self):
        return self.raw[5:-1]

    @property
    def caller_bytes(self):
        return self.raw[1:-1]


@dataclass(frozen=True)
class FrameAt:
    offset: int
    frame: Frame


@dataclass(frozen=True)
class Scan:
    frames: tuple[FrameAt, ...]
    anomalies: dict[str, int]
    skipped_bytes: int


def scan(data):
    accepted = []
    anomalies = Counter()
    skipped = 0
    offset = 0
    while offset < len(data):
        if data[offset] != SYNC:
            skipped += 1
            offset += 1
            continue
        if len(data) - offset < 3:
            anomalies["truncated_candidate"] += 1
            skipped += len(data) - offset
            break
        size = data[offset + 2]
        end = offset + 3 + size
        if size < 3:
            anomalies["invalid_length_candidate"] += 1
        elif end > len(data):
            anomalies["truncated_candidate"] += 1
        else:
            try:
                frame = Frame.decode(data[offset:end])
            except ValueError:
                anomalies["invalid_crc_candidate"] += 1
            else:
                accepted.append(FrameAt(offset, frame))
                offset = end
                continue
        skipped += 1
        offset += 1
    return Scan(tuple(accepted), dict(anomalies), skipped)


def summarize(data):
    result = scan(data)
    counts = Counter((record.frame.address, record.frame.function) for record in result.frames)
    return {
        "sha256": sha256(data).hexdigest(),
        "size": len(data),
        "valid_frame_candidates": len(result.frames),
        "skipped_bytes": result.skipped_bytes,
        "anomalies": result.anomalies,
        "by_address_function": [
            {"address": f"{addr:02x}", "function": f"{func:02x}", "count": count}
            for (addr, func), count in sorted(counts.items())
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, nargs="+")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = {path.name: summarize(path.read_bytes()) for path in args.capture}
    if len(report) != len(args.capture):
        parser.error("Los nombres de las capturas deben ser únicos")
    result = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(result, encoding="utf-8")
    else:
        print(result, end="")
