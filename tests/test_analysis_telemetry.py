"""Deterministic envelope replay through the fuel gauge and production dashboard."""
import os
import sys
import time
import math
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))

from services.battery_intelligence import (
    BatteryHealthEngine,
    CycleAccounting,
    EstimatorConfig,
    FuelGaugeEngine,
    HealthEvidence,
    MeasurementQuality,
    OperatingMode,
    TelemetrySample,
    snapshot_from_envelope,
    snapshot_from_protocol,
)
from services.telemetry_schema import (
    SensorValidity,
    TelemetryEnvelope,
    TelemetryProvenance,
    TelemetryQuality,
)


def envelope(sequence, device_time_s, current_a, voltage_v=40.0, **changes):
    fields = dict(
        sequence=sequence,
        device_time_s=device_time_s,
        received_time_s=5000.0 + sequence * 100.0,
        voltage_v=voltage_v,
        current_a=current_a,
        power_w=voltage_v * current_a,
        temperature_c=25.0,
        battery_id="BAT-1",
        quality=TelemetryQuality.VALID,
        provenance=TelemetryProvenance.REPLAY,
        sensor_validity=SensorValidity.VALID,
    )
    return TelemetryEnvelope(**(fields | changes))


@pytest.fixture
def replay_cycle():
    points = (
        (0, -2, 42), (4, -2, 42), (10, -2, 42),
        *((t, 0, 40) for t in range(15, 76, 10)),
        (80, 2, 38), (84, 2, 38), (87.5, 2, 38),
        *((t + 0.5, 0, 40) for t in range(92, 153, 10)),
    )
    return [envelope(seq, *point) for seq, point in enumerate(points)]


def gauge(capacity=1.0, source="KNOWN_ENDPOINT", rest_window_s=60):
    return FuelGaugeEngine(
        "BAT-1", capacity, initial_soc_pct=50.0, initial_soc_source=source,
        config=EstimatorConfig(rest_stability_window_s=rest_window_s),
    )


def test_charge_rest_discharge_rest_uses_device_clock(replay_cycle):
    engine = gauge()
    cycle = CycleAccounting()
    cycle.update_from_snapshot(engine.ingest(TelemetryEnvelope(
        provenance=TelemetryProvenance.REPLAY, quality=TelemetryQuality.UNAVAILABLE,
    )))
    snapshots = []
    for point in replay_cycle:
        snapshots.append(engine.ingest(point))
        cycle.update_from_snapshot(snapshots[-1])
        assert cycle.snapshot().energy_efficiency_pct is None

    charge, rest, discharge, end = [snapshots[i] for i in (2, 9, -8, -1)]
    assert charge.current_a == -2.0
    assert charge.c_rate == pytest.approx(2.0)
    assert charge.time_to_full_s == pytest.approx(890.0)
    assert charge.time_to_empty_s is None
    assert charge.soc_uncertainty_pct > 5.0
    assert rest.mode is OperatingMode.REST
    assert rest.rest_elapsed_s == 60.0
    assert rest.rest_voltage_stable is True
    assert rest.time_to_full_s is None
    assert discharge.current_a == 2.0
    assert discharge.time_to_empty_s == pytest.approx(902.5)
    assert discharge.time_to_full_s is None
    assert end.rest_voltage_stable is True
    assert end.elapsed_s == 152.5
    assert end.soc_pct == pytest.approx(50.0)
    assert end.charged_ah == pytest.approx(25.0 / 3600)
    assert end.discharged_ah == pytest.approx(25.0 / 3600)
    assert end.charged_wh == pytest.approx(1050.0 / 3600)
    assert end.discharged_wh == pytest.approx(950.0 / 3600)
    assert end.telemetry_provenance is TelemetryProvenance.REPLAY

    assert cycle.close_cycle(comparable_endpoints=False).energy_efficiency_pct is None
    cycle.set_path_losses(charge_wh=0.03, discharge_wh=0.02)
    result = cycle.close_cycle(comparable_endpoints=True)
    assert result.coulombic_efficiency_pct == pytest.approx(100.0)
    assert result.energy_efficiency_pct == pytest.approx(100.0 * 950 / 1050)
    assert result.charge_path_loss_wh == 0.03
    assert result.discharge_path_loss_wh == 0.02


def test_fuel_gauge_exposes_qualified_operating_state_elapsed_time():
    engine = gauge(rest_window_s=10)
    charging = engine.ingest(envelope(0, 0, -2))
    charging_next = engine.ingest(envelope(1, 1, -2))
    resting = engine.ingest(envelope(2, 2, 0))
    resting_next = engine.ingest(envelope(3, 12, 0))
    discharging = engine.ingest(envelope(4, 13, 2))

    assert charging.state_elapsed_s == pytest.approx(0)
    assert charging_next.state_elapsed_s == pytest.approx(1)
    assert resting.state_elapsed_s == pytest.approx(0)
    assert resting_next.state_elapsed_s == pytest.approx(10)
    assert discharging.state_elapsed_s == pytest.approx(0)


def test_fuel_gauge_resets_state_elapsed_after_invalid_boundary():
    engine = gauge()
    engine.ingest(envelope(0, 0, 0))
    engine.ingest(envelope(1, 1, 0))

    interrupted = engine.ingest(envelope(2, 2, 0, quality=TelemetryQuality.STALE))
    resumed = engine.ingest(envelope(3, 3, 0))

    assert interrupted.telemetry_quality is TelemetryQuality.STALE
    assert resumed.state_elapsed_s == pytest.approx(0)


