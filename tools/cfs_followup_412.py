"""Compara caminos CFS concretos con respuestas en memoria, en el huésped."""
from types import SimpleNamespace

from cfs_oracle import ReactorProbe, packet


def compare_cfs_callers(box, outcome, script_probe):
    cases = []
    for status in (None, 0, 3):
        serial, scripts, args = [], [], []
        actor = box.BoxAction.__new__(box.BoxAction)
        actor.parse = box.ParseData()
        actor.boxcfg = SimpleNamespace(version=1)
        actor.box_save = SimpleNamespace()
        actor.box_state = box.BoxState()
        actor.print_stats = SimpleNamespace(state="standby")
        actor.gcode = script_probe(scripts)
        actor.reactor = ReactorProbe(scripts)
        actor.filament_sensor_enable = True
        actor.extrude_tnn = "T1A"
        actor.extrude_process_ret_state = False

        def exchange(request, timeout):
            serial.append({"request": request.hex(), "budget": timeout})
            return None if status is None else packet(b"", status, 0x10)

        actor._serial = SimpleNamespace(cmd_send_data_with_response=exchange)
        high = box.MultiColorMeterialBoxWrapper.__new__(box.MultiColorMeterialBoxWrapper)
        delegated = []
        native = actor.communication_extrude_process

        def observed(*values, **options):
            result = native(*values, **options)
            delegated.append({"args": values, "kwargs": options, "return": result})
            return result

        actor.communication_extrude_process = observed
        high.box_action = actor
        high.boxcfg = actor.boxcfg

        def get(name, default=None, **bounds):
            args.append(name)
            return {"ADDR": 1, "NUM": "A", "STAGE": 2}.get(name, default)

        gcmd = SimpleNamespace(get=get, get_int=get, get_float=get,
                               get_command_parameters=lambda: {"ADDR": "1", "NUM": "A", "STAGE": "2"})
        for name, run in (("cmd_extrude_process", lambda: high.cmd_extrude_process(gcmd)),
                          ("extrude_process_stage7", actor.extrude_process_stage7)):
            serial.clear()
            scripts.clear()
            args.clear()
            delegated.clear()
            actor.extrude_process_ret_state = False
            result = outcome(run)
            cases.append({"case": name, "status": status, "scripts": scripts[:],
                          "serial": serial[:], "delegated": delegated[:], "argument_names": args[:],
                          "followup_flag": actor.extrude_process_ret_state, **result})
    return cases
