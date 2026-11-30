"""Read-only STM32 telemetry, stream health, and deterministic replay."""

from __future__ import annotations

import math
import sys
import time
from dataclasses import dataclass, replace
from threading import Event, Lock
from types import ModuleType
from typing import Callable

from .protocol import FAULT_STATES, PROTOCOL_VERSION, SIMULATOR_SUFFIX, OsbamsSample, StreamStats
from .protocol_v2 import PROTOCOL_VERSION_V2, SS_ACCUM_INVALID, SS_TIME_JUMP, parse_any
from .telemetry_schema import SensorValidity, TelemetryEnvelope, TelemetryProvenance, TelemetryQuality


# Both desktop.services and the standalone GUI's services package import here.
# Use one registry key even when both module names are imported concurrently.
_serial_state = sys.modules.setdefault("_osbams_serial_state", ModuleType("_osbams_serial_state"))
_SERIAL_OWNER = vars(_serial_state).setdefault("owner", Lock())
_MAX_FRAME_BYTES = 256
_INITIAL_BACKOFF_S = 0.25
_MAX_BACKOFF_S = 5.0
_KNOWN_VERSIONS = {PROTOCOL_VERSION, PROTOCOL_VERSION_V2}


@dataclass(frozen=True)
class TelemetryRecord:
    """The envelope and any wire bytes or stream events that explain its quality."""

    envelope: TelemetryEnvelope
    events: tuple[str, ...] = ()
    raw_frame: bytes | None = None
    detail: str | None = None
    info_type: str = ""
    info_data: tuple[str, ...] = ()
    wire_sample: OsbamsSample | None = None

    @property
    def breaks_continuity(self) -> bool:
        """Clear the previous integration point before accepting another sample."""
        if self.info_type == "FAULT":
            return True
        if self.info_type == "STATE" and self.info_data:
            return self.info_data[0] in FAULT_STATES
        return not self.envelope.is_usable and (not self.info_type or "simulator_banner" in self.events)


