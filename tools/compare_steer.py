"""Valida resultados del ELF .79 y la proyección abierta de solo lectura."""
import argparse
import json
from pathlib import Path

from simulator.steer_protocol import NATIVE_BUDGET, POLL_INTERVAL, REQUEST, LinkHealth, decode_reply
from tools.compare_cfs_decoder import BOX_SHA256, ROOTFS_SHA256

STEER_SHA256 = "a38f730e2789be8133c75866d05c65089d87764ca37f2252276b3918e32e3728"


def require(condition, description):
    if not condition:
        raise ValueError(description)


def checked_result(document, binary, digest):
    require((document["machine"], document["python"], document["interfaces"], document["rootfs_sha256"],
             document[binary]) == ("armv7l", "3.9.12", ["lo"], ROOTFS_SHA256, digest),
            "Identidad inesperada del banco ARM32")


def compare_steer(document):
    checked_result(document, "steer_wrapper_sha256", STEER_SHA256)
    suite = document["steer412"]
    require(suite["initial"] == {"state": False, "enable": False}
            and suite["events"] == ["klippy:ready", "klippy:shutdown"]
            and suite["callbacks"] == ["heart_process"] and suite["shutdown_flag"]
            and suite["enable_flags"] == [1, 1], "Cambió el ciclo de vida nativo")
    expected = {"ack": (True, 1), "payload": (True, 1), "none": (None, 1), "params": (False, 1),
                "crc": (False, 3), "crc-then-ok": (True, 2), "state": ("ProbeLimit", 13),
                "unknown": ("ProbeLimit", 13), "short": ("IndexError", 1), "wrong-address": (True, 1),
                "wrong-function": (True, 1), "bad-wire-crc": (True, 1), "exception": ("TimeoutError", 1)}
    calls = {"request": REQUEST.hex(), "budget": NATIVE_BUDGET, "args": [], "kwargs": {}}
    rows = {r["case"]: (r.get("exception", r.get("return")), len(r["calls"])) for r in suite["reads"]}
    require(rows == expected and all(call == calls for row in suite["reads"] for call in row["calls"]),
            "Cambió la solicitud o las ramas de lectura")
    commands = {row["address"]: row for row in suite["cmd_get_state"]}
    require(all(commands[i]["calls"] == [calls] and commands[i]["return"] is None for i in (0, 65))
            and all(commands[i]["exception"] == "ValueError" for i in (-1, 256))
            and commands[1]["calls"][0]["request"] == "0103ff0a", "Cambió el contrato ADDR del llamador")
    replies = {row["status"]: decode_reply(bytes.fromhex(row["response"])) for row in suite["parser"]}
    require(set(replies) == {0, 1, 2, 3, 255} and all(
        replies[row["status"]].label == row["return"] for row in suite["parser"]),
        "Las etiquetas del parser abierto y el nativo difieren")

    synthetic = {"miss-after-ack": [0, *[None] * 6], "ack-after-misses": [*[None] * 5, 0],
                 "reject-after-ack": [0, *[None] * 4, 1, None], "latency": [0, 0]}
    compared = 0
    for row in suite["heart"]:
        states = LinkHealth()
        offsets = row["periods"]
        require(all(entry["until"] - entry["now"] == POLL_INTERVAL for entry in offsets),
                "Cambió la pausa del sondeo nativo")
        require(row["calls"] == [calls] * len(offsets), "Cambió el cuerpo de sondeo")
        for entry, status in zip(offsets, synthetic.pop(row["case"]), strict=True):
            states.observe(None if status is None else replies[status])
            if row["case"] == "reject-after-ack":
                continue  # El nativo considera el retorno False como actividad.
            require(states.reachable is entry["status"]["state"], "Derivación de salud distinta")
            compared += 1
    require(not synthetic, "Faltan casos de sondeo")
    return {"native_read_cases": len(rows), "parser_labels": len(replies),
            "matching_poll_projections": compared, "native_command_address_cases": len(commands),
            "native_crc_status_max_calls_observed": rows["crc"][1]}


def compare_cfs(document):
    checked_result(document, "box_wrapper_sha256", BOX_SHA256)
    rows = document["box411"]["state_err_callers"]
    outcomes = {None: (False, False), 0: (True, "OK"), 3: (True, "STATE_ERR")}
    callers = {
        "cmd_extrude_process": ("0106ff10010200", [1, "A", 2], {}),
        "extrude_process_stage7": ("0106ff10010600", [1, "A"], {"stage": 6}),
    }
    coverage = set()
    for row in rows:
        returned, flag = outcomes[row["status"]]
        request, args, kwargs = callers[row["case"]]
        require(row["serial"] == [{"request": request, "budget": 15}]
                and row["return"] is None and row["followup_flag"] == flag
                and row["delegated"] == [{"args": args, "kwargs": kwargs, "return": returned}],
                "Cambió la propagación de un llamador CFS")
        coverage.add((row["case"], row["status"]))
    require(coverage == {(case, status) for case in callers for status in outcomes}, "Matriz CFS incompleta")
    return {"cfs_caller_cases": len(coverage), "distinct_state_err_preserved": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("steer", type=Path)
    parser.add_argument("--cfs", type=Path)
    args = parser.parse_args()
    result = compare_steer(json.loads(args.steer.read_bytes()))
    if args.cfs:
        result.update(compare_cfs(json.loads(args.cfs.read_bytes())))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
