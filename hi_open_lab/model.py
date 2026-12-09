"""Adaptadores de interfaz para los modelos existentes."""
from dataclasses import asdict, is_dataclass
from pathlib import Path
from datetime import datetime
from enum import Enum
from uuid import uuid4

from recovery.artifacts import ARTIFACTS, PARTITION_BYTES, image_info, read_manifest, verify_backup
from recovery.lab import BootFailure, Interrupted, VirtualDisk, sample_candidate
from simulator.cfs_controller import REMAINING_REQUEST, STATUS_REQUEST, VirtualCFSController
from simulator.cfs_filament import Presence, Signal, Snapshot, Step
from simulator.cfs_remaining import decode_remaining
from simulator.cfs_status import Profile, decode_status
from simulator.community_cfs import legacy_status_projection
from simulator.klipper_lab import select
from simulator.filament_rack import REQUEST as RACK_REQUEST, VirtualFilamentRack
from simulator.rack_model import F018_PURGE, fallback_targets, plan_purge
from simulator.steer import VirtualSteer
from simulator.steer_protocol import ADDRESS as STEER_ADDRESS, FUNCTION as STEER_FUNCTION, REQUEST as STEER_REQUEST, decode_reply
from simulator.virtual_bus import Arrival, Exchange, VirtualBus
from tools.cfs_capture import Frame, crc8_smbus

ROOT = Path(__file__).resolve().parents[1]
SLOTS = "ABCD"

CFS_EVIDENCE = (
    ("Selección", "Diferencial", "BoxState .79 y solicitudes nativas", "T1A/T1D se separan en caja y ranura. El escenario usa A–D."),
    ("Carga", "Diferencial parcial", "box_wrapper .79 en QEMU", "Formato de 0x10 y diagnóstico de transporte cotejados. Sensores y confirmaciones del guion son simulados."),
    ("Extrusor y etapa 7", "Diferencial parcial", "box_wrapper .79 · G-code y RS485 interceptados", "Se observó una solicitud de avance antes de 0x10 con stage=6. La secuencia completa y el criterio de fin siguen pendientes."),
    ("Descarga y retracción", "Diferencial parcial", "box_wrapper .79 en QEMU", "Formato de 0x11 y resultados del transporte cotejados. Secuencia interna pendiente."),
    ("Cambio de filamento", "Simulación", "Macros F018 y máquina virtual", "Orden de hitos documentado. La interacción completa con el extrusor sigue pendiente."),
    ("Presencia en 1D", "Observación física", "Klippy · fase 4.8", "La posición 4 de 0x03 volvió al valor inicial tras reinsertar. Queda pendiente usarla como condición de control."),
    ("Cancelación, paro y recuperación", "Simulación", "Máquina de estados del banco", "La parada permanece enclavada. Cancelación y recuperación nativas pendientes."),
    ("RFID", "Bloqueado", "Llamador .79 y registros G32", "La máscara está cotejada. Faltan respuestas 0x02 reales."),
)
SAMPLE_STATUSES = {"ack": 0, "state-error": 3, "missing": None}


def json_value(value):
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return json_value(asdict(value))
    if isinstance(value, bytes):
        return value.hex(" ").upper()
    if isinstance(value, dict):
        return {key: json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(item) for item in value]
    return value


def frame_info(raw, direction, at, kind, profile=Profile.G32_152):
    row = {"at": at, "direction": direction, "kind": kind, "raw": json_value(raw)}
    if raw is None:
        return dict(row, error="Pérdida de enlace")
    if len(raw) >= 6:
        row.update(address=f"{raw[1]:02X}", function=f"{raw[4]:02X}",
                   status=f"{raw[3]:02X}", data=json_value(raw[5:-1]),
                   crc=f"{raw[-1]:02X}", calculated=f"{crc8_smbus(raw[2:-1]):02X}")
    try:
        frame = Frame.decode(raw)
    except ValueError as error:
        return dict(row, error=str(error))
    if direction == "RX" and (frame.address, frame.function) == (STEER_ADDRESS, STEER_FUNCTION):
        reply = decode_reply(raw)
        row["decoded"] = {"label": reply.label, "opaque_payload": json_value(reply.opaque_payload),
                          "evidence": "Proyección .79 en QEMU. Sin recepción física documentada."}
        return row
    if direction != "RX" or frame.address != 1:
        return row
    if frame.function == 3 and frame.status == 0 and len(frame.payload) == 4:
        reply = decode_remaining(raw, 15) if kind == "Correlacionada" else None
        row["fields"] = [byte_field(i, byte, slot, "parcial",
                                   "Posición del parser .79. Contraste físico disponible para D.")
                         for i, (slot, byte) in enumerate(zip(SLOTS, frame.payload), 1)]
        if reply:
            row["decoded"] = json_value(reply.values)
    elif frame.function == 10:
        try:
            decoded = (decode_status(raw, profile) if profile == Profile.G32_152
                       else legacy_status_projection()(raw))
        except ValueError as error:
            return dict(row, error=str(error))
        row["decoded"] = json_value(decoded)
        if profile == Profile.G32_152 and decoded.telemetry:
            names = ("temperature", "dry_and_humidity", "Byte opaco", "mode", "Byte opaco", "slot_rfid_scrap")
            row["fields"] = [byte_field(i, byte, name, "desconocido" if i in (3, 5) else "parcial",
                                       "Semántica física pendiente. La proyección nativa está documentada.")
                             for i, (name, byte) in enumerate(zip(names, frame.payload), 1)]
    return row


