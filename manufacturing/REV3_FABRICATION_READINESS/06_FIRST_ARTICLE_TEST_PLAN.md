# First-article test plan (not authorization)

This plan is intentionally non-energized at the current release state.  It is
a checklist for a later, independently reviewed Gate B procedure.

1. Confirm the exact schematic, PCB, BOM, assembly revision, source hashes, and
   connector/wiring tables match the approved Gate A package.
2. Inspect component MPNs, orientation, solder joints, creepage/clearance,
   isolation slots, fuses, shunts, sensor footprints, and mechanical fit.
3. With no battery, charger, load, or external high-energy source connected,
   check continuity, polarity, shorts, protected rail resistance, connector
   pinout, chassis/shield policy, and isolation resistance with calibrated
   instruments.
4. Verify controller reset/brownout defaults, E-stop loop, ARM/re-arm logic,
   contactor feedback, watchdog behavior, sensor absence, and host-loss states
   using approved low-energy fixtures only.
5. Verify STM32/Pi communication, CRC, sequence/timestamps, calibration
   provenance, stale/reconnect behavior, and fault persistence without power
   actuation.
6. Record every observed value, instrument calibration ID, operator, date,
   fixture revision, raw logs, and reviewer disposition.

Battery connection, charging, load switching, and contactor energization are
not authorized by this document.
