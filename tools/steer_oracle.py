"""Sonda del ELF Steer .79 con reloj y transporte simulados."""
import inspect
import json
import logging
from types import SimpleNamespace


class ProbeLimit(RuntimeError):
    pass


def outcome(action):
    try:
        return {"return": action()}
    except Exception as error:
        return {"exception": type(error).__name__}


def response(status, address=0x41, function=0x0A, payload=b""):
    body = bytes((3 + len(payload), status, function)) + payload
    crc = 0
    for byte in body:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (7 if crc & 128 else 0)) & 255
    return bytes((0xF7, address)) + body + bytes((crc,))


class Fixture:
    def __init__(self, module, replies=()):
        self.now = 0.
        self.transport_latency = 0.
        self.replies = list(replies)
        self.events = {}
        self.commands = {}
        self.callbacks = []
        self.calls = []
        self.lookups = []
        self.remaining_ticks = 0
        self.history = []
        self.gcode = SimpleNamespace(register_command=lambda name, fn: self.commands.update({name: fn}))
        self.serial = SimpleNamespace(cmd_send_data_with_response=self.exchange)
        self.wrapper = module.SteerWrapper(SimpleNamespace(get_printer=lambda: self))

    def register_event_handler(self, event, cb):
        self.events.setdefault(event, []).append(cb)

    def emit(self, name):
        for callback in self.events[name]:
            callback()

    def lookup_object(self, name):
        self.lookups.append(name)
        return {"gcode": self.gcode, "webhooks": object(), "toolhead": object(),
                "serial_485 serial485": self.serial, "print_stats": SimpleNamespace(state="standby")}[name]

    def get_reactor(self):
        return self

    def register_callback(self, cb):
        self.callbacks.append(cb)

    def monotonic(self):
        return self.now

    def pause(self, until):
        self.history.append({"now": self.now, "until": until, "status": self.wrapper.get_status(self.now)})
        self.now = until
        self.remaining_ticks -= 1
        return until

    def is_shutdown(self):
        return self.remaining_ticks <= 0

    def exchange(self, request, budget, *args, **kwargs):
        self.calls.append({"request": request.hex(), "budget": budget, "args": args, "kwargs": kwargs})
        if len(self.calls) > 12:
            raise ProbeLimit("tope sintético")
        self.now += self.transport_latency
        reply = self.replies.pop(0) if self.replies else None
        if isinstance(reply, Exception):
            raise reply
        return reply


def probe(module):
    logging.disable(logging.CRITICAL)
    apis = {cls.__name__: {name: str(inspect.signature(getattr(cls, name)))
                          for name in dir(cls) if not name.startswith("__") and callable(getattr(cls, name))}
            for cls in (module.State, module.Service, module.SteerWrapper)}
    lifecycle = Fixture(module)
    initial = lifecycle.wrapper.get_status(0.)
    lifecycle.emit("klippy:ready")
    callback_names = [callback.__name__ for callback in lifecycle.callbacks]
    lifecycle.emit("klippy:shutdown")

    clean = response(0)
    scenarios = {
        "ack": [clean], "payload": [response(0, payload=b"\x12\x34")],
        "none": [None], "params": [response(1)], "crc": [response(2)] * 12,
        "crc-then-ok": [response(2), clean], "state": [response(3)] * 12,
        "unknown": [response(255)] * 12, "short": [b"\xf7\x41\x03"],
        "wrong-address": [response(0, address=1)], "wrong-function": [response(0, function=3)],
        "bad-wire-crc": [clean[:-1] + bytes((clean[-1] ^ 1,))], "exception": [TimeoutError("sintético")],
    }
    results = []
    for name, data in scenarios.items():
        fixture = Fixture(module, data)
        fixture.emit("klippy:ready")
        result = outcome(lambda: fixture.wrapper.service.communication_get_state(0x41))
        results.append({"case": name, "calls": fixture.calls, **result})

    cmd = []
    for address in (0, 0x41, 1, -1, 256):
        fixture = Fixture(module, [clean])
        fixture.emit("klippy:ready")
        arguments = []

        def get_int(name, default):
            arguments.append([name, default])
            return address

        cmd.append({"address": address, "arguments": arguments, "calls": fixture.calls,
                    **outcome(lambda: fixture.commands["STEER_GET_STATE"](SimpleNamespace(get_int=get_int)))})

    heart = []
    for name, data in (("miss-after-ack", [clean] + [None] * 6),
                       ("reject-after-ack", [clean] + [None] * 4 + [response(1), None]),
                       ("ack-after-misses", [None] * 5 + [clean]),
                       ("latency", [clean, clean])):
        fixture = Fixture(module, data)
        fixture.remaining_ticks = len(data)
        fixture.transport_latency = .125 if name == 'latency' else 0.
        fixture.emit("klippy:ready")
        result = outcome(lambda: fixture.callbacks[0](0.))
        heart.append({"case": name, "periods": fixture.history, "calls": fixture.calls, **result})
    parser_rows = []
    for status in (0, 1, 2, 3, 255):
        raw = response(status, payload=bytes((0x12, 0x34)))
        parser_rows.append({"status": status, "response": raw.hex(),
                            **outcome(lambda: lifecycle.wrapper.service.ret_parse_process(
                                bytes.fromhex("4103ff0a"), raw))})
    lifecycle.wrapper.service.enable_heart_process()
    enabled = lifecycle.wrapper.get_status(0.)["enable"]
    lifecycle.wrapper.service.disable_heart_process()
    disabled = lifecycle.wrapper.get_status(0.)["enable"]
    return {"enable_flags": [enabled, disabled], "parser": parser_rows, "api": apis, "initial": initial, "events": sorted(lifecycle.events),
            "callbacks": callback_names, "commands": sorted(lifecycle.commands), "lookups": lifecycle.lookups,
            "shutdown_flag": lifecycle.wrapper.service.is_shutdown,
            "reads": results, "cmd_get_state": cmd, "heart": heart}
