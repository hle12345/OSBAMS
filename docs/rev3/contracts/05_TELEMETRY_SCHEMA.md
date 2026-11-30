# Versioned telemetry schema

The host immutable contract is
`desktop.services.telemetry_schema.TelemetryEnvelope` and the wire reference
is `desktop.services.telemetry_service` plus `protocol.py`/`protocol_v2.py`.

## Invariants

| Field | Rule |
|---|---|
| `schema_version`, `protocol_version` | Explicit integers; unsupported versions are unavailable/invalid |
| `sequence` | uint32 wire value; gaps, repeats, reversals are continuity boundaries |
| `device_time_s` | uint32 millisecond tick converted to seconds; receipt time is separate |
| `current_a` | signed, discharge-positive / charge-negative |
| `crc_valid` | real telemetry must have valid CRC before it qualifies |
| `sensor_validity` | invalid sensor samples may be logged but do not feed estimates |
| `hardware_state` | `FAULT`/`E_STOP` is a causal safety boundary |
| `provenance` | real, simulated, replay, or explicit unavailable; never inferred from appearance |
| `quality` | valid, invalid, stale, or unavailable; nullable derived totals remain null |
| MCU counters | accepted only on a qualified terminal sample and ordered stream |

Changes require a protocol version or backward-compatible optional field,
golden vectors, host tests, firmware tests, and review by Sessions 1, 4, 5,
and 6.  Only one service may own the STM32 serial connection.

