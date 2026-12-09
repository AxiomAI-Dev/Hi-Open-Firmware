"""Compara respuestas y bytes de envío de las sondas ARM32 con la sesión abierta."""
import argparse
import json
from pathlib import Path

from simulator.klipper_lab import select
from simulator.virtual_bus import Arrival, Exchange, VirtualBus
from tools.cfs_capture import Frame, scan

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "upstream/creality-cfs-klipper/captures/cfs_toolchange_capture_20260520_013844.bin"


def recorded_a3():
    by_offset = {row.offset: row.frame for row in scan(CAPTURE.read_bytes()).frames}
    return by_offset[22783], by_offset[22789]


def result(call):
    try:
        value = call()
    except (TypeError, ValueError, RuntimeError) as error:
        return {"exception": type(error).__name__}
    return {"return": {"hex": value.hex()} if isinstance(value, bytes) else value}


def compare(native):
    if native.get("interfaces") != ["lo"] or native.get("construction") != {"status": "ok"}:
        raise ValueError("Se requiere una ejecución ARM32 aislada con construcción completa")
    request, response = recorded_a3()
    configurations = {
        "a3_reply": (request.caller_bytes, (Arrival(0, response.raw),), 1, False),
        "a3_timeout": (request.caller_bytes, (), 1, False),
        "a3_default_retry": (request.caller_bytes, (), 5, None),
        "invalid_length": (bytes.fromhex("010900a3"), (), 0, False),
        "disconnect_pending": (request.caller_bytes, (Arrival(0, None),), 1, False),
    }
    report = {}
    for name, (data, arrivals, count, retry) in configurations.items():
        bus = VirtualBus([Exchange(request.raw, arrivals)] * count)
        with select("open", bus) as open_result:
            compare_call = open_result.wrapper.cmd_send_data_with_response
            args = (data, 0.05) if retry is None else (data, 0.05, retry)
            observed = result(lambda: compare_call(*args))
            state = bus.state.value
        source = native["scenarios"][name]
        observed_original = {
            key: value for key, value in source["result"].items() if key != "detail"
        }
        native_writes = [event[1] for event in source["events"] if event[0] == "wire"]
        virtual_writes = [raw[1:-1].hex() for raw in bus.transmitted]
        report[name] = {
            "input_hex": data.hex(),
            "native": observed_original,
            "open": observed,
            "same_result_or_exception_type": observed == observed_original,
            "same_send_bodies": virtual_writes == native_writes,
            "native_send_bodies": native_writes,
            "open_send_bodies": virtual_writes,
            "open_link_state_after_call": state,
            "native_mock_queue_exit": any(event[0] == "queue_exit" for event in source["events"]),
        }
    with select("open", VirtualBus()) as selection:
        original = native["calls"]["query_no_args"]["exception"]
        opened = result(selection.wrapper.cmd_send_data_with_response)
        report["query_no_args"] = {
            "native": {"exception": original},
            "open": opened,
            "same_result_or_exception_type": opened == {"exception": original},
        }
    return {
        "native_platform": native["machine"],
        "native_python": native["python"],
        "captured_a3_offsets": [22783, 22789],
        "probes": report,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = compare(json.loads(args.native.read_text(encoding="utf-8")))
    contents = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(contents, encoding="utf-8", newline="\n")
    else:
        print(contents, end="")
