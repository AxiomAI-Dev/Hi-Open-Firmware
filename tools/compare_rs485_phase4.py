"""Reduce dos sondas nativas y compara su cola A3/0A con el medio abierto."""
import argparse
import json
from pathlib import Path

from simulator.cfs_replay import CaptureReplay
from simulator.klipper_lab import select
from simulator.virtual_bus import Arrival, Exchange, VirtualBus
from tools.compare_rs485 import compare, recorded_a3

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "upstream/creality-cfs-klipper/captures/buffer_test_20260520_022430.bin"


def reduced(native, open_writes, cfs_reads):
    phase = native["phase4"]
    good = phase["queue_with_waiters"]
    other = phase["queue"]
    native_writes = [event[1] for event in good["events"] if event[0] == "wire"]
    probes = compare(native)["probes"]
    return {
        "machine": native["machine"],
        "python": native["python"],
        "interfaces": native["interfaces"],
        "wrapper_sha256": native["wrapper_sha256"],
        "probes_reused": probes,
        "cfs_reads": {
            name: {
                "native": native["scenarios"][name]["result"],
                "open": {"return": {"hex": value.hex()}},
                "same_return": native["scenarios"][name]["result"] == {"return": {"hex": value.hex()}},
            } for name, value in cfs_reads.items()
        },
        "a3_then_0a": {
            "native_queue_lengths": good["lengths"],
            "native_writes": native_writes,
            "match_open_order_and_bytes": native_writes == open_writes,
            "native_first_tick": good["first_tick"],
            "native_queue_exit": any(event[0] == "queue_exit" for event in good["events"]),
        },
        "queue_without_waiter": {
            "lengths": other["lengths"], "first_tick": other["first_tick"],
            "second_tick": other["second_tick"],
        },
        "callback_registration": phase["callbacks"],
    }


def compare_profiles(old, new):
    if (old.get("stock_firmware_profile"), new.get("stock_firmware_profile")) != ("1.1.0.50", "1.1.0.79"):
        raise ValueError("Se esperan perfiles oficiales de la Hi .50 y .79 en ese orden")
    a3, answer = recorded_a3()
    pairs = CaptureReplay(CAPTURE.read_bytes()).exchanges()
    state = next(pair for pair in pairs if pair.query.frame.function == 10)
    hardware = next(pair for pair in pairs if pair.query.frame.function == 8)
    cfs_reads = {"cfs_state_0a": state, "cfs_hardware_08": hardware}
    cfs_responses = {}
    for name, pair in cfs_reads.items():
        with select("open", VirtualBus([pair.exchange(0)])) as opened:
            cfs_responses[name] = opened.wrapper.cmd_send_data_with_response(
                pair.query.frame.caller_bytes, 0.05, False,
            )
    bus = VirtualBus([Exchange(a3.raw, (Arrival(0, answer.raw),)), state.exchange(0)])
    with select("open", bus) as selected:
        session = selected.wrapper.session
        first = session.submit(a3.caller_bytes, 0.05)
        second = session.submit(state.query.frame.caller_bytes, 0.05)
        before = session.status()["pending"]
        session.tick(0.01)
        after = session.status()
        if (first.result(), second.result()) != (answer.raw, state.response.frame.raw):
            raise AssertionError("El banco abierto no reprodujo las dos respuestas")
        results = [first.outcome.value, second.outcome.value]
    wire = [item[1:-1].hex() for item in bus.transmitted]
    return {
        "open_queue": {
            "pending_before": before, "pending_after": after["pending"], "writes": wire,
            "outcomes": results, "response_hex": [answer.raw.hex(), state.response.frame.raw.hex()],
        },
        "profiles": {item["stock_firmware_profile"]: reduced(item, wire, cfs_responses) for item in (old, new)},
    }


def compare_phase41(old, new):
    if (old.get("stock_firmware_profile"), new.get("stock_firmware_profile")) != ("1.1.0.50", "1.1.0.79"):
        raise ValueError("Se esperan perfiles oficiales de la Hi .50 y .79 en ese orden")
    query, answer = recorded_a3()
    bus = VirtualBus([])
    hits = []
    with select("open", bus) as selected:
        session = selected.wrapper.session
        session.register(lambda raw, _: hits.append(raw.hex()), query.function, query.address)
        job = session.add_periodic(bytes.fromhex("0103ff0a"), interval=1, timeout=0.05)
        session.remove_periodic(job)
        bus.inject(Arrival(0.01, answer.raw))
        session.tick(5.)
    profiles = {}
    for item in (old, new):
        native = item["phase41"]
        profiles[item["stock_firmware_profile"]] = {
            "wrapper_sha256": item["wrapper_sha256"],
            "runtime": {name: item[name] for name in ("machine", "python", "qemu", "interfaces")},
            **{name: value for name, value in native.items() if name != "events"},
            "timer_registration": next(event for event in native["events"] if event[0] == "timer"),
            "wire": [event[1] for event in native["events"] if event[0] == "wire"],
            "queue_exits": sum(event[0] == "queue_exit" for event in native["events"]),
        }
    return {"native_profiles": profiles, "open": {"unsolicited_hits": hits, "wire_after_cancel": [
        packet.hex() for packet in bus.transmitted
    ]}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--probe", choices=("phase4", "phase41"), default="phase4")
    args = parser.parse_args()
    old = json.loads(args.old.read_text(encoding="utf-8"))
    new = json.loads(args.new.read_text(encoding="utf-8"))
    compare_probe = compare_phase41 if args.probe == "phase41" else compare_profiles
    report = compare_probe(old, new)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
