"""Sondas de evolución del controlador .79 con dependencias simuladas."""
import inspect
import json
import logging
from pathlib import Path
import re
from types import SimpleNamespace

from cfs_followup_412 import compare_cfs_callers
from cfs_oracle import encode_probe_value, GcodeProbe, ReactorProbe, StateProbe, packet

HIGH = {
    "box_extrude_material": ("T1A",),
    "box_retrude_material": (),
    "extrude_process_stage7": (),
    "box_extrude_material_stage8": ("T1A",),
}
WRAPPER = {
    "material_change_flush": ("T1A", "T1D"), "Tnn_retry_process": (),
    "error_resume_process": (), "error_clear": (),
}


class Boundary:
    """Interrumpe al cruzar una dependencia nativa aún sin modelo."""

    def __init__(self, trace, name):
        self.trace, self.name = trace, name

    def __getattr__(self, name):
        self.trace.append({"lookup": self.name + "." + name})
        def stop(*args, **kwargs):
            self.trace.append({"boundary": self.name + "." + name, "args": args, "kwargs": kwargs})
            raise RuntimeError("límite de sonda")
        return stop


def script_probe(trace):
    dummy = GcodeProbe(trace)
    dummy.run_script_from_command = lambda text: trace.append({"virtual_gcode": text})
    return dummy


def outcome(callback):
    try:
        return {"return": callback()}
    except Exception as error:
        return {"exception": type(error).__name__, "detail": str(error)}


def f018_fixture():
    text = Path("/bench/box-f018.cfg").read_text(encoding="utf-8")
    section = text.split("[box]", 1)[1].split("[gcode_macro ", 1)[0]
    entries = re.findall(r"^[ \t]*(\w+)[ \t]*:[ \t]*(-?\d+(?:\.\d+)?)[ \t]*(?:#.*)?$",
                         section, flags=re.MULTILINE)
    return SimpleNamespace(**{key: float(value) if "." in value else int(value) for key, value in entries})