def byte_field(i, byte, name, evidence, detail):
    return {"position": i, "hex": f"{byte:02X}", "name": name, "evidence": evidence, "detail": detail}


def reply_for(fn, profile, status=0):
    payload = bytes((8, 24, 45, 0)) if fn == 3 else (
        bytes((26, 34, 0, 2, 0, 0)) if profile == Profile.G32_152 else bytes((17, 30, 0, 2)))
    return Frame.from_caller(bytes((1, len(payload) + 3, status, fn)) + payload).raw


class Monitor:
    def __init__(self):
        self.context = None
        self.rows = []
        self.replay = []
        self.operation = None
        self.steer = self.companion = self.periodic = None
        self.rack = self.rack_read = None

    def close(self):
        if self.context:
            self.context.__exit__(None, None, None)
            self.context = None
        self.operation = None
        self.steer = self.companion = self.periodic = None
        self.rack = self.rack_read = None

    def query(self, fn, scenario, profile):
        profile = Profile(profile)
        if fn in ("rack", "rack-shared"):
            self.query_rack(fn, scenario, profile)
            return
        if fn in ("steer", "shared", "periodic"):
            self.query_steer(fn, scenario, profile)
            return
        if fn not in ("03", "0A") or scenario not in ("normal", "retry", "crc", "spontaneous", "lost"):
            raise ValueError("Consulta o escenario inválido")
        if fn == "03" and (profile != Profile.G32_152 or scenario == "retry"):
            raise ValueError("La consulta 03 se ofrece para G32 sin reintento en este banco")
        request = REMAINING_REQUEST if fn == "03" else STATUS_REQUEST
        wire = Frame.from_caller(request).raw
        received = reply_for(int(fn, 16), profile)
        result = {"crc": received[:-1] + bytes((received[-1] ^ 1,)), "lost": None}.get(scenario, received)
        arrivals = (Arrival(.02, result),)
        bus = VirtualBus(([Exchange(wire, ())] if scenario == "retry" else []) + [Exchange(wire, arrivals)], trace=True)
        self.open_bus(bus, profile)
        if scenario == "spontaneous":
            bus.inject(Arrival(.01, reply_for(10, profile)))
        self.operation = (self.controller.read_remaining(.05) if fn == "03" else
                          self.controller.read_state(.05, retries=int(scenario == "retry")))
        self.controller.tick(0)
        self._refresh()

    def open_bus(self, bus, profile):
        self.close()
        context = select("open", bus)
        wrapper = context.__enter__().wrapper
        self.context = context
        self.bus, self.profile = bus, profile
        self.controller = VirtualCFSController(wrapper, profile=profile)
        self.session = wrapper.session
        return wrapper

    def query_steer(self, mode, scenario, profile):
        allowed = ("normal", "crc", "spontaneous", "lost") if mode == "steer" else ("normal",)
        if profile != Profile.G32_152 or scenario not in allowed:
            raise ValueError("Usa el perfil G32 y un escenario disponible para Steer")
        wire = Frame.from_caller(STEER_REQUEST).raw
        reply = Frame.from_caller(bytes((STEER_ADDRESS, 3, 0, STEER_FUNCTION))).raw
        result = {"crc": reply[:-1] + bytes((reply[-1] ^ 1,)), "lost": None}.get(scenario, reply)
        exchange = Exchange(wire, (Arrival(.02, result),))
        exchanges = [exchange]
        if mode == "shared":
            cfs = Frame.from_caller(STATUS_REQUEST).raw
            exchanges.append(Exchange(cfs, (Arrival(.02, reply_for(10, profile)),)))
        elif mode == "periodic":
            exchanges.extend((exchange, Exchange(wire, ())))
        bus = VirtualBus(exchanges, trace=True)
        self.steer = VirtualSteer(self.open_bus(bus, profile))
        if scenario == "spontaneous":
            bus.inject(Arrival(.01, reply))
        if mode == "periodic":
            self.periodic = self.steer.start_periodic(.05)
        else:
            self.operation = self.steer.read(.05)
        if mode == "shared":
            self.companion = self.controller.read_state(.05)
        self.controller.tick(0)
        self._refresh()

    def query_rack(self, mode, scenario, profile):
        if profile != Profile.G32_152 or scenario != "normal":
            raise ValueError("El rack solo ofrece el escenario de lectura F018 sin respuesta")
        rack_wire = Frame.from_caller(RACK_REQUEST).raw
        shared = mode == "rack-shared"
        exchanges = []
        if shared:
            steer_wire = Frame.from_caller(STEER_REQUEST).raw
            steer_reply = Frame.from_caller(bytes((STEER_ADDRESS, 3, 0, STEER_FUNCTION))).raw
            cfs_wire = Frame.from_caller(STATUS_REQUEST).raw
            exchanges.extend((
                Exchange(steer_wire, (Arrival(.02, steer_reply),)),
                Exchange(cfs_wire, (Arrival(.02, reply_for(10, profile)),)),
            ))
        exchanges.append(Exchange(rack_wire, ()))
        wrapper = self.open_bus(VirtualBus(exchanges, trace=True), profile)
        self.rack = VirtualFilamentRack(wrapper)
        self.rack.on_auto_address_start()
        if shared:
            self.steer = VirtualSteer(wrapper)
            self.operation = self.steer.read(.05)
            self.companion = self.controller.read_state(.05)
        self.rack_read = self.rack.read_rfid(.05)
        if not shared:
            self.operation = self.rack_read
        self.controller.tick(0)
        self._refresh()

    def cancel_steer(self):
        if self.steer is None:
            raise ValueError("Prepara una consulta Steer virtual")
        if self.periodic is not None:
            self.steer.cancel_periodic(self.periodic)
            self.periodic = None
        elif self.operation:
            self.operation.cancel()
        self._refresh()

    def advance(self):
        if self.context is None:
            raise ValueError("Prepara una consulta virtual")
        step = 5.025 if self.periodic is not None else .025
        self.controller.tick(round(self.bus.now + step, 6))
        self._refresh()

    def _refresh(self):
        unmatched = list(self.bus.unmatched)
        delivered = {operation.result().raw for operation in (self.operation, self.companion, self.rack_read) if operation}
        if self.steer:
            delivered.add(self.steer.last_periodic_reply)
        self.rows = []
        for at, direction, raw in self.bus.trace:
            kind = "Consulta" if direction == "TX" else "Recibida"
            if direction == "RX" and raw in unmatched:
                unmatched.remove(raw)
                kind = "Espontánea"
            elif direction == "RX" and raw is not None and raw in delivered:
                kind = "Correlacionada"
            self.rows.append(frame_info(raw, direction, at, kind, self.profile))

    def import_records(self, document):
        records = document.get("records") if type(document) is dict else None
        if not isinstance(records, list) or not 1 <= len(records) <= 4000:
            raise ValueError("El JSON debe contener entre 1 y 4000 registros")
        with select("open", VirtualBus()) as opened:
            controller = VirtualCFSController(opened.wrapper, profile=Profile.G32_152)
            observed = list(controller.replay(records))
        rows = []
        start = None
        observations = iter(observed)
        for item in records:
            direction = item["direction"]
            if direction not in ("rx", "tx"):
                raise ValueError("Dirección de registro inválida")
            if not item["time_local"]:
                continue
            timestamp = datetime.strptime(item["time_local"], "%Y-%m-%d %H:%M:%S,%f")
            start = start or timestamp
            raw = bytes.fromhex(item["rx_frame"] if direction == "rx" else item["tx_caller"])
            if direction == "tx":
                raw = Frame.from_caller(raw).raw
            kind = "TX reconstruida" if direction == "tx" else "Replay pasivo"
            info = frame_info(raw, direction.upper(), (timestamp-start).total_seconds(), kind)
            if direction == "rx" and raw[1] == 1 and raw[4] in (3, 10):
                _, observation = next(observations)
                if observation.reason:
                    info["observation"] = observation.reason
            rows.append(info)
        self.replay = rows

    def state(self):
        return {"rows": self.rows, "replay": self.replay,
                "state": json_value(self.operation.result()) if self.operation else None,
                "companion": json_value(self.companion.result()) if self.companion else None,
                "session": self.session.status() if self.context else None,
                "steer": self.steer.get_status() if self.steer else None,
                "steer_periodic": self.periodic is not None,
                "rack": json_value({"read": self.rack_read.result(), "initial_status": self.rack.get_status(),
                                    "address_event": self.rack.address_ready,
                                    "fallback": fallback_targets(), "plan": plan_purge(F018_PURGE)})
                if self.rack else None,
                "retries": max(0, len(self.bus.transmitted)-1)
                if self.operation and self.steer is None and self.rack is None else 0}


