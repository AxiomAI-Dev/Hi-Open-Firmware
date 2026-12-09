"""Usa los decodificadores del CFS comunitario con el transporte en memoria."""
from hashlib import sha256
from pathlib import Path
from types import ModuleType

from simulator.cfs_status import FUNCTION, Profile, decode_status
from simulator.rs485_session import documented_read
from simulator.virtual_bus import VirtualBus
from tools.cfs_capture import Frame

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream/creality-cfs-klipper/src/creality_cfs.py"
SOURCE_SHA256 = "c6b7d5474c418fededb35efad3fc75e08baa96ad385bb13067c0e620355dea9e"


def _load_verified():
    data = SOURCE.read_bytes()
    if sha256(data).hexdigest() != SOURCE_SHA256:
        raise ValueError("El CFS comunitario debe coincidir con la revisión fijada")
    module = ModuleType("_hi_open_community_cfs")
    exec(compile(data, SOURCE, "exec"), module.__dict__)
    return module


def legacy_status_projection():
    """Usar el decodificador comunitario histórico sin iniciar su controlador."""
    module = _load_verified()

    def project(raw):
        profile = Profile.COMMUNITY_FOUR_BYTES
        reply = decode_status(raw, profile)
        driver = object.__new__(module.CrealityCFS)
        driver._send_command = lambda *args, **kwargs: module.parse_message(reply.raw)
        driver._note_box_status = lambda *args: None
        return driver.get_box_state(reply.address)

    return project


def connect_virtual(wrapper, *, profile=Profile.COMMUNITY_FOUR_BYTES):
    if type(wrapper.session.transport) is not VirtualBus:
        raise TypeError("La integración comunitaria requiere el medio en memoria")
    profile = Profile(profile)
    module = _load_verified()
    driver = object.__new__(module.CrealityCFS)

    def transact(addr, status, func, data=b"", timeout=None, retries=None):
        frame = Frame.from_caller(bytes([addr, len(data) + 3, status, func]) + data)
        if not documented_read(frame):
            raise NotImplementedError("El enlace virtual solo ofrece las lecturas de CFS ensayadas")
        if retries not in (None, 1):
            raise NotImplementedError("La integración virtual utiliza un solo intento")
        budget = module.CMD_TIMEOUTS[func] if timeout is None else timeout
        return wrapper.cmd_send_data_with_response(frame.caller_bytes, budget, False)

    def exchange(addr, status, func, data=b"", timeout=None, retries=None):
        raw = transact(addr, status, func, data, timeout, retries)
        if raw is None:
            return None
        if func == FUNCTION:
            decode_status(raw, Profile.COMMUNITY_FOUR_BYTES)
        return module.parse_message(raw)

    def read_g32_status(addr, timeout=None, retries=None):
        if addr != 1:
            raise ValueError("Solo se ha comprobado la dirección 1 para G32 1.5.2")
        raw = transact(addr, 0xFF, FUNCTION, timeout=timeout, retries=retries)
        return None if raw is None else decode_status(raw, profile)

    driver._send_command = exchange
    # El objeto se crea sin el constructor de Klippy. Solo salen las dos lecturas.
    state_reader = read_g32_status if profile == Profile.G32_152 else driver.get_box_state
    return state_reader, driver.get_hardware_status
