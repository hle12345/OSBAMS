"""Shared immutable telemetry contract for host, firmware adapters, and UI.

The envelope intentionally contains both raw transport facts and source
provenance.  Derived battery estimates belong in ``battery_intelligence`` and
must not be smuggled into this transport boundary.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Mapping, Optional


class TelemetryProvenance(str, Enum):
    REAL = "real"
    REPLAY = "replay"
    SIMULATED = "simulated"


class TelemetryQuality(str, Enum):
    VALID = "valid"
    STALE = "stale"
    INVALID = "invalid"
    UNAVAILABLE = "unavailable"


class SensorValidity(str, Enum):
    VALID = "valid"
    INVALID = "invalid"
    UNKNOWN = "unknown"


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(float(value))


@dataclass(frozen=True)
class TelemetryEnvelope:
    """One source measurement and its transport-quality evidence.

    Current is signed by contract: positive means discharge and negative means
    charge.  ``device_time_s`` is the STM32 monotonic clock; ``received_time_s``
    is host receipt time and is never used to repair device-time ordering.
    """

    schema_version: int = 1
    protocol_version: int = 1
    sequence: Optional[int] = None
    device_time_s: Optional[float] = None
    received_time_s: float = 0.0
    voltage_v: Optional[float] = None
    current_a: Optional[float] = None
    power_w: Optional[float] = None
    temperature_c: Optional[float] = None
    flags: int = 0
    hardware_state: str = "UNKNOWN"
    sensor_validity: SensorValidity = SensorValidity.UNKNOWN
    crc_valid: Optional[bool] = None
    provenance: TelemetryProvenance = field(kw_only=True)
    quality: TelemetryQuality = TelemetryQuality.UNAVAILABLE
    battery_id: Optional[str] = None
    mcu_charge_ah: Optional[float] = None
    mcu_energy_wh: Optional[float] = None

    def __post_init__(self) -> None:
        if self.schema_version < 1 or self.protocol_version < 1:
            raise ValueError("schema and protocol versions must be positive")
        if self.sequence is not None and self.sequence < 0:
            raise ValueError("sequence must be non-negative")
        if not _finite(self.received_time_s):
            raise ValueError("received_time_s must be finite")
        if self.device_time_s is not None and not _finite(self.device_time_s):
            raise ValueError("device_time_s must be finite")
        if self.device_time_s is not None and self.device_time_s < 0:
            raise ValueError("device_time_s must be non-negative")
        for name in (
            "voltage_v", "current_a", "power_w", "temperature_c",
            "mcu_charge_ah", "mcu_energy_wh",
        ):
            value = getattr(self, name)
            if value is not None and not _finite(value):
                raise ValueError(f"{name} must be finite")
        if self.quality is TelemetryQuality.VALID:
            if self.sensor_validity is not SensorValidity.VALID:
                raise ValueError("valid telemetry requires valid sensor status")
            if self.provenance is TelemetryProvenance.REAL and self.crc_valid is not True:
                raise ValueError("valid real telemetry requires a valid CRC")

    @property
    def is_usable(self) -> bool:
        return (
            self.quality is TelemetryQuality.VALID
            and self.sensor_validity is SensorValidity.VALID
            and self.voltage_v is not None
            and self.current_a is not None
        )

    def to_mapping(self) -> dict[str, Any]:
        """Return a JSON/SQLite-friendly representation with enum values."""
        result = asdict(self)
        for name in ("sensor_validity", "provenance", "quality"):
            result[name] = result[name].value
        return result

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> "TelemetryEnvelope":
        """Restore an envelope and reject unknown enum values explicitly."""
        data = dict(values)
        crc = data.get("crc_valid")
        if crc is not None:
            if not isinstance(crc, int) or crc not in (0, 1):
                raise ValueError("crc_valid must be a boolean, 0, 1, or NULL")
            data["crc_valid"] = bool(crc)
        try:
            data["sensor_validity"] = SensorValidity(data.get("sensor_validity", "unknown"))
            data["provenance"] = TelemetryProvenance(data.get("provenance"))
            data["quality"] = TelemetryQuality(data.get("quality", "unavailable"))
        except ValueError as exc:
            raise ValueError(f"invalid telemetry quality/provenance: {exc}") from exc
        return cls(**data)
