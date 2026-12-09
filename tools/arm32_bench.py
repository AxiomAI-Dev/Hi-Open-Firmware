"""Arma y ejecuta una VM ARM32 efímera para comparar el wrapper de V1.1.0.50."""
import argparse
from gzip import GzipFile
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import posixpath
import stat
import subprocess

from elftools.elf.elffile import ELFFile
from PySquashfsImage import SquashFsImage

ROOT = Path(__file__).resolve().parents[1]
ROOTFS_HASH = "6dd097fff336cd4329ee888c2ecc3473a78480289e794757c128d47da63b9d49"
KERNEL_HASH = "1ae18b60e4720ef744afac6fb51d18a1cd377521072dab55772c2fc09ed290d4"
ORIGINAL_HASH = "0cf42ba304861570ea3b5e5c9b05088400b2f24a595f6f6a38bc793423959806"
ORIGINAL_NAME = "serial_485_wrapper.cpython-39.so"
PROFILES = {
    "1.1.0.50": (ROOTFS_HASH, ORIGINAL_HASH),
    "1.1.0.79": (
        "8adc0d8f84ba7f218cb7a1be89d77cfb9d1157b06026608d8dfb30acb12f19fe",
        "045ebccd730f604d449edb650e9db62ec000fc67ed9b402969f24c7207db1f13",
    ),
}


class Archive:
    def __init__(self):
        self.entries = {}

    def add(self, path, data=b"", mode=stat.S_IFREG | 0o644):
        pure = PurePosixPath(path)
        for parent in reversed(pure.parents):
            if str(parent) not in (".", "/"):
                self.entries.setdefault(parent.as_posix(), (stat.S_IFDIR | 0o755, b""))
        self.entries[pure.as_posix()] = (mode, data)

    def write(self, output):
        with output.open("wb") as file, GzipFile(fileobj=file, mode="wb", filename="", mtime=0) as stream:
            for index, (path, (mode, content)) in enumerate(
                (*self.entries.items(), ("TRAILER!!!", (0, b""))), start=1
            ):
                name = path.lstrip("/").encode("ascii") + b"\0"
                dev = (5, 1) if path == "/dev/console" else (0, 0)
                fields = (index, mode, 0, 0, 1, 0, len(content), 0, 0, *dev, len(name), 0)
                stream.write(b"070701" + "".join(f"{v:08x}" for v in fields).encode("ascii"))
                stream.write(name + b"\0" * (-(110 + len(name)) % 4))
                stream.write(content + b"\0" * (-len(content) % 4))


def verified(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"SHA-256 inesperado para {path.name}")
    return data


BOX_WRAPPER_SHA256 = "86ae5bc3fc120f6ecf8837deaeba9a02b060e776047950dba5e603ba7a53d894"
KLIPPY_PROBE = "klippy414"
RACK_PROBE = "rack413-read"
RACK_WRAPPER_SHA256 = "a933059f7425eaee63edff31216702d8bd0450dc605aea99c4ba276352430080"
STEER_PROBE = "steer412-read"
STEER_WRAPPER_SHA256 = "a38f730e2789be8133c75866d05c65089d87764ca37f2252276b3918e32e3728"
BOX_PROBES = ("box43", "box46-dev", "box46-check", "box47-contracts", "box48-rfid", "box49-actuation", "box411-control")