class CFS:
    def __init__(self):
        self.context = None
        self.reset()

    def close(self):
        if self.context:
            self.context.__exit__(None, None, None)

    def reset(self):
        self.close()
        self.bus = VirtualBus()
        self.context = select("open", self.bus)
        self.controller = VirtualCFSController(self.context.__enter__().wrapper, profile=Profile.G32_152)
        self.filament = self.controller.filament
        self.epoch = uuid4().hex
        self.sample_feedback = None
        self.slots = [Presence.EMPTY] * 4
        self.head = Presence.EMPTY
        self.slot = "A"

    def action(self, data):
        action = data["action"]
        if action in ("insert", "remove", "select"):
            slot = data["slot"]
            if slot not in tuple(SLOTS):
                raise ValueError("Ranura inválida")
            self.slot = slot
            if action != "select":
                self.slots[SLOTS.index(slot)] = Presence.PRESENT if action == "insert" else Presence.EMPTY
        elif action == "start":
            self.filament.start(data["operation"], self.slot, self.snapshot(), target=data.get("target"))
        elif action in ("signal", "native-sample"):
            command = self.filament.current
            if (command is None or data.get("epoch") != self.epoch
                    or type(data.get("token")) is not int or command.token != data["token"]):
                raise ValueError("La confirmación debe corresponder al paso vigente")
            if action == "native-sample":
                status = SAMPLE_STATUSES[data["sample"]]
                raw = None if status is None else Frame.from_caller(bytes((1, 3, status, 0x10))).raw
                self.sample_feedback = command, self.filament.inspect_feed_reply(command, raw)
            else:
                signal = Signal(data["signal"])
                head = Presence(data["head"])
                self.head = head
                self.filament.observe(command, signal, self.snapshot())
        elif action == "cancel":
            self.filament.cancel()
        elif action == "recover":
            self.filament.recover(self.snapshot())
        elif action == "disconnect":
            self.bus.disconnect()
            self.filament.poll()
        elif action == "stop":
            self.controller.stop()
        elif action == "head":
            self.head = Presence(data["head"])
        elif action == "reset":
            self.reset()
        else:
            raise ValueError("Operación CFS desconocida")

    def snapshot(self):
        return Snapshot(tuple(self.slots), self.head, True, True)

    def state(self):
        current = self.filament.current
        feedback = self.sample_feedback[1] if self.sample_feedback and self.sample_feedback[0] is current else None
        return json_value({"sample_feedback": feedback, "sample_available": current is not None and current.step is Step.FEED,
                           "evidence": CFS_EVIDENCE, "slots": dict(zip(SLOTS, self.slots)), "head": self.head, "selected": self.slot,
                           "phase": self.filament.phase, "command": self.filament.current,
                           "trace": self.filament.trace[-16:], "diagnostics": self.filament.diagnostics[-12:],
                           "bus": self.bus.state, "epoch": self.epoch})


