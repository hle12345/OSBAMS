# Battery-analysis calculation definitions

- SOC is coulomb-counted from discharge-positive current and actual qualified
  elapsed time. It requires a known battery identity, qualified usable
  capacity, and a trusted initial reference (`BMS`, `KNOWN_ENDPOINT`, or
  qualified chemistry-specific relaxed OCV). Voltage alone cannot seed SOC.
- Report SOC uncertainty separately from SOC and increase uncertainty with
  qualified integration time/current uncertainty. Invalid, stale, gap,
  identity-change, or source-change intervals do not integrate.
- Charge rate is negative current and positive charging magnitude; discharge
  rate is positive current. Report A, W, and C-rate only when capacity and
  measurements are qualified.
- Remaining Ah/Wh and time-to-full/empty are unavailable without the same
  qualification gates and a recent valid rate.
- SOH requires a valid reference and a qualified completed capacity/energy
  test. Missing/invalid/zero reference or incomplete test means SOH null.
  Measured capacity remains an independent nullable result.
- Round-trip efficiency requires comparable qualified charge/discharge
  endpoints. Path losses remain distinct from battery losses unless measured
  by an accepted method.
- DCIR, rest stability, voltage recovery, cycle history, and aging evidence
  retain their test identity, calibration identity, source provenance, and
  uncertainty. No unidentified or uncharacterized battery receives a health
  claim.