@pytest.mark.parametrize(
    ("changes", "quality", "event"),
    [
        ({"quality": TelemetryQuality.INVALID}, TelemetryQuality.INVALID, "INVALID_TELEMETRY"),
        ({"quality": TelemetryQuality.STALE}, TelemetryQuality.STALE, "STALE_TELEMETRY"),
        ({"quality": TelemetryQuality.UNAVAILABLE}, TelemetryQuality.UNAVAILABLE, "UNAVAILABLE_TELEMETRY"),
        ({"crc_valid": False}, TelemetryQuality.INVALID, "CRC_FAILED"),
        ({"device_time_s": 0}, TelemetryQuality.INVALID, "TIMESTAMP_NOT_MONOTONIC"),
        ({"device_time_s": None}, TelemetryQuality.UNAVAILABLE, "DEVICE_ORDER_UNAVAILABLE"),
        ({"sequence": None}, TelemetryQuality.UNAVAILABLE, "DEVICE_ORDER_UNAVAILABLE"),
        ({"sequence": 9}, TelemetryQuality.INVALID, "SEQUENCE_GAP_NOT_INTEGRATED"),
        ({"device_time_s": 20}, TelemetryQuality.INVALID, "SAMPLE_GAP_NOT_INTEGRATED"),
        ({"battery_id": "BAT-2"}, TelemetryQuality.INVALID, "BATTERY_ID_CHANGED"),
    ],
)
def test_discontinuity_blocks_live_estimates_and_does_not_bridge(changes, quality, event):
    engine = gauge()
    engine.ingest(envelope(0, 0, 2))
    before = engine.ingest(envelope(1, 1, 2))
    rejected = engine.ingest(replace(envelope(2, 2, -20), **changes))
    assert rejected.telemetry_quality is quality
    assert event in rejected.quality_events
    assert rejected.discharged_ah == before.discharged_ah
    assert rejected.charged_ah == 0
    assert rejected.soc_pct is None
    assert rejected.soc_uncertainty_pct is None
    assert rejected.time_to_empty_s is None
    assert rejected.c_rate is None
    assert rejected.rest_voltage_stable is None

    seq = changes.get("sequence") or 2
    now = max(2, changes.get("device_time_s") or 2)
    # A forward anchor may be required when the rejected packet had no identity
    # or sequence. No rejected interval contributes to the totals.
    for offset in (1, 2):
        resumed = engine.ingest(envelope(seq + offset, now + offset, 2))
        assert resumed.discharged_ah == before.discharged_ah
        assert resumed.soc_pct is None
        assert resumed.time_to_empty_s is None
        if resumed.telemetry_quality is TelemetryQuality.VALID:
            break
    assert resumed.telemetry_quality is TelemetryQuality.VALID
    next_point = engine.ingest(envelope(seq + offset + 1, now + offset + 1, 2))
    assert next_point.discharged_ah == pytest.approx(before.discharged_ah + 2 / 3600)
    assert next_point.soc_pct is None


def test_source_switch_never_reuses_pack_history():
    engine = gauge()
    engine.ingest(envelope(0, 0, -2))
    engine.ingest(envelope(1, 1, -2))
    simulated = engine.ingest(envelope(0, 0, 2, provenance=TelemetryProvenance.SIMULATED))
    assert simulated.telemetry_provenance is TelemetryProvenance.SIMULATED
    assert simulated.current_a == 2
    assert simulated.charged_ah == 0
    assert simulated.soc_pct is None
    assert "TELEMETRY_SOURCE_CHANGED" in simulated.quality_events


def test_device_tick_wrap_integrates_one_forward_interval():
    engine = gauge()
    wrap_start = (1 << 32) / 1000.0 - 0.296
    engine.ingest(envelope(0xFFFFFFFF, wrap_start, 2.0))

    wrapped = engine.ingest(envelope(0, 0.5, 2.0))

    assert wrapped.elapsed_s == pytest.approx(0.796)
    assert wrapped.discharged_ah == pytest.approx(2.0 * 0.796 / 3600.0)


@pytest.mark.parametrize("changes", [
    {"quality": TelemetryQuality.STALE}, {"crc_valid": False},
    {"sequence": None}, {"battery_id": "OTHER"},
    {"quality": TelemetryQuality.UNAVAILABLE, "sequence": None, "device_time_s": None},
])
def test_rejected_foreign_envelope_preserves_totals_and_order(changes):
    engine = gauge()
    engine.ingest(envelope(10, 10, 2))
    before = engine.ingest(envelope(11, 11, 2))
    foreign = envelope(0, 0, 2, provenance=TelemetryProvenance.SIMULATED)
    rejected = engine.ingest(replace(foreign, **changes))
    assert rejected.telemetry_quality is not TelemetryQuality.VALID
    assert rejected.stream_epoch == before.stream_epoch
    assert rejected.discharged_wh == before.discharged_wh > 0
    assert engine.ingest(envelope(0, 0, 2)).telemetry_quality is TelemetryQuality.INVALID
    resumed = engine.ingest(envelope(12, 12, 2))
    assert resumed.discharged_wh == before.discharged_wh
    switched = engine.ingest(foreign)
    assert switched.telemetry_quality is TelemetryQuality.VALID
    assert switched.stream_epoch == before.stream_epoch + 1
    assert switched.discharged_wh == 0


def test_unknown_identity_and_untrusted_reference_cannot_seed_soc():
    assert gauge(None).ingest(envelope(0, 0, 1)).soc_pct is None
    assert gauge(source="VOLTAGE_ONLY").ingest(envelope(0, 0, 1)).soc_pct is None
    unidentified = gauge().ingest(envelope(0, 0, 1, battery_id=None))
    assert unidentified.current_a == 1
    assert unidentified.soc_pct is None
    assert unidentified.c_rate is None
    simulated = gauge().ingest(envelope(0, 0, 1, provenance=TelemetryProvenance.SIMULATED))
    assert simulated.soc_quality is MeasurementQuality.SIMULATED


@pytest.mark.parametrize("legacy", [False, True])
def test_anonymous_current_never_enters_matched_totals(legacy):
    engine = gauge()

    def feed(t, current, pack):
        if legacy:
            return engine.ingest(TelemetrySample(t, 40, current, battery_id=pack))
        return engine.ingest(envelope(t, t, current, battery_id=pack))

    feed(0, 2, "BAT-1")
    before = feed(1, 2, "BAT-1")
    for t in (2, 3):
        anonymous = feed(t, -80, None)
        assert anonymous.current_a == -80
        assert anonymous.soc_pct is None
    resumed = feed(4, 2, "BAT-1")
    assert resumed.elapsed_s == before.elapsed_s
    assert resumed.charged_ah == resumed.charged_wh == 0
    assert resumed.discharged_wh == before.discharged_wh
    assert feed(5, 2, "BAT-1").elapsed_s == before.elapsed_s + 1


