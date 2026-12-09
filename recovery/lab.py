"""Modelo en memoria de la recuperación. El selector es una abstracción."""
from dataclasses import dataclass, replace
from hashlib import sha256

from recovery.artifacts import FAMILY, PARTITION_BYTES, PROFILE

# La geometría lógica del host aporta límites. Los datos del modelo son sintéticos.
LOGICAL_SLOTS = {side: (f"boot{side}", f"rootfs{side}") for side in ("A", "B")}
CAPACITY = {**PARTITION_BYTES, "config": 65536, "calibrations": 65536, "factory": 65536}
MODEL = (PROFILE, FAMILY, "revision-sintetica")


class Incompatible(ValueError):
    pass


class Interrupted(RuntimeError):
    pass


class BootFailure(RuntimeError):
    pass


def digest(payload):
    return sha256(payload).hexdigest()


@dataclass(frozen=True)
class Snapshot:
    model: tuple
    active: str
    images: tuple
    hashes: tuple


@dataclass(frozen=True)
class Candidate:
    model: tuple
    kernel: bytes
    rootfs: bytes
    hashes: tuple
    bootable: bool = True


class VirtualDisk:
    def __init__(self):
        self.active = "B"
        self.regions = {name: f"original:{name}".encode() for name in CAPACITY}
        self.expected_sides = self._side_hashes()
        self.official = self.hashes()
        self.official_side = self.active
        self.bootable = {"A": True, "B": True}

    def hashes(self):
        return {name: digest(payload) for name, payload in self.regions.items()}

    def _side_hashes(self):
        return {side: tuple(digest(self.regions[name]) for name in names)
                for side, names in LOGICAL_SLOTS.items()}

    def snapshot(self):
        self.boot()
        if self.active != self.official_side or self.hashes() != self.official:
            raise ValueError("El modelo solo captura la línea base oficial inicial")
        return Snapshot(MODEL, self.active, tuple(self.regions.items()), tuple(self.hashes().items()))

    def _validate_snapshot(self, snapshot):
        if snapshot.model != MODEL:
            raise Incompatible("Revisión incompatible")
        images = dict(snapshot.images)
        hashes = dict(snapshot.hashes)
        if (snapshot.active != self.official_side or set(images) != set(CAPACITY) or set(hashes) != set(CAPACITY)
                or len(snapshot.images) != len(CAPACITY) or len(snapshot.hashes) != len(CAPACITY)):
            raise ValueError("Respaldo virtual incompleto")
        for name, payload in images.items():
            if not isinstance(payload, bytes) or not 0 < len(payload) <= CAPACITY[name] or digest(payload) != hashes[name]:
                raise ValueError("Hash o límite de región virtual inválido")
        if hashes != self.official:
            raise ValueError("El respaldo no corresponde a la línea base oficial del modelo")
        return images, hashes

    def _write(self, name, payload, fail_during):
        if fail_during == name:
            half = len(payload) // 2
            self.regions[name] = payload[:half] + self.regions[name][half:]
            raise Interrupted(f"Escritura virtual interrumpida en {name}")
        self.regions[name] = payload

    def restore(self, snapshot, *, fail_during=None):
        images, hashes = self._validate_snapshot(snapshot)
        if fail_during is not None and fail_during not in (*images, "selector"):
            raise ValueError("Punto de fallo fuera de la restauración virtual")
        before = self.hashes()
        for name, payload in images.items():
            if before[name] != hashes[name]:
                self._write(name, payload, fail_during)
        if self.hashes() != hashes:
            raise ValueError("La verificación posterior a restaurar falló")
        if fail_during == "selector":
            raise Interrupted("Corte antes de fijar el selector virtual")
        self.expected_sides = self._side_hashes()
        self.bootable = {"A": True, "B": True}
        self.active = snapshot.active
        self.boot()
        return {"before": before, "after": self.hashes(), "active": self.active}

    def install_experimental(self, candidate, original, *, fail_during=None):
        # El laboratorio exige un respaldo verificable y una línea base intacta antes de escribir.
        _, hashes = self._validate_snapshot(original)
        if self.active != original.active or self.hashes() != hashes:
            raise ValueError("La línea base del respaldo difiere del disco virtual")
        if candidate.model != MODEL:
            raise Incompatible("Revisión incompatible")
        side = "A" if self.active == "B" else "B"
        targets = LOGICAL_SLOTS[side]
        if fail_during is not None and fail_during not in (*targets, "selector"):
            raise ValueError("Punto de fallo fuera del lado virtual")
        images = tuple(zip(targets, (candidate.kernel, candidate.rootfs)))
        if any(not isinstance(data, bytes) or not 0 < len(data) <= CAPACITY[name] for name, data in images):
            raise ValueError("Imagen fuera de límites virtuales")
        expected = tuple(digest(data) for _, data in images)
        if expected != candidate.hashes:
            raise ValueError("Imagen virtual corrupta")
        for name, payload in images:
            self._write(name, payload, fail_during)
        if self._side_hashes()[side] != expected:
            raise ValueError("La verificación del lado virtual falló")
        if fail_during == "selector":
            raise Interrupted("Corte antes de fijar el selector virtual")
        self.expected_sides[side] = expected
        self.bootable[side] = candidate.bootable
        self.active = side
        return self.boot()

    def boot(self):
        if not self.bootable[self.active] or self._side_hashes()[self.active] != self.expected_sides[self.active]:
            raise BootFailure("Fallo de arranque virtual")
        return self.active


def sample_candidate(**overrides):
    kernel, rootfs = b"candidate:boot", b"candidate:rootfs"
    return replace(Candidate(MODEL, kernel, rootfs, (digest(kernel), digest(rootfs))), **overrides)


def run_lab():
    disk = VirtualDisk()
    original = disk.snapshot()
    side = disk.install_experimental(sample_candidate(), original)
    restored = disk.restore(original)
    repeated = disk.restore(original)
    return {
        "scope": "simulacion en memoria",
        "experimental_side": side, "restored_side": restored["active"],
        "backup_matches": restored["after"] == dict(original.hashes),
        "calibrations_preserved": restored["before"]["calibrations"] == restored["after"]["calibrations"],
        "repeated_restore_identical": repeated["before"] == repeated["after"],
        "physical_validated": False,
    }
