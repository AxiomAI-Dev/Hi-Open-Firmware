"""Sonda de contrato ejecutada exclusivamente en la VM de laboratorio."""
import inspect
import json
import os
import sys
import traceback
from threading import RLock
from types import ModuleType, SimpleNamespace

EVENTS = []


class Completion:
    def __init__(self, reactor):
        self.value = None
        self.reactor = reactor

    def complete(self, result=None):
        EVENTS.append(("complete", type(result).__name__))
        self.value = result

    def wait(self, deadline=None, **kwargs):
        EVENTS.append(("wait", deadline))
        if deadline is None and self.reactor.drive and not self.reactor.pumping:
            self.reactor.pumping = True
            try:
                self.reactor.timer(self.reactor.now)
            finally:
                self.reactor.pumping = False
        if self.value is None and deadline is not None:
            self.reactor.now = max(self.reactor.now, deadline)
        return self.value


class MockReactor:
    NEVER = 1e30
    NOW = 0

    def __init__(self):
        self.now = 0.0
        self.drive = False
        self.pumping = False
        self.timer = None

    def monotonic(self):
        return self.now

    def completion(self):
        EVENTS.append(("completion",))
        return Completion(self)

    def async_complete(self, completion, result):
        completion.complete(result)

    def pause(self, waketime):
        EVENTS.append(("pause", waketime))
        self.now = max(self.now, waketime)
        return self.now

    def mutex(self):
        return RLock()

    def register_timer(self, callback, waketime=None):
        EVENTS.append(("timer", callback.__name__, waketime))
        if callback.__name__ == "send_queue_process":
            self.timer = callback
        return callback

    def unregister_timer(self, timer):
        EVENTS.append(("unregister_timer", timer.__name__))

    def update_timer(self, timer, waketime):
        EVENTS.append(("update_timer", timer.__name__, waketime))


class MockConfig:
    def __init__(self):
        self.reactor = MockReactor()

    def get_printer(self):
        return self

    def get_reactor(self):
        return self.reactor

    def get_name(self):
        return "serial_485 serial485"

    def add_object(self, name, obj):
        EVENTS.append(("object", name, type(obj).__name__))

    def register_event_handler(self, name, method):
        EVENTS.append(("event", name, method.__name__))

    def lookup_object(self, name):
        EVENTS.append(("lookup", name))
        if name != "gcode":
            raise KeyError(name)
        return self

    def register_command(self, name, method, **kwargs):
        EVENTS.append(("command", name, method.__name__))

    def get(self, name, default=None, **kwargs):
        EVENTS.append(("get", name, default))
        return "virtual-port" if name == "serial" else default

    def getint(self, name, default=None, **kwargs):
        EVENTS.append(("getint", name, default))
        return 230400 if name == "baud" else default

    def getfloat(self, name, default=None, **kwargs):
        EVENTS.append(("getfloat", name, default))
        return default

    def getboolean(self, name, default=None, **kwargs):
        return default

    def error(self, text):
        return ValueError(text)


class FakeFFI:
    NULL = None
    respond = None
    incoming = None

    def new(self, ctype):
        EVENTS.append(("ffi.new", ctype))
        return SimpleNamespace()

    def serial_485_queue_send(self, queue, command, length):
        EVENTS.append(("wire", bytes(command[:length]).hex()))
        if self.respond is not None:
            self.respond()

    def serial_485_queue_pull(self, queue, message):
        packet, self.incoming = self.incoming, None
        message.len = -1 if packet is None else len(packet)
        if packet is not None:
            message.msg = packet
            EVENTS.append(("ingress", packet.hex()))

    def buffer(self, data, length):
        return memoryview(data)[:length]

    def serial_485_queue_exit(self, queue):
        EVENTS.append(("queue_exit",))

    def serial_485_queue_free(self, queue):
        EVENTS.append(("queue_free",))

    def gc(self, obj, destroy):
        return obj


