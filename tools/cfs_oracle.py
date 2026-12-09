"""Prueba aislada del parser nativo de caja en el huésped ARM32."""
import json
import logging
import os
import random
from types import SimpleNamespace

REQUEST = bytes.fromhex("0103ff0a")
BASE = bytes((26, 34, 0, 0, 0, 0))


def packet(payload, status=0, function=10):
    body = bytes((len(payload) + 3, status, function)) + payload
    crc = 0
    for value in body:
        crc ^= value
        for _ in range(8):
            crc = ((crc << 1) ^ (7 if crc & 128 else 0)) & 255
    return b"\xf7\x01" + body + bytes((crc,))


def synthetic_cases(validation):
    if validation:
        rng = random.Random(460079)
        for index in range(128):
            payload = bytes(rng.randrange(256) for _ in range(6))
            yield "heldout-%03d" % index, packet(payload)
        for index, value in enumerate((0, 1, 3, 255, 0, 15, 0)):
            yield "sequence-%02d" % index, packet(BASE[:5] + bytes((value,)))
        yield "heldout-event-with-telemetry", packet(bytes((26, 34, 255, 2, 255, 255)), 0x30)
        yield "heldout-error-short", packet(b"", 1)
        yield "heldout-unknown-error", packet(bytes(6), 0xFF)
        yield "heldout-too-long", packet(BASE + b"\x01")
        return

    for position in range(len(BASE)):
        for value in range(256):
            mutated = BASE[:position] + bytes((value,)) + BASE[position + 1:]
            yield "byte%d-%03d" % (position + 1, value), packet(mutated)
    for size in range(13):
        yield "length-%02d" % size, packet((BASE * 2)[:size])
    for status in range(256):
        yield "status-%03d" % status, packet(BASE, status)
    raw = packet(BASE)
    yield "bad-crc", raw[:-1] + bytes((raw[-1] ^ 1,))
    yield "bad-header", b"\x00" + raw[1:]
    yield "short-frame", raw[:2]


class StateProbe:
    def __init__(self, trace, state):
        self.trace = trace
        self.state = state

    def modify_Tn_data(self, addr, value, field):
        self.trace.append((addr, field, value))
        self.state[addr, field] = value

    def get_Tn_data(self, addr, field):
        return self.state.get((addr, field))

    def __getattr__(self, name):
        self.trace.append(("missing-state", name))
        raise AttributeError(name)


class GcodeProbe:
    def __init__(self, trace):
        self.trace = trace

    def respond_info(self, *args, **kwargs):
        self.trace.append("respond_info")

    def __getattr__(self, name):
        self.trace.append(name)
        raise AttributeError(name)


class ReactorProbe:
    def __init__(self, trace):
        self.trace = trace

    def register_callback(self, callback, *args, **kwargs):
        self.trace.append(("register_callback", getattr(callback, "__name__", type(callback).__name__)))

    def register_async_callback(self, callback, *args, **kwargs):
        self.trace.append(("register_async_callback", getattr(callback, "__name__", type(callback).__name__)))

    def __getattr__(self, name):
        self.trace.append(("missing-reactor", name))
        raise AttributeError(name)


def native_cases(box, validation=False):
    logging.disable(logging.CRITICAL)
    fixtures = list(synthetic_cases(validation))
    if validation and os.path.exists("/bench/box-frames.json"):
        with open("/bench/box-frames.json") as stream:
            fixtures.extend(("private-%d" % i, bytes.fromhex(raw)) for i, raw in enumerate(json.load(stream)))
    sequence_state = {}
    sequence_action = box.BoxAction.__new__(box.BoxAction)
    sequence_action.parse = box.ParseData()
    rows = []
    for name, raw in fixtures:
        box_state = sequence_state if name.startswith("sequence-") else {}
        writes, gcode, updates, reactor, errors = [], [], [], [], []
        if name.startswith("sequence-"):
            action = sequence_action
        else:
            action = box.BoxAction.__new__(box.BoxAction)
            action.parse = box.ParseData()
        action.reactor = ReactorProbe(reactor)
        action.print_stats = SimpleNamespace(state="standby")
        action.box_save = SimpleNamespace()
        if callable(getattr(box, "error", None)):
            def record_error(*args, **kwargs):
                errors.append({"args": [str(a) if isinstance(a, (int, str)) else type(a).__name__
                                        for a in args], "kwargs": sorted(kwargs)})
            box.error = record_error
        action.box_state = StateProbe(writes, box_state)
        action.gcode = GcodeProbe(gcode)
        action.update_state_process = lambda addr, data: updates.append((addr, len(data)))
        try:
            result = action.ret_parse_process(REQUEST, raw)
        except Exception as error:
            outcome = {"exception": type(error).__name__, "detail": str(error)}
        else:
            outcome = {"return": result}
        rows.append({"case": name, "raw": raw.hex(), "outcome": outcome,
                     "writes": writes, "gcode": gcode, "reactor": reactor, "errors": errors, "update_hooks": updates})
    action = box.BoxAction.__new__(box.BoxAction)
    requests = []
    action.parse = box.ParseData()

    def mock_send(*args, **kwargs):
        requests.append([[(value.hex() if isinstance(value, bytes) else value) for value in args], kwargs])
    action.send_data = mock_send
    try:
        action.communication_get_box_state(1)
    except Exception as error:
        requests.append({"exception": type(error).__name__, "detail": str(error)})
    return {"suite": "validation" if validation else "development", "rows": rows, "caller": requests}


