from dataclasses import FrozenInstanceError, replace
from functools import partial
from pathlib import Path
from threading import Event

import pytest

from desktop.services.protocol import crc16, encode_data_frame
from desktop.services.protocol_v2 import encode_data_frame_v2
from desktop.services.telemetry_schema import SensorValidity, TelemetryEnvelope
from desktop.services.telemetry_schema import TelemetryProvenance, TelemetryQuality


@pytest.fixture
def service_type():
    from desktop.services.telemetry_service import TelemetryService

    return partial(TelemetryService, provenance=TelemetryProvenance.REAL)


def frame(sequence=1, tick=500, **kwargs):
    return encode_data_frame(sequence, tick, 40000, -900, -36000, 250, **kwargs)


def test_serial_sources_require_explicit_provenance():
    from desktop.gui.serial_reader import SerialReader
    from desktop.services.telemetry_service import TelemetryService

    with pytest.raises(TypeError, match="provenance"):
        TelemetryService()
    with pytest.raises(TypeError, match="provenance"):
        SerialReader("test-port")


@pytest.mark.parametrize("banner", [
    b"# OSBAMS Simulator  profile=normal\r\n",
    "# OSBAMS Simulator — profile=normal  samples=4\n".encode(),
])
def test_simulator_banner_and_following_sample_persist_as_simulated(service_type, tmp_path,
                                                                    monkeypatch, banner):
    from desktop.db import database

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "sim.db")
    database.init_db()
    service = service_type(persist=database.insert_telemetry)
    service.ingest_frame(banner)
    sample = service.ingest_frame(frame())
    with database.get_connection() as conn:
        rows = conn.execute("SELECT provenance, raw_frame FROM telemetry ORDER BY telemetry_id")
        assert [tuple(row) for row in rows] == [
            ("simulated", banner), ("simulated", frame().encode()),
        ]
    assert sample.envelope.is_usable


@pytest.mark.parametrize("output", ["stdout", "port"])
def test_repository_simulator_identifies_samples_even_when_joining_midstream(
    service_type, monkeypatch, capsys, output,
):
    import io
    import serial
    from tools import simulate_serial

    monkeypatch.setattr(simulate_serial.Simulator6060B, "generate_lines", lambda self: [frame()])
    monkeypatch.setattr(simulate_serial.time, "sleep", lambda seconds: None)
    if output == "stdout":
        simulate_serial.run_stdout("normal", 500, 1)
        lines = capsys.readouterr().out.encode().splitlines()
    else:
        from contextlib import nullcontext
        wire = io.BytesIO()
        monkeypatch.setattr(serial, "Serial", lambda *a, **kw: nullcontext(wire))
        simulate_serial.run_port("normal", 500, 1, "fixture")
        lines = wire.getvalue().splitlines()

    raw, = [line for line in lines if not line.startswith(b"#")]
    record = service_type().ingest_frame(raw)
    assert record.envelope.provenance == TelemetryProvenance.SIMULATED
    assert record.raw_frame == raw
    assert record.envelope.is_usable


def test_preserves_signed_values_device_time_and_receipt(service_type):
    raw = (frame(state="RESTING") + "\r\n").encode("ascii")
    service = service_type(wall_clock=lambda: 1700000000.25)

    record = service.ingest_frame(raw)
    envelope = record.envelope

    assert record.raw_frame == raw
    assert envelope.to_mapping() == {
        "schema_version": 1, "protocol_version": 1, "sequence": 1,
        "device_time_s": 0.5, "received_time_s": 1700000000.25,
        "voltage_v": 40.0, "current_a": -0.9, "power_w": -36.0,
        "temperature_c": 25.0, "flags": 0, "hardware_state": "RESTING",
        "sensor_validity": "valid", "crc_valid": True, "provenance": "real",
        "quality": "valid", "battery_id": None, "mcu_charge_ah": None,
        "mcu_energy_wh": None,
    }
    with pytest.raises(FrozenInstanceError):
        envelope.current_a = 2.0


