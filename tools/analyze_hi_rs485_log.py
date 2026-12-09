"""Agrega registros RS485 de Klippy y conserva opcionalmente evidencia privada."""
import argparse
import ast
from collections import Counter, defaultdict
from datetime import datetime
from itertools import combinations
import json
from pathlib import Path
import re
from statistics import median

from tools.cfs_capture import Frame
from tools.collect_hi_readonly import private_destination

TX = re.compile(r"\bdata_send: ((?:0x[0-9a-f]{1,2}(?: +|$)){4,256})$", re.I)
RX_TAG = "Serial_485: got "
STAMP = re.compile(r"^(?:\[[A-Z]+\] )?(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}) ")
LOGGER = re.compile(r"\[[A-Za-z0-9_.]+:[A-Za-z0-9_.]+:\d+\]\s*(.*)")
COUNTER_ROW = re.compile(r"^retries = (\d+), cmd = ((?:0x[0-9a-f]{1,2} ?)+)$", re.I)
AMBIGUOUS_ROW = re.compile(r"^cmd\[((?:0x[0-9a-f]{1,2} ?)+)\] get response or timeout$", re.I)
STATE = re.compile(r"\bstate:\s*([A-Z][A-Z0-9_]*)\s*\[0x[0-9a-fA-F]+\]")
DIAGNOSTICS = {
    "timeout_text_without_outcome": r"^cmd.{0,120}\btimeout\b",
    "logged_retry_counter": r"^retries\b",
    "explicit_timeout_text": r"\b(?:timed out|timeout waiting|no response)\b",
    "explicit_disconnect_text": r"\b(?:disconnect(?:ed)?|not connected)\b",
    "explicit_frame_error_text": r"\b(?:CRC_ERR|LENGTH_ERR|PARAMS_ERR|invalid crc|invalid length)\b",
}


def messages(lines):
    for number, line in enumerate(lines, 1):
        if RX_TAG in line:
            payload = None
            record = line.split(RX_TAG, 1)[1].strip()
            if len(record) <= 4096:
                try:
                    item = ast.literal_eval(record)
                    if isinstance(item, dict) and isinstance(item.get("#msg"), bytes):
                        payload = item["#msg"]
                except (ValueError, SyntaxError, RecursionError):
                    pass
            yield number, line, "rx", payload
        elif (match := TX.search(line.rstrip())) is not None:
            yield number, line, "tx", bytes(int(byte, 16) for byte in match[1].split())
        else:
            yield number, line, None, None


def variation(rows):
    patterns = Counter(rows)
    columns = [Counter(column) for column in zip(*rows)]
    return {
        "count": len(rows),
        "distinct_patterns": len(patterns),
        "peak_pattern_count": max(patterns.values(), default=0),
        "column_cardinality": [len(c) for c in columns],
        "adjacent_changes": [sum(a[i] != b[i] for a, b in zip(rows, rows[1:]))
                             for i in range(len(columns))],
        "variable_column_pairs": [
            {"positions": [i + 1, j + 1], "distinct_pairs": len({(row[i], row[j]) for row in rows})}
            for i, j in combinations(range(len(columns)), 2) if len(columns[i]) > 1 and len(columns[j]) > 1
        ],
    }


def distribution(values):
    if not values:
        return {}
    return {"count": len(values), "min_s": min(values), "median_s": median(values), "max_s": max(values)}


