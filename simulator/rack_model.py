"""Proyecciones y planificación inerte de Filament Rack, perfil F018."""
from collections.abc import Mapping
from dataclasses import dataclass

F018_INTERVAL = 63
F018_PURGE = 140
INITIAL_STATUS = {"vender": "-1", "color_value": "-1", "material_type": "-1"}


def project_status(values: Mapping) -> dict:
    """Proyección separada del estado de entrada, sin interpretar RFID."""
    return dict(values)


@dataclass(frozen=True)
class FallbackTargets:
    temperature: int
    velocity: int


def fallback_targets(configured_temperature=220, configured_velocity=360) -> FallbackTargets:
    """Valores observados cuando el catálogo de material no está disponible."""
    if (type(configured_temperature) is not int or not 140 <= configured_temperature <= 350
            or type(configured_velocity) is not int or not 0 <= configured_velocity <= 900):
        raise ValueError("Valores fuera de los límites de configuración del rack")
    return FallbackTargets(configured_temperature, configured_velocity)


@dataclass(frozen=True)
class PurgePlan:
    segments: tuple[int, ...]
    clean_calls: int


def plan_purge(length: int) -> PurgePlan:
    """Proyección de longitudes F018. Se conserva un último tramo de hasta dos intervalos."""
    if type(length) is not int or not 0 <= length <= 300:
        raise ValueError("Longitud fuera del dominio entero cotejado (0–300)")
    segments = []
    remaining = length
    while remaining > 2 * F018_INTERVAL:
        segments.append(F018_INTERVAL)
        remaining -= F018_INTERVAL
    if remaining:
        segments.append(remaining)
    return PurgePlan(tuple(segments), len(segments))