def test_corrupt_crc_preserves_evidence_without_advancing_order(service_type):
    service = service_type()
    service.ingest_frame(frame())
    corrupt = frame(2, 1000).replace(",-900,", ",-901,")

    bad = service.ingest_frame(corrupt)
    after = service.ingest_frame(frame(3, 1500))

    assert bad.events == ("bad_crc",)
    assert bad.envelope.crc_valid is False
    assert bad.envelope.current_a == -0.901
    assert not bad.envelope.is_usable
    assert after.events == ("sequence_gap",)
    assert not after.envelope.is_usable
    assert service.stats.frames_crc_bad == 1
    assert service.stats.total_frames == 3
    assert service.stats.samples_lost == 1


@pytest.mark.parametrize("crc_text", ["12", "12G4"])
@pytest.mark.parametrize("line", [frame(), encode_data_frame_v2(1, 500, 40000, -900, -36000, 250)])
def test_crc_syntax_error_counts_as_bad_crc(service_type, line, crc_text):
    service = service_type()
    raw = line.rsplit(",", 1)[0] + "," + crc_text
    result = service.ingest_frame(raw)

    assert service.stats.frames_crc_bad == 1
    assert service.stats.frames_malformed == service.stats.total_frames == 1
    assert result.raw_frame == raw.encode()
    assert not result.envelope.is_usable
    assert "four hex digits" in result.detail


def test_accumulator_invalid_is_an_explicit_quality_event(service_type):
    service = service_type()
    result = service.ingest_frame(encode_data_frame_v2(
        1, 500, 40000, -900, -36000, 250,
        q_mcu_uah=1000, e_mcu_uwh=40000, sensor_status=1 << 3,
    ))

    assert "accumulator_invalid" in result.events
    assert "CAPACITY_VALIDATION_WARNING" in result.events
    assert result.envelope.mcu_charge_ah is None
    assert result.envelope.mcu_energy_wh is None


@pytest.mark.parametrize("raw", [
    b"OSBAMS,1,\xff",
    b"OSBAMS,1,2",
    frame().replace("OSBAMS,1,", "OSBAMS,9,", 1).encode("ascii"),
    frame().replace(",250,", ",oops,").encode("ascii"),
])
def test_malformed_and_unknown_version_preserve_raw_record(service_type, raw):
    service = service_type()

    result = service.ingest_frame(raw)

    assert "malformed_frame" in result.events
    assert result.raw_frame == raw
    assert result.envelope.quality is TelemetryQuality.INVALID
    assert result.envelope.current_a is None
    assert service.stats.frames_malformed == 1


@pytest.mark.parametrize("version", [1, 2])
@pytest.mark.parametrize("sequence", ["-1", "4294967296", "1_0", " 1"])
def test_crc_valid_out_of_wire_range_or_nondecimal_sequence(service_type, version, sequence):
    line = frame() if version == 1 else encode_data_frame_v2(1, 500, 40000, -900, -36000, 250)
    fields = line.split(",")
    fields[2] = sequence
    body = ",".join(fields[:-1])
    result = service_type().ingest_frame(f"{body},{crc16(body.encode('ascii')):04X}")

    assert result.events == ("malformed_frame",)
    assert result.envelope.crc_valid is True
    assert not result.envelope.is_usable


def test_gap_duplicate_and_reversal_are_invalid_without_rewinding_order(service_type):
    service = service_type()
    for seq, tick, event in [
        (1, 500, None),
        (4, 2000, "sequence_gap"),
        (4, 2500, "sequence_repeat"),
        (5, 1500, "timestamp_reversal"),
        (5, 2500, None),
    ]:
        record = service.ingest_frame(frame(seq, tick))
        assert record.events == (() if event is None else (event,))
        assert record.envelope.is_usable is (event is None)
    assert service.stats.sequence_gaps == 1
    assert service.stats.samples_lost == 2
    assert service.stats.time_reversals == 1


def test_sequence_and_device_tick_wrap_are_forward_progress(service_type):
    service = service_type()
    for seq, tick in ((0xFFFFFFFE, 0xFFFFFF00), (0xFFFFFFFF, 0xFFFFFFFF), (0, 500)):
        record = service.ingest_frame(frame(seq, tick))
        assert record.events == ()
        assert record.envelope.is_usable

    assert service.stats.sequence_gaps == 0
    assert service.stats.time_reversals == 0


