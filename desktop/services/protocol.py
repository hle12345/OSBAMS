"""
services/protocol.py — OSBAMS Serial Protocol v1

SINGLE AUTHORITATIVE DEFINITION. Firmware, parser, simulator, tests, and
documentation all derive from this file. If the frame changes, it changes
here first and everything else follows.

────────────────────────────────────────────────────────────────────────────
PROTOCOL v1 FRAME
────────────────────────────────────────────────────────────────────────────

    OSBAMS,<ver>,<seq>,<tick_ms>,<V_mV>,<I_mA>,<P_mW>,<T_C10>,<flags>,<state>,<CRC16>

Example:

    OSBAMS,1,42,1500,41820,3000,125460,250,0,DISCHARGING,A1A4

11 fields, comma-separated, terminated with CRLF.

| # | Field   | Type   | Units  | Notes                                        |
|---|---------|--------|--------|----------------------------------------------|
| 0 | OSBAMS  | literal| —      | frame synchronisation                        |
| 1 | ver     | uint8  | —      | protocol version, currently 1                |
| 2 | seq     | uint32 | —      | increments per frame; gaps indicate loss     |
| 3 | tick_ms | uint32 | ms     | controller uptime                            |
| 4 | V_mV    | int32  | mV     | bus voltage                                  |
| 5 | I_mA    | int32  | mA     | positive = discharge                         |
| 6 | P_mW    | int32  | mW     | power                                        |
| 7 | T_C10   | int16  | 0.1 °C | ALWAYS a multiple of 10 (TC74 is 1 °C)       |
| 8 | flags   | uint32 | bits   | firmware sensor-manager fault mask           |
| 9 | state   | string | —      | controller state machine state               |
|10 | CRC16   | hex4   | —      | CRC-16/CCITT-FALSE over fields 0..9 inclusive|

CRC is computed over the frame text from 'O' up to but NOT including the
comma that precedes the CRC field.

────────────────────────────────────────────────────────────────────────────
NON-DATA FRAMES
────────────────────────────────────────────────────────────────────────────

    OSBAMS,BOOT,<fw_version>,<protocol_version>
    OSBAMS,SENSOR,<channel>,<health>
    OSBAMS,STATE,<state>
    OSBAMS,FAULT,<reason>

These are informational and are not CRC-protected.
"""

import re
from dataclasses import dataclass
from typing import Optional

# ── Protocol identity ────────────────────────────────────────────────────────
PROTOCOL_VERSION = 1
FRAME_PREFIX     = "OSBAMS"
DATA_FIELD_COUNT = 11          # including prefix and CRC
LEGACY_FIELD_COUNT = 6         # firmware v0.1: OSBAMS,tick,V,I,P,T
_COUNTER_MODULUS = 1 << 32
_COUNTER_HALF_RANGE = 1 << 31

# ── Status flags (bit field, field 8) ────────────────────────────────────────
# These values are the versioned wire map emitted by Firmware/App/Src/protocol.c.
# A v1 frame cannot distinguish which electrical channel caused SENSOR_ERR;
# channel-level fault masks are not copied directly onto the wire.
FLAG_SENSOR_ERR    = 1 << 0
FLAG_TEMP_ERR      = 1 << 1
FLAG_OVERTEMP      = 1 << 2
FLAG_UNDERVOLT     = 1 << 3
FLAG_OVERCURRENT   = 1 << 4
FLAG_REVERSE_CURR = 1 << 5
FLAG_LOAD_FAULT    = 1 << 6
FLAG_VOLTAGE_DISAGREE = 1 << 30  # legacy diagnostic encoding, not v1 firmware output

# Deprecated source-compatibility aliases.  v1 does not carry channel detail.
FLAG_BUS_VOLTAGE_ERR = FLAG_SENSOR_ERR
FLAG_CURRENT_ERR = FLAG_SENSOR_ERR
FLAG_POWER_ERR = FLAG_SENSOR_ERR

FLAG_NAMES = {
    FLAG_SENSOR_ERR: "SENSOR_ERR",
    FLAG_TEMP_ERR: "TEMP_ERR",
    FLAG_OVERTEMP: "OVERTEMP",
    FLAG_UNDERVOLT: "UNDERVOLT",
    FLAG_OVERCURRENT: "OVERCURRENT",
    FLAG_REVERSE_CURR: "REVERSE_CURR",
    FLAG_LOAD_FAULT: "LOAD_FAULT",
    FLAG_VOLTAGE_DISAGREE: "VOLTAGE_DISAGREE",
}

