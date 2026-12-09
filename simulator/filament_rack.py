"""Consulta de rack en la sesión compartida virtual. El RX queda opaco."""
from simulator.cfs_controller import ReadOperation
from simulator.cfs_status import DecodeError
from simulator.rack_model import INITIAL_STATUS, project_status
from simulator.rs485_session import BusSession
from simulator.virtual_bus import VirtualBus

ADDRESS = 0x11
FUNCTION = 0x02
REQUEST = bytes((ADDRESS, 3, 0xFF, FUNCTION))
NATIVE_BUDGET = 0.5


def unverified_response(raw):
    raise DecodeError("rack-rfid-response-unverified", raw)


class VirtualFilamentRack:
    def __init__(self, wrapper):
        session = wrapper.session
        if type(session) is not BusSession or type(session.transport) is not VirtualBus:
            raise TypeError("La consulta del rack exige un bus estrictamente virtual")
        self.session = session
        self._address_epoch = None

    @property
    def address_ready(self):
        return self._address_epoch == self.session.transport.epoch

    def on_auto_address_start(self):
        """Registra el evento de la fixture, sin iniciar descubrimiento."""
        self._address_epoch = self.session.transport.epoch

    def read_rfid(self, timeout):
        if not self.address_ready:
            raise RuntimeError("Falta el evento virtual auto_addr:start")
        return ReadOperation(self.session.submit(REQUEST, timeout), unverified_response)

    def get_status(self, eventtime=None):
        return project_status(INITIAL_STATUS)
