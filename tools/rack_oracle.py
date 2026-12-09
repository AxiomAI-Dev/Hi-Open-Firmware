"""Sonda Filament Rack .79 con objetos de Klippy en memoria."""
import inspect
import logging
import os
import sys
from pathlib import Path
import re
from types import SimpleNamespace


def outcome(callback):
    try:
        return {"return": callback()}
    except Exception as error:
        return {"exception": type(error).__name__, "detail": str(error)}


class Boundary:
    def __init__(self, label, trace, **methods):
        self.label, self.trace = label, trace
        vars(self).update(methods)

    def __getattr__(self, name):
        self.trace.append(("missing", self.label, name))
        raise AttributeError(self.label + "." + name)


class Fixture:
    def __init__(self, temperature=220, can_extrude=True, block_on=None):
        self.trace, self.events, self.commands = [], {}, {}
        config = "\n".join(path.read_text(encoding="utf-8") for path in
                           sorted(Path("/bench").glob("rack-*.cfg")))
        fan_section = config.split("[output_pin fan0]", 1)[1].split("\n[", 1)[0]
        scale = re.search(r"^scale:\s*([0-9]+)", fan_section, re.MULTILINE)
        self.fan_scale = int(scale[1]) if scale else 1
        self.sections = {}
        portions = re.split(r"^\[(.*?)\]", config, flags=re.MULTILINE)
        for name, body in zip(portions[1::2], portions[2::2]):
            self.sections.setdefault(name, {}).update(re.findall(
                r"^([a-zA-Z_][\w]*):[ \t]*([^\n#;]+)", body, re.MULTILINE))
        rack = config.split("[filament_rack]", 1)[1].split("[box]", 1)[0]
        self.config = {key: int(value) for key, value in re.findall(r"^(\w+):\s*(\d+)", rack, re.MULTILINE)}
        self.block_on = block_on
        self.temperature = temperature
        self.can_extrude = can_extrude
        self.current_time = 0.
        self.gcode = Boundary("gcode", self.trace, register_command=self.register_command,
                              run_script_from_command=self.script, run_script=self.script,
                              respond_info=lambda text: self.trace.append(("info", text)))
        self.reactor = Boundary("reactor", self.trace, monotonic=lambda: self.current_time,
                                pause=self.pause,
                                register_callback=lambda cb, *args: self.trace.append(("callback", cb.__name__)),
                                register_timer=lambda cb, *args: self.trace.append(("timer", cb.__name__)))

    def script(self, text):
        if sum(row[0] == "script" for row in self.trace) >= 110:
            raise RuntimeError("traza de guion acotada")
        self.trace.append(("script", text))
        if self.block_on is not None and text.startswith(self.block_on):
            raise InterruptedError("fallo o interrupción inyectados en el despachador virtual")

    def pause(self, until):
        if sum(row[0] == "pause" for row in self.trace) >= 8:
            raise RuntimeError("espera de sonda acotada")
        self.trace.append(("pause", until))
        self.current_time = until
        return until

    def stage(self, name, value=None):
        def record(*args, **kwargs):
            self.trace.append((name, args, kwargs))
            return value
        return record

    def register_command(self, name, callback, **kwargs):
        self.commands[name] = callback
        self.trace.append(("command", name))

    def register_event_handler(self, name, callback):
        self.events.setdefault(name, []).append(callback)
        self.trace.append(("event", name))

    def lookup_object(self, name, default=None):
        self.trace.append(("lookup", name))
        if name == "gcode":
            return self.gcode
        if name == "serial_485 serial485":
            return Boundary(name, self.trace,
                            cmd_send_data_with_response=lambda body, budget, *args, **kwargs:
                            self.trace.append(("serial", body.hex(), budget, args, kwargs)))
        if name == "print_stats":
            return SimpleNamespace(state="standby")
        if name == "toolhead":
            heater = Boundary("heater", self.trace, get_temp=self.stage("get-temp", (self.temperature, 220)),
                              can_extrude=self.can_extrude, target_temp=220, smoothed_temp=self.temperature)
            extruder = Boundary("extruder", self.trace, get_heater=self.stage("get-heater", heater),
                                get_status=self.stage("get-extruder-status", {"can_extrude": self.can_extrude}))
            return Boundary(name, self.trace, get_position=self.stage("get-position", [0., 0., 0., 0.]),
                            extruder=extruder, get_extruder=self.stage("get-extruder", extruder),
                            get_status=self.stage("get-toolhead-status", {"homed_axes": "xyz"}),
                            wait_moves=self.stage("wait-moves"))
        if name == "output_pin fan0":
            return Boundary(name, self.trace, last_value=.25, scale=self.fan_scale,
                            get_status=self.stage("get-fan-status", {"value": .25}))
        return Boundary(name, self.trace)

    def load_object(self, config, name):
        self.trace.append(("load", name))
        if name == "buttons":
            return Boundary(name, self.trace, register_buttons=self.register_buttons)
        return Boundary(name, self.trace)

    def register_buttons(self, pins, callback):
        self.trace.append(("button-registration", len(pins), callback.__name__))

    def has_section(self, name):
        self.trace.append(("has-section", name))
        return name in self.sections

    def getsection(self, name):
        self.trace.append(("section", name))
        def get(key, default=None, **bounds):
            self.trace.append(("section-option", name, key))
            value = self.sections.get(name, {}).get(key, default)
            return "inert-pin" if key == "switch_pin" else value

        def getint(key, default=None, **bounds):
            value = get(key, default, **bounds)
            return int(value) if value is not None else None

        return Boundary(name, self.trace, get=get, getint=getint)

    def get_printer(self):
        return self

    def get_reactor(self):
        return self.reactor

    def get_name(self):
        return "filament_rack"

    def get(self, name, default=None, **bounds):
        self.trace.append(("config", name, default, bounds))
        return self.config.get(name, default)

    getint = getfloat = getboolean = get

    def error(self, text):
        return ValueError(text)

    def is_shutdown(self):
        return False

    def ready(self):
        return [outcome(cb) for cb in self.events.get("klippy:ready", ())]