def forbidden(*args, **kwargs):
    raise RuntimeError("physical I/O absent in lab")


def stub(name, **attrs):
    module = ModuleType(name)
    vars(module).update(attrs)
    sys.modules[name] = module
    return module


def record(call):
    try:
        output = call()
    except Exception as exc:
        return {"exception": type(exc).__name__, "detail": str(exc)}
    if isinstance(output, bytes):
        output = {"hex": output.hex()}
    return {"return": output}


QUERY = bytes.fromhex("010300a3")
REPLY = bytes.fromhex("f7011100a301004f4930201030330e4734383767")


def scenario(cls, data, response, retries=False, disconnect=False):
    mark = len(EVENTS)
    config = MockConfig()
    wrapper = cls(config)
    config.reactor.drive = True
    handler = wrapper._serial
    handler.serialqueue = 1

    def ingress():
        keys = sorted(repr(key) for key in handler.pending_notifications)
        EVENTS.append(("pending_keys", keys))
        if disconnect:
            wrapper._disconnect()
        if response is not None:
            handler.ffi_lib.incoming = response
            handler._bg_thread()

    handler.ffi_lib.respond = ingress
    args = (data, 0.05) if retries is None else (data, 0.05, retries)
    result = record(lambda: wrapper.cmd_send_data_with_response(*args))
    queue_length = len(wrapper.send_list)
    release = record(wrapper._disconnect)
    return {"result": result, "queue_length": queue_length, "release": release, "events": EVENTS[mark:]}


def callbacks_scenario(cls):
    wrapper = cls(MockConfig())
    handler = wrapper._serial
    handler.serialqueue = 1
    called = []

    def capture(name):
        def callback(*args):
            values = []
            for arg in args:
                if isinstance(arg, dict):
                    values.append({key: value.hex() if isinstance(value, bytes) else value for key, value in arg.items()})
                else:
                    values.append(repr(arg))
            called.append((name, values))
        return callback

    a = ("#addr_1", "#cmd_163")
    registrations = [
        record(lambda: wrapper.register_response(capture("first"), *a)),
        record(lambda: wrapper.register_response(capture("second"), *a)),
    ]
    keys = sorted(repr(key) for key in handler.handlers)
    handler.ffi_lib.incoming = REPLY
    receive = record(handler._bg_thread)
    removed = record(lambda: wrapper.register_response(None, *a))
    handler.ffi_lib.incoming = REPLY
    receive_after_removal = record(handler._bg_thread)
    wrapper._disconnect()
    return {"register": registrations, "handler_keys": keys, "calls": called, "remove": removed,
            "ingress": receive, "ingress_after_remove": receive_after_removal}


def send_command_scenario(cls):
    mark = len(EVENTS)
    wrapper = cls(MockConfig())
    wrapper._serial.serialqueue = 1

    class Parameters(dict):
        def __getitem__(self, key):
            EVENTS.append(("gcmd.key", key))
            return "010300a3"

        def get(self, key, default=None):
            EVENTS.append(("gcmd.key", key))
            return "010300a3"

    class Gcmd:
        def get_command_parameters(self):
            return Parameters(DATA="010300a3", STR="010300a3", S="010300a3")

        def get(self, key, *args, **kwargs):
            EVENTS.append(("gcmd.get", key))
            return "010300a3"

    result = record(lambda: wrapper.cmd_485_send_data(Gcmd()))
    wrapper._disconnect()
    return {"result": result, "events": EVENTS[mark:]}


def queue_scenario(cls):
    wrapper = cls(MockConfig())
    args = (QUERY, 0.05, "#addr_1", "#cmd_163", False)
    first = record(lambda: wrapper.add_send_data(*args))
    before = len(wrapper.send_list)
    again = record(lambda: wrapper.add_send_data(*args))
    duplicate = len(wrapper.send_list)
    removed = record(lambda: wrapper.remove_send_data(args))
    after = len(wrapper.send_list)
    return {"returns": [first, again, removed], "lengths": [before, duplicate, after]}


