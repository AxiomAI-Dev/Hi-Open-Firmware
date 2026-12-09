"""Coteja el contrato de lectura CFS de fase 4.7 sin conservar RX privados."""
import argparse
from collections import Counter
import json
from pathlib import Path

from simulator.cfs_controller import REMAINING_REQUEST, STATUS_REQUEST, VirtualCFSController
from simulator.cfs_status import Profile
from simulator.klipper_lab import select
from simulator.virtual_bus import VirtualBus
from simulator.cfs_remaining import decode_remaining
from tools.compare_cfs_decoder import BOX_SHA256, ROOTFS_SHA256


def reduce_contracts(result):
    if (result.get("machine"), result.get("python"), result.get("interfaces"),
            result.get("box_wrapper_sha256"), result.get("rootfs_sha256")) != (
            "armv7l", "3.9.12", ["lo"], BOX_SHA256, ROOTFS_SHA256):
        raise ValueError("Identidad inesperada del banco nativo")
    cases = result["box47"]
    for caller, request in (("communication_get_box_state", STATUS_REQUEST),
                             ("communication_get_remain_len", REMAINING_REQUEST)):
        requests = cases["callers"][caller][0]["requests"]
        if len(requests) != 1:
            raise ValueError("Número inesperado de envíos del llamador")
        addr, function, _ = requests[0]["args"]
        payload = bytes.fromhex(requests[0]["kwargs"].get("data", {}).get("bytes", ""))
        wire = bytes((int(addr["bytes"], 16), len(payload) + 3, 255, int(function["bytes"], 16))) + payload
        if wire != request:
            raise ValueError("La forma del llamador y la consulta abierta difieren")
    counts = {"synthetic": 0, "recorded": 0}
    for row in cases["remain"]:
        request = bytes.fromhex(row["request"])
        raw = bytes.fromhex(row["response"])
        projected = {slot: str(value) for slot, value in decode_remaining(raw, request[-1]).values}
        if row["parsed"] != {"return": projected}:
            raise ValueError("La proyección posicional difiere del parser nativo")
        counts["recorded" if row.get("private") else "synthetic"] += 1
    return {"projection_matches": counts, "box_wrapper_sha256": BOX_SHA256, "callers": cases["callers"]}


def verify_recorded_replay(native, records):
    bus = VirtualBus()
    with select("open", bus) as selected:
        controller = VirtualCFSController(selected.wrapper, profile=Profile.G32_152)
        projections = list(controller.replay(records))
    counts = Counter("state" if observation.value is not None else observation.reason
                     for _, observation in projections)
    raw_patterns = {obs.raw for _, obs in projections if obs.reason == "remaining-without-request"}
    native_patterns = {bytes.fromhex(row["response"]) for row in native["box47"]["remain"]
                       if row.get("private")}
    if not raw_patterns or raw_patterns != native_patterns or bus.transmitted:
        raise ValueError("El replay excede la evidencia nativa o produjo TX")
    return {"observations": dict(counts), "remaining_patterns": len(raw_patterns),
            "transmitted": len(bus.transmitted)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--records", type=Path, help="Registros locales privados para el replay sin TX")
    args = parser.parse_args()
    result = json.loads(args.result.read_text(encoding="utf-8"))
    report = reduce_contracts(result)
    if args.records:
        records = json.loads(args.records.read_text(encoding="utf-8"))["records"]
        report["passive_replay"] = verify_recorded_replay(result, records)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
