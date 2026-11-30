# OSBAMS development instructions

## Source and scope

- This checkout is the authenticated `hle12345/OSBAMS` repository. The
  current public baseline is Rev.2-oriented; the requested Rev.3 branches and
  commit hashes must be treated as unavailable until verified in Git history.
- Preserve native KiCad, STM32, and desktop sources. Keep integration changes
  in isolated branches and do not reset or rewrite shared history.
- Every live value must retain provenance: `VERIFIED_MEASURED`, `ESTIMATED`,
  `SIMULATED`, `STALE`, or `UNAVAILABLE`.

## Battery and safety rules

- Firmware convention is discharge-positive current; charge is negative.
- Never derive a universal SOC percentage from voltage alone. SOC requires a
  battery identity, qualified usable capacity, and a trusted initial reference.
- Never invent rated/reference capacity, SOH, efficiency, loss-as-heat, or
  charge authorization for unidentified, damaged, stale, or unqualified packs.
- Negative current is measured direction only; it is not proof that charging is
  authorized.
- Never enable charger/load/contactor outputs from the Raspberry Pi UI or
  simulator. Automated power control remains disabled until the physical
  safety architecture is independently qualified.
- Simulator/replay data must remain clearly distinct from real STM32 telemetry.

## Verification

- Use deterministic unit tests for signed integration, irregular samples,
  parser validity, battery replacement, restart recovery, rest qualification,
  SOH evidence gates, and complete versus provisional efficiency.
- Run `python3 -m pytest tests` when dependencies are installed. The firmware
  suite is `make -C Firmware/Tests run`.
- If the environment lacks GUI or test dependencies, report that limitation;
  do not claim the production touchscreen or hardware was validated.
- Do not claim physical validation, hardware release, or charge/discharge
  qualification without recorded independent measurements and review evidence.

## Change discipline

- Use `apply_patch` for source edits.
- Prefer small commits with explicit scope and run the narrowest relevant tests
  after each change.
- Do not push, merge, procure, fabricate, energize a battery, or inject faults
  without explicit authorization and evidence.