# ── Controller states (field 9) ──────────────────────────────────────────────
STATES = [
    "BOOT", "SELF_TEST", "IDLE", "PACK_DETECTED", "PRECHECK", "READY",
    "RESTING", "DISCHARGING", "PAUSED", "CUTOFF", "RECOVERY",
    "COMPLETE", "FAULT", "E_STOP",
]
FAULT_STATES = frozenset({"FAULT", "E_STOP"})


# ── CRC-16/CCITT-FALSE ───────────────────────────────────────────────────────
# Must match Protocol_Crc16() in firmware/Middleware/Src/protocol.c exactly:
#   init 0xFFFF, poly 0x1021, no reflection, no final XOR.

def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if (crc & 0x8000) else (crc << 1) & 0xFFFF
    return crc


# ── Sample ───────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class OsbamsSample:
    protocol_version: int
    sequence:         int
    tick_ms:          int
    voltage_mv:       int
    current_ma:       int
    power_mw:         int
    temp_c10:         int
    flags:            int
    state:            str
    crc_valid:        bool

    # ── Convenience conversions ──────────────────────────────────────────
    @property
    def time_s(self) -> float: return self.tick_ms / 1000.0
    @property
    def voltage_v(self) -> float: return self.voltage_mv / 1000.0
    @property
    def current_a(self) -> float: return self.current_ma / 1000.0
    @property
    def power_w(self)   -> float: return self.power_mw   / 1000.0
    @property
    def temp_c(self)    -> float: return self.temp_c10   / 10.0

    @property
    def active_flags(self) -> list[str]:
        return [name for bit, name in FLAG_NAMES.items() if self.flags & bit]

    @property
    def has_fault(self) -> bool:
        return bool(self.flags) or self.state in FAULT_STATES


# ── Parse result ─────────────────────────────────────────────────────────────

@dataclass
class ParseResult:
    sample:  Optional[OsbamsSample] = None
    error:   Optional[str]          = None
    is_info: bool                   = False   # BOOT/SENSOR/STATE/FAULT frame
    info_type: Optional[str]        = None
    info_data: Optional[list]       = None
    crc_valid: Optional[bool]        = None
    protocol_version: Optional[int]  = None

    @property
    def ok(self) -> bool:
        return self.sample is not None or self.is_info


# Source marker appended outside the STM32 payload/CRC by the serial simulator.
SIMULATOR_SUFFIX = ",SIMULATED"


# ── Encoder (used by the simulator and by tests) ─────────────────────────────

def encode_data_frame(seq: int, tick_ms: int, voltage_mv: int,
                      current_ma: int, power_mw: int, temp_c10: int,
                      flags: int = 0, state: str = "DISCHARGING") -> str:
    """Build a complete Protocol v1 DATA frame including CRC."""
    body = (f"{FRAME_PREFIX},{PROTOCOL_VERSION},{seq},{tick_ms},"
            f"{voltage_mv},{current_ma},{power_mw},{temp_c10},"
            f"{flags},{state}")
    crc = crc16(body.encode("ascii"))
    return f"{body},{crc:04X}"


# ── Parser ───────────────────────────────────────────────────────────────────

def _wire_int(text: str, bits: int, *, signed: bool = False) -> int:
    pattern = r"-?[0-9]+" if signed else r"[0-9]+"
    if re.fullmatch(pattern, text) is None:
        raise ValueError(f"bad integer field: {text!r}")
    value = int(text)
    minimum = -(1 << (bits - 1)) if signed else 0
    maximum = (1 << (bits - int(signed))) - 1
    if not minimum <= value <= maximum:
        raise ValueError(f"integer out of range: {text!r}")
    return value


def _check_crc(parts: list[str]) -> tuple[bool, Optional[str]]:
    crc_text = parts[-1]
    if re.fullmatch(r"[0-9A-Fa-f]{4}", crc_text) is None:
        raise ValueError(f"CRC field is not four hex digits: {crc_text!r}")
    received = int(crc_text, 16)
    calculated = crc16(",".join(parts[:-1]).encode("ascii"))
    if received != calculated:
        return False, f"CRC mismatch: got {received:04X}, computed {calculated:04X}"
    return True, None