@pytest.mark.parametrize("changes", [
    {"battery_id": "BAT-2"}, {"source_valid": False},
    {"source_quality": MeasurementQuality.STALE}, {"current_a": float("nan")},
    {"telemetry_quality": TelemetryQuality.INVALID},
    {"timestamp_s": 0}, {"sequence": 1}, {"sequence": 7},
])
def test_legacy_rejected_interval_cannot_bridge(changes):
    engine = gauge()
    base = TelemetrySample(0, 40, 2, sequence=0, battery_id="BAT-1")
    engine.ingest(base)
    before = engine.ingest(replace(base, timestamp_s=1, sequence=1))
    rejected = engine.ingest(replace(replace(base, timestamp_s=2, sequence=2), **changes))
    assert rejected.stale
    assert rejected.soc_pct is None
    seq = max(3, changes.get("sequence", 2) + 1)
    resumed = engine.ingest(replace(base, timestamp_s=3, sequence=seq))
    assert resumed.elapsed_s == before.elapsed_s
    assert resumed.soc_pct is None
    assert engine.ingest(replace(base, timestamp_s=4, sequence=seq + 1)).elapsed_s == 2


def test_legacy_provenance_switch_starts_new_totals():
    engine = gauge()
    base = TelemetrySample(0, 40, 2, battery_id="BAT-1", provenance=TelemetryProvenance.REAL)
    engine.ingest(base)
    assert engine.ingest(replace(base, timestamp_s=1)).elapsed_s == 1
    switched = engine.ingest(replace(base, timestamp_s=0, provenance=TelemetryProvenance.REPLAY))
    assert switched.telemetry_provenance is TelemetryProvenance.REPLAY
    assert switched.elapsed_s == switched.discharged_wh == 0
    assert switched.soc_pct is None


@pytest.mark.parametrize("currents", [
    (-2, -2, 2, 2, 0, 0), (-2, -2, 0, 0, 2, 2, 0),
    (2, 2, 0, 0, -2, -2),
])
def test_legacy_efficiency_requires_ordered_legs_and_stable_rests(currents):
    engine, cycle = gauge(rest_window_s=1), CycleAccounting()
    for t, current in enumerate(currents):
        cycle.update_from_snapshot(engine.ingest(TelemetrySample(t, 40, current, battery_id="BAT-1")))
    assert cycle.close_cycle(comparable_endpoints=True).energy_efficiency_pct is None


def test_legacy_interruption_invalidates_closed_cycle_and_losses():
    engine, cycle = gauge(rest_window_s=1), CycleAccounting()
    sample = TelemetrySample(0, 40, -2, battery_id="BAT-1")
    for t, current in enumerate((-2, -2, 0, 0, 2, 2, 0, 0)):
        cycle.update_from_snapshot(engine.ingest(replace(sample, timestamp_s=t, current_a=current)))
    cycle.set_path_losses(charge_wh=0.03, discharge_wh=0.02)
    assert not cycle.close_cycle(comparable_endpoints=True).provisional
    cycle.update_from_snapshot(engine.ingest(replace(sample, timestamp_s=8, source_valid=False)))
    cycle.update_from_snapshot(engine.ingest(replace(sample, timestamp_s=9)))
    result = cycle.close_cycle(comparable_endpoints=True)
    assert result.provisional
    assert result.energy_efficiency_pct is result.coulombic_efficiency_pct is None
    assert result.charge_path_loss_wh is result.discharge_path_loss_wh is None


@pytest.mark.parametrize("provenance", [None, TelemetryProvenance.REAL])
def test_legacy_simulated_quality_starts_a_new_source(provenance):
    engine = gauge()
    base = TelemetrySample(0, 40, 2, battery_id="BAT-1", provenance=provenance)
    engine.ingest(base)
    measured = engine.ingest(replace(base, timestamp_s=1))
    sim = replace(base, source_quality=MeasurementQuality.SIMULATED, current_a=-50)
    for t in (2, 3):
        snapshot = engine.ingest(replace(sim, timestamp_s=t))
        assert snapshot.telemetry_provenance is TelemetryProvenance.SIMULATED
        assert snapshot.stream_epoch == measured.stream_epoch + 1
        assert snapshot.soc_pct is None
    back = engine.ingest(replace(base, timestamp_s=4))
    assert back.stream_epoch == measured.stream_epoch + 2
    assert back.elapsed_s == back.charged_ah == back.discharged_ah == 0
    assert back.soc_pct is None


def test_explicit_legacy_simulated_provenance_labels_soc():
    snapshot = gauge().ingest(TelemetrySample(0, 40, 2, battery_id="BAT-1",
                                              provenance=TelemetryProvenance.SIMULATED))
    assert snapshot.soc_quality is MeasurementQuality.SIMULATED


def test_unattributed_invalid_legacy_sample_preserves_measured_totals():
    engine = gauge()
    sample = TelemetrySample(0, 40, 1, battery_id="BAT-1", provenance=TelemetryProvenance.REAL)
    engine.ingest(sample)
    before = engine.ingest(replace(sample, timestamp_s=1))
    rejected = engine.ingest(replace(sample, timestamp_s=2, source_valid=False, provenance=None))
    assert rejected.soc_pct is None
    assert rejected.discharged_wh == before.discharged_wh


def test_crc_alone_cannot_upgrade_legacy_protocol_sample():
    from services.protocol import OsbamsSample

    valid_crc = OsbamsSample(1, 1, 1000, 40000, -1000, -40000, 250, 0, "RESTING", True)
    unknown_source = snapshot_from_protocol(valid_crc, battery_id="BAT-1")
    assert unknown_source.source_quality is MeasurementQuality.ESTIMATED
    simulated = snapshot_from_protocol(
        valid_crc, battery_id="BAT-1", provenance=TelemetryProvenance.SIMULATED,
    )
    assert simulated.source_quality is MeasurementQuality.SIMULATED
    replay = snapshot_from_protocol(
        valid_crc, battery_id="BAT-1", provenance=TelemetryProvenance.REPLAY,
    )
    assert replay.source_quality is MeasurementQuality.ESTIMATED


