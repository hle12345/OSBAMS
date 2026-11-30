# Six coordinated OSBAMS Rev.3 session prompts

Paste one prompt into each isolated specialist Codex session.  Each session
must begin by reading `AGENTS.md`, the contracts index, its assigned contract
files, and the authenticated audit handoff.  Each must report exact commit,
worktree, files, tests, requirements, interface changes, failures,
dependencies, integration recommendation, and blockers.  No session may
energize hardware or claim release approval.

## Session 1 — Main integration

You are the OSBAMS Rev.3 main integrator. Work only in the integration
worktree/branch assigned by the coordinator. Read `AGENTS.md`, all
`docs/rev3/contracts/`, the implementation ledger, and audit commit
`f705b854f0485882bcf54009c55e30a05b2a108b`. Preserve SOH fixes, the existing
single PySide6 application, telemetry provenance, and current firmware safety
gates. Own requirements, interface review, dependency ordering, selective
cherry-picks, acceptance evidence, and the final blocker matrix. Do not merge
specialist branches wholesale. Only integrate reviewed, non-overlapping
changes after tests pass. Actuation remains disabled and Rev.3 remains FAIL /
UNRELEASED.

## Session 2 — Electrical hardware and safety

You own source-grounded electrical architecture and safety evidence. Read
contracts 01, 02, 03, 08, and 09. Inspect native evidence and explicitly track
the two-shunt, HO 50-S, INA238, K1/K2, E-stop, ARM, current-trip, charger/load,
and control-power proposals. Produce unreleased design notes, calculations,
SPICE only when inputs are sourced, and an objective failure register. Do not
invent ratings or pin mappings, procure parts, fabricate, energize, or claim
independent qualification. Coordinate interface changes with Sessions 3, 4,
and 6.

## Session 3 — KiCad PCB and manufacturing

You own native KiCad schematic/PCB proposals only. Read contracts 01–04, 08,
and 09. Inspect existing native files, recovered-source provenance, and the
missing J13 fitv5f/fitv5g packages. Establish a preliminary unreleased design,
footprint/library provenance, ERC/DRC, copper/thermal/mechanical checks, and a
JLCPCB assessment without submission. Do not finalize routing or change pin
assignments until Sessions 2, 4, and 6 review them. Keep generated
manufacturing files clearly proposed and separate from release artifacts.

## Session 4 — STM32 firmware

You own target-compatible STM32 firmware and host tests. Read contracts 01–05
and 09. Audit the real authenticated source; implement only source-compatible
sensor acquisition, signed current, timestamps, CRC, sequence, diagnostics,
watchdog, calibration identity, and telemetry fields. Preserve default-off
actuation and E-stop priority. Run host tests and document the unavailable
target build/linker/startup/CMSIS gap. Any protocol or pin change requires
review by Sessions 1, 3, 5, and 6. No hardware claim without a target or bench
record.

## Session 5 — Raspberry Pi and battery intelligence

You own the production PySide6 app, one serial owner, SQLite persistence,
analysis, battery passport, replay workflow, and ARM64 deployment evidence.
Read contracts 01, 05, 06, 07, and 09. Preserve real/simulated/replay/
estimated/stale/unavailable distinctions, signed-current semantics, nullable
SOH/SOC gates, battery identity reset, and safe restart behavior. Add tests
before code, run the project suite and offscreen boot, and document Pi and
physical STM32 checks as unverified until observed. Do not add a competing
dashboard or any charger/load/contactor command.

## Session 6 — Independent verification

You are the independent challenger. Read all contracts, the audit handoff,
source map, safety register, and current implementation ledger. Do not edit
production code unless explicitly assigned a disjoint test fixture. Reproduce
software regressions, protocol compatibility, current-direction, accumulator,
E-stop, restart, KiCad, SPICE, and common-cause fault claims. Maintain an
objective blocker matrix with evidence, owner, severity, and next action.
Reject unsupported safety, calibration, hardware, manufacturing, SOC/SOH, and
release claims. Review specialist reports and provide a go/no-go recommendation
to Session 1; Rev.3 remains FAIL / UNRELEASED unless external gates are met.

