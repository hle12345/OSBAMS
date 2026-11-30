# Verification and acceptance criteria

## Software evidence

- Project Python suite passes with the exact command recorded in the
  implementation ledger; warnings are reported, not hidden.
- Firmware host tests pass, including CRC/telemetry, signed current, E-stop,
  default-off actuation, recovery, watchdog, and sensor-fault cases.
- Deterministic charge → rest → discharge → rest replay verifies SOC gates,
  uncertainty, rates, Ah/Wh, rest, cycle efficiency, provenance, and SQLite.
- Battery selection resets all battery-specific state; SOH regressions remain
  asserted without weakening.
- Production PySide6 no-port boot reaches the Qt event loop and keeps Start
  Test/actuation disabled without verified real telemetry.

## Hardware and release evidence

- ARM64 Raspberry Pi deployment, touchscreen, serial identity, calibration,
  and physical STM32 link are recorded on the actual target.
- Target STM32 build and firmware-to-hardware telemetry are reproducible.
- KiCad ERC/DRC, thermal/copper/mechanical review, and manufacturing outputs
  are reviewed as unreleased proposals.
- Independent safety reviewer signs off E-stop, K1/K2, ARM, current trips,
  sensor loss, host loss, brownout, contact separation, and calibration.
- No M8/M9 release gate can pass from host tests alone.