@pytest.mark.parametrize(("source", "quality"), [
    (TelemetryProvenance.REAL, MeasurementQuality.VERIFIED),
    (TelemetryProvenance.REPLAY, MeasurementQuality.ESTIMATED),
    (TelemetryProvenance.SIMULATED, MeasurementQuality.SIMULATED),
])
def test_envelope_adapter_preserves_source_and_quality(source, quality):
    frame = envelope(7, 2.5, -1, provenance=source, crc_valid=True)
    sample = snapshot_from_envelope(frame, battery_id="BAT-1")
    assert sample.timestamp_s == 2.5
    assert sample.current_a == -1
    assert sample.sequence == 7
    assert sample.battery_id == "BAT-1"
    assert sample.provenance is source
    assert sample.telemetry_quality is TelemetryQuality.VALID
    assert sample.source_quality is quality
    assert sample.source_valid
    stale = snapshot_from_envelope(replace(frame, quality=TelemetryQuality.STALE))
    assert stale.provenance is source
    assert stale.telemetry_quality is TelemetryQuality.STALE
    assert stale.source_quality is MeasurementQuality.STALE
    assert not stale.source_valid
    mismatch = snapshot_from_envelope(frame, battery_id="BAT-2")
    assert not mismatch.source_valid
    assert mismatch.battery_id == "BAT-1"
    missing_time = snapshot_from_envelope(replace(frame, device_time_s=None))
    assert missing_time.timestamp_s is None
    assert not missing_time.source_valid


def test_cycle_cannot_close_early_or_after_a_quality_break(replay_cycle):
    engine = gauge()
    cycle = CycleAccounting()
    for point in replay_cycle[:-8]:
        cycle.update_from_snapshot(engine.ingest(point))
    assert cycle.close_cycle(comparable_endpoints=True).provisional
    cycle.update_from_snapshot(engine.ingest(replace(
        replay_cycle[-8], quality=TelemetryQuality.STALE,
    )))
    for point in replay_cycle[-7:]:
        cycle.update_from_snapshot(engine.ingest(point))
    assert cycle.close_cycle(comparable_endpoints=True).energy_efficiency_pct is None
    assert cycle.snapshot().provisional


def test_rest_starts_again_after_a_missing_interval():
    engine = gauge(rest_window_s=10)
    for seq, t in enumerate((0, 5, 10)):
        rest = engine.ingest(envelope(seq, t, 0))
    assert rest.rest_voltage_stable is True
    gap = engine.ingest(envelope(3, 30, 0))
    assert gap.rest_voltage_stable is None
    restart = engine.ingest(envelope(4, 35, 0))
    assert restart.rest_elapsed_s == 0
    for seq, t in ((5, 40), (6, 45)):
        rest = engine.ingest(envelope(seq, t, 0))
    assert rest.rest_voltage_stable is True


def test_restart_requires_an_explicit_unavailable_stream_marker():
    engine = gauge()
    engine.ingest(envelope(10, 30, 2))
    before = engine.ingest(envelope(11, 31, 2))
    assert engine.ingest(envelope(0, 0, 2)).telemetry_quality is TelemetryQuality.INVALID
    assert engine.ingest(envelope(1, 1, 2)).telemetry_quality is TelemetryQuality.INVALID
    engine.ingest(TelemetryEnvelope(
        provenance=TelemetryProvenance.REPLAY, quality=TelemetryQuality.UNAVAILABLE,
    ))
    resumed = engine.ingest(envelope(2, 2, 2))
    assert resumed.telemetry_quality is TelemetryQuality.VALID
    assert resumed.discharged_ah == before.discharged_ah
    assert resumed.soc_pct is None


def test_adapter_feed_retains_stateful_order_checks():
    engine = gauge()
    first = snapshot_from_envelope(envelope(2, 5, -2), battery_id="BAT-1")
    assert engine.ingest(first).telemetry_provenance is TelemetryProvenance.REPLAY
    reversed_frame = snapshot_from_envelope(envelope(3, 2, -2), battery_id="BAT-1")
    snapshot = engine.ingest(reversed_frame)
    assert snapshot.telemetry_quality is TelemetryQuality.INVALID
    assert snapshot.soc_pct is None
    assert snapshot.charged_ah == 0


def test_unqualified_legacy_sample_cannot_extend_envelope_history():
    from services.battery_intelligence import TelemetrySample

    engine = gauge()
    frame = envelope(0, 0, 2, provenance=TelemetryProvenance.REAL, crc_valid=True)
    engine.ingest(frame)
    legacy = TelemetrySample(1, 40, 2, battery_id="BAT-1", provenance=TelemetryProvenance.SIMULATED)
    snapshot = engine.ingest(legacy)
    assert snapshot.telemetry_quality is TelemetryQuality.UNAVAILABLE
    assert snapshot.telemetry_provenance is TelemetryProvenance.SIMULATED
    assert snapshot.discharged_ah == 0
    assert snapshot.soc_pct is None


def test_envelope_contract_imported_from_repository_root():
    from desktop.services.telemetry_schema import TelemetryEnvelope as RepositoryEnvelope

    frame = RepositoryEnvelope.from_mapping(envelope(0, 1, 2).to_mapping())
    assert snapshot_from_envelope(frame).source_valid
    snapshot = gauge().ingest(frame)
    assert snapshot.telemetry_provenance is TelemetryProvenance.REPLAY
    assert snapshot.telemetry_quality is TelemetryQuality.VALID
    assert snapshot.current_a == 2


def test_health_grade_requires_verified_finite_evidence():
    engine = BatteryHealthEngine()
    evidence = HealthEvidence(
        measured_capacity_ah=8, reference_capacity_ah=10,
        measured_discharge_energy_wh=160, reference_energy_wh=200,
        qualified_cycle=True, measurement_quality=MeasurementQuality.VERIFIED,
        temperature_c=25, c_rate=0.2, history_cycles=1,
    )
    health = engine.evaluate(evidence)
    assert health.capacity_soh_pct == 80.0
    assert health.health_grade == "B"
    for suspect in (
        replace(evidence, c_rate=float("nan")),
        replace(evidence, measured_capacity_ah=-2),
        replace(evidence, measurement_quality=MeasurementQuality.STALE),
    ):
        assert not engine.evaluate(suspect).grade_available


