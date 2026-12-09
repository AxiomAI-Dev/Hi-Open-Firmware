"""Reversión local del despacho Filament Rack con referencias .79."""
import argparse
import json
from pathlib import Path

from tools.cfs_rollback_lab import CONFIG, DEVICE_EXTRAS, rehearse_dispatch
from tools.compare_filament_rack import RACK_SHA256

SHIM = DEVICE_EXTRAS + "filament_rack.py"
DIGESTS = {
    SHIM: "b26941469b25f6b21452a3497ea17e7469cb7e06fce4cc985a66f3a717b4e4bf",
    DEVICE_EXTRAS + "filament_rack.pyc": "de40a1c1a3bd109b8e0de436b163d4d39ec241cf95384b2eb1272fa0306e91d3",
    DEVICE_EXTRAS + "filament_rack_wrapper.cpython-39.so": RACK_SHA256,
    DEVICE_EXTRAS + "serial_485.py": "24a5e82a327610b79aefec829720355b5dc35cbfbcb08f1b7683dca39efb0e92",
    DEVICE_EXTRAS + "heaters.py": "fa56153e2dc48b88632d1a2f4ba8445f08294bc1b9739d471f1b655cd1883451",
    DEVICE_EXTRAS + "verify_heater.py": "268d6713503257f24f8751c261ddbe9bb6ba8294cf31f0f57a3d2932918e6089",
    DEVICE_EXTRAS + "filament_switch_sensor.py": "8370d5bd6d82f51de4c9dea42e10ae2f2605814fb0d12173570f20d4d688dcfd",
    "/usr/share/klipper/klippy/toolhead.py": "9e70caf04c658b59e97f30c7767f0f9d2c5f3ff878917a6b4999571829e96bda",
    "/usr/share/klipper/klippy/kinematics/extruder.py": "904244012972460adfaa8a3ab13da86adcd9b34197d9e01f7b258fa568755144",
    CONFIG + "box.cfg": "5641e0118feb132619120edfd8e121047f6792e8d4cfc93bb5d0236bd672d27b",
    CONFIG + "printer.cfg": "9accbf3d547b0225f6a73d1d509c5993b9fab40ff358483dd40f7311e46a73b3",
    CONFIG + "motor_control.cfg": "8666948560f34f480b9d7840d046799e16b53aa7883b47d09e4135374b33b7d2",
    CONFIG + "gcode_macro.cfg": "baf24a09bff2bc9754753ce2c080b54c2858c3e75c6c7952f6fa6ab34948030c",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rootfs", type=Path)
    args = parser.parse_args()
    print(json.dumps(rehearse_dispatch(args.rootfs, DIGESTS, SHIM), indent=2))


if __name__ == "__main__":
    main()