def build(rootfs, initramfs, firmware="1.1.0.50", probe="full", box_frames=None, *, mcu_scenario=None):
    if mcu_scenario is not None:
        from simulator.virtual_mcu import SCENARIOS

        if probe != KLIPPY_PROBE or mcu_scenario not in SCENARIOS:
            raise ValueError("Invalid virtual MCU scenario for this probe")
    box_probe = probe in BOX_PROBES
    if (box_probe or probe in (STEER_PROBE, RACK_PROBE, KLIPPY_PROBE)) and firmware != "1.1.0.79":
        raise ValueError("La sonda usa el perfil 1.1.0.79")
    root_digest, wrapper_digest = PROFILES[firmware]
    verified(rootfs, root_digest)
    archive = Archive()
    dependencies = {"ld-linux-armhf.so.3"}
    done = set()

    def add_elf(path, data, mode=0o644):
        archive.add(path, data, stat.S_IFREG | mode)
        elf = ELFFile(BytesIO(data))
        if elf.elfclass != 32 or elf.header.e_machine != "EM_ARM":
            raise ValueError(f"ABI inesperada en {path}")
        dynamic = elf.get_section_by_name(".dynamic")
        if dynamic is not None:
            dependencies.update(tag.needed for tag in dynamic.iter_tags("DT_NEEDED"))

    with SquashFsImage.from_file(str(rootfs)) as image:
        def copy_elf(path, mode=0o644):
            item = image.select(path)
            if item is None:
                raise ValueError(f"Falta {path} en el rootfs fijado")
            while item.is_symlink:
                real_path = posixpath.join(posixpath.dirname(item.path), item.readlink())
                item = image.select(posixpath.normpath(real_path))
            add_elf(path, item.read_bytes(), mode)

        copy_elf("/bin/busybox", 0o755)
        copy_elf("/usr/bin/python3.9", 0o755)
        for item in image:
            if not item.is_file or not item.path.startswith("/usr/lib/python3.9/"):
                continue
            if any(part in item.path.split("/") for part in ("site-packages", "test", "tests", "__pycache__")):
                continue
            if item.path.endswith((".py", ".pyc")):
                archive.add(item.path, item.read_bytes())
            elif item.path.endswith(".so") and "/lib-dynload/" in item.path:
                add_elf(item.path, item.read_bytes())
        official = "/usr/share/klipper/klippy/"
        original = image.select(official + "extras/" + ORIGINAL_NAME).read_bytes()
        if sha256(original).hexdigest() != wrapper_digest:
            raise ValueError("El wrapper ARM no coincide con el perfil")
        add_elf(f"/bench/extras/{ORIGINAL_NAME}", original)
        msgproto = image.select(official + "msgproto.py").read_bytes()
        if sha256(msgproto).hexdigest() != "75159bc6f126929ec412943571c8a548643d7e42f9ec56d891f349b8ba1d022e":
            raise ValueError("msgproto del perfil no coincide")
        archive.add("/bench/msgproto.py", msgproto)
        if box_probe:
            box_name = "box_wrapper.cpython-39.so"
            box = image.select(official + "extras/" + box_name).read_bytes()
            if sha256(box).hexdigest() != BOX_WRAPPER_SHA256:
                raise ValueError("El wrapper de caja no coincide con el perfil")
            add_elf("/bench/extras/" + box_name, box)
            if probe == "box411-control":
                config = image.select("/usr/share/klipper/config/F018_CR4NU200360C20/box.cfg").read_bytes()
                archive.add("/bench/box-f018.cfg", config)
            for name in ("gcode.py", "util.py"):
                archive.add("/bench/" + name, image.select(official + name).read_bytes())
            for name in ("base_info.py", "auto_addr_wrapper.py"):
                item = image.select(official + "extras/" + name)
                if item is not None and item.is_file:
                    archive.add("/bench/extras/" + name, item.read_bytes())
            for item in image:
                if not item.is_file or not item.path.startswith("/usr/lib/python3.9/site-packages/numpy/"):
                    continue
                if "tests" in item.path.split("/"):
                    continue
                if item.path.endswith(".so"):
                    add_elf(item.path, item.read_bytes())
                elif item.path.endswith((".py", ".pyc")):
                    archive.add(item.path, item.read_bytes())

        if probe == STEER_PROBE:
            name = "steer_wrapper.cpython-39.so"
            data = image.select(official + "extras/" + name).read_bytes()
            if sha256(data).hexdigest() != STEER_WRAPPER_SHA256:
                raise ValueError("El wrapper de steer no coincide con el perfil")
            add_elf("/bench/extras/" + name, data)
            archive.add("/bench/steer_oracle.py", (ROOT / "tools/steer_oracle.py").read_bytes())

        if probe == RACK_PROBE:
            name = "filament_rack_wrapper.cpython-39.so"
            data = image.select(official + "extras/" + name).read_bytes()
            if sha256(data).hexdigest() != RACK_WRAPPER_SHA256:
                raise ValueError("Filament Rack no coincide con el perfil")
            add_elf("/bench/extras/" + name, data)
            for dependency in ("gcode.py", "util.py", "extras/base_info.py"):
                item = image.select(official + dependency)
                if item is not None and item.is_file:
                    archive.add("/bench/" + dependency, item.read_bytes())
            archive.add("/bench/rack_oracle.py", (ROOT / "tools/rack_oracle.py").read_bytes())
            for name in ("box.cfg", "printer.cfg", "gcode_macro.cfg", "motor_control.cfg",
                         "printer_params.cfg", "sensorless.cfg"):
                config = image.select("/usr/share/klipper/config/F018_CR4NU200360C20/" + name).read_bytes()
                archive.add("/bench/rack-" + name, config)

        if probe == KLIPPY_PROBE:
            add_klippy_inputs(image, archive, add_elf)
        if mcu_scenario is not None:
            from tools.mcu_dictionary import extract

            blob, source = extract(image, "mcu")
            archive.add("/bench/mcu-dictionary.z", blob)
            archive.add("/bench/mcu-source.json", json.dumps(source).encode())

        while dependencies - done:
            name = min(dependencies - done)
            if PurePosixPath(name).name != name:
                raise ValueError(f"Nombre de biblioteca inesperado: {name}")
            for folder in ("/lib", "/usr/lib"):
                path = f"{folder}/{name}"
                if image.select(path) is not None:
                    copy_elf(path, 0o755 if name == "ld-linux-armhf.so.3" else 0o644)
                    break
            else:
                raise ValueError(f"Dependencia ABI ausente: {name}")
            done.add(name)

    if box_frames is not None:
        from cfs_capture import Frame

        if probe not in ("box43", "box46-check", "box47-contracts") or box_frames.stat().st_size > 1024:
            raise ValueError("Entrada fuera del perfil diferencial de caja")
        data = json.loads(box_frames.read_text(encoding="utf-8"))
        if not isinstance(data, list) or not 1 <= len(data) <= 4:
            raise ValueError("Incluya entre una y cuatro respuestas de caja")
        for item in data:
            frame = Frame.decode(bytes.fromhex(item))
            function = 0x03 if probe == "box47-contracts" else 0x0A
            sizes = (4,) if probe == "box47-contracts" else (4, 6)
            if (frame.address, frame.status, frame.function) != (1, 0, function) or len(frame.payload) not in sizes:
                raise ValueError("Respuesta fuera del perfil nativo seleccionado")
        archive.add("/bench/box-frames.json", json.dumps(data).encode())
    archive.add("/bench/extras/__init__.py")
    if box_probe and probe != "box43":
        archive.add("/bench/cfs_oracle.py", (ROOT / "tools/cfs_oracle.py").read_bytes())
    if probe == "box411-control":
        archive.add("/bench/cfs_oracle_411.py", (ROOT / "tools/cfs_oracle_411.py").read_bytes())
        archive.add("/bench/cfs_followup_412.py", (ROOT / "tools/cfs_followup_412.py").read_bytes())
    guest = "klippy_boot_guest.py" if probe == KLIPPY_PROBE else "arm32_guest.py"
    archive.add("/bench/run.py", (ROOT / "tools" / guest).read_bytes())
    if probe == KLIPPY_PROBE:
        archive.add("/tmp", b"", stat.S_IFDIR | 0o700)
    archive.add("/bin/sh", b"busybox", stat.S_IFLNK | 0o777)
    archive.add("/dev/console", b"", stat.S_IFCHR | 0o600)
    archive.add("/proc", b"", stat.S_IFDIR | 0o755)
    devpts = ""
    if mcu_scenario is not None:
        archive.add("/dev/pts", b"", stat.S_IFDIR | 0o755)
        archive.add("/dev/ptmx", b"pts/ptmx", stat.S_IFLNK | 0o777)
        for relative in ("tools/klippy_mcu_guest.py", "simulator/virtual_mcu.py"):
            source = ROOT / relative
            archive.add("/bench/" + source.name, source.read_bytes())
        devpts = "/bin/busybox mount -t devpts -o ptmxmode=0666 devpts /dev/pts || exit 2\n"
    archive.add("/init", f"""#!/bin/sh
/bin/busybox mount -t proc proc /proc
{devpts}export PATH=/bin:/usr/bin
export LC_ALL=C
export HOME=/nonexistent
export PYTHONDONTWRITEBYTECODE=1
/usr/bin/python3.9 /bench/run.py {probe} {mcu_scenario or ""}
/bin/busybox poweroff -f
""".encode(), stat.S_IFREG | 0o755)
    archive.write(initramfs)
    return len(archive.entries)


