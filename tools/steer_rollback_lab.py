"""Reversión en memoria del futuro punto de despacho Steer de .79."""
import argparse
import json
from pathlib import Path

from tools.cfs_rollback_lab import CONFIG, DEVICE_EXTRAS, rehearse_dispatch
from tools.compare_steer import STEER_SHA256

SHIM = DEVICE_EXTRAS + "steer.py"
DIGESTS = {
    SHIM: "0aa4cd54c27ed6f3ad518092e1e907a654997dc330c7182755213fc71cb42595",
    DEVICE_EXTRAS + "steer.pyc": "738a16cac05358739c6b6695df0dcc4402d5063fb286f0b1062e4479c91021a1",
    DEVICE_EXTRAS + "steer_wrapper.cpython-39.so": STEER_SHA256,
    DEVICE_EXTRAS + "steer_wrapper.py": "92325248a8635bd239e76aef638f30267077343fba1f68172ad30c9b716ebd59",
    DEVICE_EXTRAS + "serial_485.py": "24a5e82a327610b79aefec829720355b5dc35cbfbcb08f1b7683dca39efb0e92",
    DEVICE_EXTRAS + "serial_485_wrapper.cpython-39.so": "045ebccd730f604d449edb650e9db62ec000fc67ed9b402969f24c7207db1f13",
    DEVICE_EXTRAS + "virtual_sdcard.py": "474add4fdcd15cca807b2c4c642308a182f936f4770875ccc638c404981a7e8d",
    CONFIG + "printer.cfg": "9accbf3d547b0225f6a73d1d509c5993b9fab40ff358483dd40f7311e46a73b3",
}


def rehearse(rootfs):
    return rehearse_dispatch(rootfs, DIGESTS, SHIM)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rootfs", type=Path)
    args = parser.parse_args()
    print(json.dumps(rehearse(args.rootfs), indent=2))


if __name__ == "__main__":
    main()
