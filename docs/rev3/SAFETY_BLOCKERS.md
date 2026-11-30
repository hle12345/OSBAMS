# Rev.3 safety blockers

This increment is software-only and does not clear any physical release gate.

- The authenticated checkout is Rev.2-oriented; the requested Rev.3 commits
  were not found.
- No physical STM32 telemetry, calibrated shunt/INA measurement, charger
  readback, Keysight 6060B interface qualification, or independent contactor
  interruption evidence was available.
- Automated charge/discharge output remains disabled by project rules.
- Unknown, damaged, stale, or unidentified packs must not receive an invented
  SOC or become eligible for charging.
- Cell-level monitoring remains unavailable until a documented, electrically
  qualified cell-monitor interface exists. Balance taps must not be connected
  directly to STM32 inputs.
- A PySide6 offscreen test is not touchscreen or hardware validation.
- Independent audit found the host v1 state table rejects firmware `E_STOP`,
  while the firmware can report a failed current channel using a bit the host
  interprets as `TEMP_ERR`; this can conceal a protection event until the
  versioned telemetry contract and tests are reconciled.
- The firmware `Load_Enable()` path can drive the contactor before feedback is
  confirmed, and the host/orchestrator still has controllable-driver call
  paths. These paths remain outside the authorized safe operating envelope and
  must stay disabled until independent review adds a qualified interlock.
- Existing acceptance evidence does not establish contact separation at zero
  current and lacks independent fuse/relay ratings plus E-stop, ARM, sensor
  loss, host loss, and brownout/restart results.

Before any physical power-control work, complete the existing Rev.2 safety
acceptance plan, verify installed part numbers and measurement locations, and
obtain independent electrical review of the safe state, contact feedback,
interlocks, overcurrent protection, E-stop path, and brownout/restart behavior.