def native_read_contracts(box):
    """Interceptar llamadas de lectura sin inicializar Klipper ni ejecutar G-code."""
    logging.disable(logging.CRITICAL)

    def value(raw):
        return {"bytes": raw.hex()} if isinstance(raw, bytes) else raw

    def record(call):
        try:
            result = value(call())
        except Exception as error:
            return {"exception": type(error).__name__, "detail": str(error)}
        return {"return": result}

    action = box.BoxAction.__new__(box.BoxAction)
    action.parse = box.ParseData()
    requests = []
    action.send_data = lambda *args, **kwargs: requests.append(
        {"args": [value(arg) for arg in args],
         "kwargs": {name: value(arg) for name, arg in kwargs.items()}})
    callers = {}
    for name, args in (
        ("communication_get_box_state", (1,)),
        ("communication_get_remain_len", (1,)),
        ("communication_get_rfid", (1,)),
        ("communication_get_filament_sensor_state", (1, 0)),
        ("communication_get_filament_sensor_state", (1, 1)),
        ("communication_get_buffer_state", (1,)),
    ):
        requests.clear()
        result = record(lambda: getattr(action, name)(*args))
        callers.setdefault(name, []).append({"inputs": args, "requests": requests[:], "result": result})

    remain = []
    for mask in (1, 2, 4, 8, 15):
        request = bytes((1, 4, 255, 3, mask))
        for payload in (bytes(4), bytes((0, 1, 127, 255)), bytes((200, 254, 255, 3))):
            reply = packet(payload, function=3)
            parsed = record(lambda: action.parse.get_remain_len(request, reply))
            remain.append({"request": request.hex(), "response": reply.hex(), "parsed": parsed})
    if os.path.exists("/bench/box-frames.json"):
        with open("/bench/box-frames.json") as stream:
            private = json.load(stream)
        request = bytes.fromhex("0104ff030f")
        for raw in private:
            reply = bytes.fromhex(raw)
            parsed = record(lambda: action.parse.get_remain_len(request, reply))
            remain.append({"request": request.hex(), "response": raw, "parsed": parsed, "private": True})
    return {"callers": callers, "remain": remain}


def native_rfid_contract(box):
    """Sonda pura del parser y del llamador 02 con datos sintéticos."""
    logging.disable(logging.CRITICAL)
    action = box.BoxAction.__new__(box.BoxAction)
    action.parse = box.ParseData()
    requests = []

    def spy(address, function, argument, *, data):
        requests.append({"address": address.hex(), "function": function.hex(),
                         "argument": argument, "data": data.hex()})

    action.send_data = spy

    def record(call):
        try:
            value = call()
        except Exception as error:
            return {"exception": type(error).__name__}
        return {"return": value, "type": type(value).__name__}

    callers = []
    for address in (-1, 0, 1, 2, 4, 8, 15, 255, 256):
        requests.clear()
        result = record(lambda: action.communication_get_rfid(address))
        callers.append({"address_input": address, "requests": requests[:], "result": result})

    historical = b"A:unknown;B:none;C:none;D:none;"
    historical_frame = packet(historical, function=2)
    fixtures = {f"length-{n}": packet(b"X" * n, function=2)
                for n in (*range(9), 64, 252)}
    fixtures.update({
        "historical": packet(historical, function=2),
        "historical-with-label": packet(b"A:PLA;B:none;C:none;D:none;", function=2),
        "single-slot": packet(b"A:PLA;", function=2),
        "duplicate-slot": packet(b"A:PLA;A:none;", function=2),
        "different-order": packet(b"D:none;C:none;A:PLA;B:unknown;", function=2),
        "invalid-encoding": packet(b"A:\xff;", function=2),
        "error-empty": packet(b"", status=1, function=2),
        "error-with-data": packet(historical, status=1, function=2),
        "unknown-status": packet(historical, status=255, function=2),
        "bad-crc": historical_frame[:-1] + bytes((historical_frame[-1] ^ 1,)),
        "wrong-function": packet(historical, function=3),
        "truncated": packet(historical, function=2)[:-2],
    })
    return {"callers": callers, "parser": {
        name: record(lambda: box.ParseData().get_rfid(raw)) for name, raw in fixtures.items()
    }}