class TelemetryService:
    """Single-producer service. Callbacks run on the producer's thread.

    Pass a record sink to `persist` for durable logging before delivery.
    Replay callers drive `ingest_replay` directly with fixture timestamps.
    """

    def __init__(
        self,
        *,
        provenance: TelemetryProvenance,
        on_record: Callable[[TelemetryRecord], None] | None = None,
        persist: Callable[[TelemetryRecord], None] | None = None,
        wall_clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
        stale_after_s: float = 3.0,
    ):
        if not math.isfinite(stale_after_s) or stale_after_s <= 0:
            raise ValueError("stale_after_s must be positive and finite")
        self.stats = StreamStats()
        self._provenance = TelemetryProvenance(provenance)
        self._on_record = on_record
        self._persist = persist
        self._wall_clock = wall_clock
        self._monotonic = monotonic
        self._stale_after_s = stale_after_s
        self._freshness_anchor: float | None = None
        self._stale = False
        self._opened_before = False
        self._reconnect_boundary = False
        self._protocol_version = PROTOCOL_VERSION
        self._battery_id: str | None = None

    def _publish(self, record: TelemetryRecord) -> TelemetryRecord:
        if record.detail is not None or record.envelope.quality in (
            TelemetryQuality.INVALID, TelemetryQuality.STALE,
        ):
            self.stats.last_error = record.detail or ", ".join(record.events)
        if self._persist is not None:
            self._persist(record)
        if self._on_record is not None:
            self._on_record(record)
        return record

    def _status(
        self,
        event: str,
        quality: TelemetryQuality = TelemetryQuality.UNAVAILABLE,
        detail: str | None = None,
        raw: bytes | None = None,
        *,
        receipt: float | None = None,
        version: int | None = None,
        crc_valid: bool | None = None,
        events: tuple[str, ...] = (),
        info_type: str = "",
        info_data: tuple[str, ...] = (),
    ) -> TelemetryRecord:
        envelope = TelemetryEnvelope(
            protocol_version=version or self._protocol_version,
            received_time_s=self._wall_clock() if receipt is None else receipt,
            provenance=self._provenance,
            quality=quality,
            battery_id=self._battery_id,
            crc_valid=crc_valid,
        )
        return self._publish(TelemetryRecord(
            envelope, (event, *events), raw, detail, info_type, info_data,
        ))

    def check_stale(self) -> TelemetryRecord | None:
        """Emit one stale marker per silence interval using the host monotonic clock."""
        if (self._freshness_anchor is None or self._stale
                or self._monotonic() - self._freshness_anchor < self._stale_after_s):
            return None
        self._stale = True
        self.stats.stale_events += 1
        return self._status("stale", TelemetryQuality.STALE)

    def _qualify_order(
        self, envelope: TelemetryEnvelope, events: list[str], *, track_freshness: bool,
    ) -> TelemetryEnvelope:
        self._protocol_version = envelope.protocol_version
        if self.stats.last_sequence is not None and envelope.battery_id != self._battery_id:
            self.stats.reset_order()
            events.append("battery_changed")
        self._battery_id = envelope.battery_id
        events.extend(self.stats.record_order(envelope.sequence, envelope.device_time_s * 1000))

        if self._reconnect_boundary:
            self._reconnect_boundary = False
            events.append("reconnect_boundary")
        if track_freshness and envelope.is_usable and not events:
            self._freshness_anchor = self._monotonic()
            if self._stale:
                self._stale = False
                events.append("stale_recovery")
        return replace(envelope, quality=TelemetryQuality.INVALID) if events else envelope

    def ingest_frame(self, raw: bytes | str, *, battery_id: str | None = None) -> TelemetryRecord:
        """Ingest a complete line and retain untrusted bytes as diagnostic evidence."""
        receipt = self._wall_clock()
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        payload = raw.rstrip(b"\r\n")
        banner = payload.startswith(b"# OSBAMS Simulator")
        tagged = payload.endswith(SIMULATOR_SUFFIX.encode("ascii"))
        if (banner or tagged) and self._provenance is TelemetryProvenance.REAL:
            self._provenance = TelemetryProvenance.SIMULATED
            if self.stats.last_sequence is not None:
                self.stats.reset_order()
                if not banner:
                    self._status("source_changed", receipt=receipt)
        self.check_stale()
        if self._freshness_anchor is None:
            self._freshness_anchor = self._monotonic()
        if len(raw) > _MAX_FRAME_BYTES:
            self.stats.frames_malformed += 1
            return self._status("malformed_frame", TelemetryQuality.INVALID, "frame too long",
                                raw, receipt=receipt)
        if banner:
            self.stats.frames_info += 1
            return self._status("simulator_banner", raw=raw, receipt=receipt, info_type="COMMENT",
                                info_data=(payload.decode("utf-8", errors="replace"),))
        try:
            line = payload.removesuffix(SIMULATOR_SUFFIX.encode("ascii")).decode("ascii")
        except UnicodeDecodeError:
            self.stats.frames_malformed += 1
            return self._status("malformed_frame", TelemetryQuality.INVALID, "non-ASCII frame",
                                raw, receipt=receipt)

        # Parse corrupt frames for logging. Only a matching CRC can affect order.
        parsed = parse_any(line, strict_crc=False)
        if parsed.crc_valid is False:
            self.stats.frames_crc_bad += 1
        if parsed.error is not None or parsed.crc_valid is False:
            self.stats.frames_malformed += 1
        if parsed.error is not None:
            return self._status(
                "malformed_frame", TelemetryQuality.INVALID, parsed.error, raw,
                receipt=receipt, version=parsed.protocol_version, crc_valid=parsed.crc_valid,
                events=("bad_crc",) if parsed.crc_valid is False else (),
            )
        if parsed.is_info:
            self.stats.frames_info += 1
            return self._status("info", raw=raw, receipt=receipt, info_type=parsed.info_type,
                                info_data=parsed.info_data)

        sample = parsed.sample
        base = sample.base
        status = sample.sensor_status or 0
        events = []
        if status & SS_ACCUM_INVALID:
            # The host may continue displaying the independently measured
            # frame, but device totals are not evidence for capacity
            # validation until a new explicitly qualified baseline exists.
            events.extend(("accumulator_invalid", "CAPACITY_VALIDATION_WARNING"))
        if not base.crc_valid:
            events.append("bad_crc")
            validity = SensorValidity.UNKNOWN
        else:
            self.stats.frames_ok += 1
            sensor_fault = base.flags or status & ~(SS_ACCUM_INVALID | SS_TIME_JUMP)
            validity = SensorValidity.INVALID if sensor_fault else SensorValidity.VALID
            if sensor_fault:
                events.append("sensor_invalid")
            if base.state in FAULT_STATES:
                events.append("hardware_fault")
            if status & SS_TIME_JUMP:
                events.append("device_time_jump")

        counters_valid = not events and not status & SS_ACCUM_INVALID
        continuity_events = [event for event in events
                             if event not in ("accumulator_invalid",
                                              "CAPACITY_VALIDATION_WARNING")]
        envelope = TelemetryEnvelope(
            protocol_version=base.protocol_version, sequence=base.sequence,
            device_time_s=base.time_s, received_time_s=receipt, voltage_v=base.voltage_v,
            current_a=base.current_a, power_w=base.power_w, temperature_c=base.temp_c,
            flags=base.flags, hardware_state=base.state, sensor_validity=validity,
            crc_valid=base.crc_valid, provenance=self._provenance, battery_id=battery_id,
            # An invalid device accumulator is a validation warning, not a
            # reason to discard otherwise valid terminal measurements.
            quality=TelemetryQuality.INVALID
            if continuity_events or status & SS_TIME_JUMP else TelemetryQuality.VALID,
        )
        if base.crc_valid and not status & SS_TIME_JUMP:
            envelope = self._qualify_order(envelope, continuity_events, track_freshness=True)
            # Device totals are evidence only when the terminal sample and
            # stream order are both qualified.  Keeping counters on a
            # sequence-gap envelope would make a lost interval look measured.
            if counters_valid and not continuity_events:
                envelope = replace(
                    envelope,
                    mcu_charge_ah=(sample.q_mcu_uah / 1e6
                                   if sample.q_mcu_uah is not None else None),
                    mcu_energy_wh=(sample.e_mcu_uwh / 1e6
                                   if sample.e_mcu_uwh is not None else None),
                )
            for event in continuity_events:
                if event not in events:
                    events.append(event)
        return self._publish(TelemetryRecord(envelope, tuple(events), raw, wire_sample=base))

    def ingest_replay(self, envelope: TelemetryEnvelope | TelemetryRecord) -> TelemetryRecord:
        """Play recorded decisions verbatim, or qualify a non-real envelope fixture."""
        # The standalone GUI can produce the same record under services.*.
        if hasattr(envelope, "envelope"):
            if self._provenance is not TelemetryProvenance.REPLAY:
                raise ValueError("record playback requires replay provenance")
            values = envelope.envelope.to_mapping()
            values["provenance"] = self._provenance
            recorded = TelemetryEnvelope.from_mapping(values)
            return self._publish(replace(envelope, envelope=recorded))
        envelope = TelemetryEnvelope.from_mapping(envelope.to_mapping())
        if self._provenance is TelemetryProvenance.REAL or envelope.provenance is not self._provenance:
            raise ValueError("replay envelope provenance must match the non-real service")

        events = []
        sensor_fault = (envelope.quality is TelemetryQuality.INVALID
                        and envelope.sensor_validity is SensorValidity.INVALID)
        if envelope.hardware_state in FAULT_STATES:
            events.append("hardware_fault")
        if not envelope.is_usable and envelope.crc_valid is not False and not sensor_fault:
            # Other bare boundaries lack the recorded event that explains their order.
            self.stats.reset_order()
        if envelope.protocol_version not in _KNOWN_VERSIONS:
            events.append("unsupported_version")
        elif envelope.crc_valid is False:
            events.append("bad_crc")
        elif sensor_fault:
            # Sensor readings can be invalid while the wire counters are trustworthy.
            events.append("sensor_invalid")
            if (envelope.crc_valid is True and envelope.sequence is not None
                    and envelope.device_time_s is not None and envelope.device_time_s >= 0):
                envelope = self._qualify_order(envelope, events, track_freshness=False)
        elif envelope.quality is TelemetryQuality.VALID:
            if (not envelope.is_usable or envelope.sequence is None
                    or envelope.device_time_s is None or envelope.device_time_s < 0):
                events.append("incomplete_sample")
            else:
                if envelope.flags:
                    events.append("sensor_invalid")
                    envelope = replace(envelope, sensor_validity=SensorValidity.INVALID,
                                       quality=TelemetryQuality.INVALID)
                envelope = self._qualify_order(envelope, events, track_freshness=False)
        if events:
            envelope = replace(envelope, quality=TelemetryQuality.INVALID)
        return self._publish(TelemetryRecord(envelope, tuple(events)))

    def run_serial(
        self,
        port: str,
        *,
        stop: Event,
        baud: int = 115200,
        timeout: float = 1.0,
        open_port: Callable | None = None,
        battery_id: Callable[[], str | None] | None = None,
    ) -> None:
        """Own the sole STM32 connection until stopped. Backoff waits are interruptible."""
        if self._provenance is not TelemetryProvenance.REAL:
            raise ValueError("only real provenance can open serial")
        if stop.is_set():
            return
        if not _SERIAL_OWNER.acquire(blocking=False):
            self._status("owner_busy", detail="STM32 serial connection already has an owner")
            return
        try:
            if open_port is None:
                from serial import Serial

                open_port = Serial
            self._run_serial(port, stop, baud, timeout, open_port, battery_id)
        finally:
            _SERIAL_OWNER.release()

    def _run_serial(self, port, stop, baud, timeout, open_port, battery_id) -> None:
        backoff = _INITIAL_BACKOFF_S
        while not stop.is_set():
            try:
                connection = open_port(port, baud, timeout=timeout)
            except OSError as exc:
                self.stats.open_failures += 1
                self._status("open_failed", detail=f"Could not open {port}: {exc}")
            else:
                previous_frames_ok = self.stats.frames_ok
                try:
                    self.stats.reset_order()
                    self._freshness_anchor = self._monotonic()
                    self._stale = False
                    self._reconnect_boundary = self._opened_before
                    self._opened_before = True
                    if self._reconnect_boundary:
                        self.stats.reconnects += 1
                        self._status("reconnected")
                    else:
                        self._status("connected")
                    error = self._read_port(connection, stop, battery_id)
                finally:
                    connection.close()
                if error is not None:
                    self.stats.disconnects += 1
                    self._freshness_anchor = None
                    self._status("disconnected", detail=f"Read failed on {port}: {error}")
                if self.stats.frames_ok > previous_frames_ok:
                    backoff = _INITIAL_BACKOFF_S
            if stop.is_set() or stop.wait(backoff):
                return
            backoff = min(backoff * 2, _MAX_BACKOFF_S)

    def _read_port(self, connection, stop, battery_id) -> OSError | None:
        pending = bytearray()
        discarding = False
        while not stop.is_set():
            try:
                raw = connection.read_until(size=_MAX_FRAME_BYTES + 1)
            except OSError as exc:
                if pending:
                    self.stats.frames_malformed += 1
                    self._status("malformed_frame", TelemetryQuality.INVALID,
                                 "partial frame at disconnect", bytes(pending))
                return exc
            if not raw:
                if not stop.is_set():
                    self.check_stale()
                continue
            complete = raw.endswith(b"\n")
            if discarding:
                discarding = not complete
                self.check_stale()
                continue
            pending.extend(raw)
            if complete or len(pending) > _MAX_FRAME_BYTES:
                self.ingest_frame(bytes(pending), battery_id=battery_id() if battery_id else None)
                discarding = not complete
                pending.clear()
            else:
                self.check_stale()
        return None