def phase4_probe(cls):
    callback_routes = {}
    for key in ((1, 0xA3), ("#addr_1", "#cmd_163")):
        wrapper = cls(MockConfig())
        handler = wrapper._serial
        handler.serialqueue = 1
        hits, lookups = [], []

        class Observe(dict):
            def get(self, route, *args):
                lookups.append(repr(route))
                return super().get(route, *args)

            def __getitem__(self, route):
                lookups.append(repr(route))
                return super().__getitem__(route)

        handler.handlers = Observe(handler.handlers)
        wrapper.register_response(lambda *args: hits.append([type(v).__name__ for v in args]), *key)
        stored = sorted(repr(index) for index in handler.handlers)
        handler.ffi_lib.incoming = REPLY
        incoming = record(handler._bg_thread)
        wrapper.register_response(None, *key)
        wrapper._disconnect()
        callback_routes[repr(key)] = {"stored": stored, "lookups": lookups, "hits": hits, "ingress": incoming}

    mark = len(EVENTS)
    config = MockConfig()
    wrapper = cls(config)
    wrapper._serial.serialqueue = 1
    a3 = (QUERY, 0.05, "#addr_1", "#cmd_163", False)
    poll = (bytes.fromhex("0103ff0a"), 0.05, "#addr_1", "#cmd_10", False)
    for entry in (a3, poll, a3):
        wrapper.add_send_data(*entry)
    wrapper.remove_send_data(a3)
    before = len(wrapper.send_list)
    first = record(lambda: wrapper.send_queue_process(config.reactor.monotonic()))
    after = len(wrapper.send_list)
    second = record(lambda: wrapper.send_queue_process(config.reactor.monotonic()))
    release = record(wrapper._disconnect)

    mark_valid = len(EVENTS)
    config = MockConfig()
    wrapper = cls(config)
    handler = wrapper._serial
    handler.serialqueue = 1
    poll_body = bytes.fromhex("0103ff0a")
    poll_reply = bytes.fromhex("f70107000a17290000b2")
    # Con el reloj mock detenido, el llamador real puede registrar ambos waiters.
    queued_calls = [
        record(lambda: wrapper.cmd_send_data_with_response(QUERY, 0.05, False)),
        record(lambda: wrapper.cmd_send_data_with_response(poll_body, 0.05, False)),
    ]
    count = len(wrapper.send_list)

    def reply_to_waiter():
        latest = next(x[1] for x in reversed(EVENTS) if x[0] == "wire")
        handler.ffi_lib.incoming = {QUERY.hex(): REPLY, poll_body.hex(): poll_reply}[latest]
        handler._bg_thread()

    handler.ffi_lib.respond = reply_to_waiter
    valid_first = record(lambda: wrapper.send_queue_process(config.reactor.monotonic()))
    valid_after_first = len(wrapper.send_list)
    valid_second = record(lambda: wrapper.send_queue_process(config.reactor.monotonic()))
    valid_after_second = len(wrapper.send_list)
    wrapper._disconnect()
    return {
        "callbacks": callback_routes,
        "queue_with_waiters": {"calls": queued_calls, "lengths": [count, valid_after_first, valid_after_second],
                               "first_tick": valid_first, "second_tick": valid_second, "events": EVENTS[mark_valid:]},
        "queue": {"lengths": [before, after, len(wrapper.send_list)], "first_tick": first,
                  "second_tick": second, "release": release,
                  "events": EVENTS[mark:mark_valid]},
    }


