"""Run the fixed Virtual MCU scenarios and check the observed native gates."""
import argparse
import json
from pathlib import Path
from threading import Event

from hi_open_lab.boot import original
from simulator.virtual_mcu import SCENARIOS


def verdict(scenario, report):
    events = report["events"]
    peer = report["virtual_mcu"]
    trace = peer["trace"]
    stages = {event["name"]: event for event in events if event["kind"] == "stage"}
    printer = {event["name"] for event in events if event["kind"] == "printer-event"}
    paths = {event.get("path") for event in events if event["kind"] == "blocked-io"}
    requests = [item["message"] for item in trace if item["kind"] == "rx"]
    faults = {item.get("reason") for item in trace if item["kind"] in ("fault", "fault-tx")}
    identify = stages.get("mcu-main-dictionary-accepted", {})
    passed_main = "mcu-main-identify-returned" in stages
    invalid = scenario in ("crc", "sequence", "truncated", "silent", "loss")
    checks = {
        "isolation": (report["interfaces"] == ["lo"] and "klippy:ready" not in printer
                      and "klippy:connect" not in printer),
        "input": "identify" in requests and not peer["trace_limit_reached"],
    }
    if scenario in ("identify", "delay", "shutdown"):
        checks["dictionary"] = (identify.get("official_match") is True and passed_main
                                and "get_uptime" in requests and requests.count("get_clock") >= 8)
        checks["next_role"] = "/dev/ttyS3" in paths
        if scenario == "delay":
            checks["fault"] = "delay" in faults
        if scenario == "shutdown":
            checks["shutdown"] = (report["stock_shutdown"] and peer["state"] == "shutdown"
                                  and any(row.get("message") == "shutdown" for row in trace))
        else:
            checks["boot"] = report["klippy_state"] == "startup" and not report["stock_shutdown"]
    elif scenario == "incomplete":
        checks["reject"] = not identify and not passed_main and "Error during identify:" in report["message"]
    elif scenario == "incompatible":
        checks["reject"] = not identify.get("official_match") and not passed_main and "CLOCK_FREQ" in report["message"]
    elif invalid:
        checks["reject"] = (not identify and not passed_main and
                            "mcu-main-session-timeout" in stages and report["klippy_state"] == "startup")
        if scenario != "silent":
            checks["fault"] = scenario in faults
        else:
            checks["silent"] = not any(row["kind"] == "tx" for row in trace)
    return {"scenario": scenario, "host_state": report["klippy_state"], "mcu_state": peer["state"],
            "native_shutdown": report["stock_shutdown"], "checks": checks, "ok": all(checks.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("scenarios", choices=SCENARIOS, nargs="+")
    parser.add_argument("--check-only", action="store_true", help="Verify existing reports")
    args = parser.parse_args()
    results = []
    for scenario in args.scenarios:
        directory = args.output / scenario
        result_path = directory / "report.json"
        if args.check_only:
            report = json.loads(result_path.read_text(encoding="utf-8"))
        else:
            directory.mkdir(parents=True, exist_ok=True)
            report = original(directory, Event(), lambda _: None, mcu_scenario=scenario)
            result_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        result = verdict(scenario, report)
        results.append(result)
        print(json.dumps(result), flush=True)
    return int(not all(result["ok"] for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
