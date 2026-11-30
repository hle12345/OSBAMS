import math

import pytest

from desktop.services.telemetry_schema import (
    SensorValidity,
    TelemetryEnvelope,
    TelemetryProvenance,
    TelemetryQuality,
)


def test_negative_device_time_is_rejected():
    with pytest.raises(ValueError, match="device_time_s"):
        TelemetryEnvelope(device_time_s=-0.001, provenance=TelemetryProvenance.REPLAY)


def test_real_valid_envelope_preserves_signed_current_and_serializes():
    envelope = TelemetryEnvelope(
        protocol_version=2,
        sequence=17,
        device_time_s=12.5,
        received_time_s=100.25,
        voltage_v=41.2,
        current_a=-3.4,
        power_w=-140.08,
        temperature_c=24.5,
        flags=0,
        hardware_state="RESTING",
        sensor_validity=SensorValidity.VALID,
        crc_valid=True,
        provenance=TelemetryProvenance.REAL,
        quality=TelemetryQuality.VALID,
        battery_id="OSB-000001",
    )

    restored = TelemetryEnvelope.from_mapping(envelope.to_mapping())

    assert restored == envelope
    assert restored.current_a == -3.4
    assert restored.quality is TelemetryQuality.VALID
    assert restored.provenance is TelemetryProvenance.REAL


def test_valid_real_envelope_requires_crc_and_sensor_validity():
    with pytest.raises(ValueError, match="CRC"):
        TelemetryEnvelope(
            protocol_version=1,
            sequence=1,
            device_time_s=1.0,
            received_time_s=2.0,
            voltage_v=40.0,
            current_a=1.0,
            power_w=40.0,
            temperature_c=25.0,
            sensor_validity=SensorValidity.VALID,
            crc_valid=False,
            provenance=TelemetryProvenance.REAL,
            quality=TelemetryQuality.VALID,
        )

    with pytest.raises(ValueError, match="sensor"):
        TelemetryEnvelope(
            protocol_version=1,
            sequence=1,
            device_time_s=1.0,
            received_time_s=2.0,
            voltage_v=40.0,
            current_a=1.0,
            power_w=40.0,
            temperature_c=25.0,
            crc_valid=True,
            sensor_validity=SensorValidity.INVALID,
            provenance=TelemetryProvenance.REAL,
            quality=TelemetryQuality.VALID,
        )


def test_nonfinite_values_and_unknown_enum_values_are_rejected():
    with pytest.raises(ValueError, match="finite"):
        TelemetryEnvelope(
            protocol_version=1,
            sequence=1,
            device_time_s=math.nan,
            provenance=TelemetryProvenance.REAL,
            received_time_s=2.0,
            voltage_v=40.0,
            current_a=1.0,
            power_w=40.0,
            temperature_c=25.0,
            crc_valid=True,
        )

    with pytest.raises(ValueError, match="quality"):
        TelemetryEnvelope.from_mapping(
            {
                "protocol_version": 1,
                "sequence": 1,
                "device_time_s": 1.0,
                "received_time_s": 2.0,
                "voltage_v": 40.0,
                "current_a": 1.0,
                "power_w": 40.0,
                "temperature_c": 25.0,
                "crc_valid": True,
                "quality": "made-up",
                "provenance": "real",
            }
        )


def test_missing_envelope_provenance_cannot_become_real():
    with pytest.raises(TypeError, match="provenance"):
        TelemetryEnvelope()
    with pytest.raises(ValueError, match="provenance"):
        TelemetryEnvelope.from_mapping({})


def test_invalid_envelope_remains_explicitly_unusable():
    envelope = TelemetryEnvelope(
        protocol_version=1,
        sequence=9,
        device_time_s=9.0,
        received_time_s=10.0,
        voltage_v=40.0,
        current_a=3.0,
        power_w=120.0,
        temperature_c=25.0,
        sensor_validity=SensorValidity.INVALID,
        crc_valid=True,
        provenance=TelemetryProvenance.REAL,
        quality=TelemetryQuality.INVALID,
    )

    assert envelope.is_usable is False
    assert envelope.to_mapping()["quality"] == "invalid"