@pytest.fixture
def dashboard(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    pytest.importorskip("pyqtgraph")
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication
    from gui.tabs import dashboard_tab

    class Source(QObject):
        envelope_received = Signal(object)

    app = QApplication.instance() or QApplication([])
    source = Source()
    monkeypatch.setattr(dashboard_tab, "get_battery", lambda _: {
        "osbams_id": "BAT-1", "safety_status": "OK",
        "capacity_usable_ah": 1, "capacity_quality": "VERIFIED_MEASURED",
        "soc_initial_pct": 50, "soc_initial_source": "KNOWN_ENDPOINT",
    })
    tab = dashboard_tab.DashboardTab(telemetry_signal=source.envelope_received)
    tab.set_battery(1, "Test pack")
    tab.show()
    app.processEvents()
    yield tab, source
    tab.close()


def test_dashboard_labels_provenance_direction_and_quality(dashboard):
    tab, source = dashboard
    assert tab._c_soc._val_lbl.text() == "N/A"
    assert tab._c_soh._val_lbl.text() == "N/A"
    assert "UNAVAILABLE" in tab._telemetry_status_lbl.text()
    assert not tab.start_btn.isEnabled()

    source.envelope_received.emit(envelope(0, 0, -2))
    assert "REPLAY" in tab._telemetry_status_lbl.text()
    assert "CHARGING_MEASURED" in tab._telemetry_status_lbl.text()
    assert tab._c_i._val_lbl.text() == "-2.000"
    assert tab._c_rate._val_lbl.text() == "-2.000"
    assert "±" in tab._c_soc._val_lbl.text()
    assert not tab.start_btn.isEnabled()

    for seq, quality in enumerate((
        TelemetryQuality.STALE, TelemetryQuality.INVALID, TelemetryQuality.UNAVAILABLE,
    ), start=1):
        source.envelope_received.emit(envelope(seq, seq, -2, quality=quality))
        assert quality.value.upper() in tab._telemetry_status_lbl.text()
        assert "REPLAY" in tab._telemetry_status_lbl.text()
        assert tab._c_soc._val_lbl.text() == "N/A"
        assert tab._c_i._val_lbl.text() == "N/A"
        assert tab._c_eta._val_lbl.text() == "N/A"
    assert len(tab._t) == 1

    source.envelope_received.emit(envelope(0, 0, 1, provenance=TelemetryProvenance.SIMULATED))
    assert "SIMULATED" in tab._telemetry_status_lbl.text()
    assert tab._c_i._val_lbl.text() == "+1.000"
    source.envelope_received.emit(envelope(
        0, 0, 1, provenance=TelemetryProvenance.REAL, crc_valid=True,
    ))
    assert "REAL" in tab._telemetry_status_lbl.text()
    assert "VERIFIED_MEASURED" in tab._telemetry_status_lbl.text()
    tab.set_battery(2, "Other pack")
    assert tab._c_i._val_lbl.text() == "N/A"
    assert not tab._t


def test_dashboard_live_monitor_updates_without_active_test(dashboard):
    tab, source = dashboard
    assert tab._test_id is None

    source.envelope_received.emit(envelope(0, 0, 0.02))
    source.envelope_received.emit(envelope(1, 1, 0.02))

    assert tab._c_v._val_lbl.text() == "40.000"
    assert tab._c_i._val_lbl.text() == "+0.020"
    assert "REST" in tab._monitor_state_lbl.text()
    assert "1.0 s" in tab._monitor_state_lbl.text()
    assert len(tab._soc_t) == 2
    assert len(tab._rest_v) == 2


def test_dashboard_rest_keeps_measured_residual_current(dashboard):
    tab, source = dashboard

    source.envelope_received.emit(envelope(0, 0, 0.021))

    assert tab._c_i._val_lbl.text() == "+0.021"
    assert "REST" in tab._monitor_state_lbl.text()
    assert "measured" in tab._telemetry_status_lbl.text().lower()


def test_dashboard_directional_counters_and_battery_reset(dashboard):
    tab, source = dashboard

    source.envelope_received.emit(envelope(0, 0, -2.0))
    source.envelope_received.emit(envelope(1, 1, -2.0))
    source.envelope_received.emit(envelope(2, 2, 2.0))
    source.envelope_received.emit(envelope(3, 3, 2.0))

    assert float(tab._c_chg_ah._val_lbl.text()) > 0
    assert float(tab._c_total_ah._val_lbl.text()) > 0
    assert tab._c_chg_wh._val_lbl.text() != "N/A"
    assert tab._c_total_wh._val_lbl.text() != "N/A"

    tab.set_battery(2, "Other pack")
    for card in (tab._c_soc, tab._c_chg_ah, tab._c_chg_wh,
                 tab._c_total_ah, tab._c_total_wh, tab._c_rem_ah, tab._c_rem_wh):
        assert card._val_lbl.text() == "N/A"
    assert not tab._soc_t
    assert not tab._rest_v


def test_dashboard_fault_does_not_present_last_sample_as_live(dashboard):
    tab, source = dashboard
    source.envelope_received.emit(envelope(0, 0, 1.0))
    points = len(tab._t)

    source.envelope_received.emit(envelope(1, 1, 1.0, quality=TelemetryQuality.STALE))

    assert tab._c_v._val_lbl.text() == "N/A"
    assert tab._c_i._val_lbl.text() == "N/A"
    assert len(tab._t) == points
    assert "STALE" in tab._telemetry_status_lbl.text()
    assert "FAULT/DISCONNECTED" in tab._monitor_state_lbl.text()

    source.envelope_received.emit(envelope(2, 2, 1.0))
    assert tab._c_v._val_lbl.text() == "40.000"
    assert len(tab._t) == points + 2
    assert any(math.isnan(value) for value in tab._v)


def test_dashboard_hardware_fault_clears_live_cards(dashboard):
    tab, source = dashboard
    source.envelope_received.emit(envelope(0, 0, 1.0))
    source.envelope_received.emit(envelope(1, 1, 1.0, hardware_state="E_STOP"))

    assert tab._c_v._val_lbl.text() == "N/A"
    assert tab._c_i._val_lbl.text() == "N/A"
    assert "TRIPPED" in tab._hardware_status_lbl.text()
    assert "FAULT/DISCONNECTED" in tab._monitor_state_lbl.text()


def test_dashboard_unmatched_battery_does_not_feed_derived_charts(dashboard):
    tab, source = dashboard
    source.envelope_received.emit(envelope(0, 0, 1.0, battery_id="OTHER"))

    assert tab._c_v._val_lbl.text() == "N/A"
    assert tab._c_soc._val_lbl.text() == "N/A"
    assert tab._c_chg_ah._val_lbl.text() == "N/A"
    assert not tab._t
    assert not tab._soc_t


def test_dashboard_hardware_feedback_is_explicitly_unavailable(dashboard):
    tab, source = dashboard
    source.envelope_received.emit(envelope(0, 0, 0.0))

    text = tab._hardware_status_lbl.text()
    assert "ARM: UNAVAILABLE" in text
    assert "CONTACTOR: UNAVAILABLE" in text
    assert "LIVE APPLY: UNAVAILABLE" in tab._calibration_status_lbl.text()


def test_dashboard_shows_replay_accounting_and_separate_losses(dashboard, replay_cycle):
    tab, source = dashboard
    for point in replay_cycle[:-7]:
        source.envelope_received.emit(point)
    assert "Round-trip energy N/A" in tab._cycle_lbl.text()
    for point in replay_cycle[-7:]:
        source.envelope_received.emit(point)
    tab.finish_cycle(comparable_endpoints=True, charge_loss_wh=0.03, discharge_loss_wh=0.02)
    assert "Round-trip energy 90.5%" in tab._cycle_lbl.text()
    assert "Charge path loss 0.030 Wh" in tab._cycle_lbl.text()
    assert "Discharge path loss 0.020 Wh" in tab._cycle_lbl.text()
    assert "Stable" in tab._rest_lbl.text()


def test_dashboard_marks_derived_power_and_gates_manual_test(dashboard):
    tab, source = dashboard
    tab._profile = object()
    source.envelope_received.emit(envelope(
        0, 0, 2, provenance=TelemetryProvenance.REAL, crc_valid=True, power_w=None,
    ))
    assert tab._c_p._val_lbl.text() == "+80.00"
    assert tab._c_p._title_lbl.text() == "POWER (EST.)"
    assert not tab.start_btn.isEnabled()
    source.envelope_received.emit(envelope(1, 1, 2, provenance=TelemetryProvenance.REAL, crc_valid=True))
    assert tab._c_p._title_lbl.text() == "POWER"
    assert tab.start_btn.isEnabled()
    source.envelope_received.emit(envelope(2, 2, -2, provenance=TelemetryProvenance.REAL, crc_valid=True))
    assert tab._c_i._val_lbl.text() == "-2.000"
    assert not tab.start_btn.isEnabled()


@pytest.mark.parametrize("new_source", [False, True])
def test_second_cycle_uses_its_own_intervals_and_losses(dashboard, replay_cycle, new_source):
    tab, source = dashboard
    for frame in replay_cycle:
        source.envelope_received.emit(frame)
    first = tab.finish_cycle(comparable_endpoints=True, charge_loss_wh=3, discharge_loss_wh=4)
    assert not first.provisional
    for index, frame in enumerate(replay_cycle):
        # Same-stream boundary includes a 1 s ramp from rest to charge.
        next_frame = replace(frame, sequence=len(replay_cycle) + index,
                             device_time_s=153.5 + frame.device_time_s,
                             current_a=2 * frame.current_a, power_w=2 * frame.power_w)
        if new_source:
            next_frame = replace(next_frame, provenance=TelemetryProvenance.SIMULATED,
                                 sequence=index, device_time_s=frame.device_time_s)
        source.envelope_received.emit(next_frame)
        if index == 0:
            assert "Charge path loss N/A" in tab._cycle_lbl.text()
            assert "Discharge path loss N/A" in tab._cycle_lbl.text()
    second = tab.finish_cycle(comparable_endpoints=True)
    assert not second.provisional
    assert second.charged_ah == pytest.approx((50 if new_source else 52) / 3600)
    assert second.discharged_wh == pytest.approx(1900 / 3600)
    assert tab._c_wh._val_lbl.text() == f"{second.discharged_wh:.3f}"


def test_rest_drift_after_close_invalidates_closed_endpoint(replay_cycle):
    engine, cycle = gauge(), CycleAccounting()
    for frame in replay_cycle:
        cycle.update_from_snapshot(engine.ingest(frame))
    assert not cycle.close_cycle(comparable_endpoints=True).provisional
    cycle.set_path_losses(charge_wh=0.1)
    cycle.update_from_snapshot(engine.ingest(envelope(len(replay_cycle), 153.5, 0.03)))
    assert cycle.snapshot().provisional
    assert cycle.snapshot().charge_path_loss_wh is None


@pytest.fixture
def manual_setup(dashboard, monkeypatch, tmp_path, request):
    from db import database
    from db.migrations import migrate
    from gui.tabs import dashboard_tab
    from services.test_orchestrator import RunConfig

    tab, source = dashboard
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "run.db"))
    database.init_db()
    migrate()
    bid, _ = database.create_battery(source_type="fleet", model="NEB1002-H", chemistry="NMC",
                                     nominal_voltage=36, max_charge_voltage=42, cutoff_voltage=30,
                                     capacity_rated_ah=5.2)
    pack = dict(database.get_battery(bid), safety_status="OK", capacity_reference_ah=5.2,
                capacity_reference_source="qualified discharge",
                energy_reference_wh=187.0,
                capacity_quality="VERIFIED_MEASURED", capacity_usable_ah=5.2,
                soc_initial_source="KNOWN_ENDPOINT", soc_initial_pct=100)
    pack.update(getattr(request, "param", {}))
    monkeypatch.setattr(dashboard_tab, "get_battery", lambda _: pack)
    tab._battery_id = None
    tab.set_battery(bid, "Manual test pack")
    cfg = RunConfig(ocv_min_samples=2, ocv_window_s=1, max_duration_s=2,
                    recovery_s=1, battery_safety_status="OK")
    monkeypatch.setattr(dashboard_tab, "RunConfig", lambda **kw: cfg)

    def emit(t, current=0, voltage=42, **changes):
        frame = envelope(t, t, current, voltage, battery_id=pack["osbams_id"],
                         provenance=TelemetryProvenance.REAL, crc_valid=True, received_time_s=time.time())
        source.envelope_received.emit(replace(frame, **changes))

    return tab, emit, cfg, lambda: database.get_tests_for_battery(bid)[0]


