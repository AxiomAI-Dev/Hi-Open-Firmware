"""Cotejo offline de intenciones, diagnósticos y orden de macros del F018."""
import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path

from simulator.cfs_actuation import INTENTS, project_call, response_label
from simulator.cfs_filament import Operation, Step, plan
from tools.cfs_capture import Frame
from tools.cfs_rollback_lab import CONFIG
from tools.compare_cfs_decoder import BOX_SHA256, ROOTFS_SHA256

BOX_CFG_SHA256 = "5641e0118feb132619120edfd8e121047f6792e8d4cfc93bb5d0236bd672d27b"
MACROS = {
    "BOX_LOAD_MATERIAL_WITHOUT_MATERIAL": (Operation.LOAD, None),
    "BOX_QUIT_MATERIAL": (Operation.UNLOAD, None),
    "BOX_RETRUDE_MATERIAL_WITH_TNN": (Operation.RETRACT, None),
    "BOX_LOAD_MATERIAL_WITH_MATERIAL": (Operation.CHANGE, "B"),
}
STEPS_BY_MACRO = {
    "BOX_CUT_MATERIAL": Step.CUT,
    "BOX_RETRUDE_MATERIAL_WITH_TNN": Step.RETRACT,
    "BOX_RETRUDE_MATERIAL": Step.RETRACT,
    "BOX_EXTRUDE_MATERIAL": Step.FEED,
    "BOX_EXTRUDER_EXTRUDE": Step.PRIME,
    "BOX_MATERIAL_CHANGE_FLUSH": Step.PURGE,
}


def compare_orders(rootfs):
    from PySquashfsImage import SquashFsImage

    with rootfs.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != ROOTFS_SHA256:
            raise ValueError("Rootfs fuera del perfil oficial")
    with SquashFsImage.from_file(str(rootfs)) as image:
        raw = image.select(CONFIG + "box.cfg").read_bytes()
    if sha256(raw).hexdigest() != BOX_CFG_SHA256:
        raise ValueError("Configuración de macros fuera del perfil oficial")
    macros = {}
    current = None
    for line in raw.decode("utf-8").splitlines():
        content = line.split("#", 1)[0].strip()
        if content.startswith("["):
            current = content.removeprefix("[gcode_macro ").removesuffix("]")
            if current in MACROS:
                macros[current] = []
        elif current in MACROS and content:
            token = content.split()[0]
            if token in STEPS_BY_MACRO:
                macros[current].append(STEPS_BY_MACRO[token])
    expected = {name: [step for step in plan(op, "A", target).steps if step is not Step.SELECT]
                for name, (op, target) in MACROS.items()}
    if macros != expected:
        raise ValueError("Orden distinto para los hitos cotejados del plan")
    return macros


def compare_native(native):
    if (native.get("machine"), native.get("python"), native.get("interfaces"),
            native.get("rootfs_sha256"), native.get("box_wrapper_sha256")) != (
            "armv7l", "3.9.12", ["lo"], ROOTFS_SHA256, BOX_SHA256):
        raise ValueError("Identidad inesperada del banco")
    suite = native["box49"]
    by_function = {function: project_call(method, "A", trigger)
                   for (method, trigger), (function, *_) in INTENTS.items()}
    expected_coverage = {(method, trigger, slot, mode) for method, trigger in INTENTS for slot in "ABCD"
                         for mode in (("return", "none", "raise") if slot == "A" else ("return",))}
    checked = set()
    invalid_slot_checks = set()
    total_cases = sum(map(len, suite["calls"].values()))
    for method, rows in suite["calls"].items():
        for row in rows:
            case = method, row["trigger"], row["num"], row["transport"]
            if (row["addr"], row["f018_version"], row["num"]) == (1, 1, "T1A"):
                if row["requests"] or row.get("exception") != "KeyError":
                    raise ValueError("Forma compuesta admitida inesperadamente en el llamador nativo")
                try:
                    project_call(method, row["num"], row["trigger"])
                except ValueError:
                    invalid_slot_checks.add(method)
                else:
                    raise ValueError("El modelo aceptó una ranura de formato no permitido")
            if row["addr"] != 1 or row["f018_version"] != 1 or case not in expected_coverage:
                continue
            intent = project_call(method, row["num"], row["trigger"])
            kwargs = {"data": {"bytes": intent.data.hex()}}
            if intent.report_err is not None:
                kwargs["report_err"] = intent.report_err
            args = [{"bytes": f"{intent.address:02x}"}, {"bytes": f"{intent.function:02x}"}, intent.timeout_arg]
            if row["requests"] != [{"args": args, "kwargs": kwargs}]:
                raise ValueError(f"Solicitud nativa diferente: {case}")
            if row["transport"] == "raise":
                consistent = row.get("exception") == "TimeoutError"
            elif row["transport"] == "none":
                consistent = "return" in row and row["return"] is None
            else:
                consistent = row.get("return") == "mock-send-result"
            if not consistent:
                raise ValueError(f"Propagación nativa distinta: {case}")
            checked.add(case)
    if checked != expected_coverage or len(invalid_slot_checks) != 3:
        raise ValueError("Casos nativos insuficientes")
    replies = set()
    for row in suite["parser"]:
        intent = by_function[row["function"]]
        raw = Frame.from_caller(bytes((1, 3, row["status"], intent.function))).raw
        if row["effects"] or response_label(intent, raw) != row.get("return"):
            raise ValueError("Proyección nativa distinta")
        replies.add((intent.function, row["status"]))
    if len(replies) != 18:
        raise ValueError("Diagnósticos nativos incompletos")
    return {"native_call_cases": total_cases, "matching_call_cases": len(checked),
            "invalid_slot_checks": len(invalid_slot_checks),
            "matching_synthetic_replies": len(replies), "request_mode": "send_data spy"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("rootfs", type=Path)
    args = parser.parse_args()
    result = compare_native(json.loads(args.native.read_bytes()))
    result["macro_milestones"] = compare_orders(args.rootfs)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
