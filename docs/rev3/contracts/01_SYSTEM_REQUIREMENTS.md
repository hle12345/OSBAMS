# System requirements and operating envelope

## Required behavior

- Provide one production PySide6 application fed by one application-owned
  STM32 serial service.
- Preserve discharge-positive and charge-negative current everywhere:
  `I > 0` removes battery charge; `I < 0` adds charge.
- Preserve CRC status, sequence continuity, controller/device time, host
  receipt time, sensor validity, reconnect/stale state, battery identity, and
  provenance in durable records.
- Distinguish `VERIFIED_MEASURED`, `ESTIMATED`, `SIMULATED`, `STALE`, and
  `UNAVAILABLE` in data and UI.  Missing evidence is nullable, never zero-filled.
- Never derive universal SOC from pack voltage alone.  Never create SOH,
  capacity, efficiency, cell values, or charge authorization without qualified
  evidence.
- Keep charger, load, contactor, ARM, and other power actuation disabled.

## Operating envelope status

The supported energized battery envelope is **not approved**. Chemistry,
series/parallel configuration, nominal/max/cutoff voltage, current limits,
temperature limits, protection ratings, and connector ratings are per-battery
identity and must be qualified before use. Software may parse signed numeric
telemetry in the versioned wire range, but that is not an electrical approval.

## Release state

Rev.3 remains FAIL / UNRELEASED until independent electrical, calibration,
firmware-target, physical-bench, and operator-safety evidence is reviewed and
authorized.