def test_sequence_gap_withholds_device_counters(service_type):
    service = service_type()
    service.ingest_frame(encode_data_frame_v2(
        1, 500, 40000, -900, -36000, 250,
        q_mcu_uah=1000, e_mcu_uwh=40000,
    ))
    gap = service.ingest_frame(encode_data_frame_v2(
        3, 1500, 40000, -900, -36000, 250,
        q_mcu_uah=3000, e_mcu_uwh=120000,
    ))

    assert gap.events == ("sequence_gap",)
    assert not gap.envelope.is_usable
    assert gap.envelope.mcu_charge_ah is None
    assert gap.envelope.mcu_energy_wh is None


@pytest.mark.parametrize("flags", [1, 2, 4, 8, 1 << 30])
def test_firmware_sensor_faults_keep_raw_values_but_block_estimates(service_type, flags):
    service = service_type()
    service.ingest_frame(frame())
    held = service.ingest_frame(frame(2, 1000, flags=flags))

    assert held.events == ("sensor_invalid",)
    assert held.envelope.crc_valid is True
    assert held.envelope.current_a == -0.9
    assert held.envelope.flags == flags
    assert held.envelope.sensor_validity is SensorValidity.INVALID
    assert not held.envelope.is_usable


def test_estop_state_is_visible_without_qualifying_sample(service_type):
    result = service_type().ingest_frame(frame(state="E_STOP"))

    assert result.events == ("hardware_fault",)
    assert result.envelope.hardware_state == "E_STOP"
    assert result.envelope.sensor_validity is SensorValidity.VALID
    assert not result.envelope.is_usable


def test_bare_estop_replay_preserves_hardware_boundary(service_type):
    from desktop.services.telemetry_service import TelemetryRecord

    envelope = TelemetryEnvelope(
        sequence=1, device_time_s=1.0, received_time_s=2.0,
        hardware_state="E_STOP", crc_valid=True,
        provenance=TelemetryProvenance.REPLAY,
        quality=TelemetryQuality.INVALID,
    )
    record = service_type(provenance=TelemetryProvenance.REPLAY).ingest_replay(envelope)

    assert "hardware_fault" in record.events
    assert record.breaks_continuity


@pytest.mark.parametrize(("status", "usable", "charge", "energy"), [
    (0, True, -0.0123, -0.0456),
    (8, True, None, None),
    (1, False, None, None),
    (16, False, None, None),
])
def test_v2_status_gates_optional_counters(service_type, status, usable, charge, energy):
    raw = encode_data_frame_v2(1, 500, 40000, -900, -36000, 250,
                               q_mcu_uah=-12300, e_mcu_uwh=-45600, sensor_status=status)
    result = service_type().ingest_frame(raw)

    assert result.envelope.protocol_version == 2
    assert result.envelope.is_usable is usable
    assert result.envelope.mcu_charge_ah == charge
    assert result.envelope.mcu_energy_wh == energy


def test_replay_keeps_supplied_clocks_and_marks_identity_boundary(service_type):
    service = service_type(provenance=TelemetryProvenance.REPLAY)
    first = TelemetryEnvelope(
        sequence=100, device_time_s=45.0, received_time_s=1000.0, voltage_v=40.0,
        current_a=0.5, battery_id="pack-a", provenance=TelemetryProvenance.REPLAY,
        quality=TelemetryQuality.VALID, sensor_validity=SensorValidity.VALID,
    )
    swapped = replace(first, sequence=1, device_time_s=0.5, received_time_s=1001.0,
                      battery_id="pack-b")

    assert service.ingest_replay(first).envelope == first
    boundary = service.ingest_replay(swapped)
    assert boundary.events == ("battery_changed",)
    assert boundary.envelope == replace(swapped, quality=TelemetryQuality.INVALID)
    assert service.ingest_replay(replace(swapped, sequence=2, device_time_s=1.0)).envelope.is_usable
    with pytest.raises(ValueError, match="replay|provenance"):
        service_type().ingest_replay(first)
    with pytest.raises(ValueError, match="serial|provenance"):
        service.run_serial("no physical port", stop=Event())


