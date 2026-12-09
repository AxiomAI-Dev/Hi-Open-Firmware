"""Selecciona el wrapper de un shim fijado dentro de un contexto local y efímero."""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sys
from types import ModuleType
from uuid import uuid4

from simulator.virtual_bus import VirtualBus

ROOT = Path(__file__).resolve().parents[1]
EXTRAS = ROOT / "upstream/hi-klipper/klippy/extras"
SHIM = EXTRAS / "serial_485.py"
SHIM_SHA256 = "24a5e82a327610b79aefec829720355b5dc35cbfbcb08f1b7683dca39efb0e92"
ORIGINAL = EXTRAS / "serial_485_wrapper.cpython-39.so"
ORIGINAL_SHA256 = "0cf42ba304861570ea3b5e5c9b05088400b2f24a595f6f6a38bc793423959806"
OPEN = ROOT / "klipper-modules/serial_485_wrapper.py"


@dataclass(frozen=True)
class MockConfig:
    bus: VirtualBus

    def get_printer(self):
        return self

    def lookup_object(self, name):
        if name != "hi_open_virtual_bus":
            raise KeyError(name)
        return self.bus


@dataclass(frozen=True)
class Selection:
    mode: str
    sha256: str
    wrapper: object | None


def read_verified(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"La fuente no coincide con la revisión fijada: {path}")
    return data


@contextmanager
def select(mode, bus=None):
    if mode == "original":
        read_verified(ORIGINAL, ORIGINAL_SHA256)
        yield Selection(mode, ORIGINAL_SHA256, None)
        return
    if mode != "open" or type(bus) is not VirtualBus:
        raise ValueError("Selección desconocida o falta un VirtualBus")
    shim = read_verified(SHIM, SHIM_SHA256)
    wrapper = OPEN.read_bytes()

    package = "_hi_open_lab_" + uuid4().hex
    python_package = ModuleType(package)
    python_package.__path__ = []
    sys.modules[package] = python_package
    opened = None
    names = [package]
    try:
        for name, path, data in (
            ("serial_485_wrapper", OPEN, wrapper),
            ("serial_485", SHIM, shim),
        ):
            qualified = f"{package}.{name}"
            module = ModuleType(qualified)
            module.__file__ = str(path)
            module.__package__ = package
            sys.modules[qualified] = module
            names.append(qualified)
            exec(compile(data, path, "exec"), module.__dict__)
        opened = module.load_config_prefix(MockConfig(bus))
        yield Selection(mode, sha256(wrapper).hexdigest(), opened)
    finally:
        try:
            if opened is not None:
                opened.close()
        finally:
            for name in reversed(names):
                sys.modules.pop(name, None)