class Recovery:
    def __init__(self, vault=None):
        self.vault = vault
        self.reset()

    def reset(self):
        self.disk = VirtualDisk()
        self.backup = self.disk.snapshot()
        self.last = None

    def action(self, action):
        if action not in ("reset", "restore", "restore-cut", "install", "boot-fail",
                          "power-cut", "corrupt", "bad-image", "boot"):
            raise ValueError("Escenario de recuperación desconocido")
        try:
            if action == "reset":
                self.reset()
            elif action in ("restore", "restore-cut"):
                self.disk.restore(self.backup, fail_during="selector" if action == "restore-cut" else None)
            elif action == "boot":
                self.disk.boot()
            elif action == "corrupt":
                self.disk.regions[f"rootfs{self.disk.active}"] = b"corrupted:virtual"
                self.disk.boot()
            else:
                details = {"bootable": False} if action == "boot-fail" else {}
                if action == "bad-image":
                    details["hashes"] = ("bad", "bad")
                self.disk.install_experimental(sample_candidate(**details), self.backup,
                                               fail_during="rootfsA" if action == "power-cut" else None)
        except (BootFailure, Interrupted, ValueError) as error:
            self.last = {"action": action, "ok": False, "detail": str(error)}
        else:
            self.last = {"action": action, "ok": True}

    def state(self):
        hashes = self.disk.hashes()
        base = dict(self.backup.hashes)
        return {"active": self.disk.active, "hashes": hashes, "baseline": base,
                "matches": hashes == base, "calibrations": hashes["calibrations"] == base["calibrations"],
                "last": self.last, "partitions": PARTITION_BYTES, "images": list(ARTIFACTS),
                "vault": self.vault is not None}

    def image(self, name):
        if name not in ARTIFACTS:
            raise ValueError("Imagen fuera del catálogo fijo")
        return image_info(ROOT / "upstream/official-images" / name, name)

    def verify(self):
        if self.vault is None:
            raise ValueError("Inicia el laboratorio con una bóveda local autorizada")
        return verify_backup(self.vault / "backup", read_manifest(self.vault / "manifest.json"))