def test_stale_uses_monotonic_clock_and_emits_a_single_boundary(service_type):
    now = [0.0]
    service = service_type(stale_after_s=2.0, monotonic=lambda: now[0],
                           wall_clock=lambda: 1000.0 - now[0])
    service.ingest_frame(frame())
    now[0] = 2.0

    stale = service.check_stale()

    assert stale.events == ("stale",)
    assert stale.envelope.quality is TelemetryQuality.STALE
    assert stale.envelope.received_time_s == 998.0
    assert service.check_stale() is None
    recovery = service.ingest_frame(frame(2, 1000))
    assert recovery.events == ("stale_recovery",)
    assert not recovery.envelope.is_usable
    assert service.ingest_frame(frame(3, 1500)).envelope.is_usable


@pytest.mark.parametrize("full_records", [False, True])
def test_replay_preserves_recorded_quality_after_fault_and_gap(service_type, full_records):
    live = service_type()
    replay = service_type(provenance=TelemetryProvenance.REPLAY)
    for raw in (frame(), frame(2, 1000, flags=2), frame(3, 1500),
                frame(5, 2500), frame(6, 3000), frame(6, 3000)):
        original = live.ingest_frame(raw)
        expected = replace(original.envelope, provenance=TelemetryProvenance.REPLAY)
        if full_records:
            assert replay.ingest_replay(original) == replace(original, envelope=expected)
        else:
            assert replay.ingest_replay(expected).envelope == expected


def test_record_stream_resets_integration_at_sensor_fault(monkeypatch):
    import serial

    from desktop.gui.serial_reader import SerialReader
    from desktop.services.charge_integration import integrate

    reader = SerialReader("fixture", provenance=TelemetryProvenance.REAL, persist=None)
    records = []
    reader.record_received.connect(records.append)
    frames = iter((frame(seq, seq * 1000, flags=flags) + "\n").encode()
                  for seq, flags in enumerate([0, 0, 2, 0, 0], start=1))

    class Port:
        def read_until(self, *, size):
            raw = next(frames, b"")
            if not raw:
                reader.stop()
            return raw

        def close(self):
            pass

    monkeypatch.setattr(serial, "Serial", lambda *args, **kwargs: Port())
    reader.run()

    previous = None
    intervals = []
    for record in records:
        if record.breaks_continuity:
            previous = None
        elif record.envelope.is_usable:
            sample = record.envelope
            point = (sample.device_time_s, sample.voltage_v, sample.current_a)
            if previous is not None:
                intervals.append(integrate([previous, point]))
            previous = point
    assert [r.breaks_continuity for r in records if r.envelope.sequence is not None] == [
        False, False, True, False, False,
    ]
    assert [result.duration_s for result in intervals] == [1, 1]
    assert sum(result.ah for result in intervals) == pytest.approx(1.8 / 3600)
    assert sum(result.wh for result in intervals) == pytest.approx(72 / 3600)


@pytest.mark.parametrize(("seq", "tick", "event"), [
    (3, 750, "timestamp_reversal"),
    (2, 1500, "sequence_repeat"),
])
def test_bare_replay_orders_against_sensor_fault(service_type, seq, tick, event):
    capture = service_type(provenance=TelemetryProvenance.SIMULATED)
    replay = service_type(provenance=TelemetryProvenance.SIMULATED)
    first = capture.ingest_frame(frame()).envelope
    fault = capture.ingest_frame(frame(2, 1000, flags=2)).envelope
    replay.ingest_replay(first)
    assert replay.ingest_replay(fault).breaks_continuity

    following = replay.ingest_replay(replace(first, sequence=seq, device_time_s=tick / 1000))
    assert following.events == (event,)
    assert not following.envelope.is_usable
    assert replay.ingest_replay(replace(first, sequence=3, device_time_s=1.5)).envelope.is_usable


