"""Valida los contratos de lectura y el plan numérico Filament Rack de .79."""
import argparse
import json
from pathlib import Path

from simulator.filament_rack import NATIVE_BUDGET, REQUEST
from simulator.rack_model import F018_INTERVAL, INITIAL_STATUS, fallback_targets, plan_purge, project_status
from tools.compare_steer import checked_result, require

RACK_SHA256 = "a933059f7425eaee63edff31216702d8bd0450dc605aea99c4ba276352430080"


def compare(document):
    checked_result(document, "rack_wrapper_sha256", RACK_SHA256)
    suite = document["rack413"]
    require(["section-option", "motor_control", "switch"] in suite.get("init", []),
            "La sonda debe incluir motor_control del perfil F018")
    status = next(row for row in suite["read"] if row["method"] == "get_status")
    require(status["return"] == project_status(INITIAL_STATUS), "Cambió el estado inicial")
    state_cases = suite["state_projection"]
    require(len(state_cases) == 4 and all(
        row["return"] == project_status(row["data"]) and not row["linked"] and not row["trace"]
        for row in state_cases), "La proyección de estado difiere")

    targets = suite["alternate_targets"]
    for row in targets:
        projection = fallback_targets(row["temp"], row["velocity"])
        require(row["temperature"] == {"return": projection.temperature}
                and row["speed"] == {"return": projection.velocity}, "Cambió el fallback sin catálogo")
    require(len(targets) == 8, "Cobertura de fallback incompleta")

    plans = [row for row in suite["plans"] if (row["interval"], row["first"]) == (F018_INTERVAL, 66)]
    require(sorted(row["amount"] for row in plans) == list(range(301)), "Barrido entero incompleto")
    for row in plans:
        plan = plan_purge(row["amount"])
        require(row["return"] is None and (row["segments"], row["cleans"]) ==
                (list(plan.segments), plan.clean_calls), "Plan de purga F018 distinto")

    actions = {row["case"]: row for row in suite["actions"]}
    before_address = actions["scan-before-address"]
    require(before_address["detail"] == "espera de sonda acotada"
            and all(row[0] == "pause" for row in before_address["trace"])
            and suite["events"]["auto_addr:start"]["flags"] == [True, False],
            "Cambió la espera de auto_addr:start")
    require(actions["scan"]["trace"] == [["serial", REQUEST.hex(), NATIVE_BUDGET, [], {}]]
            and actions["scan"]["return"] is None, "Solicitud de rack o retorno sin respuesta diferente")
    require(actions["cold"]["trace"] == actions["flush"]["trace"]
            and actions["runout"]["trace"] == actions["runout-cold"]["trace"],
            "Cambió el camino sin el despachador real de Klippy")
    for name, last in (("flush-fault", "BOX_GO_TO_EXTRUDE_POS"), ("runout-cancel", "G91"),
                       ("cold-host-guard", "G0 E63.00 F360.00")):
        require(actions[name]["exception"] == "InterruptedError" and actions[name]["trace"][-1] == ["script", last],
                "La interrupción sintética no se propagó o hubo llamadas posteriores")
    require(actions["fan-save"]["fan_after"] == 63.75 and actions["fan-restore"]["fan_after"] is None,
            "Cambió la conservación del valor del ventilador en la fixture")
    require(actions["wait"]["return"] is None
            and actions["wait-cold"]["detail"] == "espera de sonda acotada"
            and not any(row[0] == "script" and row[1].startswith("G0 E")
                        for row in actions["wait-cold"]["trace"]),
            "Cambió la espera del calentador en la fixture fría")
    return {"matching_status_cases": len(state_cases) + 1, "matching_fallback_cases": len(targets),
            "matching_purge_plans": len(plans), "native_boundary_cases": len(actions),
            "matching_read_requests": 1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(json.loads(args.native.read_bytes())), indent=2))


if __name__ == "__main__":
    main()