@pytest.fixture
def fitted_calibration():
    from services.calibration import CalPoint, CalibrationProfile, fit_linear

    return CalibrationProfile("fixture", voltage=fit_linear([CalPoint(30, 30), CalPoint(42, 42)]),
                              current=fit_linear([CalPoint(0, 0), CalPoint(2, 2)]),
                              zero_current_offset_a=0)


@pytest.fixture
def manual_run(manual_setup, fitted_calibration):

    tab, emit, cfg, row = manual_setup
    emit(0)
    tab._start_test()
    tab._cal = fitted_calibration
    emit(1)
    emit(2)
    assert tab.confirm_btn.isEnabled()
    tab.confirm_btn.click()
    return manual_setup


@pytest.mark.parametrize("cutoff", [True, False])
def test_soh_requires_profile_cutoff(manual_run, cutoff):
    from PySide6.QtWidgets import QApplication

    tab, emit, cfg, row = manual_run
    if cutoff:
        cfg.max_duration_s = 30
    for t in range(3, 8):
        emit(t, 1, 30 if cutoff else 40)
        if tab._orch.phase.value == "LOAD_OFF":
            break
    for t_off in range(t + 1, t + 5):
        emit(t_off)
    QApplication.processEvents()
    assert tab._orch is None
    assert row()["capacity_ah"] > 0
    assert ("cutoff" in row()["stop_reason"]) == cutoff
    assert (tab._c_soh._val_lbl.text() != "N/A") == cutoff


