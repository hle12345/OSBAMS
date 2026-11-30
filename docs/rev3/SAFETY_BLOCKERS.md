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
- Historical audit found the host v1 state table rejected firmware `E_STOP`,
  while the firmware could report a failed current channel using a bit the
  host interpreted as `TEMP_ERR`. The versioned contract and host/firmware
  tests now cover these names and flags, but physical fault-injection evidence
  is still absent.
- The firmware `Load_Enable()` path and host/orchestrator controllable-driver
  call paths remain outside the authorized safe operating envelope. The
  default firmware now returns `NOT_SUPPORTED` before asserting PC8 through an
  explicit `OSBAMS_ACTUATION_AUTHORIZED=0` gate, but the path must remain
  disabled until independent review adds a qualified interlock.
- Existing acceptance evidence does not establish contact separation at zero
  current and lacks independent fuse/relay ratings plus E-stop, ARM, sensor
  loss, host loss, and brownout/restart results.
- Software review still has qualification follow-ups for exact bare-envelope
  replay of E_STOP/time-jump evidence, legacy rest/cycle qualification edge
  cases, and a near-deadline firmware ACK/conversion timing case.

Before any physical power-control work, complete the existing Rev.2 safety
acceptance plan, verify installed part numbers and measurement locations, and
obtain independent electrical review of the safe state, contact feedback,
interlocks, overcurrent protection, E-stop path, and brownout/restart behavior.
