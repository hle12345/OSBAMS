"""Live battery measurement, fuel-gauge, health, and cycle accounting.

This module deliberately separates measured telemetry from derived values.  It
does not turn pack voltage into a universal percentage: a SOC value requires a
qualified battery identity, a qualified usable capacity, and a trusted initial
reference (BMS, known endpoint, or a chemistry-specific relaxed-OCV model).

The firmware convention is discharge-positive current.  Therefore positive
current removes charge and negative current adds charge::

    Q_remaining(t) = Q_remaining(t0) - integral(I dt) / 3600

All cumulative integration is driven by one ordered telemetry stream.  Gaps,
backward timestamps, invalid samples, and battery identity changes are explicit
quality events; they are never silently integrated across.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Deque, Iterable, Optional


class MeasurementQuality(str, Enum):
    VERIFIED = "VERIFIED_MEASURED"
    ESTIMATED = "ESTIMATED"
    SIMULATED = "SIMULATED"
    STALE = "STALE"
    UNAVAILABLE = "UNAVAILABLE"


class OperatingMode(str, Enum):
    REST = "REST"
    DISCHARGING = "DISCHARGING"
    CHARGING = "CHARGING_MEASURED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class TelemetrySample:
    """One source-matched terminal measurement.

    ``current_a`` follows OSBAMS' discharge-positive convention.  ``source_valid``
    must be false for parser failures, stale packets, sensor faults, or a
    battery identity mismatch.  ``power_w`` may be omitted and is then derived
    from the measured terminal voltage and current.
    """

    timestamp_s: float
    voltage_v: float
    current_a: float
    power_w: Optional[float] = None
    temperature_c: Optional[float] = None
    sequence: Optional[int] = None
    battery_id: Optional[str] = None
    source_quality: MeasurementQuality = MeasurementQuality.VERIFIED
    source_valid: bool = True
    hardware_state: str = "UNKNOWN"


@dataclass(frozen=True)
class EstimatorConfig:
    residual_current_a: float = 0.05
    max_gap_s: float = 10.0
    recent_window_s: float = 120.0
    current_uncertainty_a: float = 0.02
    initial_soc_uncertainty_pct: float = 5.0
    bms_soc_uncertainty_pct: float = 2.0
    rest_stability_window_s: float = 60.0
    rest_stability_spread_v: float = 0.02
    power_tolerance_w: float = 2.0
    power_tolerance_fraction: float = 0.05


@dataclass(frozen=True)
class FuelGaugeSnapshot:
    battery_id: Optional[str]
    mode: OperatingMode
    voltage_v: Optional[float]
    current_a: Optional[float]
    power_w: Optional[float]
    temperature_c: Optional[float]
    capacity_ah: Optional[float]
    remaining_ah: Optional[float]
    soc_pct: Optional[float]
    soc_uncertainty_pct: Optional[float]
    soc_quality: MeasurementQuality
    initialization_source: Optional[str]
    c_rate: Optional[float]
    average_current_a: Optional[float]
    average_power_w: Optional[float]
    elapsed_s: float
    charged_ah: float
    discharged_ah: float
    charged_wh: float
    discharged_wh: float
    time_to_empty_s: Optional[float]
    time_to_full_s: Optional[float]
    rest_elapsed_s: float
    rest_voltage_stable: Optional[bool]
    stale: bool
    quality_events: tuple[str, ...]


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(float(value))


class FuelGaugeEngine:
    """Coulomb-counting fuel gauge with explicit qualification gates."""

    def __init__(
        self,
        battery_id: Optional[str],
        usable_capacity_ah: Optional[float],
        *,
        initial_soc_pct: Optional[float] = None,
        initial_soc_source: Optional[str] = None,
        bms_soc_pct: Optional[float] = None,
        config: Optional[EstimatorConfig] = None,
    ) -> None:
        self.config = config or EstimatorConfig()
        self.battery_id = str(battery_id) if battery_id is not None else None
        self.capacity_ah = self._qualified_capacity(usable_capacity_ah)
        self.remaining_ah: Optional[float] = None
        self.initialization_source: Optional[str] = None
        self.soc_uncertainty_pct: Optional[float] = None
        self._initialize(initial_soc_pct, initial_soc_source, bms_soc_pct)

        self.last_sample: Optional[TelemetrySample] = None
        self.last_power_w: Optional[float] = None
        self.last_mode = OperatingMode.UNKNOWN
        self.elapsed_s = 0.0
        self.charged_ah = 0.0
        self.discharged_ah = 0.0
        self.charged_wh = 0.0
        self.discharged_wh = 0.0
        self.rest_elapsed_s = 0.0
        self.rest_voltage_stable: Optional[bool] = None
        self._history: Deque[tuple[float, float, float, float]] = deque()
        self._quality_events: list[str] = []
        self._signed_ah = 0.0
        self._signed_wh = 0.0

    @staticmethod
    def _qualified_capacity(value: Optional[float]) -> Optional[float]:
        if value is None or not _finite(value) or float(value) <= 0:
            return None
        return float(value)

    def _initialize(
        self,
        initial_soc_pct: Optional[float],
        initial_soc_source: Optional[str],
        bms_soc_pct: Optional[float],
    ) -> None:
        if self.battery_id is None or self.capacity_ah is None:
            return
        source = initial_soc_source
        value = initial_soc_pct
        uncertainty = self.config.initial_soc_uncertainty_pct
        if _finite(bms_soc_pct) and 0 <= float(bms_soc_pct) <= 100:
            value = float(bms_soc_pct)
            source = "BMS"
            uncertainty = self.config.bms_soc_uncertainty_pct
        if _finite(value) and 0 <= float(value) <= 100 and source:
            self.remaining_ah = self.capacity_ah * float(value) / 100.0
            self.initialization_source = str(source)
            self.soc_uncertainty_pct = float(uncertainty)

    @property
    def soc_available(self) -> bool:
        return self.remaining_ah is not None and self.capacity_ah is not None

    @property
    def quality_events(self) -> tuple[str, ...]:
        return tuple(self._quality_events)

    def _event(self, message: str) -> None:
        if message not in self._quality_events:
            self._quality_events.append(message)

    def _mode_for(self, current_a: float) -> OperatingMode:
        if current_a > self.config.residual_current_a:
            return OperatingMode.DISCHARGING
        if current_a < -self.config.residual_current_a:
            return OperatingMode.CHARGING
        return OperatingMode.REST

    def _power_for(self, sample: TelemetrySample) -> float:
        derived = sample.voltage_v * sample.current_a
        if sample.power_w is None or not _finite(sample.power_w):
            return derived
        measured = float(sample.power_w)
        allowed = max(self.config.power_tolerance_w,
                      abs(derived) * self.config.power_tolerance_fraction)
        if abs(measured - derived) > allowed:
            self._event("POWER_CHANNEL_DISAGREEMENT")
            return derived
        return measured

    def _trim_history(self, now_s: float) -> None:
        cutoff = now_s - max(self.config.recent_window_s,
                             self.config.rest_stability_window_s)
        while self._history and self._history[0][0] < cutoff:
            self._history.popleft()

    def _recent_rate(self, mode: OperatingMode) -> Optional[float]:
        if not self.last_sample or len(self._history) < 2:
            return None
        now = self.last_sample.timestamp_s
        cutoff = now - self.config.recent_window_s
        points = [p for p in self._history if p[0] >= cutoff]
        if len(points) < 2:
            return None
        first, last = points[0], points[-1]
        dt = last[0] - first[0]
        if dt <= 0:
            return None
        avg_i = sum(p[2] for p in points) / len(points)
        if mode is OperatingMode.DISCHARGING:
            return avg_i if avg_i > self.config.residual_current_a else None
        if mode is OperatingMode.CHARGING:
            return -avg_i if avg_i < -self.config.residual_current_a else None
        return None

    @staticmethod
    def _signed_areas(first: float, last: float, duration_s: float) -> tuple[float, float]:
        """Return positive-area and negative-area magnitudes for a linear segment."""
        if duration_s <= 0:
            return 0.0, 0.0
        if first >= 0 and last >= 0:
            return (first + last) * duration_s / 2.0, 0.0
        if first <= 0 and last <= 0:
            return 0.0, -(first + last) * duration_s / 2.0
        # Current/power crossed zero; split at the crossing so a charge to
        # discharge transition cannot cancel two different physical totals.
        fraction = -first / (last - first)
        before_s = duration_s * fraction
        after_s = duration_s - before_s
        before_area = abs(first) * before_s / 2.0
        after_area = abs(last) * after_s / 2.0
        return (before_area, after_area) if first >= 0 else (after_area, before_area)

    def ingest(self, sample: TelemetrySample) -> FuelGaugeSnapshot:
        """Consume one sample and return a UI-safe immutable snapshot."""
        if self.battery_id is None:
            self._event("BATTERY_ID_UNAVAILABLE")
        elif sample.battery_id is not None and str(sample.battery_id) != self.battery_id:
            self._event("BATTERY_ID_CHANGED")
            return self.snapshot(stale=True)

        if not sample.source_valid or sample.source_quality in (
            MeasurementQuality.STALE, MeasurementQuality.UNAVAILABLE):
            self._event("INVALID_OR_STALE_TELEMETRY")
            return self.snapshot(stale=True)
        if not all(_finite(v) for v in (sample.timestamp_s, sample.voltage_v, sample.current_a)):
            self._event("NONFINITE_TELEMETRY")
            return self.snapshot(stale=True)

        mode = self._mode_for(float(sample.current_a))
        previous_mode = self.last_mode
        power_w = self._power_for(sample)
        previous = self.last_sample
        dt: Optional[float] = None
        integrate = previous is not None
        if previous is not None:
            dt = float(sample.timestamp_s) - float(previous.timestamp_s)
            if dt <= 0:
                self._event("TIMESTAMP_NOT_MONOTONIC")
                integrate = False
            elif dt > self.config.max_gap_s:
                self._event("SAMPLE_GAP_NOT_INTEGRATED")
                integrate = False

        if integrate and dt is not None:
            avg_i = (previous.current_a + sample.current_a) / 2.0
            previous_power = self.last_power_w if self.last_power_w is not None else previous.voltage_v * previous.current_a
            avg_p = (previous_power + power_w) / 2.0
            delta_ah = avg_i * dt / 3600.0
            delta_wh = avg_p * dt / 3600.0
            discharge_as, charge_as = self._signed_areas(
                previous.current_a, sample.current_a, dt)
            discharge_ws, charge_ws = self._signed_areas(
                previous_power, power_w, dt)
            self._signed_ah += delta_ah
            self._signed_wh += delta_wh
            self.discharged_ah += discharge_as / 3600.0
            self.charged_ah += charge_as / 3600.0
            self.discharged_wh += discharge_ws / 3600.0
            self.charged_wh += charge_ws / 3600.0
            self.elapsed_s += dt
            if self.remaining_ah is not None and self.capacity_ah is not None:
                self.remaining_ah = min(self.capacity_ah,
                                        max(0.0, self.remaining_ah - delta_ah))
                drift_ah = self.config.current_uncertainty_a * dt / 3600.0
                drift_pct = drift_ah / self.capacity_ah * 100.0
                self.soc_uncertainty_pct = min(100.0, math.sqrt(
                    (self.soc_uncertainty_pct or 0.0) ** 2 + drift_pct ** 2))

        self.last_sample = sample
        self.last_power_w = power_w
        self.last_mode = mode
        self._history.append((sample.timestamp_s, sample.voltage_v,
                              sample.current_a, power_w))
        self._trim_history(sample.timestamp_s)

        if mode is OperatingMode.REST:
            if previous_mode is OperatingMode.REST and dt is not None and integrate:
                self.rest_elapsed_s += dt
            elif previous_mode is not OperatingMode.REST:
                # Rest starts at the first residual-current sample; do not
                # count the preceding loaded interval as relaxation time.
                self.rest_elapsed_s = 0.0
            rest_points = [p for p in self._history
                           if sample.timestamp_s - p[0] <= self.config.rest_stability_window_s]
            if len(rest_points) >= 2 and self.rest_elapsed_s >= self.config.rest_stability_window_s:
                volts = [p[1] for p in rest_points]
                self.rest_voltage_stable = max(volts) - min(volts) <= self.config.rest_stability_spread_v
        else:
            self.rest_elapsed_s = 0.0
            self.rest_voltage_stable = None

        return self.snapshot()

    def snapshot(self, stale: bool = False) -> FuelGaugeSnapshot:
        sample = self.last_sample
        c_rate = None
        if self.capacity_ah and sample and _finite(sample.current_a):
            c_rate = abs(sample.current_a) / self.capacity_ah
        soc = None
        quality = MeasurementQuality.UNAVAILABLE
        if self.remaining_ah is not None and self.capacity_ah:
            soc = max(0.0, min(100.0, self.remaining_ah / self.capacity_ah * 100.0))
            quality = MeasurementQuality.ESTIMATED
        if stale or sample is None:
            quality = MeasurementQuality.STALE if sample is not None else MeasurementQuality.UNAVAILABLE
        avg_i = None
        avg_p = None
        if self.elapsed_s > 0:
            avg_i = self._signed_ah * 3600.0 / self.elapsed_s
            avg_p = self._signed_wh * 3600.0 / self.elapsed_s
        time_empty = time_full = None
        if self.remaining_ah is not None:
            discharge_rate = self._recent_rate(OperatingMode.DISCHARGING)
            charge_rate = self._recent_rate(OperatingMode.CHARGING)
            if discharge_rate and discharge_rate > 0:
                time_empty = self.remaining_ah / discharge_rate * 3600.0
            if charge_rate and self.capacity_ah:
                time_full = max(0.0, self.capacity_ah - self.remaining_ah) / charge_rate * 3600.0
        return FuelGaugeSnapshot(
            battery_id=self.battery_id,
            mode=self.last_mode,
            voltage_v=None if sample is None else sample.voltage_v,
            current_a=None if sample is None else sample.current_a,
            power_w=self.last_power_w,
            temperature_c=None if sample is None else sample.temperature_c,
            capacity_ah=self.capacity_ah,
            remaining_ah=self.remaining_ah,
            soc_pct=soc,
            soc_uncertainty_pct=self.soc_uncertainty_pct,
            soc_quality=quality,
            initialization_source=self.initialization_source,
            c_rate=c_rate,
            average_current_a=avg_i,
            average_power_w=avg_p,
            elapsed_s=self.elapsed_s,
            charged_ah=self.charged_ah,
            discharged_ah=self.discharged_ah,
            charged_wh=self.charged_wh,
            discharged_wh=self.discharged_wh,
            time_to_empty_s=time_empty,
            time_to_full_s=time_full,
            rest_elapsed_s=self.rest_elapsed_s,
            rest_voltage_stable=self.rest_voltage_stable,
            stale=stale,
            quality_events=tuple(self._quality_events),
        )


@dataclass(frozen=True)
class HealthEvidence:
    measured_capacity_ah: Optional[float]
    reference_capacity_ah: Optional[float]
    measured_discharge_energy_wh: Optional[float] = None
    reference_energy_wh: Optional[float] = None
    dcir_mohm: Optional[float] = None
    temperature_c: Optional[float] = None
    c_rate: Optional[float] = None
    qualified_cycle: bool = False
    measurement_quality: MeasurementQuality = MeasurementQuality.UNAVAILABLE
    history_cycles: int = 0


@dataclass(frozen=True)
class HealthResult:
    capacity_soh_pct: Optional[float]
    energy_soh_pct: Optional[float]
    health_grade: str
    grade_available: bool
    reasons: tuple[str, ...]


class BatteryHealthEngine:
    """SOH calculator that refuses to grade unqualified evidence."""

    def evaluate(self, evidence: HealthEvidence) -> HealthResult:
        reasons: list[str] = []
        capacity_soh = None
        energy_soh = None
        if (evidence.measured_capacity_ah is not None and evidence.reference_capacity_ah
                and evidence.reference_capacity_ah > 0):
            capacity_soh = evidence.measured_capacity_ah / evidence.reference_capacity_ah * 100.0
        else:
            reasons.append("qualified measured and reference capacity are required")
        if evidence.measured_discharge_energy_wh is not None and evidence.reference_energy_wh and evidence.reference_energy_wh > 0:
            energy_soh = evidence.measured_discharge_energy_wh / evidence.reference_energy_wh * 100.0
        if evidence.dcir_mohm is not None:
            reasons.append("DCIR is supporting evidence, not a complete health diagnosis")

        grade_available = bool(
            capacity_soh is not None
            and evidence.qualified_cycle
            and evidence.measurement_quality is MeasurementQuality.VERIFIED
            and evidence.temperature_c is not None
            and 15.0 <= evidence.temperature_c <= 35.0
            and evidence.c_rate is not None
            and evidence.history_cycles >= 1
        )
        grade = "UNAVAILABLE"
        if not grade_available:
            reasons.append("health grade requires a qualified, verified cycle with defined conditions")
        elif capacity_soh >= 90:
            grade = "A"
        elif capacity_soh >= 80:
            grade = "B"
        elif capacity_soh >= 70:
            grade = "C"
        else:
            grade = "F"
        return HealthResult(capacity_soh, energy_soh, grade, grade_available, tuple(reasons))


@dataclass(frozen=True)
class CycleEfficiency:
    charged_ah: float
    discharged_ah: float
    charged_wh: float
    discharged_wh: float
    coulombic_efficiency_pct: Optional[float]
    energy_efficiency_pct: Optional[float]
    charge_path_loss_wh: Optional[float]
    discharge_path_loss_wh: Optional[float]
    provisional: bool
    reason: str


class CycleAccounting:
    """Signed charge/discharge energy accounting with explicit cycle bounds."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.charged_ah = self.discharged_ah = 0.0
        self.charged_wh = self.discharged_wh = 0.0
        self.charge_path_loss_wh: Optional[float] = None
        self.discharge_path_loss_wh: Optional[float] = None
        self.complete = False
        self.boundary_reason = "cycle boundary not established"

    def update_from_snapshot(self, snapshot: FuelGaugeSnapshot) -> None:
        self.charged_ah = snapshot.charged_ah
        self.discharged_ah = snapshot.discharged_ah
        self.charged_wh = snapshot.charged_wh
        self.discharged_wh = snapshot.discharged_wh

    def set_path_losses(self, *, charge_wh: Optional[float] = None,
                        discharge_wh: Optional[float] = None) -> None:
        self.charge_path_loss_wh = charge_wh
        self.discharge_path_loss_wh = discharge_wh

    def close_cycle(self, *, comparable_endpoints: bool) -> CycleEfficiency:
        self.complete = comparable_endpoints
        self.boundary_reason = "complete comparable cycle" if comparable_endpoints else "incomplete cycle"
        coulombic = None
        energy = None
        if comparable_endpoints and self.charged_ah > 0 and self.charged_wh > 0:
            coulombic = self.discharged_ah / self.charged_ah * 100.0
            energy = self.discharged_wh / self.charged_wh * 100.0
        return self.snapshot()

    def snapshot(self) -> CycleEfficiency:
        coulombic = energy = None
        if self.complete and self.charged_ah > 0 and self.charged_wh > 0:
            coulombic = self.discharged_ah / self.charged_ah * 100.0
            energy = self.discharged_wh / self.charged_wh * 100.0
        return CycleEfficiency(
            charged_ah=self.charged_ah,
            discharged_ah=self.discharged_ah,
            charged_wh=self.charged_wh,
            discharged_wh=self.discharged_wh,
            coulombic_efficiency_pct=coulombic,
            energy_efficiency_pct=energy,
            charge_path_loss_wh=self.charge_path_loss_wh,
            discharge_path_loss_wh=self.discharge_path_loss_wh,
            provisional=not self.complete,
            reason=self.boundary_reason,
        )


def snapshot_from_protocol(sample, *, battery_id: Optional[str] = None) -> TelemetrySample:
    """Adapt an existing protocol-v1/v2 base sample without changing protocol code."""
    return TelemetrySample(
        timestamp_s=sample.time_s,
        voltage_v=sample.voltage_v,
        current_a=sample.current_a,
        power_w=sample.power_w,
        temperature_c=sample.temp_c,
        sequence=getattr(sample, "sequence", None),
        battery_id=battery_id,
        source_quality=MeasurementQuality.VERIFIED if getattr(sample, "crc_valid", False)
        else MeasurementQuality.ESTIMATED,
        source_valid=bool(getattr(sample, "crc_valid", False)) and not sample.has_fault,
        hardware_state=getattr(sample, "state", "UNKNOWN"),
    )
