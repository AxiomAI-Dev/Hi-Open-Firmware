"""Guest PTY boundary for the single F018 main-MCU link."""
from hashlib import sha256
import json
import os
import tty
from time import monotonic

from virtual_mcu import VirtualMCU

MAIN_PORT = "/dev/ttyS2"
NEXT_PORT = "/dev/ttyS3"


class GuestLink:
    def __init__(self, scenario):
        import msgproto

        with open("/bench/mcu-dictionary.z", "rb") as stream:
            blob = stream.read()
        with open("/bench/mcu-source.json", encoding="utf-8") as stream:
            source = json.load(stream)
        self.master, self.slave = os.openpty()
        self.device = os.ttyname(self.slave)
        if not self.device.startswith("/dev/pts/") or not self.device.rsplit("/", 1)[1].isdigit():
            self.close()
            raise RuntimeError("Expected a guest devpts slave")
        tty.setraw(self.slave)
        os.set_blocking(self.master, False)
        self.model = VirtualMCU(msgproto, blob, source, monotonic, scenario)
        self.generation = 0

    def install(self, engine, serial, mcu, emit):
        self.engine = engine
        original = serial.Serial.open
        link = self

        def stop(now):
            emit("stage", "mcu-probe-stop")
            engine.end()

        def open_port(port):
            if port.port != MAIN_PORT:
                try:
                    return original(port)
                except OSError:
                    if port.port == NEXT_PORT:
                        engine.register_callback(stop, engine.monotonic() + .5)
                    raise
            link.generation += 1
            link.model.open()
            emit("stage", "mcu-main-guest-pty")
            port.port = link.device
            return original(port)

        serial.Serial.open = open_port
        identify = mcu.MCU._mcu_identify

        def observe(mcu_self):
            initial = mcu_self._serial
            if mcu_self._serialport == MAIN_PORT:
                start = initial._start_session

                def observed_start(*args, **kwargs):
                    result = start(*args, **kwargs)
                    if result:
                        parsed = initial.get_msgparser()
                        version, _ = parsed.get_version_info()
                        digest = sha256(parsed.get_raw_data_dictionary()).hexdigest()
                        emit("stage", "mcu-main-dictionary-accepted", version=version, sha256=digest,
                             official_match=digest == link.model.source["json_sha256"])
                    else:
                        emit("stage", "mcu-main-session-timeout")
                        engine.register_callback(stop)
                    return result

                initial._start_session = observed_start
            result = identify(mcu_self)
            if mcu_self._serialport == MAIN_PORT:
                emit("stage", "mcu-main-identify-returned")
                if link.model.scenario == "shutdown":
                    def signal(now):
                        link.write(link.model.shutdown())

                    engine.register_callback(signal, engine.monotonic() + .05)
            return result

        mcu.MCU._mcu_identify = observe
        engine.register_fd(self.master, self.receive)

    def write(self, packets):
        if packets:
            size = os.write(self.master, packets)
            self.model.log("wire-write", raw=packets[:size].hex())
            if size != len(packets):
                raise OSError("Incomplete guest PTY write")

    def receive(self, now):
        try:
            data = os.read(self.master, 1024)
        except BlockingIOError:
            return
        packets = self.model.receive(data)
        if self.model.scenario != "delay" or not packets:
            self.write(packets)
            return
        self.model.log("fault", reason="delay", seconds=.025)
        generation = self.generation

        def delayed(now):
            if self.generation == generation:
                self.write(packets)

        self.engine.register_callback(delayed, now + .025)

    def close(self):
        os.close(self.master)
        os.close(self.slave)