@pytest.mark.parametrize(("sequence", "tick", "event"), [
    (3, 1500, "sequence_gap"),
    (2, 400, "timestamp_reversal"),
])
def test_bare_replay_keeps_watermark_across_bad_crc(service_type, sequence, tick, event):
    capture = service_type()
    first = capture.ingest_frame(frame()).envelope
    corrupt = capture.ingest_frame(frame(20, 10000).replace(",-900,", ",-901,")).envelope
    replay = service_type(provenance=TelemetryProvenance.REPLAY)
    first = replace(first, provenance=TelemetryProvenance.REPLAY)
    replay.ingest_replay(first)
    bad = replay.ingest_replay(replace(corrupt, provenance=TelemetryProvenance.REPLAY))
    assert bad.events == ("bad_crc",)
    assert bad.breaks_continuity

    following = replay.ingest_replay(replace(first, sequence=sequence, device_time_s=tick / 1000))
    assert following.events == (event,)
    assert not following.envelope.is_usable


@pytest.mark.parametrize(("notification", "boundary"), [
    ("FAULT,overtemperature", True),
    ("STATE,FAULT", True),
    ("STATE,E_STOP", True),
    ("STATE,RESTING", False),
])
def test_notification_continuity_between_samples(service_type, notification, boundary):
    service = service_type()
    assert service.ingest_frame(frame()).envelope.is_usable
    notice = service.ingest_frame(f"OSBAMS,{notification}")
    assert notice.breaks_continuity is boundary
    assert service.ingest_frame(frame(2, 1000)).envelope.is_usable


@pytest.mark.parametrize("standalone_producer", [True, False])
def test_bare_envelope_replay_across_import_aliases(monkeypatch, standalone_producer):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "desktop"))
    from desktop.services import telemetry_service as packaged
    from services import telemetry_service as standalone

    producer, consumer = (standalone, packaged) if standalone_producer else (packaged, standalone)
    capture = producer.TelemetryService(provenance=producer.TelemetryProvenance.SIMULATED)
    replay = consumer.TelemetryService(provenance=consumer.TelemetryProvenance.SIMULATED)
    sample = capture.ingest_frame(frame()).envelope
    played = replay.ingest_replay(sample).envelope
    assert played.to_mapping() == sample.to_mapping()
    assert played.provenance is consumer.TelemetryProvenance.SIMULATED
    assert played.quality is consumer.TelemetryQuality.VALID
    assert played.sensor_validity is consumer.SensorValidity.VALID
    assert replay.ingest_replay(sample).events == ("sequence_repeat", "timestamp_repeat")
    with pytest.raises(ValueError, match="provenance"):
        replay.ingest_replay(replace(sample, provenance=producer.TelemetryProvenance.REPLAY))


@pytest.mark.parametrize("standalone_producer", [True, False])
def test_record_replay_across_import_aliases(monkeypatch, standalone_producer):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "desktop"))
    from desktop.services import telemetry_service as packaged
    from services import telemetry_service as standalone

    producer, consumer = (standalone, packaged) if standalone_producer else (packaged, standalone)
    capture = producer.TelemetryService(provenance=producer.TelemetryProvenance.REAL,
                                        wall_clock=lambda: 23.0)
    replay = consumer.TelemetryService(provenance=consumer.TelemetryProvenance.REPLAY)
    for raw in (frame(), frame(2, 1000, flags=2), "OSBAMS,STATE,E_STOP", b"\xff"):
        original = capture.ingest_frame(raw)
        played = replay.ingest_replay(original)
        assert played.envelope.provenance is consumer.TelemetryProvenance.REPLAY
        assert played.envelope.to_mapping() == dict(original.envelope.to_mapping(), provenance="replay")
        assert played.envelope.is_usable == original.envelope.is_usable
        assert played.events == original.events
        assert played.raw_frame == original.raw_frame
        assert played.detail == original.detail
        assert played.info_type == original.info_type
        assert played.info_data == original.info_data
        assert played.wire_sample == original.wire_sample