def add_klippy_inputs(image, archive, add_elf):
    stock = "/usr/share/klipper/"
    conf = stock + "config/F018_CR4NU200360C20/"
    site = "/usr/lib/python3.9/site-packages/"
    packages = {"cffi", "_cffi_backend.cpython-39.so", "greenlet", "serial", "jinja2", "markupsafe",
                "numpy", "pycparser", "ply", "six.pyc", "pkg_resources"}
    for item in image:
        path = item.path
        if not item.is_file:
            continue
        if path.startswith(conf) and path.endswith(".cfg"):
            archive.add(path, item.read_bytes())
        elif path.startswith(stock + "klippy/") or (
            path.startswith(site) and path[len(site):].split("/")[0] in packages
            and "tests" not in path.split("/")
        ):
            if path.endswith(".so"):
                add_elf(path, item.read_bytes())
            elif path.endswith((".py", ".pyc", ".c", ".h", ".o", ".cfg")):
                archive.add(path, item.read_bytes())


def qemu_arguments(qemu, kernel, ram):
    verified(kernel, KERNEL_HASH)
    return [
        str(qemu.resolve()), "-machine", "virt", "-cpu", "cortex-a7", "-m", "256",
        "-nodefaults", "-no-user-config", "-nic", "none", "-display", "none",
        "-monitor", "none", "-serial", "stdio", "-no-reboot",
        "-kernel", str(kernel.resolve()), "-initrd", str(ram.resolve()),
        "-append", "console=ttyAMA0 rdinit=/init panic=-1 loglevel=6",
    ]


