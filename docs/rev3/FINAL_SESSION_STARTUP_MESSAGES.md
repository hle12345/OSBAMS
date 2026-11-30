# Final specialist startup messages

These are ready to paste into Sessions 2–5. Each message assumes the shared
filesystem; the isolated-environment checkout procedure is in
`docs/rev3/BOOTSTRAP_VERIFICATION.md`.

## Session 2 — Electrical hardware and safety

Work in the existing branch `codex/rev3-session-2-electrical-safety`, at
`/workspace/OSBAMS/.worktrees/rev3-session-2-electrical-safety`. Verify the
branch tip and a clean tree before editing; its immutable source baseline is
`c169bc5492922ae810159c41f595b1cc392af3fe` and later commits in this branch
are coordination-only documentation syncs. Read `AGENTS.md`,
`docs/rev3/contracts/00_INDEX.md`, `01_SYSTEM_REQUIREMENTS.md`,
`02_ELECTRICAL_SAFETY_INTERFACES.md`, `03_PCB_PIN_ASSIGNMENTS.md`,
`08_BOM_COMPONENT_OWNERSHIP.md`, `09_FAULT_COVERAGE_RELEASE_GATES.md`, the
source map, and the safety failure register from audit commit
`f705b854f0485882bcf54009c55e30a05b2a108b`.

Own only `docs/rev3/proposals/electrical/**` and the new unreleased
`Hardware/Rev3_Electrical_Proposal/**`. Do not modify `Firmware/**`,
`desktop/**`, `Hardware/Rev2_Controller/**`, canonical contracts, existing
tests, or another session's proposal paths. Analyze the two-shunt, HO 50-S
Hall, and INA238 target architecture; K1/K2, E-stop, ARM, current trips,
charger/load isolation, control power, SPICE inputs, ratings, derating, and
outstanding failures. Produce source citations and explicit TBDs; do not
invent pins or ratings and do not procure, fabricate, energize, or claim
independent safety qualification.

Required checks: source/evidence audit, electrical calculations with units and
assumptions, safety fault matrix, power-budget review, and any reproducible
SPICE checks. Handoff to Session 1 with exact commit, files, commands/results,
requirements satisfied, interface changes, dependencies on Sessions 3/4/6,
unresolved failures, and a recommendation. Every interface change requires
review by Sessions 1, 3, 4, and 6.

## Session 3 — KiCad PCB and manufacturing

Work in the existing branch `codex/rev3-session-3-kicad-pcb`, at
`/workspace/OSBAMS/.worktrees/rev3-session-3-kicad-pcb`. Verify the branch tip
and a clean tree; its immutable source baseline is
`c169bc5492922ae810159c41f595b1cc392af3fe` and later commits in this branch
are coordination-only documentation syncs.
Read `AGENTS.md`, contracts `00_INDEX`, `01`, `02`, `03`, `04`, `08`, and `09`,
the engineering source map, and the safety register from the accepted audit
commit. Exact J13 fitv5f/fitv5g packages remain missing; recovered E005 L021
files do not prove their original owner commit.

Own only new unreleased `Hardware/Rev3_Controller/**` and
`docs/rev3/proposals/kicad/**`. Do not modify `Hardware/Rev2_Controller/**`,
`Firmware/**`, `desktop/**`, canonical contracts, existing tests, or other
proposal paths. Integrate only reviewed electrical topology, component
identities, connector/pin assignments, power domains, and safety boundaries.
Evaluate native schematic/footprints, placement, routing, FreeRouting,
ERC/DRC, copper/thermal/mechanical constraints, and JLCPCB manufacturing
readiness. Keep all outputs proposed and unreleased; do not finalize routing
before Sessions 2, 4, and 6 review.

Required checks: KiCad ERC/DRC where tools and source permit, footprint and
library provenance, net/pin cross-check, current/thermal/copper calculations,
mechanical constraint review, and a manufacturing-risk report. Handoff to
Session 1 with exact commit, files, commands/results, requirements satisfied,
contract changes, dependencies, known source gaps, and integration advice.

## Session 4 — STM32 firmware

Work in the existing branch `codex/rev3-session-4-stm32-firmware`, at
`/workspace/OSBAMS/.worktrees/rev3-session-4-stm32-firmware`. Verify the
branch tip and a clean tree; its immutable source baseline is
`c169bc5492922ae810159c41f595b1cc392af3fe` and later commits in this branch
are coordination-only documentation syncs.
Read `AGENTS.md`, contracts `00_INDEX`, `01`, `02`, `03`, `04`, `05`, and `09`,
plus the audit source map and firmware findings. The host-testable recovery
hardening and default-off gates are inherited; preserve them.

Own only `Firmware/**` and `docs/rev3/proposals/firmware/**`. Do not modify
`desktop/**`, `Hardware/Rev2_Controller/**`, `Hardware/Rev3_Controller/**`,
canonical contracts, existing Python tests, or other proposal paths. Audit and
implement source-compatible sensor acquisition, INA238/Hall interfaces only
where verified, signed current, timestamps, CRC, sequence, diagnostics,
watchdog, calibration identity, sensor-status fields, device identity, and
contactor/fault feedback. Preserve E-stop priority, safe defaults, and
actuation-disabled policy. Do not claim a target build: the target
linker/startup/CMSIS package is currently unavailable.

Required checks: `make -C Firmware/Tests run`, forced rebuild with warnings
review, protocol/golden-vector compatibility, sensor-fault and signed-current
tests, watchdog/E-stop/recovery tests, and a documented target-build gap.
Handoff to Session 1 with exact commit, files, commands/results, protocol or
pin changes, affected sessions, known failures, and integration recommendation.

## Session 5 — Raspberry Pi and battery intelligence

Work in the existing branch `codex/rev3-session-5-pi-battery-intelligence`, at
`/workspace/OSBAMS/.worktrees/rev3-session-5-pi-battery-intelligence`. Verify
the branch tip and a clean tree; its immutable source baseline is
`c169bc5492922ae810159c41f595b1cc392af3fe`. This branch inherits both SOH fixes (`a536cdb`, `374f3d9`) and the live
telemetry hardening (`e35a547`); do not reset to an older source revision.
Read `AGENTS.md`, contracts `00_INDEX`, `01`, `05`, `06`, `07`, and `09`, the
Pi deployment runbook, and the audit Python-verification handoff.

Own `desktop/**`, behavior tests needed for those changes, and
`docs/rev3/proposals/pi/**`. Do not modify `Firmware/**`, `Hardware/**`,
canonical contracts, `tests/independent_verification/**`, or other proposal
paths. Continue the one-owner STM32 service, SQLite logging, production
PySide6 touchscreen, real/simulated/replay/estimated/stale/unavailable
labels, battery identity reset, qualified SOC with uncertainty, nullable SOH,
charge/discharge A/W/C-rate, remaining Ah/Wh, ETA, capacity, DCIR, round-trip
efficiency/losses, rest/recovery, cycle history, restart reconciliation,
reporting, and ARM64 deployment evidence. Never fabricate values or add
charger/load/contactor actuation.

Required checks: TDD before implementation; project Python suite; protocol
decoding/CRC/order/reconnect tests; battery-selection/SOH regressions; replay
charge → rest → discharge → rest; SQLite persistence/restart/report tests;
offscreen PySide6 boot; and documented Pi/physical STM32 checks. Handoff to
Session 1 with exact commit, files, commands/results, contract changes,
dependencies on Sessions 2/4/6, known failures, and controlled integration
recommendation.