def test_repeated_frames_do_not_refresh_stale_deadline(service_type):
    records = []
    now = [0.0]
    service = service_type(stale_after_s=2.0, monotonic=lambda: now[0],
                           on_record=records.append)
    service.ingest_frame(frame())
    now[0] = 1.0
    service.ingest_frame(frame())
    now[0] = 2.0

    service.ingest_frame(frame())

    assert [record.events for record in records] == [
        (), ("sequence_repeat", "timestamp_repeat"), ("stale",),
        ("sequence_repeat", "timestamp_repeat"),
    ]


def test_serial_reconnect_resets_epoch_and_stops_with_port_closed(service_type):
    records = []
    delays = []

    class Stop(Event):
        def wait(self, delay):
            delays.append(delay)
            return self.is_set()

    stop = Stop()

    class Port:
        def __init__(self, readings):
            self.readings = iter(readings)
            self.closed = False

        def read_until(self, *, size):
            result = next(self.readings, b"")
            if isinstance(result, OSError):
                raise result
            if not result:
                stop.set()
            return result

        def close(self):
            self.closed = True

    raw = (frame(8, 4000) + "\r\n").encode("ascii")
    first = Port([raw[:14], raw[14:], OSError("unplugged")])
    second = Port([(frame(1, 500) + "\r\n").encode("ascii"),
                   (frame(2, 1000) + "\r\n").encode("ascii")])
    ports = iter([OSError("offline"), first, second])

    def open_port(name, baud, *, timeout):
        assert (name, baud, timeout) == ("test-port", 115200, 1.0)
        result = next(ports)
        if isinstance(result, OSError):
            raise result
        if result is second:
            assert first.closed
        return result

    service = service_type(on_record=records.append)
    service.run_serial("test-port", baud=115200, timeout=1.0, stop=stop, open_port=open_port)

    assert [(record.events, record.envelope.sequence) for record in records] == [
        (("open_failed",), None), (("connected",), None), ((), 8),
        (("disconnected",), None), (("reconnected",), None),
        (("reconnect_boundary",), 1), ((), 2),
    ]
    assert records[2].raw_frame == raw
    assert not records[-2].envelope.is_usable
    assert records[-1].envelope.is_usable
    assert delays == [0.25, 0.25]
    assert service.stats.disconnects == service.stats.reconnects == 1
    assert first.closed and second.closed


@pytest.mark.parametrize("mixed_imports", [False, True])
def test_only_one_service_can_open_a_serial_transport(service_type, monkeypatch, mixed_imports):
    stop = Event()
    competing_records = []
    competitor_type = service_type
    if mixed_imports:
        monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "desktop"))
        from services.telemetry_service import TelemetryService
        competitor_type = TelemetryService
    competitor = competitor_type(provenance=TelemetryProvenance.REAL,
                                 on_record=competing_records.append)

    def cannot_open(*args, **kwargs):
        pytest.fail("second service tried to open a serial connection")

    class Port:
        def read_until(self, *, size):
            competitor.run_serial("another-port", stop=Event(), open_port=cannot_open)
            stop.set()
            return b""

        def close(self):
            pass

    service_type().run_serial("test-port", stop=stop, open_port=lambda *a, **k: Port())
    assert [record.events for record in competing_records] == [("owner_busy",)]


def test_qt_bridge_delivers_fault_envelopes_only_to_quality_aware_consumers(monkeypatch):
    import serial

    from desktop.gui.serial_reader import SerialReader

    frames = iter([
        (frame(1, 500, flags=2, state="E_STOP") + "\n").encode("ascii"),
        (frame(2, 1000) + "\n").encode("ascii"),
    ])

    class Port:
        def read_until(self, *, size):
            raw = next(frames, b"")
            if not raw:
                reader.stop()
            return raw

        def close(self):
            pass

    monkeypatch.setattr(serial, "Serial", lambda *args, **kwargs: Port())
    envelopes, legacy, errors, persisted = [], [], [], []
    reader = SerialReader("test-port", provenance=TelemetryProvenance.REAL, persist=persisted.append)
    reader.envelope_received.connect(envelopes.append)
    reader.sample_received.connect(legacy.append)
    reader.frame_error.connect(errors.append)
    reader.run()

    assert [item.hardware_state for item in envelopes] == ["UNKNOWN", "E_STOP", "DISCHARGING"]
    assert not envelopes[1].is_usable
    assert [sample.sequence for sample in legacy] == [2]
    assert "E_STOP" in errors[0]
    assert [record.envelope for record in persisted] == envelopes


