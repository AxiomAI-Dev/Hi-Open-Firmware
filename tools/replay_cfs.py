"""Reproduce bytes registrados y prueba intercambios CFS con el cargador original en el banco virtual."""
import argparse
from collections import Counter
from contextlib import nullcontext
import json
from pathlib import Path

from simulator.cfs_replay import CaptureReplay
from simulator.klipper_lab import select
from simulator.virtual_bus import VirtualBus


def run(data, transcript=None):
    replay = CaptureReplay(data)

    def receive(sequence, record):
        if transcript is not None:
            transcript.write(json.dumps({
                "sequence": sequence, "offset": record.offset, "frame_hex": record.frame.raw.hex(),
            }) + "\n")

    wire_sha256 = replay.play(receive)
    exchanges = replay.exchanges()
    delay = 0.01  # Inyección de reloj virtual, no latencia medida.
    bus = VirtualBus(pair.exchange(delay) for pair in exchanges)

    counts = Counter()
    examples = []
    with select("open", bus) as selected:
        for pair in exchanges:
            query = pair.query.frame
            response = selected.wrapper.cmd_send_data_with_response(query.caller_bytes, 1, False)
            if response != pair.response.frame.raw:
                raise AssertionError(f"Respuesta distinta en offset {pair.response.offset}")
            code = f"{query.function:02x}"
            counts[code] += 1
            if counts[code] == 1:
                examples.append({"function": code, "request_offset": pair.query.offset, "response_offset": pair.response.offset})
    return {
        "source_sha256": replay.source_sha256,
        "replayed_frames": len(replay.result.frames),
        "concatenated_frames_sha256": wire_sha256,
        "skipped_bytes": replay.result.skipped_bytes,
        "anomalies": replay.result.anomalies,
        "synthetic_delay_seconds": delay,
        "exchanges_matched": sum(counts.values()),
        "exchanges_by_function": dict(sorted(counts.items())),
        "offset_examples": examples,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--transcript", type=Path, help="JSONL local de tramas válidas en orden de captura")
    args = parser.parse_args()
    data = args.capture.read_bytes()
    with (args.transcript.open("x", encoding="utf-8") if args.transcript else nullcontext()) as transcript:
        print(json.dumps(run(data, transcript), indent=2))