def summarize(lines, private=None):
    counts = {"tx": Counter(), "rx": Counter()}
    rejected, diagnostics, states, sequence = (Counter() for _ in range(4))
    timing = defaultdict(list)
    counters_by_command = Counter()
    samples = []
    previous = None
    for number, line, direction, payload in messages(lines):
        if direction is None:
            if (logger := LOGGER.search(line)) is not None:
                body = logger[1]
                for name, pattern in DIAGNOSTICS.items():
                    if re.search(pattern, body, re.I):
                        diagnostics[name] += 1
                row = COUNTER_ROW.fullmatch(body.strip()) or AMBIGUOUS_ROW.fullmatch(body.strip())
                if row:
                    payload = bytes(int(word, 16) for word in row.groups()[-1].split())
                    try:
                        command = Frame.from_caller(payload)
                    except ValueError:
                        diagnostics["invalid_diagnostic_command"] += 1
                    else:
                        counter = row[1] if len(row.groups()) == 2 else "response_or_timeout"
                        counters_by_command[command.address, command.function, command.status, counter] += 1
                if state := STATE.search(body):
                    states[state[1]] += 1
            continue
        try:
            frame = Frame.decode(payload or b"") if direction == "rx" else Frame.from_caller(payload)
        except ValueError:
            rejected[direction] += 1
            continue
        key = (frame.address, frame.function, frame.status, len(frame.payload))
        counts[direction][key] += 1
        label = f"{direction}:{frame.address:02x}/{frame.function:02x}"
        if previous is not None:
            sequence[previous, label] += 1
        previous = label
        stamp = STAMP.match(line)
        if stamp:
            try:
                timestamp = datetime.strptime(stamp[1], "%Y-%m-%d %H:%M:%S,%f")
            except ValueError:
                diagnostics["invalid_timestamp"] += 1
                stamp = None
            else:
                timing[label].append(timestamp)
        if direction == "rx" and key == (1, 0x0A, 0, 6):
            samples.append(frame.payload)
        if private is not None:
            private.append({"line": number, "direction": direction, "time_local": stamp[1] if stamp else None,
                            "rx_frame" if direction == "rx" else "tx_caller": payload.hex()})
    split = len(samples) * 3 // 4
    return {
        "by_direction": {
            direction: {"valid": sum(groups.values()), "rejected": rejected[direction], "shapes": [
                {"bus_address": f"{addr:02x}", "function": f"{fn:02x}", "status": f"{status:02x}",
                 "payload_bytes": size, "count": count}
                for (addr, fn, status, size), count in sorted(groups.items())
            ]} for direction, groups in counts.items()
        },
        "cadence": {
            key: {"timestamp_count": len(values),
                  "nonpositive_intervals": sum(b <= a for a, b in zip(values, values[1:])),
                  **distribution([(b - a).total_seconds() for a, b in zip(values, values[1:]) if b > a])}
            for key, values in timing.items()
        },
        "successive_log_entries": [
            {"from": a, "to": b, "count": count} for (a, b), count in sequence.most_common()
        ],
        "diagnostics": dict(diagnostics),
        "command_diagnostics": [
            {"bus_address": f"{addr:02x}", "function": f"{fn:02x}", "status": f"{status:02x}",
             "retry_value_or_label": label, "count": count}
            for (addr, fn, status, label), count in sorted(counters_by_command.items())
        ],
        "logged_state_labels": dict(states),
        "0a_six_byte_variant": {
            "overall": variation(samples),
            "first_75_percent": variation(samples[:split]),
            "last_25_percent": variation(samples[split:]),
            "patterns_new_in_last_quarter": len(set(samples[split:]) - set(samples[:split])),
        },
    }


def write(path, data):
    with path.open("x", encoding="utf-8") as output:
        json.dump(data, output, indent=2)
        output.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--private-details", help="Ruta privada absoluta nueva fuera del repositorio y OneDrive")
    args = parser.parse_args()
    destination = private_destination(args.private_details) if args.private_details else None
    details = [] if destination is not None else None
    with args.log.open(encoding="utf-8", errors="replace") as stream:
        report = summarize(stream, details)
    if destination is not None:
        payloads = Counter(
            record["rx_frame"][10:-2] for record in details
            if record["direction"] == "rx" and record["rx_frame"].startswith("f70109000a")
        )
        write(destination, {"records": details, "six_byte_status_payload_counts": dict(payloads)})
    write(args.output, report)