def test_sqlite_persists_wire_evidence_and_replay_metadata(service_type, tmp_path, monkeypatch):
    from desktop.db import database

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "telemetry.db")
    database.init_db()
    service = service_type(persist=database.insert_telemetry, wall_clock=lambda: 3000.0)
    failed = (frame(12, 6000, flags=2, state="E_STOP") + "\r\n").encode("ascii")
    service.ingest_frame(failed)
    service.ingest_frame(b"\xff")
    replay = service_type(provenance=TelemetryProvenance.REPLAY, persist=database.insert_telemetry)
    replay.ingest_replay(TelemetryEnvelope(
        protocol_version=2, sequence=1, device_time_s=2.0, received_time_s=3.0,
        voltage_v=40.0, current_a=0.5, power_w=20.0, temperature_c=25.0,
        hardware_state="RESTING", sensor_validity=SensorValidity.VALID,
        provenance=TelemetryProvenance.REPLAY, quality=TelemetryQuality.VALID,
        battery_id="pack-2", mcu_charge_ah=0.1, mcu_energy_wh=4.0,
    ))

    conn = database.get_connection()
    try:
        rows = [dict(row) for row in conn.execute("SELECT * FROM telemetry ORDER BY telemetry_id")]
    finally:
        conn.close()
    assert [
        (row["protocol_version"], row["sequence"], row["device_time_s"], row["received_time_s"],
         row["current_a"], row["flags"], row["crc_valid"], row["hardware_state"],
         row["sensor_validity"], row["provenance"], row["quality"], row["raw_frame"])
        for row in rows
    ] == [
        (1, 12, 6.0, 3000.0, -0.9, 2, 1, "E_STOP", "invalid", "real", "invalid", failed),
        (1, None, None, 3000.0, None, 0, None, "UNKNOWN", "unknown", "real", "invalid", b"\xff"),
        (2, 1, 2.0, 3.0, 0.5, 0, None, "RESTING", "valid", "replay", "valid", None),
    ]
    assert rows[0]["events_json"] == '["sensor_invalid", "hardware_fault"]'
    assert rows[1]["detail"]
    assert (rows[2]["battery_id"], rows[2]["mcu_charge_ah"], rows[2]["mcu_energy_wh"]) == ("pack-2", 0.1, 4.0)


@pytest.mark.parametrize(("raw", "crc"), [
    (frame(), True),
    (frame().replace(",-900,", ",-901,"), False),
    (b"\xff", None),
])
def test_sqlite_crc_round_trip(service_type, tmp_path, monkeypatch, raw, crc):
    from desktop.db import database

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "capture.db")
    database.init_db()
    recorded = service_type(persist=database.insert_telemetry).ingest_frame(raw).envelope
    columns = ", ".join(recorded.to_mapping())
    with database.get_connection() as conn:
        row = conn.execute(f"SELECT {columns} FROM telemetry").fetchone()
    restored = TelemetryEnvelope.from_mapping(row)
    assert restored.crc_valid is crc
    assert restored == recorded


def test_sqlite_migration_adds_telemetry_table_without_rewriting_readings(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "desktop"))
    from db import database
    from db.migrations import migrate

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "old.db")
    database.init_db()
    with database.get_connection() as conn:
        conn.execute("DROP TABLE IF EXISTS telemetry")
        conn.execute("INSERT INTO batteries (battery_id, osbams_id, intake_date) VALUES (1, 'old', '2020-01-01')")
        conn.execute("INSERT INTO tests (test_id, battery_id, started_at) VALUES (1, 1, '2020-01-01')")
    database.insert_reading(1, 500, 40000, -900, -36000, 250)
    migrate()
    migrate()

    with database.get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0] == 0
        assert tuple(conn.execute("SELECT tick_ms, current_ma FROM readings").fetchone()) == (500, -900)