def test_interrupted_run_quality_is_persisted(manual_run):
    import json
    from PySide6.QtWidgets import QApplication

    tab, emit, cfg, row = manual_run
    emit(3, quality=TelemetryQuality.STALE)
    for t in range(4, 4 + cfg.off_samples):
        emit(t)
    QApplication.processEvents()
    assert tab._orch is None
    saved = row()
    assert saved["measurement_quality"] == "REVIEW REQUIRED"
    quality = json.loads(saved["quality_json"])
    assert quality["status"] == saved["measurement_quality"]
    assert any("interrupt" in reason for reason in quality["reasons"])


@pytest.mark.parametrize("manual_setup,start_v", [
    ({"soc_initial_source": None}, 42), ({"soc_initial_pct": 50}, 42), ({}, 36),
], indirect=["manual_setup"])
def test_cutoff_from_unverified_or_partial_start_withholds_soh(manual_setup, start_v, fitted_calibration):
    from PySide6.QtWidgets import QApplication

    tab, emit, cfg, row = manual_setup
    cfg.max_duration_s = 30
    emit(0, voltage=start_v)
    tab.start_btn.click()
    tab._cal = fitted_calibration
    for t in (1, 2):
        emit(t, voltage=start_v)
    tab.confirm_btn.click()
    for t in range(3, 8):
        emit(t, 1, 30)
        if tab._orch.phase.value == "LOAD_OFF":
            break
    for off in range(t + 1, t + 5):
        emit(off)
    QApplication.processEvents()
    assert "profile cutoff" in row()["stop_reason"]
    assert row()["capacity_ah"] > 0
    assert tab._c_soh._val_lbl.text() == "N/A"


@pytest.mark.parametrize("mode", [0, 1], ids=["capacity", "dcir"])
def test_pre_first_sample_interruption_saves_null_results(manual_setup, mode):
    from PySide6.QtWidgets import QApplication

    tab, emit, cfg, row = manual_setup
    tab.mode_combo.setCurrentIndex(mode)
    emit(0)
    tab.start_btn.click()
    emit(1, quality=TelemetryQuality.UNAVAILABLE)
    tab._off_watchdog.timeout.emit()
    QApplication.processEvents()
    saved = row()
    assert saved["ended_at"] and saved["sample_count"] == 0
    assert saved["measurement_quality"] == "REVIEW REQUIRED"
    assert "LOAD-OFF NOT CONFIRMED" in saved["stop_reason"]
    for key in ("max_temp_c", "min_voltage_mv", "capacity_ah", "energy_wh",
                "discharge_time_s", "average_current_a", "average_power_w",
                "capacity_retention_pct", "reliability_score", "grade", "soh_percent"):
        assert saved[key] is None, key


@pytest.mark.parametrize("timeout", ["watchdog", "device"])
def test_restart_needs_consecutive_off_samples_after_timeout(manual_run, timeout):
    from PySide6.QtWidgets import QApplication

    tab, emit, cfg, row = manual_run
    emit(3, 1)
    tab.stop_btn.click()
    if timeout == "watchdog":
        tab._off_watchdog.timeout.emit()
    else:
        cfg.off_timeout_s = 0.5
        emit(4, 1)
    QApplication.processEvents()
    assert tab._orch is None and "LOAD-OFF NOT CONFIRMED" in row()["stop_reason"]
    assert not tab.start_btn.isEnabled()
    t = 5
    for interrupt in ({"current": 1}, {"quality": TelemetryQuality.STALE},
                      {"provenance": TelemetryProvenance.REPLAY}, {"battery_id": "OTHER"}):
        for _ in range(cfg.off_samples - 1):
            emit(t)
            t += 1
            assert not tab.start_btn.isEnabled()
        emit(t, **interrupt)
        t += 1
        tab._start_test()
        assert tab._orch is None
    for i in range(cfg.off_samples):
        emit(t + i)
        assert tab.start_btn.isEnabled() == (i + 1 == cfg.off_samples)


