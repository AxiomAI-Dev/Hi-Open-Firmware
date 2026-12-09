"""Mide la misma carga CRC de CFS Open de forma aislada y bajo contención."""
import argparse
import ctypes
from hashlib import sha256
import json
import multiprocessing as mp
import os
from pathlib import Path
import platform
from statistics import median
from time import monotonic, process_time

from simulator.community_cfs import ROOT, SOURCE_SHA256, _load_verified

LIMIT = 1.0
ROUNDS = 10_000
PAYLOAD = b"\xAA\x55" * 50


def pin_one():
    if os.name != "nt":
        core = min(os.sched_getaffinity(0))
        os.sched_setaffinity(0, {core})
        return core
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.GetProcessAffinityMask.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t),
                                               ctypes.POINTER(ctypes.c_size_t))
    kernel.SetProcessAffinityMask.argtypes = (ctypes.c_void_p, ctypes.c_size_t)
    handle = kernel.GetCurrentProcess()
    mask, system = ctypes.c_size_t(), ctypes.c_size_t()
    if not kernel.GetProcessAffinityMask(handle, ctypes.byref(mask), ctypes.byref(system)):
        raise ctypes.WinError(ctypes.get_last_error())
    bit = mask.value & -mask.value
    if not bit or not kernel.SetProcessAffinityMask(handle, bit):
        raise ctypes.WinError(ctypes.get_last_error())
    return bit.bit_length() - 1


def compete(ready, stop):
    pin_one()
    ready.set()
    while not stop.is_set():
        for _ in range(1_000):
            pass


def trial(crc):
    before_cpu, before_wall = process_time(), monotonic()
    for _ in range(ROUNDS):
        crc(PAYLOAD)
    wall = monotonic() - before_wall
    cpu = process_time() - before_cpu
    return {"wall_s": round(wall, 6), "cpu_s": round(cpu, 6), "below_original_limit": wall < LIMIT}


def summarize(trials):
    return {"trials": trials, "wall_median_s": median(t["wall_s"] for t in trials),
            "cpu_median_s": median(t["cpu_s"] for t in trials),
            "above_or_at_limit": sum(not t["below_original_limit"] for t in trials)}


def run(samples):
    workload = ROOT / "upstream/creality-cfs-klipper/tests/test_crc.py"
    crc = _load_verified().crc8_cfs
    core = pin_one()
    solo, loaded = [], []
    for _ in range(samples):
        solo.append(trial(crc))
        ready, stop = mp.Event(), mp.Event()
        worker = mp.Process(target=compete, args=(ready, stop), daemon=True)
        worker.start()
        try:
            if not ready.wait(10):
                raise RuntimeError("No arrancó la carga controlada")
            loaded.append(trial(crc))
        finally:
            stop.set()
            worker.join(5)
            if worker.is_alive():
                worker.terminate()
                worker.join()
    return {"python": platform.python_version(), "host": platform.platform(),
            "logical_processors": os.cpu_count(), "pinned_logical_processor": core,
            "source_sha256": SOURCE_SHA256, "upstream_test_sha256": sha256(workload.read_bytes()).hexdigest(),
            "calls": ROUNDS, "payload_bytes": len(PAYLOAD), "wall_limit_s": LIMIT,
            "one_competing_process_on_same_core": True, "order": "paired, solo then contention",
            "solo": summarize(solo), "contention": summarize(loaded)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=6, choices=range(1, 11), metavar="1-10")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.samples)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print({name: {key: value for key, value in result[name].items() if key != "trials"}
           for name in ("solo", "contention")})


if __name__ == "__main__":
    main()