def _parse_sample(parts: list[str], version: int, crc_valid: bool) -> OsbamsSample:
    state = parts[9]
    if state not in STATES:
        raise ValueError(f"unknown state {state!r}")
    return OsbamsSample(
        protocol_version=version,
        sequence=_wire_int(parts[2], 32),
        tick_ms=_wire_int(parts[3], 32),
        voltage_mv=_wire_int(parts[4], 32, signed=True),
        current_ma=_wire_int(parts[5], 32, signed=True),
        power_mw=_wire_int(parts[6], 32, signed=True),
        temp_c10=_wire_int(parts[7], 16, signed=True),
        flags=_wire_int(parts[8], 32),
        state=state,
        crc_valid=crc_valid,
    )


def parse_frame(line: str, strict_crc: bool = True,
                allow_legacy: bool = False) -> ParseResult:
    """
    Parse one line into a ParseResult.

    Never silently discards a malformed line: every failure path returns
    an error string so the caller can count and report it.

    strict_crc   — reject frames whose CRC does not match
    allow_legacy — also accept the 6-field firmware v0.1 format
    """
    line = line.rstrip("\r\n")
    if not line:
        return ParseResult(error="empty line")
    if not line.isascii():
        return ParseResult(error="non-ASCII frame")

    if line.startswith("#"):
        return ParseResult(is_info=True, info_type="COMMENT", info_data=[line])

    if not line.startswith(FRAME_PREFIX + ","):
        return ParseResult(error=f"missing {FRAME_PREFIX} prefix")

    parts = line.split(",")

    # ── Informational frames ──────────────────────────────────────────
    if len(parts) >= 2 and parts[1] in ("BOOT", "SENSOR", "STATE", "FAULT",
                                         "SELFTEST", "SIM_END"):
        return ParseResult(is_info=True, info_type=parts[1],
                           info_data=parts[2:])

    # ── Legacy v0.1 format ────────────────────────────────────────────
    if len(parts) == LEGACY_FIELD_COUNT:
        if not allow_legacy:
            return ParseResult(
                error=f"legacy 6-field frame rejected (protocol v1 requires "
                      f"{DATA_FIELD_COUNT} fields); pass allow_legacy=True to accept")
        try:
            return ParseResult(sample=OsbamsSample(
                protocol_version=0, sequence=0,
                tick_ms=int(parts[1]), voltage_mv=int(parts[2]),
                current_ma=int(parts[3]), power_mw=int(parts[4]),
                temp_c10=int(parts[5]), flags=0, state="UNKNOWN",
                crc_valid=False))
        except ValueError as e:
            return ParseResult(error=f"legacy frame bad integer: {e}")

    # ── Protocol v1 DATA frame ────────────────────────────────────────
    try:
        ver = _wire_int(parts[1], 8)
    except ValueError:
        if len(parts) != DATA_FIELD_COUNT:
            return ParseResult(error=f"field count {len(parts)}, expected {DATA_FIELD_COUNT}")
        return ParseResult(error=f"bad protocol version field: {parts[1]!r}")

    result = ParseResult(protocol_version=ver or None)
    if ver != PROTOCOL_VERSION:
        result.error = f"protocol version {ver}, expected {PROTOCOL_VERSION}"
        return result
    if len(parts) != DATA_FIELD_COUNT:
        result.error = f"field count {len(parts)}, expected {DATA_FIELD_COUNT}"
        return result

    try:
        result.crc_valid, crc_error = _check_crc(parts)
    except ValueError as exc:
        return ParseResult(error=str(exc), crc_valid=False, protocol_version=ver)
    if strict_crc and crc_error:
        result.error = crc_error
        return result
    try:
        result.sample = _parse_sample(parts, ver, result.crc_valid)
    except ValueError as exc:
        result.error = str(exc)
    return result


# ── Stream statistics ────────────────────────────────────────────────────────