def deny_device(event, args):
    if event.startswith(("socket.", "subprocess.")) or event in (
        "os.system", "os.exec", "os.fork", "os.remove", "os.rename", "os.mkdir", "os.rmdir",
        "os.chmod", "os.chown", "os.symlink", "os.link",
    ):
        raise PermissionError("E/S externa bloqueada en la sonda")
    if event == "open":
        path, _, flags = args
        if isinstance(path, (str, bytes)) and (os.fsdecode(path).startswith("/dev/") or
                                               flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)):
            raise PermissionError("Lectura de dispositivo o escritura bloqueada en la sonda")


def probe(module):
    logging.disable(logging.CRITICAL)
    sys.addaudithook(deny_device)
    cls = module.FilamentRackWrapper
    interfaces = {name: str(inspect.signature(getattr(cls, name)))
                  for name in dir(cls) if not name.startswith("__") and callable(getattr(cls, name))}
    fixture = Fixture()
    try:
        rack = cls(fixture)
    except Exception as error:
        return {"api": interfaces, "init": fixture.trace, "init_error": type(error).__name__,
                "detail": str(error)}
    init = fixture.trace[:]
    findings = {"api": interfaces, "init": init, "commands": sorted(fixture.commands),
                "fields": {name: type(value).__name__ for name, value in vars(rack).items()},
                "read": [], "events": {}}
    for name in ("get_status", "get_material_target_temp", "get_material_target_speed",
                 "get_material_target_material_type"):
        fn = getattr(rack, name)
        fixture.trace.clear()
        args = (0.,) if name == "get_status" else ()
        result = outcome(lambda: fn(*args))
        findings["read"].append({"method": name, "trace": fixture.trace[:], **result})
    for name, callbacks in fixture.events.items():
        fixture.trace.clear()
        results = [outcome(cb) for cb in callbacks]
        findings["events"][name] = {"outcomes": results, "trace": fixture.trace[:],
                                   "flags": [rack.can_get_filament_rack, rack.can_get_filament_rack_tmp]}
    findings["material_data"] = rack.filament_rack_data
    findings["material_path"] = rack.material_database
    findings["remain_api"] = sorted(name for name in dir(rack.remain_material) if not name.startswith("_"))
    findings["lookups"] = []
    for method in ("get_material_target_temp", "get_material_target_speed", "get_material_target_material_type"):
        for material in (None, "PLA", "PETG", "TPU", "UNKNOWN", 0):
            fixture.trace.clear()
            result = outcome(lambda: getattr(rack, method)(material))
            findings["lookups"].append({"method": method, "type": material, "trace": fixture.trace[:], **result})
    findings["state_projection"] = []
    for data in ({}, {"vender": "test", "color_value": "opaque", "material_type": "unknown", "extra": 1},
                 {"material_type": None}, {"vender": -1, "color_value": 42, "material_type": "PLA"}):
        fixture.trace.clear()
        obj = cls(fixture)
        fixture.trace.clear()
        obj.filament_rack_data = data.copy()
        result = outcome(lambda: obj.get_status(42.))
        findings["state_projection"].append({"data": data, "linked": result.get("return") is obj.filament_rack_data,
                                             "trace": fixture.trace[:], **result})

    findings["alternate_targets"] = []
    for temp, velocity in ((190, 240), (235, 300)):
        mock = Fixture()
        mock.config.update(temp=temp, velocity=velocity)
        obj = cls(mock)
        for kind in (None, "PLA", "", "UNKNOWN"):
            findings["alternate_targets"].append({"temp": temp, "velocity": velocity, "type": kind,
                 "temperature": outcome(lambda: obj.get_material_target_temp(kind)),
                 "speed": outcome(lambda: obj.get_material_target_speed(kind)),
                 "material_type": outcome(lambda: obj.get_material_target_material_type(kind))})

    findings["actions"] = []
    for case, method, temperature, allowed in (
        ("scan-before-address", "send_data", 220, True),
        ("scan", "send_data", 220, True),
        ("pre", "cmd_filament_rack_pre_flush", 220, True),
        ("flush", "cmd_filament_rack_flush", 220, True),
        ("cold", "cmd_filament_rack_flush", 25, False),
        ("runout", "cmd_filament_runout_flush", 220, True),
        ("runout-cold", "cmd_filament_runout_flush", 25, False),
        ("cold-host-guard", "cmd_filament_rack_flush", 25, False),
        ("temperature", "cmd_filament_rack_set_temp", 220, True),
        ("wait", "quickly_wait_heating", 220, True),
        ("wait-cold", "quickly_wait_heating", 25, False),
        ("fan-save", "cmd_save_fan", 220, True),
        ("fan-restore", "cmd_restore_fan", 220, True),
        ("flush-fault", "cmd_filament_rack_flush", 220, True),
        ("runout-cancel", "cmd_filament_runout_flush", 220, True),
    ):
        block_on = {"flush-fault": "BOX_GO_TO_EXTRUDE_POS", "runout-cancel": "G91", "cold-host-guard": "G0 E"}.get(case)
        mock = Fixture(temperature, allowed, block_on)
        obj = cls(mock)
        mock.ready()
        if case == "scan":
            for callback in mock.events.get("auto_addr:start", ()):
                callback()
        mock.trace.clear()
        gcmd = Boundary("gcmd", mock.trace, get=lambda name, default=None, **kw: default,
                        get_float=lambda name, default=None, **kw: default,
                        get_int=lambda name, default=None, **kw: default,
                        respond_info=mock.stage("response"), error=mock.error)
        args = (220,) if method == "quickly_wait_heating" else (() if method == "send_data" else (gcmd,))
        if case == "fan-restore":
            obj.cmd_save_fan(gcmd)
            mock.trace.clear()
        result = outcome(lambda: getattr(obj, method)(*args))
        findings["actions"].append({"case": case, "trace": mock.trace[:], "fan_after": obj.fan0_last_value,
                                    "flags": [obj.can_get_filament_rack, obj.can_get_filament_rack_tmp], **result})
    findings["plans"] = []
    lengths = range(301)
    cases = [(amount, 63, 66) for amount in lengths]
    cases += [(amount, chunk, first) for chunk, first in ((20, 50), (40, 20), (63, 90))
              for amount in (19, 20, 21, 39, 40, 41, 49, 50, 51, 80, 100, 140)]
    for amount, chunk, first in cases:
        mock = Fixture()
        mock.config.update(extrude=amount, need_clean_length=chunk, first_clean_length=first)
        obj = cls(mock)
        mock.ready()
        gcmd = Boundary("gcmd", mock.trace, get=lambda name, default=None, **kw: default,
                        get_float=lambda name, default=None, **kw: default,
                        get_int=lambda name, default=None, **kw: default)
        mock.trace.clear()
        result = outcome(lambda: obj.cmd_filament_rack_flush(gcmd))
        scripts = [row[1] for row in mock.trace if row[0] == "script"]
        segments = [float(match[1]) for script in scripts if (match := re.match(r"^G0 E(-?\d+(?:\.\d+)?) F", script))]
        findings["plans"].append({"amount": amount, "interval": chunk, "first": first,
                                 "segments": segments, "cleans": scripts.count("BOX_NOZZLE_CLEAN"), **result})
    return findings