def phase41_probe(cls):
    mark = len(EVENTS)
    config = MockConfig()
    wrapper = cls(config)
    handler = wrapper._serial
    handler.serialqueue = 1

    # Sustituye la única apertura de puerto para ensayar el enlace del ciclo de vida.
    def connect_virtual(*args, **kwargs):
        EVENTS.append(("virtual-connect", len(args), sorted(kwargs)))
        handler.serialqueue = 1

    handler.connect_uart = connect_virtual
    connect = record(wrapper._connect)
    initial_keys = sorted(repr(key) for key in handler.handlers)

    def pack(params):
        if isinstance(params, dict):
            return {key: value.hex() if isinstance(value, bytes) else value for key, value in params.items()}
        return params.hex() if isinstance(params, bytes) else repr(params)

    hits = []

    class ParserTrace:
        def __init__(self, parser):
            self.parser = parser

        def __getattr__(self, name):
            method = getattr(self.parser, name)
            if not callable(method):
                return method

            def call(*args, **kwargs):
                result = method(*args, **kwargs)
                EVENTS.append(("parser", name, result if isinstance(result, (bool, int)) else pack(result)))
                return result

            return call

    handler.msgparser = ParserTrace(handler.msgparser)
    keys = ((1, 163), ("#addr_1", "#cmd_163"))
    callback = lambda params: hits.append(pack(params))
    regs = [record(lambda: wrapper.register_response(callback, *key)) for key in keys]
    handler.ffi_lib.incoming = REPLY
    unsolicited = record(handler._bg_thread)
    last_params = {"after_ingress": pack(wrapper.last_params)}
    direct = record(lambda: wrapper.handle_callback({"#addr": 1, "#cmd": 163, "#msg": REPLY}))
    last_params["after_direct"] = pack(wrapper.last_params)
    removes = [record(lambda: wrapper.register_response(None, *key)) for key in keys]

    # Tick del temporizador registrado, más cancelación de una entrada antes del primer envío.
    times = (0., 0.01, 1., 5.)
    ticks = []
    entry = (bytes.fromhex("0103ff0a"), 0.05, "#addr_1", "#cmd_10", False)
    wrapper.add_send_data(*entry)
    lengths = [len(wrapper.send_list)]
    wrapper.remove_send_data(entry)
    lengths.append(len(wrapper.send_list))
    for eventtime in times:
        config.reactor.now = eventtime
        ticks.append(record(lambda: config.reactor.timer(eventtime)))
    release = record(wrapper._disconnect)
    return {"connect": connect, "initial_keys": initial_keys, "register": regs,
            "unsolicited": unsolicited, "direct": direct, "hits": hits,
            "last_params": last_params, "remove": removes, "cancel_lengths": lengths,
            "times": times, "ticks": ticks, "release": release, "events": EVENTS[mark:]}


