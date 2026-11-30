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
from dataclasses import dataclass
from enum import Enum
from typing import Deque, Optional

from .telemetry_schema import TelemetryEnvelope, TelemetryProvenance, TelemetryQuality


TRUSTED_SOC_SOURCES = frozenset({"BMS", "KNOWN_ENDPOINT", "QUALIFIED_RELAXED_OCV"})
_DEVICE_TIME_MODULUS_S = (1 << 32) / 1000.0
_DEVICE_TIME_HALF_RANGE_S = _DEVICE_TIME_MODULUS_S / 2.0
_SEQUENCE_MODULUS = 1 << 32
_SEQUENCE_HALF_RANGE = 1 << 31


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

    timestamp_s: Optional[float]
    voltage_v: Optional[float]
    current_a: Optional[float]
    power_w: Optional[float] = None
    temperature_c: Optional[float] = None
    sequence: Optional[int] = None
    battery_id: Optional[str] = None
    source_quality: MeasurementQuality = MeasurementQuality.VERIFIED
    source_valid: bool = True
    hardware_state: str = "UNKNOWN"
    provenance: Optional[TelemetryProvenance] = None
    telemetry_quality: Optional[TelemetryQuality] = None
    source_envelope: Optional[TelemetryEnvelope] = None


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
    telemetry_provenance: Optional[TelemetryProvenance] = None
    telemetry_quality: Optional[TelemetryQuality] = None
    telemetry_issue: Optional[str] = None
    telemetry_continuous: bool = True
    battery_matched: bool = False
    power_measured: bool = False
    stream_epoch: int = 0
    # Elapsed time in the currently qualified derived operating mode.  This is
    # deliberately separate from ``elapsed_s`` (which spans the usable stream)
    # and resets at mode changes or continuity boundaries.
    state_elapsed_s: float = 0.0


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(float(value))


def _source_quality(provenance: Optional[TelemetryProvenance]) -> MeasurementQuality:
    if provenance is TelemetryProvenance.REAL:
        return MeasurementQuality.VERIFIED
    if provenance is TelemetryProvenance.SIMULATED:
        return MeasurementQuality.SIMULATED
    return MeasurementQuality.ESTIMATED


