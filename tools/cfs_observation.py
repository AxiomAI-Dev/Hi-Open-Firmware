"""Resume ventanas de Klippy verificadas sin mostrar datos de las tramas."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from tools.analyze_hi_rs485_log import messages
from tools.cfs_capture import Frame
from tools.collect_hi_moonraker import MAX_LOG
from tools.collect_hi_readonly import DEVICE

FUNCTIONS = {0x02, 0x03, 0x0A, 0xA2}


def load_snapshot(bundle):
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    if manifest["device"] != DEVICE or manifest["transport"] != "Moonraker GET":
        raise ValueError("Procedencia fuera del perfil Moonraker")
    rows = [row for row in manifest["files"] if row["file"] == "klippy.log"]
    if len(rows) != 1 or rows[0]["status"] != "ok" or not 0 <= rows[0]["bytes"] <= MAX_LOG:
        raise ValueError("Klippy ausente o incompleto")
    row = rows[0]
    with (bundle / "klippy.log").open("rb") as source:
        data = source.read(row["bytes"] + 1)
    if len(data) != row["bytes"] or sha256(data).hexdigest() != row["sha256"]:
        raise ValueError("Integridad SHA-256 de Klippy inválida")
    return data


def frame_counts(data):
    groups = defaultdict(Counter)
    rejected = Counter()
    for _, _, direction, raw in messages(data.decode("utf-8", errors="replace").splitlines()):
        if direction is None:
            continue
        try:
            frame = Frame.decode(raw) if direction == "rx" and raw is not None else Frame.from_caller(raw)
        except ValueError:
            rejected[direction] += 1
            continue
        if frame.address == 1 and frame.function in FUNCTIONS:
            groups[direction, frame.function, frame.status, len(frame.payload)][frame.payload] += 1
    return groups, rejected


def describe(groups, reference=None):
    rows = []
    for (direction, function, status, width), patterns in sorted(groups.items()):
        columns = [set(column) for column in zip(*patterns)]
        row = {"direction": direction, "function": f"{function:02x}", "status": f"{status:02x}",
               "payload_bytes": width, "count": sum(patterns.values()),
               "distinct_patterns": len(patterns), "column_cardinality": [len(c) for c in columns]}
        if reference is not None:
            previous = reference.get((direction, function, status, width), {})
            row["new_patterns"] = len(patterns.keys() - previous.keys())
            row["changed_value_sets"] = (
                [i for i, (a, b) in enumerate(zip(zip(*previous), columns), 1) if set(a) != b]
                if previous else None
            )
        rows.append(row)
    return rows


def report(before, after=None):
    if after is not None and not after.startswith(before):
        raise ValueError("Fotografías del log sin prefijo común íntegro. Revisar rotación o truncamiento")
    baseline = before[:before.rfind(b"\n") + 1]
    groups, rejected = frame_counts(baseline)
    result = {"baseline": describe(groups), "baseline_invalid_records": dict(rejected)}
    if after is not None:
        delta = after[len(before):]
        if before and not before.endswith(b"\n"):
            delta = delta.partition(b"\n")[2]
        delta = delta[:delta.rfind(b"\n") + 1]
        events, rejected = frame_counts(delta)
        result.update(delta=describe(events, groups), delta_invalid_records=dict(rejected),
                      append_bytes=len(after) - len(before), analyzed_delta_bytes=len(delta))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path, nargs="?")
    args = parser.parse_args()
    try:
        print(json.dumps(report(load_snapshot(args.before),
                                load_snapshot(args.after) if args.after else None), indent=2))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"{type(error).__name__}: observación no verificable\n")


if __name__ == "__main__":
    main()
