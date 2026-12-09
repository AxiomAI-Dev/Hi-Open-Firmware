"""Adaptador del shim de Creality, con APIs adicionales limitadas al banco virtual."""
from simulator.rs485_session import BusSession, native_table_read
from simulator.virtual_bus import VirtualBus
from tools.cfs_capture import Frame


class Serial_485_Wrapper:
    def __init__(self, config):
        bus = config.get_printer().lookup_object("hi_open_virtual_bus")
        if type(bus) is not VirtualBus:
            raise TypeError("El wrapper abierto requiere el bus virtual del banco de ensayo")
        self.session = BusSession(bus)

    def cmd_send_data_with_response(self, data_send, timeout, retry=None, *, retries_en=None):
        if retry is not None and retries_en is not None:
            raise TypeError("Indique una sola bandera de reintentos")
        flag = retry if retries_en is None else retries_en
        table_read = native_table_read(Frame.from_caller(data_send))
        if flag is not None and type(flag) is not bool:
            raise TypeError("La bandera de reintentos debe ser booleana")
        if flag is True and not table_read:
            raise NotImplementedError("El reintento del wrapper se verificó en banco solo para A3 de caja 1")
        retries = 4 if table_read and flag is not False else 0
        return self.session.query(data_send, timeout, retries=retries)

    def close(self):
        self.session.close()