def native_actuation_contracts(box):
    """Inspecciona los límites Python del firmware sin inicializar servicios."""
    from inspect import signature

    api = {}
    targets = {
        "BoxAction": ("communication_extrude_process", "communication_retrude_process",
                      "communication_extrude2_process", "communication_get_filament_sensor_state",
                      "ret_parse_process", "box_extrude_material", "box_retrude_material",
                      "box_extrude_material_stage8", "extrude_process_stage7"),
        "MultiColorMeterialBoxWrapper": (
            "material_change_flush",
            "Tnn_retry_process", "cmd_box_extrude_material", "cmd_box_retrude_material",
            "cmd_material_change_flush", "error_resume_process", "error_clear"),
    }
    for cls, names in targets.items():
        target = getattr(box, cls)
        for name in names:
            method = getattr(target, name, None)
            if method is None:
                continue
            info = {}
            try:
                info["signature"] = str(signature(method))
            except (ValueError, TypeError):
                try:
                    method()
                except TypeError as err:
                    info["arity_error"] = str(err)
            api[cls + "." + name] = info

    calls = {}
    inputs = [(number, "", "return", False) for number in (-1, 0, 1, 2, 3, 4, 255, 256)]
    inputs += [(number, "", "return", True) for number in ("B", "C", "D", "T1A", "T1D")]
    inputs += [("A", "", mode, True) for mode in ("return", "none", "raise")]
    # Palabras presentes en el ELF; se ensayan en el límite Python con TX interceptado.
    inputs += [("A", word, "return", True) for word in ("RUN", "STOP", "MATERIAL",
                "CONNECTION", "HEAD", "BUFFER", "TIGHT", "NONE", "EXTRUDE", "RETRUDE")]
    valid_triggers = {
        "communication_extrude_process": ("",),
        "communication_retrude_process": ("MATERIAL", "BUFFER"),
        "communication_extrude2_process": ("CONNECTION", "BUFFER"),
    }
    for name, triggers in valid_triggers.items():
        rows = []
        matrix = [(slot, trigger, mode, True) for trigger in triggers for slot in "ABCD"
                  for mode in (("return", "none", "raise") if slot == "A" else ("return",))]
        for number, trigger, mode, fixture in dict.fromkeys(inputs + matrix):
            trace = []
            action = box.BoxAction.__new__(box.BoxAction)
            action.parse = box.ParseData()
            if fixture:
                action.boxcfg = SimpleNamespace(version=1)

            def send(*args, **kwargs):
                trace.append({"args": args, "kwargs": kwargs})
                if mode == "raise":
                    raise TimeoutError("synthetic transport loss")
                return "mock-send-result" if mode == "return" else None

            action.send_data = send
            try:
                result = {"return": getattr(action, name)(1, number, trigger)}
            except Exception as error:
                result = {"exception": type(error).__name__, "detail": str(error)}
            rows.append({"addr": 1, "num": number, "trigger": trigger,
                         "f018_version": 1 if fixture else None, "transport": mode,
                         "requests": trace, **result})
        calls[name] = rows
    names = ("EXTRUDE_PROCESS", "RETRUDE_PROCESS", "EXTRUDE_PROCESS_MODEL2")
    registry = {name: {"command": box.Box_cmd[name], "timeout_arg": box.cmd_timeout[name]} for name in names}
    trace = []
    action = box.BoxAction.__new__(box.BoxAction)
    action.parse = box.ParseData()
    action.reactor = ReactorProbe(trace)
    action.gcode = GcodeProbe(trace)
    action.box_state = StateProbe(trace, {})
    action.print_stats = SimpleNamespace(state="standby")
    action.update_state_process = lambda *args: trace.append("update_state_process")
    box.error = lambda *args, **kwargs: trace.append("error")
    parser = []
    for name, triggers in valid_triggers.items():
        request_row = next(row for row in calls[name]
                           if row["num"] == "A" and row["trigger"] == triggers[0]
                           and row["transport"] == "return")
        req = request_row["requests"][0]
        address, function, _ = req["args"]
        data = req["kwargs"]["data"]
        request = address + bytes((len(data) + 3, 255)) + function + data
        for state in ("OK", "PARAMS_ERR", "STATE_ERR", "EXTRUDE_ERR1", "RETRUDE_ERR1", "UPDATE_STATE"):
            status = box.state[state]
            if isinstance(status, bytes):
                status = int.from_bytes(status, "big")
            trace.clear()
            try:
                result = {"return": action.ret_parse_process(request, packet(b"", status, function[0]))}
            except Exception as error:
                result = {"exception": type(error).__name__, "detail": str(error)}
            parser.append({"function": function[0], "state": state, "status": status, "effects": trace[:], **result})
    return json.loads(json.dumps({"api": api, "calls": calls, "registry": registry, "parser": parser},
                                 default=encode_probe_value))


def encode_probe_value(value):
    if isinstance(value, bytes):
        return {"bytes": value.hex()}
    raise TypeError(type(value).__name__)
