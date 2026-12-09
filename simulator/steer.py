"""Adaptador de lectura para Klippy simulado, sobre la sesión RS485 compartida."""
from simulator.cfs_controller import ReadOperation
from simulator.rs485_session import BusSession
from simulator.steer_protocol import ADDRESS, FUNCTION, POLL_INTERVAL, REQUEST, LinkHealth, decode_reply
from simulator.virtual_bus import BusState, VirtualBus


class VirtualSteer:
    def __init__(self, wrapper):
        session = wrapper.session
        if type(session) is not BusSession or type(session.transport) is not VirtualBus:
            raise TypeError("La lectura Steer exige una sesión estrictamente virtual")
        self.session = session
        self.health = LinkHealth()
        self._ack_epoch = None
        self.last_periodic_reply = None

    def read(self, timeout):
        return ReadOperation(self.session.submit(REQUEST, timeout), decode_reply)

    def subscribe(self, callback):
        """Observaciones ajenas a la consulta correlacionada."""
        if not callable(callback):
            raise TypeError("Se requiere un observador")
        return self.session.register(lambda raw, at: callback(decode_reply(raw), at),
                                     address=ADDRESS, function=FUNCTION)

    def unsubscribe(self, token):
        return self.session.unregister(token)

    def start_periodic(self, timeout):
        def completed(raw, at):
            self.health.observe(decode_reply(raw))
            self._ack_epoch = self.session.transport.epoch
            self.last_periodic_reply = raw

        return self.session.add_periodic(REQUEST, POLL_INTERVAL, timeout, completed)

    def cancel_periodic(self, token):
        return self.session.remove_periodic(token)

    def get_status(self, eventtime=None):
        return {"state": (self.session.status()["state"] == BusState.READY.value
                          and self._ack_epoch == self.session.transport.epoch and self.health.reachable),
                "enable": False}