def box43_probe():
    import extras.box_wrapper as box

    classes = {}
    for name in ("ParseData", "BoxAction", "MultiColorMeterialBoxWrapper"):
        cls = getattr(box, name, None)
        if cls is not None:
            classes[name] = {
                method: record(lambda value=value: str(inspect.signature(value)))
                for method, value in vars(cls).items() if callable(value) and not method.startswith("__")
            }
    def packet(data, status=0):
        body = bytes([len(data) + 3, status, 0x0A]) + data
        crc = 0
        for value in body:
            crc ^= value
            for _ in range(8):
                crc = ((crc << 1) ^ (7 if crc & 128 else 0)) & 255
        return bytes([0xF7, 1]) + body + bytes([crc])

    body = bytes((0x1A, 0x22, 0, 0))
    frames = {"synthetic4": packet(body), "synthetic6": packet(body + b"\x05\x06"),
              "synthetic_error": packet(body, status=1), "short": b"\xf7\x01"}
    frames.update({f"synthetic_tail{i}": packet(body + tail)
                   for i, tail in enumerate((bytes(2), bytes((1, 0)), bytes((0, 1))))})
    baseline = body + bytes(2)
    for position in range(len(baseline)):
        varied = bytearray(baseline)
        varied[position] ^= 0x55
        frames[f"synthetic_byte{position + 1}"] = packet(bytes(varied))
    if os.path.exists("/bench/box-frames.json"):
        with open("/bench/box-frames.json") as stream:
            frames.update({f"private_{idx}": bytes.fromhex(raw) for idx, raw in enumerate(json.load(stream))})
    request = bytes.fromhex("0103ff0a")
    calls = {}
    for name, raw in frames.items():
        action = box.BoxAction.__new__(box.BoxAction)
        action.parse = box.ParseData()
        state_access = []

        class StateTrace:
            def modify_Tn_data(self, *args, **kwargs):
                state_access.append(("modify_Tn_data", repr(args) if name.startswith("synthetic") else (
                    tuple(type(value).__name__ for value in args)), sorted(kwargs)))

            def __getattr__(self, field):
                state_access.append(("read_missing", field))
                raise AttributeError(field)

            def __setattr__(self, field, value):
                state_access.append(("write", field, type(value).__name__))
                super().__setattr__(field, value)

        action.box_state = StateTrace()
        updates = []
        action.update_state_process = lambda addr, data: updates.append((type(addr).__name__, len(data)))
        calls[name] = {
            "ret_parse_process": record(lambda: action.ret_parse_process(request, raw)),
            "process_msg": record(lambda: action.process_msg(request, raw)),
            "state_update_hooks": updates,
            "state_access": state_access,
        }
    return {"api": classes, "cases": calls}