def _local_envelope(envelope: TelemetryEnvelope) -> TelemetryEnvelope:
    # The desktop script imports services.*, while repository callers can use desktop.services.*.
    if isinstance(envelope, TelemetryEnvelope):
        return envelope
    return TelemetryEnvelope.from_mapping(envelope.to_mapping())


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
        self.battery_id = str(battery_id).strip() if battery_id is not None else None
        self.capacity_ah = self._qualified_capacity(usable_capacity_ah) if self.battery_id else None
        self.remaining_ah: Optional[float] = None
        self.initialization_source: Optional[str] = None
        self.soc_uncertainty_pct: Optional[float] = None
        self._initial_uncertainty_pct = 0.0
        self._initialize(initial_soc_pct, initial_soc_source, bms_soc_pct)

        self.last_sample: Optional[TelemetrySample] = None
        self.last_power_w: Optional[float] = None
        self._power_measured = False
        self.last_mode = OperatingMode.UNKNOWN
        self._reset_totals()
        self.rest_elapsed_s = 0.0
        self.rest_voltage_stable: Optional[bool] = None
        self._history: Deque[tuple[float, float, float, float]] = deque()
        self._quality_events: list[str] = []
        self._stream = None
        self._legacy_provenance = None
        self._stream_epoch = 0
        self._order: Optional[tuple[Optional[int], float]] = None
        self._timeline_s: Optional[float] = None
        self._mode_started_timeline_s: Optional[float] = None
        self._telemetry_provenance: Optional[TelemetryProvenance] = None
        self._telemetry_quality: Optional[TelemetryQuality] = None
        self._telemetry_issue: Optional[str] = None
        self._continuity_lost = False
        self._battery_matched = False

    def _reset_totals(self) -> None:
        self.elapsed_s = 0.0
        self.charged_ah = self.discharged_ah = 0.0
        self.charged_wh = self.discharged_wh = 0.0
        self._signed_ah = self._signed_wh = 0.0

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
        if not self.battery_id or self.capacity_ah is None:
            return
        source = initial_soc_source.strip().upper() if isinstance(initial_soc_source, str) else None
        value = initial_soc_pct
        if _finite(bms_soc_pct) and 0 <= float(bms_soc_pct) <= 100:
            value = float(bms_soc_pct)
            source = "BMS"
        if _finite(value) and 0 <= float(value) <= 100 and source in TRUSTED_SOC_SOURCES:
            self.remaining_ah = self.capacity_ah * float(value) / 100.0
            self.initialization_source = source
            self.soc_uncertainty_pct = (self.config.bms_soc_uncertainty_pct if source == "BMS"
                                        else self.config.initial_soc_uncertainty_pct)
            self._initial_uncertainty_pct = self.soc_uncertainty_pct

    @property
    def soc_available(self) -> bool:
        return (self.remaining_ah is not None and not self._continuity_lost
                and (self._telemetry_quality is None or
                     (self._telemetry_quality is TelemetryQuality.VALID and self._battery_matched)))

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

    def _power_for(self, sample: TelemetrySample) -> tuple[float, bool]:
        derived = sample.voltage_v * sample.current_a
        if sample.power_w is None or not _finite(sample.power_w):
            return derived, False
        measured = float(sample.power_w)
        allowed = max(self.config.power_tolerance_w,
                      abs(derived) * self.config.power_tolerance_fraction)
        if abs(measured - derived) > allowed or measured * derived < 0 or (derived == 0 and measured != 0):
            self._event("POWER_CHANNEL_DISAGREEMENT")
            return derived, False
        return measured, True

    def _trim_history(self, now_s: float) -> None:
        cutoff = now_s - max(self.config.recent_window_s,
                             self.config.rest_stability_window_s)
        while self._history and self._history[0][0] < cutoff:
            self._history.popleft()

    @staticmethod
    def _forward_time_delta(previous_s: float, current_s: float) -> float:
        """Return elapsed device time, including one accepted uint32 wrap."""
        delta = current_s - previous_s
        if delta >= 0:
            return delta
        wrapped = delta % _DEVICE_TIME_MODULUS_S
        return wrapped if wrapped < _DEVICE_TIME_HALF_RANGE_S else delta

    def _recent_rate(self, mode: OperatingMode) -> Optional[float]:
        if mode is OperatingMode.REST or len(self._history) < 2:
            return None
        now = self._timeline_s
        if now is None:
            return None
        cutoff = now - self.config.recent_window_s
        points = [p for p in self._history if p[0] >= cutoff]
        if len(points) < 2:
            return None
        first, last = points[0], points[-1]
        dt = last[0] - first[0]
        if dt <= 0:
            return None
        amp_seconds = sum((a[2] + b[2]) / 2 * (b[0] - a[0])
                          for a, b in zip(points, points[1:]))
        avg_i = amp_seconds / dt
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

    def ingest(self, sample: TelemetrySample | TelemetryEnvelope) -> FuelGaugeSnapshot:
        """Consume an ordered envelope or a legacy in-process measurement."""
        if not isinstance(sample, TelemetrySample):
            return self._ingest_envelope(_local_envelope(sample))
        if sample.source_envelope is not None:
            return self._ingest_envelope(sample.source_envelope, adapter_valid=sample.source_valid)
        if self._stream is not None:
            self._telemetry_provenance = sample.provenance
            return self._reject_envelope(TelemetryQuality.UNAVAILABLE, "ENVELOPE_REQUIRED")
        return self._ingest_legacy(sample)

    def _interrupt(self, reason: str) -> None:
        self._event(reason)
        self._continuity_lost |= self._order is not None or self.last_sample is not None
        self.last_sample = None
        self.last_power_w = None
        self._timeline_s = None
        self._mode_started_timeline_s = None
        self._power_measured = False
        self.last_mode = OperatingMode.UNKNOWN
        self.rest_elapsed_s = 0.0
        self.rest_voltage_stable = None
        self._history.clear()

    def _reject_envelope(self, quality: TelemetryQuality, reason: str) -> FuelGaugeSnapshot:
        self._interrupt(reason)
        self._telemetry_quality = quality
        self._telemetry_issue = reason
        self._battery_matched = False
        return self.snapshot(stale=True)

    def _change_source(self) -> None:
        self._interrupt("TELEMETRY_SOURCE_CHANGED")
        self._stream_epoch += 1
        self._order = None
        self._reset_totals()

    def _order_issue(self, seq: Optional[int], timestamp: float) -> Optional[str]:
        previous = self._order
        if previous is not None:
            previous_seq, previous_time = previous
            time_delta = (timestamp - previous_time) % _DEVICE_TIME_MODULUS_S
            if time_delta == 0 or time_delta >= _DEVICE_TIME_HALF_RANGE_S:
                return "TIMESTAMP_NOT_MONOTONIC"
            seq_delta = None
            if seq is not None and previous_seq is not None:
                seq_delta = (seq - previous_seq) % _SEQUENCE_MODULUS
                if seq_delta == 0 or seq_delta >= _SEQUENCE_HALF_RANGE:
                    return "SEQUENCE_NOT_MONOTONIC"
        self._order = (seq, timestamp)
        if previous is not None and self.last_sample is not None:
            if (previous_seq is not None and seq is not None
                    and seq_delta is not None and seq_delta != 1):
                return "SEQUENCE_GAP_NOT_INTEGRATED"
            if time_delta > self.config.max_gap_s:
                return "SAMPLE_GAP_NOT_INTEGRATED"
        return None

    def _ingest_envelope(
        self, envelope: TelemetryEnvelope, *, adapter_valid: bool = True,
    ) -> FuelGaugeSnapshot:
        stream = (envelope.provenance, envelope.schema_version, envelope.protocol_version)
        self._telemetry_provenance = envelope.provenance
        if envelope.crc_valid is False and envelope.quality in (TelemetryQuality.VALID, TelemetryQuality.INVALID):
            return self._reject_envelope(TelemetryQuality.INVALID, "CRC_FAILED")
        if envelope.quality is not TelemetryQuality.VALID:
            snapshot = self._reject_envelope(envelope.quality, f"{envelope.quality.name}_TELEMETRY")
            if (stream == self._stream and envelope.quality is TelemetryQuality.UNAVAILABLE
                    and envelope.sequence is None and envelope.device_time_s is None):
                self._order = None
            return snapshot
        if not envelope.is_usable:
            return self._reject_envelope(TelemetryQuality.UNAVAILABLE, "MEASUREMENTS_UNAVAILABLE")
        if self.battery_id and envelope.battery_id and envelope.battery_id != self.battery_id:
            return self._reject_envelope(TelemetryQuality.INVALID, "BATTERY_ID_CHANGED")

        seq, timestamp = envelope.sequence, envelope.device_time_s
        if seq is None or timestamp is None:
            return self._reject_envelope(TelemetryQuality.UNAVAILABLE, "DEVICE_ORDER_UNAVAILABLE")
        if not adapter_valid:
            return self._reject_envelope(TelemetryQuality.INVALID, "BATTERY_ID_CHANGED")
        if stream != self._stream:
            if self._stream is not None or self._order is not None:
                self._change_source()
            self._stream = stream
        reason = self._order_issue(seq, timestamp)
        if reason:
            return self._reject_envelope(TelemetryQuality.INVALID, reason)
        self._telemetry_quality = TelemetryQuality.VALID
        self._battery_matched = bool(self.battery_id and envelope.battery_id == self.battery_id)
        self._telemetry_issue = None
        if not self._battery_matched:
            self._interrupt("BATTERY_ID_UNAVAILABLE")
            self._telemetry_issue = "BATTERY_ID_UNAVAILABLE"
        return self._ingest_sample(snapshot_from_envelope(envelope))

    def _ingest_legacy(self, sample: TelemetrySample) -> FuelGaugeSnapshot:
        reason = None
        if self.battery_id and sample.battery_id is not None and str(sample.battery_id) != self.battery_id:
            reason = "BATTERY_ID_CHANGED"
        elif (not sample.source_valid or sample.telemetry_quality not in (None, TelemetryQuality.VALID)
              or sample.source_quality in (MeasurementQuality.STALE, MeasurementQuality.UNAVAILABLE)):
            reason = "INVALID_OR_STALE_TELEMETRY"
        elif sample.timestamp_s is not None and _finite(sample.timestamp_s) and sample.timestamp_s < 0:
            reason = "NEGATIVE_DEVICE_TIME"
        elif not all(_finite(v) for v in (sample.timestamp_s, sample.voltage_v, sample.current_a)):
            reason = "NONFINITE_TELEMETRY"
        else:
            provenance = sample.provenance
            if sample.source_quality is MeasurementQuality.SIMULATED:
                provenance = TelemetryProvenance.SIMULATED
            if self._order is not None and provenance != self._legacy_provenance:
                self._change_source()
            self._legacy_provenance = provenance
            self._telemetry_provenance = provenance
            self._telemetry_quality = self._telemetry_issue = None
            reason = self._order_issue(sample.sequence, sample.timestamp_s)
        if reason:
            self._interrupt(reason)
            self._battery_matched = False
            self._telemetry_quality = TelemetryQuality.INVALID
            self._telemetry_issue = reason
            # A finite forward sample after a long pause can start a new rest window.
            if reason != "SAMPLE_GAP_NOT_INTEGRATED":
                return self.snapshot(stale=True)
        self._battery_matched = bool(sample.battery_id is not None and str(sample.battery_id) == self.battery_id)
        if not self._battery_matched:
            self._interrupt("BATTERY_ID_UNAVAILABLE")
        return self._ingest_sample(sample)

    def _ingest_sample(self, sample: TelemetrySample) -> FuelGaugeSnapshot:
        mode = self._mode_for(float(sample.current_a))
        previous_mode = self.last_mode
        power_w, power_measured = self._power_for(sample)
        # Anonymous measurements can be displayed but cannot anchor a pack interval.
        previous = self.last_sample
        if previous is not None and (not self._battery_matched or previous.battery_id != self.battery_id):
            previous = None
        dt: Optional[float] = None
        integrate = previous is not None
        if previous is not None:
            dt = self._forward_time_delta(float(previous.timestamp_s), float(sample.timestamp_s))

        if integrate and self._timeline_s is not None and dt is not None:
            timeline_s = self._timeline_s + dt
        else:
            timeline_s = float(sample.timestamp_s)

        if mode is not previous_mode or not integrate or self._mode_started_timeline_s is None:
            self._mode_started_timeline_s = timeline_s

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
            if self.soc_available:
                self.remaining_ah = min(self.capacity_ah,
                                        max(0.0, self.remaining_ah - delta_ah))
                drift_ah = self.config.current_uncertainty_a * self.elapsed_s / 3600.0
                drift_pct = drift_ah / self.capacity_ah * 100.0
                self.soc_uncertainty_pct = min(100.0, math.sqrt(
                    self._initial_uncertainty_pct ** 2 + drift_pct ** 2))

        self.last_sample = sample
        self.last_power_w = power_w
        self._power_measured = power_measured
        self.last_mode = mode
        if mode is not previous_mode or not integrate:
            self._history.clear()
            self.rest_elapsed_s = 0.0
            self.rest_voltage_stable = None
        self._timeline_s = timeline_s
        self._history.append((timeline_s, sample.voltage_v,
                              sample.current_a, power_w))
        self._trim_history(timeline_s)

        if mode is OperatingMode.REST:
            if previous_mode is OperatingMode.REST and dt is not None and integrate:
                self.rest_elapsed_s += dt
            rest_points = [p for p in self._history
                           if timeline_s - p[0] <= self.config.rest_stability_window_s]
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
        if self.capacity_ah and sample and self._battery_matched:
            c_rate = abs(sample.current_a) / self.capacity_ah
        soc = None
        quality = MeasurementQuality.UNAVAILABLE
        if self.soc_available and sample is not None:
            soc = max(0.0, min(100.0, self.remaining_ah / self.capacity_ah * 100.0))
            quality = (MeasurementQuality.SIMULATED if self._telemetry_provenance is TelemetryProvenance.SIMULATED
                       else MeasurementQuality.ESTIMATED)
        if self._telemetry_quality is TelemetryQuality.STALE or (stale and sample is not None):
            quality = MeasurementQuality.STALE
        avg_i = None
        avg_p = None
        if self.elapsed_s > 0:
            avg_i = self._signed_ah * 3600.0 / self.elapsed_s
            avg_p = self._signed_wh * 3600.0 / self.elapsed_s
        time_empty = time_full = None
        rate = self._recent_rate(self.last_mode) if soc is not None and not stale else None
        if rate and self.last_mode is OperatingMode.DISCHARGING:
            time_empty = self.remaining_ah / rate * 3600.0
        if rate and self.last_mode is OperatingMode.CHARGING:
            time_full = (self.capacity_ah - self.remaining_ah) / rate * 3600.0
        return FuelGaugeSnapshot(
            battery_id=self.battery_id,
            mode=self.last_mode,
            voltage_v=None if sample is None else sample.voltage_v,
            current_a=None if sample is None else sample.current_a,
            power_w=self.last_power_w,
            temperature_c=None if sample is None else sample.temperature_c,
            capacity_ah=self.capacity_ah,
            remaining_ah=self.remaining_ah if soc is not None else None,
            soc_pct=soc,
            soc_uncertainty_pct=self.soc_uncertainty_pct if soc is not None else None,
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
            telemetry_provenance=self._telemetry_provenance,
            telemetry_quality=self._telemetry_quality,
            telemetry_issue=self._telemetry_issue,
            telemetry_continuous=not self._continuity_lost,
            battery_matched=self._battery_matched,
            power_measured=self._power_measured,
            stream_epoch=self._stream_epoch,
            state_elapsed_s=(
                max(0.0, self._timeline_s - self._mode_started_timeline_s)
                if self._timeline_s is not None and self._mode_started_timeline_s is not None
                else 0.0
            ),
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
    # This is retained as a capacity-retention diagnostic for compatibility;
    # callers must use soh_pct for the qualified overall-health value.
    capacity_soh_pct: Optional[float]
    energy_soh_pct: Optional[float]
    health_grade: str
    grade_available: bool
    reasons: tuple[str, ...]

    @property
    def soh_pct(self) -> Optional[float]:
        """Overall SOH only when both capacity and energy references exist.

        Capacity retention remains available as a measured diagnostic, but it
        is not promoted to pack SOH without a qualified energy reference.
        """
        if self.capacity_soh_pct is None or self.energy_soh_pct is None:
            return None
        return min(self.capacity_soh_pct, self.energy_soh_pct)


class BatteryHealthEngine:
    """SOH calculator that refuses to grade unqualified evidence."""

    def evaluate(self, evidence: HealthEvidence) -> HealthResult:
        reasons: list[str] = []
        capacity_soh = None
        energy_soh = None
        current_evidence = evidence.measurement_quality not in (
            MeasurementQuality.STALE, MeasurementQuality.UNAVAILABLE,
        )
        if (current_evidence
                and _finite(evidence.measured_capacity_ah) and evidence.measured_capacity_ah > 0
                and _finite(evidence.reference_capacity_ah) and evidence.reference_capacity_ah > 0):
            capacity_soh = evidence.measured_capacity_ah / evidence.reference_capacity_ah * 100.0
        else:
            reasons.append("qualified measured and reference capacity are required")
        if (current_evidence
                and _finite(evidence.measured_discharge_energy_wh) and evidence.measured_discharge_energy_wh > 0
                and _finite(evidence.reference_energy_wh) and evidence.reference_energy_wh > 0):
            energy_soh = evidence.measured_discharge_energy_wh / evidence.reference_energy_wh * 100.0
        else:
            reasons.append("qualified measured and reference energy are required")
        if evidence.dcir_mohm is not None:
            reasons.append("DCIR is supporting evidence, not a complete health diagnosis")

        grade_available = bool(
            capacity_soh is not None
            and energy_soh is not None
            and evidence.qualified_cycle
            and evidence.measurement_quality is MeasurementQuality.VERIFIED
            and evidence.temperature_c is not None
            and 15.0 <= evidence.temperature_c <= 35.0
            and _finite(evidence.c_rate) and evidence.c_rate > 0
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

    _PHASES = (OperatingMode.CHARGING, OperatingMode.REST,
               OperatingMode.DISCHARGING, OperatingMode.REST)

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.charged_ah = self.discharged_ah = 0.0
        self.charged_wh = self.discharged_wh = 0.0
        self.charge_path_loss_wh: Optional[float] = None
        self.discharge_path_loss_wh: Optional[float] = None
        self.complete = False
        self.boundary_reason = "cycle boundary not established"
        self._completed_phases = 0
        self._interrupted = False
        self._last_rest_stable = False
        self._previous: Optional[FuelGaugeSnapshot] = None
        self._baseline: Optional[FuelGaugeSnapshot] = None

    def update_from_snapshot(self, snapshot: FuelGaugeSnapshot) -> None:
        previous = self._previous
        if previous is None or previous.stream_epoch != snapshot.stream_epoch:
            self.reset()
            self._baseline = snapshot
        elif self._last_rest_stable and snapshot.mode is OperatingMode.CHARGING:
            # Include the ramp from the last resting measurement in the new charge leg.
            self.reset()
            self._baseline = previous
        self._previous = snapshot
        base = self._baseline
        if self.complete and (previous.charged_ah != snapshot.charged_ah
                              or previous.discharged_ah != snapshot.discharged_ah
                              or previous.charged_wh != snapshot.charged_wh
                              or previous.discharged_wh != snapshot.discharged_wh):
            self.complete = False
            self.set_path_losses()
            self.boundary_reason = "cycle totals changed"
        self.charged_ah = snapshot.charged_ah - base.charged_ah
        self.discharged_ah = snapshot.discharged_ah - base.discharged_ah
        self.charged_wh = snapshot.charged_wh - base.charged_wh
        self.discharged_wh = snapshot.discharged_wh - base.discharged_wh
        if snapshot.telemetry_quality is None and not snapshot.telemetry_continuous:
            self._interrupted = True
        self._last_rest_stable = snapshot.rest_voltage_stable is True
        if not snapshot.battery_matched and self._completed_phases:
            self._interrupted = True
        if not snapshot.battery_matched and not self._interrupted:
            return
        elif self._completed_phases < len(self._PHASES):
            expected = self._PHASES[self._completed_phases]
            if snapshot.mode is expected:
                if expected is not OperatingMode.REST or self._last_rest_stable:
                    self._completed_phases += 1
            elif snapshot.mode is not OperatingMode.REST and (
                self._completed_phases == 0 or snapshot.mode is not self._PHASES[self._completed_phases - 1]
            ):
                self._interrupted = True
        elif not self._last_rest_stable:
            self._interrupted = True
        if self._interrupted:
            self.complete = False
            self.set_path_losses()
            self.boundary_reason = "cycle continuity lost"

    def set_path_losses(self, *, charge_wh: Optional[float] = None,
                        discharge_wh: Optional[float] = None) -> None:
        if self._interrupted:
            charge_wh = discharge_wh = None
        self.charge_path_loss_wh = charge_wh if _finite(charge_wh) and charge_wh >= 0 else None
        self.discharge_path_loss_wh = discharge_wh if _finite(discharge_wh) and discharge_wh >= 0 else None

    def close_cycle(self, *, comparable_endpoints: bool) -> CycleEfficiency:
        ready = not self._interrupted and self._completed_phases == len(self._PHASES) and self._last_rest_stable
        self.complete = comparable_endpoints and ready and min(
            self.charged_ah, self.discharged_ah, self.charged_wh, self.discharged_wh,
        ) > 0
        if not ready and self._interrupted:
            self.boundary_reason = "cycle continuity lost"
        else:
            self.boundary_reason = "complete comparable cycle" if self.complete else "incomplete cycle"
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


def snapshot_from_envelope(
    envelope: TelemetryEnvelope, *, battery_id: Optional[str] = None,
) -> TelemetrySample:
    """Project one envelope without attributing the data to the selected pack.

    FuelGaugeEngine.ingest accepts either this projection or the original
    envelope and applies the same sequence, device-time and continuity checks.
    """
    envelope = _local_envelope(envelope)
    usable = (
        envelope.is_usable and envelope.crc_valid is not False
        and envelope.device_time_s is not None and envelope.sequence is not None
        and (battery_id is None or envelope.battery_id == battery_id)
    )
    quality = MeasurementQuality.UNAVAILABLE
    if envelope.quality is TelemetryQuality.STALE:
        quality = MeasurementQuality.STALE
    elif usable:
        quality = _source_quality(envelope.provenance)
    return TelemetrySample(
        timestamp_s=envelope.device_time_s,
        voltage_v=envelope.voltage_v,
        current_a=envelope.current_a,
        power_w=envelope.power_w,
        temperature_c=envelope.temperature_c,
        sequence=envelope.sequence,
        battery_id=envelope.battery_id,
        source_quality=quality,
        source_valid=usable,
        hardware_state=envelope.hardware_state,
        provenance=envelope.provenance,
        telemetry_quality=envelope.quality,
        source_envelope=envelope,
    )


def snapshot_from_protocol(
    sample, *, battery_id: Optional[str] = None, provenance: Optional[TelemetryProvenance] = None,
) -> TelemetrySample:
    """Adapt a legacy frame. The caller must establish the source independently of CRC."""
    usable = bool(getattr(sample, "crc_valid", False)) and not sample.has_fault
    return TelemetrySample(
        timestamp_s=sample.time_s,
        voltage_v=sample.voltage_v,
        current_a=sample.current_a,
        power_w=sample.power_w,
        temperature_c=sample.temp_c,
        sequence=getattr(sample, "sequence", None),
        battery_id=battery_id,
        source_quality=_source_quality(provenance) if usable else MeasurementQuality.UNAVAILABLE,
        source_valid=usable,
        hardware_state=getattr(sample, "state", "UNKNOWN"),
        provenance=provenance,
    )
