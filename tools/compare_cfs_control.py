"""Compara la sonda del transporte de caja con los contratos del simulador."""
import argparse
import json
from pathlib import Path

from simulator.cfs_actuation import FEED, FEED_MODEL2, RETRACT, inspect_exchange, project_call, project_feed_stage
from tools.cfs_capture import Frame
from tools.compare_cfs_decoder import BOX_SHA256, ROOTFS_SHA256

CASES = {0x10: (FEED, ""), 0x11: (RETRACT, "MATERIAL"), 0x13: (FEED_MODEL2, "CONNECTION")}
MASKS = {0, 1, 2, 4, 8, 15, 16, 255, 256, -1}
REPORT_STATUSES = (None, "timeout", 0, 1, 3, 5, 0x13, 0x30, 255)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def stages(rows):
    valid, rejected = set(), set()
    for row in rows:
        stage, ext = row["stage"], row["extrude"]
        try:
            intent = project_feed_stage("A", stage, extrude=ext, report_err=False)
        except ValueError:
            require(row.get("exception") == "ValueError" and not row["calls"], "Rechazo nativo distinto")
            rejected.add((stage, ext))
            continue
        expected = [{"args": [{"bytes": "01"}, {"bytes": "10"}, 15], "kwargs": {
            "data": {"bytes": intent.data.hex()}, "report_err": False}}]
        require(row["calls"] == expected and row.get("return", "missing") is None, "Formato de etapa distinto")
        valid.add((stage, ext))
    require(valid == ({(stage, None) for stage in range(256)} | {(2, ext) for ext in range(256)})
            and rejected == {(-1, None), (256, None), (2, -1), (2, 256)}, "Matriz de bytes incompleta")
    return len(valid), len(rejected)


def transport(rows):
    acks, timeouts, differences, errors, seen = 0, 0, 0, 0, set()
    for row in rows:
        function, state, report_err = row["function"], row["status"], row["report_err"]
        seen.add((function, state, report_err))
        method, selector = CASES[function]
        intent = project_call(method, "A", selector)
        sends = [item for item in row["trace"] if "send" in item]
        require(sends == [{"send": [{"bytes": intent.caller_bytes.hex()}, intent.timeout_arg], "kwargs": {}}],
                "Trama lógica, argumento de plazo o número de invocaciones distinto")
        if state == "timeout":
            require(row.get("exception") == "TimeoutError", "El plazo sintético no se propagó")
            timeouts += 1
            continue
        raw = None if state is None else Frame.from_caller(bytes((1, 3, state, function))).raw
        opened = inspect_exchange(intent, raw)
        if state in (None, 0):
            require(opened.ack is row.get("return"), "ACK o respuesta ausente difiere")
            acks += 1
        else:
            require(opened.ack is None, "Un error se interpretó como confirmación")
        if state == 1:
            codes = [json.loads(item["error"][0].removeprefix("!! "))["code"]
                     for item in row["trace"] if "error" in item]
            require(row.get("return") is False and codes == ["key834"], "Diagnóstico PARAMS_ERR distinto")
            errors += 1
        if (function, state, report_err) == (0x10, 3, True):
            require(row.get("return") is True and opened.reason == "STATE_ERR",
                    "El tratamiento nativo de STATE_ERR cambió")
            differences += 1
    require(seen == {(f, s, flag) for f in CASES for s in REPORT_STATUSES for flag in (False, True)}
            and len(rows) == len(seen), "Matriz de transporte incompleta")
    return len(seen), acks, timeouts, differences, errors


def reads(probe):
    rfid = probe["communication_get_rfid"]
    require({row["selector"] for row in rfid} == MASKS, "Cobertura RFID incompleta")
    for row in rfid:
        expected = [{"args": [{"bytes": "01"}, {"bytes": "02"}, 2],
                     "kwargs": {"data": {"bytes": f'{row["selector"] & 15:02x}'}}}]
        require(row["trace"] == expected, "La selección RFID no coincide")
    sensors = {row["selector"]: row for row in probe["communication_get_filament_sensor_state"]}
    require(sensors["MATERIAL"]["trace"] == [{"args": [{"bytes": "01"}, {"bytes": "08"}, 2],
                                              "kwargs": {"data": {"bytes": "00"}}}],
            "Solicitud de sensor MATERIAL distinta")
    require(all(sensors[selector].get("exception") == "KeyError" and not sensors[selector]["trace"]
                for selector in ("BUFFER", "CONNECTION", "HEAD", 0, 1)), "Cambió el rechazo de selectores")
    return len(rfid)