def main():
    result = {
        "machine": os.uname().machine,
        "python": ".".join(map(str, sys.version_info[:3])),
        "kernel": os.uname().release,
        "interfaces": [line.split(":")[0].strip() for line in open("/proc/net/dev") if ":" in line],
    }
    if result["interfaces"] != ["lo"]:
        raise RuntimeError("La VM de laboratorio solo debe tener loopback")
    try:
        stub("serial", Serial=forbidden, SerialException=OSError)
        helper = stub("chelper", get_ffi=lambda: (FakeFFI(), FakeFFI()))
        sys.modules["extras.chelper"] = helper
        if sys.argv[1:] in (["box46-dev"], ["box46-check"]):
            import extras.box_wrapper as box
            from cfs_oracle import native_cases
            result["box46"] = native_cases(box, validation=sys.argv[1] == "box46-check")
            print("ARM32_RESULT " + json.dumps(result), flush=True)
            return
        if sys.argv[1:] == ["box47-contracts"]:
            import extras.box_wrapper as box
            from cfs_oracle import native_read_contracts
            result["box47"] = native_read_contracts(box)
            print("ARM32_RESULT " + json.dumps(result), flush=True)
            return
        if sys.argv[1:] == ["rack413-read"]:
            import extras.filament_rack_wrapper as rack
            from rack_oracle import probe
            result["rack413"] = probe(rack)
            print("ARM32_RESULT " + json.dumps(result), flush=True)
            return
        if sys.argv[1:] == ["steer412-read"]:
            import extras.steer_wrapper as steer
            from steer_oracle import probe
            result["steer412"] = probe(steer)
            print("ARM32_RESULT " + json.dumps(result), flush=True)
            return
        if sys.argv[1:] == ["box411-control"]:
            import extras.box_wrapper as box
            from cfs_oracle_411 import actuation
            result["box411"] = actuation(box)
            print("ARM32_RESULT " + json.dumps(result), flush=True)
            return
        if sys.argv[1:] == ["box49-actuation"]:
            import extras.box_wrapper as box
            from cfs_oracle import native_actuation_contracts
            result["box49"] = native_actuation_contracts(box)
            print("ARM32_RESULT " + json.dumps(result), flush=True)
            return
        if sys.argv[1:] == ["box48-rfid"]:
            import extras.box_wrapper as box
            from cfs_oracle import native_rfid_contract
            result["box48"] = native_rfid_contract(box)
            print("ARM32_RESULT " + json.dumps(result), flush=True)
            return
        if sys.argv[1:] == ["box43"]:
            result["box43"] = box43_probe()
            print("ARM32_RESULT " + json.dumps(result), flush=True)
            return
        path = __import__("extras.serial_485_wrapper", fromlist=["Serial_485_Wrapper"])
        cls = path.Serial_485_Wrapper
        result["imported"] = True
        if sys.argv[1:] == ["phase41"]:
            result["phase41"] = phase41_probe(cls)
            print("ARM32_RESULT " + json.dumps(result), flush=True)
            return
        methods = {}
        for name in ("cmd_send_data_with_response", "cmd_485_send_data", "register_response",
                     "add_send_data", "remove_send_data", "send_queue_process", "_shutdown", "_disconnect"):
            value = getattr(cls, name, None)
            if value is not None:
                methods[name] = record(lambda value=value: str(inspect.signature(value)))
        result["methods"] = methods
        try:
            wrapper = cls(MockConfig())
        except Exception as exc:
            result["construction"] = {"exception": type(exc).__name__, "detail": str(exc)}
            result["trace"] = traceback.format_exc(limit=3)
        else:
            result["construction"] = {"status": "ok"}
            result["instance_fields"] = sorted(vars(wrapper))
            result["handler_fields"] = sorted(vars(wrapper._serial))
            result["handler_methods"] = {
                name: record(lambda member=member: str(inspect.signature(member)))
                for name in ("raw_send", "raw_send_wait_ack", "register_response", "connect_uart", "disconnect")
                if (member := getattr(path.Serialhdl_485, name, None)) is not None
            }
            result["calls"] = {
                "query_public_shape": record(lambda: wrapper.cmd_send_data_with_response(bytes.fromhex("010300a3"), 0.05, False)),
                "query_two_args": record(lambda: wrapper.cmd_send_data_with_response(bytes.fromhex("010300a3"), 0.05)),
                "query_no_args": record(lambda: wrapper.cmd_send_data_with_response()),
                "send_no_args": record(lambda: wrapper.cmd_485_send_data()),
                "register_no_args": record(lambda: wrapper.register_response()),
                "add_no_args": record(lambda: wrapper.add_send_data()),
                "remove_no_args": record(lambda: wrapper.remove_send_data()),
                "register_pair": record(lambda: wrapper.register_response(lambda *args: None, 1, 0xA3)),
                "add_one": record(lambda: wrapper.add_send_data(bytes.fromhex("010300a3"))),
                "remove_one": record(lambda: wrapper.remove_send_data(bytes.fromhex("010300a3"))),
                "shutdown": record(wrapper._shutdown),
                "disconnect": record(wrapper._disconnect),
            }
            result["queue_after_calls"] = repr(wrapper.send_list)
            result["callbacks"] = callbacks_scenario(cls)
            result["phase4"] = phase4_probe(cls)
            result["queue_probe"] = queue_scenario(cls)
            result["gcode_send"] = send_command_scenario(cls)
            result["scenarios"] = {
                "a3_reply": scenario(cls, QUERY, REPLY),
                "cfs_state_0a": scenario(cls, bytes.fromhex("0103ff0a"), bytes.fromhex("f70107000a17290000b2")),
                "cfs_hardware_08": scenario(cls, bytes.fromhex("0104ff0801"), bytes.fromhex("f70104000802fe")),
                "a3_timeout": scenario(cls, QUERY, None),
                "a3_default_retry": scenario(cls, QUERY, None, retries=None),
                "invalid_length": scenario(cls, bytes.fromhex("010900a3"), None),
                "disconnect_pending": scenario(cls, QUERY, None, disconnect=True),
            }
    except Exception as exc:
        result["error"] = {"exception": type(exc).__name__, "detail": str(exc)}
        result["trace"] = traceback.format_exc(limit=3)
    result["mock_events"] = EVENTS
    print("ARM32_RESULT " + json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
