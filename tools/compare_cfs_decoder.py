"""Reduce y compara el oráculo de caja .79 sin publicar tramas originales."""
import argparse
from collections import Counter
import json
from pathlib import Path

from simulator.cfs_status import DecodeError, Profile, decode_status
from simulator.recorded_rs485 import recorded_box_status

BOX_SHA256 = "86ae5bc3fc120f6ecf8837deaeba9a02b060e776047950dba5e603ba7a53d894"
ROOTFS_SHA256 = "8adc0d8f84ba7f218cb7a1be89d77cfb9d1157b06026608d8dfb30acb12f19fe"
EXPECTED_CALLER = [[["01", "0a", 3600], {}]]
FIELDS = ("temperature", "dry_and_humidity", "mode", "slot_rfid_scrap")


def native_projection(row):
    writes = []
    for addr, field, value in row["writes"]:
        writes.append((addr, field, int(value)))
    codes = []
    for effect in row["errors"]:
        text = effect["args"][0]
        if not text.startswith("!! "):
            raise ValueError("Diagnóstico sin formato conocido")
        report = json.loads(text[3:])
        codes.append((report["code"], tuple(report["values"])))
    return writes, tuple(codes)


def summarize_oracle(result):
    if (result.get("machine"), result.get("python"), result.get("interfaces"),
            result.get("box_wrapper_sha256"), result.get("rootfs_sha256")) != (
            "armv7l", "3.9.12", ["lo"], BOX_SHA256, ROOTFS_SHA256):
        raise ValueError("Identidad inesperada del banco nativo")
    oracle = result["box46"]
    if oracle["caller"] != EXPECTED_CALLER:
        raise ValueError("Contrato del llamador de caja inesperado")
    groups = Counter()
    rejected = Counter()
    mismatches = []
    for row in oracle["rows"]:
        groups["vectors"] += 1
        case = row["case"]
        if case.startswith("private-"):
            groups["private_vectors"] += 1
        raw = bytes.fromhex(row["raw"])
        native_return = row["outcome"].get("return")
        if row["errors"]:
            groups["native_diagnostics"] += 1
        try:
            decoded = decode_status(raw, Profile.G32_152)
        except DecodeError as error:
            if error.reason not in ("invalid-frame", "g32-status-length"):
                mismatches.append({"case": case, "reason": error.reason})
                continue
            rejected[(error.reason, row["outcome"].get("exception", native_return))] += 1
            groups["intentional_rejections"] += 1
            continue

        native_writes, native_codes = native_projection(row)
        telemetry = decoded.telemetry
        open_writes = [] if telemetry is None else [
            (decoded.address, field, getattr(telemetry, field)) for field in FIELDS
        ]
        open_codes = () if telemetry is None else tuple(
            (code, (telemetry.dry_and_humidity,)) for code in telemetry.diagnostics
        )
        if ("exception" in row["outcome"] or decoded.status_label != native_return
                or open_writes != native_writes or open_codes != native_codes
                or row["update_hooks"] or row["gcode"] or row["reactor"]):
            mismatches.append({"case": case, "reason": "native-observation-differs"})
        else:
            groups["matching_projections"] += 1
    return {
        "suite": oracle["suite"], "oracle": {"arm": result["machine"], "python": result["python"],
                                             "box_wrapper_sha256": BOX_SHA256, "caller_probe": oracle["caller"]},
        "counts": dict(groups),
        "intentional_rejections": [{"reason": reason, "native_outcome": outcome, "count": count}
                                   for (reason, outcome), count in rejected.items()],
        "unexpected_mismatches": mismatches,
    }


def verify_recorded_holdout(native, records):
    """Comprueba el último cuarto de RX de estado contra sus patrones del oráculo."""
    if native["box46"]["suite"] != "validation":
        raise ValueError("El cotejo reservado exige la sonda de validación")
    fingerprints = {bytes.fromhex(row["raw"]) for row in native["box46"]["rows"]
                    if row["case"].startswith("private-")}
    observations = [reply.raw for _, reply in recorded_box_status(records, Profile.G32_152)
                    if reply.status == 0]
    withheld = observations[len(observations) * 3 // 4:]
    if set(withheld) != fingerprints or not withheld:
        raise ValueError("El oráculo no cubre los patrones reservados del registro")
    return {"replayed_replies": len(withheld), "native_unique_patterns": len(fingerprints)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native_result", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--records", type=Path, help="Exportación privada de RX/TX para validar el tramo reservado")
    args = parser.parse_args()
    native = json.loads(args.native_result.read_text(encoding="utf-8"))
    report = summarize_oracle(native)
    if args.records and not report["unexpected_mismatches"]:
        records = json.loads(args.records.read_text(encoding="utf-8"))["records"]
        report["recorded_holdout"] = verify_recorded_holdout(native, records)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(report, output, indent=2)
        output.write("\n")
    return int(bool(report["unexpected_mismatches"]))


if __name__ == "__main__":
    raise SystemExit(main())
