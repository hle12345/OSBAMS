# STM32 peripheral and sensor mapping

## Source-compatible telemetry obligations

- Emit protocol v1/v2 frames only through the versioned encoder.
- Use CRC-16/CCITT-FALSE as defined by the host reference.
- Increment sequence per emitted data frame and report the 32-bit millisecond
  device tick; preserve wrap semantics.
- Report voltage, signed current, signed power, temperature, flags, and state.
- For v2, report independent ADC voltage, INA/MCU accumulators when valid,
  acquisition count, and sensor-status bits. Use `NA`, never a fake zero.
- Report calibration identity and a validity/fault status before derived values
  are treated as qualified.
- Keep watchdog, E-stop, ARM, and default-off behavior independent of the host.

## Hardware mapping status

The target project/linker/startup/CMSIS package and physical controller are not
available in this workspace. Exact INA238/Hall peripheral instances, pins,
DMA, interrupt priorities, calibration constants, and target build commands
remain `TBD` until authenticated source or hardware evidence exists.