def verify_dependencies(suite):
    fixtures = suite["stage7_fixture"]
    require(fixtures["False"] == {"trace": [], "return": None},
            "Cambió la salida de etapa 7 con el sensor deshabilitado en la muestra")
    prefix = [{"virtual_gcode": "G91"}, {"virtual_gcode": "G0 E5 F60"}, {"virtual_gcode": "G90"},
              {"stage_request": [1, "A"], "kwargs": {"stage": 6}}]
    paths = [row for key, row in fixtures.items() if key.startswith("enabled-present-")]
    require(len(paths) >= 2 and all(row["trace"][:len(prefix)] == prefix for row in paths),
            "Cambió el prefijo interceptado del extrusor o de la etapa RS485")
    state = suite["tnn"]["native"]
    require(all(state[name] == {"return": {"addr": address, "num": slot}}
                for name, address, slot in (("T1A", 1, "A"), ("T1D", 1, "D"), ("T2A", 2, "A"))),
            "Selección de caja y ranura distinta")
    require(all(state[name].get("exception") == "KeyError" for name in ("A", "invalid")),
            "Formato de entrada de caja y ranura distinto")
    sensor = suite["sensors"]["get_filament_sensor_detect"]
    require({row["present"]: row.get("return") for row in sensor} == {False: False, True: True, None: False},
            "Proyección nativa distinta del sensor de cabezal simulado")
    wrapper = next(row for row in suite["rfid_wrapper"] if row["params"] == {"ADDR": 1, "NUM": 8})
    require(wrapper["trace"] == [
        {"arg": "ADDR", "default": None, "constraints": {"minval": 1, "maxval": 4}},
        {"arg": "NUM", "default": None, "constraints": {"minval": 0, "maxval": 15}},
        {"delegated_rfid": [1, 8]}], "El wrapper RFID delegó parámetros distintos")
    require(all(fixtures[key].get("return", "absent") is None for key in (
        "enabled-present-False-state-False", "enabled-present-False-state-True")),
        "Cambió el retorno con los estados sintéticos de etapa 7")
    retrude = next(row["trace"] for row in suite["outer"] if row["method"] == "box_retrude_material")
    expected = [
        {"args": [{"bytes": "01"}, {"bytes": fn}, 2], "kwargs": {"data": {"bytes": data}}}
        for fn, data in (("04", "0001"), ("08", "00"), ("04", "0100"))
    ]
    require(retrude[:len(expected)] == expected, "Cambió el prefijo de preparación de retracción")
    return len(paths), len(expected)


def compare(native):
    require((native.get("machine"), native.get("python"), native.get("interfaces"),
             native.get("rootfs_sha256"), native.get("box_wrapper_sha256")) ==
            ("armv7l", "3.9.12", ["lo"], ROOTFS_SHA256, BOX_SHA256), "Identidad inesperada del banco")
    suite = native["box411"]
    valid, rejected = stages(suite["stages"])
    envelopes, replies, timeouts, differences, errors = transport(suite["transport"])
    rfid = reads(suite["reads"])
    prefixes, retrude = verify_dependencies(suite)
    return {"matching_call_cases": valid, "invalid_parameter_checks": rejected,
            "matching_synthetic_replies": replies, "matching_transport_envelopes": envelopes,
            "native_timeout_propagations": timeouts, "intentional_ack_differences": differences,
            "native_rfid_mask_cases": rfid, "intercepted_stage7_prefixes": prefixes,
            "intercepted_retrude_preparation_steps": retrude, "native_params_err_reports": errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(json.loads(args.result.read_bytes())), indent=2))


if __name__ == "__main__":
    main()
