"""Reproducción pasiva de RX de un registro Klippy, sin asociarlos a TX."""
from datetime import datetime

from simulator.cfs_status import FUNCTION, Profile, decode_status
from simulator.virtual_bus import Arrival, VirtualBus
from tools.cfs_capture import Frame


def recorded_arrivals(records):
    """Interpolación nula. Solo RX con reloj válido, en orden de registro."""
    origin = None
    previous = None
    for item in records:
        if item["direction"] != "rx" or not item["time_local"]:
            continue
        timestamp = datetime.strptime(item["time_local"], "%Y-%m-%d %H:%M:%S,%f")
        if previous is not None and timestamp < previous:
            raise ValueError("Separe los tramos donde el reloj del registro retrocede")
        if origin is None:
            origin = timestamp
        previous = timestamp
        frame = Frame.decode(bytes.fromhex(item["rx_frame"]))
        yield Arrival((timestamp - origin).total_seconds(), frame.raw)


def passive_replay(records):
    """Devuelve el medio y el último instante relativo del tramo."""
    bus = VirtualBus()
    until = 0.
    for arrival in recorded_arrivals(records):
        bus.inject(arrival)
        until = arrival.delay
    return bus, until

def recorded_box_status(records, profile):
    """Reproducir observaciones CFS con sus tiempos, sin inferir respuestas a TX."""
    profile = Profile(profile)
    addresses = (1,) if profile == Profile.G32_152 else range(1, 5)
    for arrival in recorded_arrivals(records):
        if arrival.raw[1] in addresses and arrival.raw[4] == FUNCTION:
            yield arrival.delay, decode_status(arrival.raw, profile)