def test_device_time_gap_restarts_off_confirmation(manual_run):
    from PySide6.QtWidgets import QApplication

    tab, emit, cfg, row = manual_run
    cfg.sample_gap_s = 2
    tab.stop_btn.click()
    tab._off_watchdog.timeout.emit()
    QApplication.processEvents()
    for seq in (3, 4):
        emit(seq)
    for seq in (5, 6, 7):
        emit(seq, device_time_s=seq + 3)
        assert tab.start_btn.isEnabled() == (seq == 7)


@pytest.mark.parametrize("timeout", ["watchdog", "device"])
def test_queued_off_frames_cannot_release_restart(manual_run, monkeypatch, timeout):
    from PySide6.QtWidgets import QApplication

    tab, emit, cfg, row = manual_run
    now = 100.0
    monkeypatch.setattr(time, "time", lambda: now)
    cfg.sample_gap_s = 2
    tab.stop_btn.click()
    if timeout == "watchdog":
        tab._off_watchdog.timeout.emit()
    else:
        cfg.off_timeout_s = 0.5
        emit(3, 1)
    QApplication.processEvents()
    assert "LOAD-OFF NOT CONFIRMED" in row()["stop_reason"]
    seq = 4
    for now, receipt in ((100.5, 99.8), (100.5, 99.9), (100.5, 100),
                         (104, 100.1), (104, 100.2), (104, 100.3),
                         (104, 105), (104, 105), (104, 105)):
        emit(seq, received_time_s=receipt)
        seq += 1
        assert not tab.start_btn.isEnabled()
    for i in range(cfg.off_samples):
        emit(seq + i, received_time_s=103 + i / 10)
        assert tab.start_btn.isEnabled() == (i + 1 == cfg.off_samples)


@pytest.mark.parametrize("channel", ["voltage", "current"])
def test_full_cutoff_with_unfitted_channel_withholds_soh(manual_setup, fitted_calibration, channel):
    from PySide6.QtWidgets import QApplication
    from services.calibration import IDENTITY

    tab, emit, cfg, row = manual_setup
    cfg.max_duration_s = 30
    emit(0)
    tab.start_btn.click()
    tab._cal = replace(fitted_calibration, **{channel: IDENTITY})
    emit(1)
    emit(2)
    tab.confirm_btn.click()
    for t in range(3, 7):
        emit(t, 1, 30)
    for t in range(7, 11):
        emit(t)
    QApplication.processEvents()
    assert row()["capacity_ah"] > 0 and "profile cutoff" in row()["stop_reason"]
    assert tab._c_soh._val_lbl.text() == "N/A"
    assert row()["measurement_quality"] == "REVIEW REQUIRED"


@pytest.mark.parametrize("mode", [0, 1], ids=["capacity", "dcir"])
@pytest.mark.parametrize("stage", ["ocv", "ready", "waiting_for_load"])
def test_run_without_loaded_current_keeps_audit_only(manual_setup, mode, stage):
    from PySide6.QtWidgets import QApplication

    tab, emit, cfg, row = manual_setup
    tab.mode_combo.setCurrentIndex(mode)
    emit(0)
    tab.start_btn.click()
    emit(1)
    if stage != "ocv":
        emit(2)
        assert tab.confirm_btn.isEnabled()
    if stage == "waiting_for_load":
        tab.confirm_btn.click()
        emit(3, 0.01)
    tab.stop_btn.click()
    first_off = {"ocv": 2, "ready": 3, "waiting_for_load": 4}[stage]
    for t in range(first_off, first_off + cfg.off_samples):
        emit(t)
    QApplication.processEvents()
    saved = row()
    assert saved["ended_at"] and saved["stop_reason"] == "operator stop"
    assert saved["sample_count"] > cfg.off_samples
    for key in ("capacity_ah", "energy_wh", "average_current_a", "average_power_w",
                "max_temp_c", "discharge_time_s", "reliability_score", "grade", "recommendation",
                "capacity_retention_pct", "soh_percent", "internal_resistance_mohm", "dcir_conditions_json"):
        assert saved[key] is None, key


def test_measured_dcir_stores_resistance_without_health_score(manual_setup):
    from PySide6.QtWidgets import QApplication

    tab, emit, cfg, row = manual_setup
    cfg.dcir_steps_a = (0.5,)
    cfg.dcir_step_s = 1
    tab.mode_combo.setCurrentIndex(1)
    emit(0)
    tab.start_btn.click()
    emit(1)
    emit(2)
    tab.confirm_btn.click()
    emit(3, 0.5, 41.9)
    emit(4, 0.5, 41.9)
    for t in range(5, 9):
        emit(t)
    QApplication.processEvents()
    saved = row()
    assert saved["stop_reason"] == "DCIR steps complete"
    assert saved["internal_resistance_mohm"] == pytest.approx(200)
    assert saved["dcir_conditions_json"]
    for key in ("capacity_ah", "energy_wh", "reliability_score", "grade", "soh_percent"):
        assert saved[key] is None, key


@pytest.mark.parametrize("stop", ["operator", "unavailable", "silence"])
def test_manual_load_off_without_measurements_times_out(manual_run, stop):
    from PySide6.QtCore import QEventLoop, QTimer

    tab, emit, cfg, row = manual_run
    cfg.sample_gap_s = cfg.off_timeout_s = 0.02
    emit(3, 1)
    if stop == "operator":
        tab.stop_btn.click()
    elif stop == "unavailable":
        emit(4, quality=TelemetryQuality.UNAVAILABLE)
    loop = QEventLoop()
    QTimer.singleShot(150, loop.quit)
    loop.exec()
    assert tab._orch is None
    assert "LOAD-OFF NOT CONFIRMED" in row()["stop_reason"]
    assert "E-stop" in tab.prompt_lbl.text()
    assert row()["measurement_quality"] == "REVIEW REQUIRED"
    assert not tab.start_btn.isEnabled()