def run(qemu, kernel, ram, log):
    argv = qemu_arguments(qemu, kernel, ram)
    with log.open("wb") as out:
        subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, check=True, timeout=90)
    return read_result(log)


def read_result(log):
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    results = [json.loads(line.removeprefix("ARM32_RESULT ")) for line in lines if line.startswith("ARM32_RESULT ")]
    if len(results) != 1:
        raise RuntimeError(f"La VM no produjo un único resultado. Consultar {log}")
    return results[0]


if __name__ == "__main__":
    import sys

    sys.path.insert(0, str(ROOT))
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("qemu", "kernel", "rootfs", "initramfs", "log", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--firmware", choices=sorted(PROFILES), default="1.1.0.50")
    parser.add_argument("--probe", choices=("full", "phase41", STEER_PROBE, RACK_PROBE, KLIPPY_PROBE, *BOX_PROBES), default="full")
    parser.add_argument("--box-frames", type=Path, help="Muestras opcionales de estado para el banco aislado")
    parser.add_argument("--mcu-scenario", help="Escenario fijo para la MCU virtual de Klippy")
    args = parser.parse_args()
    count = build(args.rootfs, args.initramfs, args.firmware, args.probe, args.box_frames,
                  mcu_scenario=args.mcu_scenario)
    result = run(args.qemu, args.kernel, args.initramfs, args.log)
    result["initramfs_entries"] = count
    result["qemu"] = subprocess.check_output(
        [str(args.qemu.resolve()), "--version"], timeout=15, encoding="utf-8"
    ).splitlines()[0]
    result["kernel_sha256"] = KERNEL_HASH
    result["stock_firmware_profile"] = args.firmware
    result["rootfs_sha256"], result["wrapper_sha256"] = PROFILES[args.firmware]
    if args.probe in BOX_PROBES:
        result["box_wrapper_sha256"] = BOX_WRAPPER_SHA256
    if args.probe == STEER_PROBE:
        result["steer_wrapper_sha256"] = STEER_WRAPPER_SHA256
    if args.probe == RACK_PROBE:
        result["rack_wrapper_sha256"] = RACK_WRAPPER_SHA256
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