@dataclass
class StreamStats:
    """Tracks frame health across a session. Nothing is silently dropped."""
    frames_ok:        int = 0
    frames_malformed: int = 0
    frames_crc_bad:   int = 0
    frames_info:      int = 0
    sequence_gaps:    int = 0
    samples_lost:     int = 0
    time_reversals:   int = 0
    last_sequence:    Optional[int] = None
    last_tick_ms:     Optional[float] = None
    last_error:       Optional[str] = None
    sequence_repeats: int = 0
    time_repeats:     int = 0
    open_failures:    int = 0
    disconnects:      int = 0
    reconnects:       int = 0
    stale_events:     int = 0

    def record(self, result: ParseResult) -> None:
        if result.error:
            self.frames_malformed += 1
            self.last_error = result.error
            if "CRC" in result.error:
                self.frames_crc_bad += 1
            return

        if result.is_info:
            self.frames_info += 1
            return

        s = result.sample
        if not s.crc_valid:
            self.frames_crc_bad += 1
            self.frames_malformed += 1
            self.last_error = "CRC mismatch"
            return
        self.frames_ok += 1
        self.record_order(s.sequence, s.tick_ms)

    def record_order(self, sequence: int, tick_ms: float) -> tuple[str, ...]:
        """Observe trusted uint32 counters, including normal wrap-around."""
        events = []
        ordered = True
        if self.last_sequence is not None:
            sequence_delta = (sequence - self.last_sequence) % _COUNTER_MODULUS
            if sequence_delta == 0:
                self.sequence_repeats += 1
                events.append("sequence_repeat")
                ordered = False
            elif sequence_delta >= _COUNTER_HALF_RANGE:
                self.sequence_gaps += 1
                events.append("sequence_reversal")
                ordered = False
        if self.last_tick_ms is not None:
            tick_delta = (tick_ms - self.last_tick_ms) % _COUNTER_MODULUS
            if tick_delta == 0:
                self.time_repeats += 1
                events.append("timestamp_repeat")
                ordered = False
            elif tick_delta >= _COUNTER_HALF_RANGE:
                self.time_reversals += 1
                events.append("timestamp_reversal")
                ordered = False
        if ordered:
            if self.last_sequence is not None and sequence_delta > 1:
                self.sequence_gaps += 1
                self.samples_lost += sequence_delta - 1
                events.append("sequence_gap")
            self.last_sequence = sequence
            self.last_tick_ms = tick_ms
        return tuple(events)

    def reset_order(self) -> None:
        self.last_sequence = None
        self.last_tick_ms = None

    @property
    def total_frames(self) -> int:
        return self.frames_ok + self.frames_malformed + self.frames_info

    @property
    def loss_percent(self) -> float:
        expected = self.frames_ok + self.samples_lost
        return (self.samples_lost / expected * 100.0) if expected else 0.0

    def summary(self) -> str:
        return (f"{self.frames_ok} ok · {self.frames_malformed} malformed "
                f"({self.frames_crc_bad} CRC) · {self.sequence_gaps} gaps · "
                f"{self.samples_lost} lost ({self.loss_percent:.2f}%) · "
                f"{self.time_reversals} time reversals")


if __name__ == "__main__":
    print("OSBAMS Protocol v1 — self-test\n")

    frame = encode_data_frame(42, 1500, 41820, 3000, 125460, 250, 0, "DISCHARGING")
    print(f"Encoded: {frame}")

    r = parse_frame(frame)
    assert r.ok and r.sample, r.error
    s = r.sample
    print(f"Parsed : seq={s.sequence} {s.voltage_v}V {s.current_a}A "
          f"{s.power_w}W {s.temp_c}C state={s.state} crc_valid={s.crc_valid}")

    # Corrupt the CRC
    bad = frame[:-1] + ("0" if frame[-1] != "0" else "1")
    r2 = parse_frame(bad)
    print(f"Bad CRC: rejected = {r2.sample is None}  ({r2.error})")

    # Wrong field count
    r3 = parse_frame("OSBAMS,1,42,1500")
    print(f"Short  : rejected = {r3.sample is None}  ({r3.error})")

    # Legacy
    r4 = parse_frame("OSBAMS,1500,41820,0,0,240", allow_legacy=True)
    print(f"Legacy : accepted = {r4.sample is not None}")

    # Stats with a gap
    stats = StreamStats()
    for seq in [1, 2, 5, 6]:
        stats.record(parse_frame(encode_data_frame(seq, seq*500, 40000, 3000,
                                                    120000, 250, 0, "DISCHARGING")))
    print(f"Stats  : {stats.summary()}")

    print("\nSelf-test passed.")
