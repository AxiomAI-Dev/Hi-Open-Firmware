"""Extract the pinned F018 identify streams without loading MCU firmware."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import zlib

PREFIX = "/usr/share/klipper/fw/F018/"
PROFILES = {
    "mcu": (PREFIX + "mcu0_110_G32-mcu0_020_000.bin", 26976, 2984,
            "c3fcdf4754d39f241caff2d26db9ecb7ee4410af8a9fa341e813fc40c69564cd",
            "f56366b130042a48d459211e1c0ab7e22130dcbfcb8c430559770b2e271f2283"),
    "nozzle_mcu": (PREFIX + "noz0_110_G30-noz0_019_000.bin", 26016, 2906,
                   "fb5c9a967541ff9723de4bbf286b17ba83707b84f2f6cb7e4ebe3cd0bdab5a46",
                   "5ab69324ef952ffc450fc81730ff5dfc95967048ee1440b5ab3e63bebe068f9f"),
    "rpi": ("/usr/bin/klipper_mcu", 32144, 3078,
            "2fa5c1a90a5c976d5be376db5710a96fa700da64f94a3828908a50c0224d964e",
            "6861c6710f02ddf22b0425e7c88b15d5ba2424730a908ca5e6e694b01b1d7f38"),
}
BOOTSTRAP = {"identify offset=%u count=%c": 1, "identify_response offset=%u data=%.*s": 0}


def extract(image, role):
    path, start, size, binary_sha, dict_sha = PROFILES[role]
    entry = image.select(path)
    if entry is None or not entry.is_file:
        raise ValueError(f"Missing official MCU artifact: {path}")
    binary = entry.read_bytes()
    blob = binary[start:start + size]
    if sha256(binary).hexdigest() != binary_sha or sha256(blob).hexdigest() != dict_sha:
        raise ValueError(f"Unexpected MCU artifact hash: {path}")
    decoder = zlib.decompressobj()
    raw = decoder.decompress(blob, 64_000)
    if not decoder.eof or decoder.unused_data:
        raise ValueError("Incomplete or trailing data in the pinned dictionary")
    parsed = json.loads(raw)
    commands, responses = parsed["commands"], parsed["responses"]
    formats = {**commands, **responses}
    if any(formats.get(name) != tag for name, tag in BOOTSTRAP.items()):
        raise ValueError("Incompatible bootstrap tags in the official dictionary")
    source = {"role": role, "path": path, "binary_sha256": binary_sha, "offset": start,
              "bytes": size, "sha256": dict_sha, "json_sha256": sha256(raw).hexdigest(),
              "version": parsed["version"], "build": parsed["build_versions"],
              "commands": len(commands), "responses": len(responses),
              "mcu": parsed["config"]["MCU"], "clock_freq": parsed["config"]["CLOCK_FREQ"]}
    return blob, source


def main():
    from PySquashfsImage import SquashFsImage
    from tools.arm32_bench import PROFILES as HOST_PROFILES, verified

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rootfs", type=Path)
    parser.add_argument("--firmware", choices=HOST_PROFILES, default="1.1.0.79")
    args = parser.parse_args()
    verified(args.rootfs, HOST_PROFILES[args.firmware][0])
    roles = PROFILES if args.firmware == "1.1.0.79" else ("mcu", "nozzle_mcu")
    with SquashFsImage.from_file(str(args.rootfs)) as image:
        summary = {role: extract(image, role)[1] for role in roles}
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