def actuation(box):
    logging.disable(logging.CRITICAL)
    report = {}
    for cls in (box.BoxAction, box.MultiColorMeterialBoxWrapper):
        report[cls.__name__] = {
            name: str(inspect.signature(getattr(cls, name)))
            for name in dir(cls) if not name.startswith("_")
            and any(word in name.lower() for word in ("send", "extrud", "retrud", "sensor",
                    "material", "rfid", "cancel", "retry", "error", "shutdown", "resume", "disconnect"))
            and callable(getattr(cls, name))
        }

    state_type = box.BoxState
    config = f018_fixture()
    steps = []
    for method, args in (*HIGH.items(), *WRAPPER.items()):
        cls = box.BoxAction if method in HIGH else box.MultiColorMeterialBoxWrapper
        trace = []
        action = cls.__new__(cls)
        action.parse = box.ParseData()
        action.boxcfg = config
        action.reactor = ReactorProbe(trace)
        action.gcode = script_probe(trace)
        action.toolhead = Boundary(trace, "toolhead")
        action.toolhead.get_position = lambda: trace.append({"fixture": "toolhead.get_position"}) or [0., 0., 0., 0.]
        action.box_state = state_type()
        action.box_save = Boundary(trace, "box_save")
        action.box_save.last_cmd = "T1A"
        action.box_save.error_tnn = {}
        action.box_save.error = {}
        action.box_save.error_list = []
        action.box_action = SimpleNamespace(box_state=action.box_state, box_save=action.box_save,
                                            print_stats=SimpleNamespace(state="standby"),
                                            error=lambda *args: Boundary(trace, "box_action").error(*args))
        action.extrude_tnn = "T1A"
        action.filament_sensor_enable = True
        action.print_stats = SimpleNamespace(state="standby")
        action.send_data = lambda *args, **kwargs: trace.append({"args": args, "kwargs": kwargs})
        steps.append({"method": method, "trace": trace, **outcome(lambda: getattr(action, method)(*args))})

    stages = []
    for stage, extrude in [(stage, None) for stage in (-1, *range(256), 256)] + [
        (2, -1), *((2, number) for number in range(256)), (2, 256),
    ]:
        calls = []
        action = box.BoxAction.__new__(box.BoxAction)
        action.boxcfg = SimpleNamespace(version=1)
        action.parse = box.ParseData()
        action.send_data = lambda *args, **kwargs: calls.append({"args": args, "kwargs": kwargs})
        stages.append({"stage": stage, "extrude": extrude, "calls": calls,
                       **outcome(lambda: action.communication_extrude_process(
                           1, "A", stage=stage, report_err=False, extrude=extrude))})

    extra = {}
    tnn = state_cases(state_type)
    for enabled, sensor_present, state_value in ((False, False, None), (True, False, None),
                                                    (True, True, None), (True, False, False),
                                                    (True, False, True)):
        action = box.BoxAction.__new__(box.BoxAction)
        action.filament_sensor_enable = enabled
        action.extrude_tnn = "T1A"
        trace = []
        action.box_state = state_type()
        action.reactor = ReactorProbe(trace)
        action.box_save = Boundary(trace, "box_save")
        action.gcode = script_probe(trace)
        action.toolhead = Boundary(trace, "toolhead")
        action.filament_switch_sensor = SimpleNamespace(
            runout_helper=SimpleNamespace(filament_present=sensor_present))
        action.communication_extrude_process = lambda *args, **kwargs: trace.append({
            "stage_request": args, "kwargs": kwargs})
        if state_value is not None:
            action.extrude_process_ret_state = state_value
        key = str(enabled) if not enabled else f"enabled-present-{sensor_present}-state-{state_value}"
        extra[key] = {"trace": trace, **outcome(action.extrude_process_stage7)}

    sensors = {}
    for name in ("get_filament_sensor_detect", "get_five_way_sensor_detect"):
        cases = []
        for present in (False, True, None):
            trace = []
            action = box.BoxAction.__new__(box.BoxAction)
            action.filament_sensor_enable = True
            action.box_state = state_type()
            action.filament_switch_sensor = SimpleNamespace(
                runout_helper=SimpleNamespace(filament_present=present))
            cases.append({"present": present, "trace": trace, **outcome(getattr(action, name))})
        sensors[name] = cases

    rfid_wrapper = []
    for params in ({}, {"ADDR": 1, "NUM": 8}):
        wrapper = box.MultiColorMeterialBoxWrapper.__new__(box.MultiColorMeterialBoxWrapper)
        trace = []

        def argument(key, default=None, **constraints):
            trace.append({"arg": key, "default": default, "constraints": constraints})
            return params.get(key, default)

        wrapper.box_action = SimpleNamespace(
            communication_get_rfid=lambda *args: trace.append({"delegated_rfid": args}))
        gcmd = SimpleNamespace(get_int=argument, get=argument)
        rfid_wrapper.append({"params": params, "trace": trace,
                             **outcome(lambda: wrapper.cmd_get_rfid(gcmd))})

    transport = []
    for function, budget, data in ((0x10, 15, bytes((1, 2, 0))),
                                   (0x11, 150, bytes((1, 1))),
                                   (0x13, 150, bytes((1, 0)))):
        transport += transport_cases(box, function, budget, data)

    reads = {}
    for name, inputs in (
        ("communication_get_rfid", (0, 1, 2, 4, 8, 15, 16, 255, 256, -1)),
        ("communication_get_filament_sensor_state", ("MATERIAL", "BUFFER", "CONNECTION", "HEAD", 0, 1)),
    ):
        reads[name] = []
        for selector in inputs:
            trace = []
            action = box.BoxAction.__new__(box.BoxAction)
            action.parse = box.ParseData()
            action.send_data = lambda *args, **kwargs: trace.append({"args": args, "kwargs": kwargs})
            reads[name].append({"selector": selector, "trace": trace,
                                **outcome(lambda: getattr(action, name)(1, selector))})
    return json.loads(json.dumps({"api": report, "outer": steps, "stages": stages,
                                  "transport": transport, "reads": reads, "stage7_fixture": extra, "tnn": tnn, "sensors": sensors, "rfid_wrapper": rfid_wrapper, "state_err_callers": compare_cfs_callers(box, outcome, script_probe)}, default=encode_value))



def state_cases(state_type):
    evidence = {}
    fixture = outcome(state_type)
    evidence["constructor"] = {"type": type(fixture["return"]).__name__} if "return" in fixture else fixture
    state = fixture.get("return")
    if state is not None:
        evidence["fields"] = sorted(vars(state))
        evidence["native"] = {name: outcome(lambda: state.get_Tnn_content(name))
                              for name in ("T1A", "T1D", "T2A", "A", "invalid")}
    return evidence


def transport_cases(box, function, budget, data):
    transport = []
    for status in (None, "timeout", 0, 1, 3, 5, 0x13, 0x30, 255):
        for enabled in (False, True):
            trace = []
            action = box.BoxAction.__new__(box.BoxAction)
            action.parse = box.ParseData()
            action.reactor = ReactorProbe(trace)
            action.gcode = GcodeProbe(trace)
            action.box_state = StateProbe(trace, {})
            action.print_stats = SimpleNamespace(state="standby")
            action.box_save = Boundary(trace, "box_save")

            def exchange(*args, **kwargs):
                trace.append({"send": args, "kwargs": kwargs})
                if status == "timeout":
                    raise TimeoutError("plazo sintético")
                return None if status is None else packet(b"", status, function)

            action._serial = SimpleNamespace(cmd_send_data_with_response=exchange)
            box.error = lambda *args, **kwargs: trace.append({"error": args, "kwargs": kwargs})
            transport.append({"function": function, "status": status, "report_err": enabled, "trace": trace,
                              **outcome(lambda: action.send_data(bytes((1,)), bytes((function,)), budget,
                                                                 data=data, report_err=enabled))})
    return transport


def encode_value(value):
    if callable(value) or isinstance(value, (GcodeProbe, ReactorProbe, Boundary, StateProbe)):
        return {"stub_type": type(value).__name__}
    return encode_probe_value(value)
