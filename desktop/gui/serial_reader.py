"""Qt adapter for the host-owned read-only telemetry service."""

from dataclasses import replace
from sqlite3 import Error as SQLiteError
from threading import Event
from typing import Callable

from PySide6.QtCore import QThread, Signal
from serial.tools.list_ports import comports

if __package__ == "desktop.gui":
    from ..config import SERIAL_BAUD, SERIAL_TIMEOUT_S
    from ..db.database import insert_telemetry
    from ..services.protocol import OsbamsSample
    from ..services.telemetry_schema import TelemetryProvenance, TelemetryQuality
    from ..services.telemetry_service import TelemetryRecord, TelemetryService
else:
    # ``python desktop/main.py`` puts desktop/ on sys.path and imports the
    # application as the standalone gui/services package tree.  Keep every
    # telemetry type in that same namespace; mixing desktop.services with
    # services creates distinct Enum classes and breaks identity checks.
    from services.protocol import OsbamsSample
    from services.telemetry_schema import TelemetryProvenance, TelemetryQuality
    from services.telemetry_service import TelemetryRecord, TelemetryService
    from config import SERIAL_BAUD, SERIAL_TIMEOUT_S
    from db.database import insert_telemetry


def list_serial_ports() -> list[str]:
    """Return available serial port device names."""
    return [port.device for port in comports()]


list_ports = list_serial_ports


class SerialReader(QThread):
    """Forward immutable envelopes and legacy valid samples to Qt consumers."""

    envelope_received = Signal(object)
    record_received = Signal(object)
    sample_received = Signal(object)
    info_received = Signal(str, list)
    frame_error = Signal(str)
    stats_updated = Signal(object)
    connection_lost = Signal(str)

    STATS_EVERY_N_FRAMES = 20

    def __init__(
        self,
        port: str,
        baud: int = SERIAL_BAUD,
        strict_crc: bool = True,
        allow_legacy: bool = False,
        *,
        provenance: TelemetryProvenance,
        battery_id: Callable[[], str | None] | None = None,
        persist=insert_telemetry,
    ):
        super().__init__()
        if not strict_crc or allow_legacy:
            raise ValueError("real telemetry requires a supported version and strict CRC validation")
        self._port = port
        self._baud = baud
        self._battery_id_provider = battery_id
        self._stop = Event()
        self._service = TelemetryService(provenance=provenance, persist=persist, on_record=self._on_record)
        self.stats = self._service.stats

    def start(self, priority=QThread.Priority.InheritPriority):
        if not self.isRunning():
            self._stop.clear()
        super().start(priority)

    def run(self):
        try:
            self._service.run_serial(self._port, baud=self._baud, timeout=SERIAL_TIMEOUT_S,
                                     stop=self._stop, battery_id=self._battery_id_provider)
        except (OSError, SQLiteError, ValueError) as exc:
            self.connection_lost.emit(f"Telemetry service stopped: {exc}")
        finally:
            self.stats_updated.emit(replace(self.stats))

    def _on_record(self, record: TelemetryRecord):
        self.record_received.emit(record)
        if record.info_type:
            self.info_received.emit(record.info_type, list(record.info_data))
        if not record.info_type or record.breaks_continuity:
            self.envelope_received.emit(record.envelope)
            if (record.envelope.is_usable and record.wire_sample is not None
                    and record.envelope.provenance is TelemetryProvenance.REAL):
                self.sample_received.emit(record.wire_sample)
            elif record.envelope.quality in (TelemetryQuality.INVALID, TelemetryQuality.STALE):
                message = record.detail or ", ".join(record.events).replace("_", " ")
                if record.envelope.hardware_state != "UNKNOWN":
                    message += f" [{record.envelope.hardware_state}]"
                self.frame_error.emit(message)
            elif record.events and record.events[0] in ("open_failed", "disconnected", "owner_busy"):
                self.connection_lost.emit(record.detail or record.events[0])

        if record.events or self.stats.total_frames % self.STATS_EVERY_N_FRAMES == 0:
            self.stats_updated.emit(replace(self.stats))

    def stop(self):
        self._stop.set()
        if QThread.currentThread() is not self:
            self.wait(2000)
