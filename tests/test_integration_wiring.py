import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from gui.serial_reader import SerialReader
from services.battery_intelligence import (
    EstimatorConfig, FuelGaugeEngine, OperatingMode, TelemetrySample,
)
from services.telemetry_schema import (
    SensorValidity,
    TelemetryEnvelope,
    TelemetryProvenance,
    TelemetryQuality,
)
from services.telemetry_service import TelemetryService


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def test_serial_reader_receives_battery_identity_provider():
    provider = lambda: "OSB-000123"
    reader = SerialReader(
        "/dev/null", provenance=TelemetryProvenance.REAL,
        battery_id=provider, persist=lambda record: None,
    )

    assert reader._battery_id_provider is provider


def test_production_import_topology_shares_telemetry_enums():
    """The script entry point imports ``gui`` and ``services`` as one tree."""
    from gui.serial_reader import TelemetryQuality as reader_quality
    from gui.tabs.dashboard_tab import TelemetryQuality as dashboard_quality

    assert reader_quality is dashboard_quality


def test_simulated_service_cannot_open_physical_serial():
    service = TelemetryService(provenance=TelemetryProvenance.SIMULATED)

    with pytest.raises(ValueError, match="only real provenance"):
        service.run_serial("/dev/ttySTM32", stop=object())


def test_dashboard_shows_fault_info_reason(qapp):
    from gui.tabs.dashboard_tab import DashboardTab
    from services.telemetry_service import TelemetryRecord

    tab = DashboardTab()
    envelope = TelemetryEnvelope(
        received_time_s=1.0, provenance=TelemetryProvenance.REAL,
    )
    tab.consume_record(TelemetryRecord(
        envelope, info_type="FAULT", info_data=("E_STOP",),
    ))

    assert "FAULT: E_STOP" in tab._telemetry_event_lbl.text()


def test_dashboard_replay_estop_interrupts_active_run(qapp):
    from gui.tabs.dashboard_tab import DashboardTab
    from services.telemetry_service import TelemetryRecord

    class FakeOrchestrator:
        done = False

        def __init__(self):
            self.reasons = []

        def abort(self, reason):
            self.reasons.append(reason)

    tab = DashboardTab()
    tab._orch = FakeOrchestrator()
    tab._last_run_frame_valid = True
    envelope = TelemetryEnvelope(
        received_time_s=1.0, hardware_state="E_STOP",
        provenance=TelemetryProvenance.REPLAY,
        quality=TelemetryQuality.INVALID,
    )

    tab.consume_record(TelemetryRecord(
        envelope, events=("hardware_fault",), info_type="STATE", info_data=("E_STOP",),
    ))

    assert tab._orch.reasons == ["replayed E_STOP"]


def test_pdf_telemetry_evidence_counts_only_qualified_readings():
    from gui.pdf_report import _telemetry_evidence

    evidence = _telemetry_evidence([
        {"crc_valid": 1, "source_valid": 1, "source_quality": "VERIFIED_MEASURED"},
        {"crc_valid": 0, "source_valid": 0, "source_quality": "STALE"},
    ])

    assert evidence == {
        "sample_count": 2,
        "crc_valid_count": 1,
        "source_valid_count": 1,
        "quality_labels": ("STALE", "VERIFIED_MEASURED"),
    }


def test_production_dashboard_accepts_crc_valid_real_frame(qapp):
    from gui.tabs.dashboard_tab import DashboardTab
    from services.protocol import encode_data_frame

    tab = DashboardTab()
    service = TelemetryService(provenance=TelemetryProvenance.REAL)
    envelope = service.ingest_frame(
        encode_data_frame(1, 500, 40000, -900, -36000, 250)
    ).envelope
    tab.consume_telemetry(envelope)

    assert tab._last_gauge_snapshot.telemetry_quality is TelemetryQuality.VALID
    assert tab._last_gauge_snapshot.telemetry_provenance is TelemetryProvenance.REAL


