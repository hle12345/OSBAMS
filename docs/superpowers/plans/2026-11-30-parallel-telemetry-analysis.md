# Plan: Parallel Telemetry, Battery Intelligence, and Firmware Integration

## Global Constraints

* Preserve signed-current convention: discharge is positive, charge is
  negative. Never infer direction from absolute current or voltage alone.
* One and only one service owns the STM32 serial connection. PySide6 widgets
  consume immutable telemetry and never open serial ports.
* Protocol frames require version validation, CRC validation, sequence tracking,
  device timestamps, explicit sensor validity, and observable reconnect/error
  state. Host receipt time is supplementary metadata.
* Do not feed stale, invalid, CRC-failed, timestamp-reversed, battery-swapped,
  or unexplained-gap samples into qualified SOC/SOH/ETA/capacity estimates.
* SOC requires qualified usable capacity and a trusted initial reference;
  voltage-only SOC and fixed chemistry guesses are prohibited.
* Keep real, replay, simulated, stale, invalid, and unavailable provenance
  visible in storage and UI. Unsupported values render `N/A`.
* Charger, electronic load, and contactor actuation are disabled. No hardware
  energization, fault injection, fabrication, procurement, push, merge, or PR
  is authorized by this plan.
* Rev.3 remains FAIL/UNRELEASED until independent electrical-protection
  qualification and verified physical STM32 evidence are recorded.

## Task 1 — Shared telemetry contract and acceptance fixtures

**Owner:** Integration agent, before parallel implementation.

**Files:**

* `desktop/services/telemetry_schema.py` (new)
* `tests/test_telemetry_schema.py` (new)
* `docs/rev3/TELEMETRY_CONTRACT.md` (new)
* `.superpowers/sdd/.../progress.md` (process ledger)

Define immutable, serializable envelope/quality/provenance types and the
versioned field table used by host, firmware, persistence, and UI. Add tests for
signed current, enum serialization, missing/invalid values, and schema
compatibility. Document ownership, units, CRC coverage, and state/flag meaning.

**Done when:** contract tests fail before implementation, then pass; A/B/C
briefs can cite one stable interface; no product layer has a second schema.

## Task 2 — Agent A: validated telemetry service

**Owner:** Agent A in `.worktrees/agent-a-telemetry`.

**Files:** `desktop/services/protocol.py`,
`desktop/services/protocol_v2.py`, `desktop/gui/serial_reader.py`,
`desktop/services/telemetry_service.py` (new), telemetry transport tests, and
the telemetry persistence adapter assigned by the integration contract.

Use test-first development to implement one serial owner with validated frame
parsing, CRC and sequence/timestamp health, reconnect/backoff behavior, sensor
validity, host receipt timestamps, immutable envelope emission, and SQLite raw
provenance. Keep compatibility adapters narrow and reject unknown versions.

**Done when:** focused tests prove valid frames, corrupt frames, sequence gaps,
timestamp reversal, reconnect, and signed current; the service can feed replay
fixtures without touching a physical port; all changes are committed.

## Task 3 — Agent B: estimator and touchscreen

**Owner:** Agent B in `.worktrees/agent-b-analysis-ui`.

**Files:** `desktop/services/battery_intelligence.py`,
`desktop/gui/tabs/dashboard_tab.py`, `desktop/gui/tabs/analytics_tab.py` as
needed, replay fixtures, and analysis/UI tests.

Use deterministic replay data to test charge → rest → discharge → rest. Expose
SOC, SOC uncertainty, SOH with evidence grade, signed charge/discharge rate,
C-rate, Ah/Wh, time remaining, round-trip efficiency only for comparable
complete cycles, separate path losses, and rest qualification. Bind the one
dashboard to injected telemetry and render provenance/quality visibly; keep the
existing production application rather than creating a competing dashboard.

**Done when:** replay acceptance tests pass, invalid/stale samples gate
estimates, signed direction is visible, UI offscreen boot passes, and no widget
opens serial.

## Task 4 — Agent C: STM32 protocol and measurement audit

**Owner:** Agent C in `.worktrees/agent-c-firmware`.

**Files:** `Firmware/App/Inc|Src`, `Firmware/Core`, `Firmware/Drivers` only as
needed, and `Firmware/Tests`.

Audit actual acquisition and state paths. Implement missing telemetry fields,
sensor-validity and hardware-state flags, and MCU counter validity only where
backed by real acquisition/calibration state. Align the versioned frame with
the shared contract and add host tests for CRC, frame bounds, state reporting,
invalid sensors, and safe-disabled actuation.

**Done when:** `make -C Firmware/Tests run` passes; protocol output is
byte-compatible with the host contract; no actuation is enabled by the changes;
hardware gaps are listed explicitly.

## Task 5 — Integration wiring and acceptance

**Owner:** Integration agent in `.worktrees/integration`.

Cherry-pick the three workstream commits after task-scoped review, resolve only
contract-level conflicts, wire one telemetry owner into the existing production
PySide6 application, and remove any direct UI serial construction. Add
end-to-end deterministic charge → rest → discharge → rest tests covering
logging, SOC validity, current direction, performance, and UI responsiveness.

Run:

* `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests`
* `make -C Firmware/Tests run`
* offscreen `MainWindow` boot smoke test

Remove generated databases/models before final status review, inspect the
worktree and diff, and update `docs/rev3/IMPLEMENTATION_STATUS.md` and
`docs/rev3/SAFETY_BLOCKERS.md` without changing FAIL/UNRELEASED.

## Task 6 — Broad review and verification

Use fresh reviewer agents for each task and a final broad review. Address
Critical/Important findings, rerun targeted tests after every fix, then run the
full verification commands above. Do not claim genuine hardware telemetry or
release readiness without physical evidence.
