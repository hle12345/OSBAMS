# Rev.3 Telemetry Contract

This is the shared interface for the host telemetry service, STM32 firmware,
SQLite persistence, and PySide6 presentation. It is a software contract only;
Rev.3 remains FAIL/UNRELEASED pending independent electrical and physical
qualification.

## Envelope

`desktop.services.telemetry_schema.TelemetryEnvelope` is immutable and carries
raw measurements plus quality evidence:

| Field | Unit | Meaning |
|---|---:|---|
| `schema_version` | — | Host contract revision |
| `protocol_version` | — | STM32 wire protocol revision |
| `sequence` | count | Device frame sequence; gaps are quality events |
| `device_time_s` | s | STM32 monotonic uptime; ordering source |
| `received_time_s` | s | Host receipt clock; diagnostic only |
| `voltage_v` | V | Pack terminal voltage |
| `current_a` | A | Signed: discharge positive, charge negative |
| `power_w` | W | Signed terminal power; may be checked against V × I |
| `temperature_c` | °C | Pack/sensor temperature |
| `flags` | bitset | Firmware sensor/fault validity and state flags |
| `hardware_state` | text | Firmware state machine state |
| `sensor_validity` | enum | `valid`, `invalid`, or `unknown` |
| `crc_valid` | bool/null | Wire CRC result; null for non-wire replay data |
| `provenance` | enum | `real`, `replay`, or `simulated` |
| `quality` | enum | `valid`, `stale`, `invalid`, or `unavailable` |
| `battery_id` | text/null | Source identity used to prevent cross-pack integration |
| `mcu_charge_ah` | Ah/null | Optional firmware charge accumulator, only if qualified |
| `mcu_energy_wh` | Wh/null | Optional firmware energy accumulator, only if qualified |

## Wire compatibility

The current v1 frame is:

```text
OSBAMS,<ver>,<seq>,<tick_ms>,<V_mV>,<I_mA>,<P_mW>,<T_C10>,<flags>,<state>,<CRC16>
```

CRC-16/CCITT-FALSE covers the bytes from `O` through the state field and
excludes the comma before the CRC. Unknown protocol versions are rejected.
Protocol v2 may append optional MCU counters only through an explicitly tested
versioned adapter; it must not change the sign convention or reinterpret v1.

Firmware identifying itself as `OSBAMS,BOOT,0.9.0-dev4,1` translates
acquisition and safety results into the following decimal v1 DATA flags.
Values combine by bitwise OR.

| Value | Name | Source for this sample |
|---:|---|---|
| 1 | SENSOR_ERR | Invalid voltage, current, signed power, or independent voltage cross-check |
| 2 | TEMP_ERR | Invalid pack temperature |
| 4 | OVERTEMP | Safety evaluation returned overtemperature |
| 8 | UNDERVOLT | Safety evaluation returned undervoltage |
| 16 | OVERCURRENT | Safety evaluation returned overcurrent |
| 32 | REVERSE_CURR | Safety evaluation returned reverse current |
| 64 | LOAD_FAULT | Switched voltage present or valid current above the off-current threshold in magnitude while commanded off |

The controller state carries latched FAULT and E_STOP. A flagged measurement
field can contain a held integer. Older v1 emitters could copy internal
channel bits directly (voltage 1, current 2, power 4, pack temperature 8).
A v1 DATA frame alone cannot distinguish those encodings. Use the BOOT
firmware identifier or recorded producer revision to interpret legacy data.
For an unidentified producer, treat ambiguous flags as unknown quality.

## Quality rules

* CRC failure, malformed frames, invalid sensor flags, stale samples, sequence
  gaps, timestamp reversals, disconnect/reconnect, and identity changes are
  observable events.
* Invalid or stale envelopes may be logged but cannot advance qualified SOC,
  SOH, ETA, capacity, or efficiency estimates.
* Host receipt time never repairs missing or reversed device time.
* Replay and simulation must be visible in the UI and database; they are not
  presented as genuine STM32 measurements.