def test_package_gui_import_path_is_supported():
    repo_root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-c", (
            "import desktop.gui.main_window; "
            "from desktop.gui.serial_reader import TelemetryQuality as a; "
            "from desktop.gui.tabs.dashboard_tab import TelemetryQuality as b; "
            "assert a is b"
        )],
        cwd=repo_root, capture_output=True, text=True,
    )

    assert result.returncode == 0, result.stderr


def test_legacy_gauge_rejects_negative_device_time():
    gauge = FuelGaugeEngine(
        "BAT-1", 1.0, initial_soc_pct=50.0,
        initial_soc_source="KNOWN_ENDPOINT",
    )
    snapshot = gauge.ingest(TelemetrySample(
        timestamp_s=-1.0, voltage_v=40.0, current_a=0.0,
        power_w=0.0, temperature_c=25.0, sequence=1,
        battery_id="BAT-1", provenance=TelemetryProvenance.REPLAY,
    ))

    assert snapshot.telemetry_issue == "NEGATIVE_DEVICE_TIME"


def test_main_window_owns_one_explicit_real_reader(monkeypatch, qapp):
    import gui.main_window as main_window

    class FakeReader(QObject):
        envelope_received = Signal(object)
        record_received = Signal(object)
        connection_lost = Signal(str)

        def __init__(self, port, *, provenance, battery_id):
            super().__init__()
            self.port = port
            self.provenance = provenance
            self.battery_id = battery_id
            self.started = False

        def start(self):
            self.started = True

        def stop(self):
            pass

    monkeypatch.setattr(main_window, "SerialReader", FakeReader, raising=False)
    monkeypatch.setenv("OSBAMS_SERIAL_PORT", "/dev/ttySTM32")

    window = main_window.MainWindow()

    assert window.telemetry_reader.port == "/dev/ttySTM32"
    assert window.telemetry_reader.provenance is TelemetryProvenance.REAL
    assert window.telemetry_reader.started is True

    window.close()


def test_replay_service_to_fuel_gauge_charge_rest_discharge_rest():
    service = TelemetryService(provenance=TelemetryProvenance.REPLAY)
    gauge = FuelGaugeEngine(
        "BAT-1", 1.0, initial_soc_pct=50.0,
        initial_soc_source="KNOWN_ENDPOINT",
        config=EstimatorConfig(rest_stability_window_s=10.0),
    )

    points = [
        (0.0, -2.0, 42.0), (5.0, -2.0, 42.0), (10.0, -2.0, 42.0),
        (15.0, 0.0, 40.0), (20.0, 0.0, 40.0), (25.0, 0.0, 40.0),
        (30.0, 2.0, 38.0), (35.0, 2.0, 38.0), (40.0, 2.0, 38.0),
        (45.0, 0.0, 40.0), (50.0, 0.0, 40.0), (55.0, 0.0, 40.0),
    ]
    snapshots = []
    for sequence, (timestamp, current, voltage) in enumerate(points):
        envelope = TelemetryEnvelope(
            sequence=sequence,
            device_time_s=timestamp,
            received_time_s=1000.0 + timestamp,
            voltage_v=voltage,
            current_a=current,
            power_w=voltage * current,
            temperature_c=25.0,
            sensor_validity=SensorValidity.VALID,
            provenance=TelemetryProvenance.REPLAY,
            quality=TelemetryQuality.VALID,
            battery_id="BAT-1",
        )
        record = service.ingest_replay(envelope)
        snapshots.append(gauge.ingest(record.envelope))

    assert snapshots[2].current_a == -2.0
    assert snapshots[6].current_a == 2.0
    assert snapshots[5].mode is OperatingMode.REST
    assert snapshots[5].rest_voltage_stable is True
    assert snapshots[-1].mode is OperatingMode.REST
    assert snapshots[-1].rest_voltage_stable is True
    assert snapshots[-1].charged_ah > 0.0
    assert snapshots[-1].discharged_ah > 0.0
    assert snapshots[-1].telemetry_provenance is TelemetryProvenance.REPLAY
