# Real STM32 Live Phase Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Harden the existing STM32-to-Pi telemetry and production PySide6 path so invalid, stale, discontinuous, or unsafe state can never be presented as qualified battery data.

**Architecture:** Preserve the existing `TelemetryService` as the sole real serial owner and keep `TelemetryEnvelope` immutable. Add fail-closed boundaries in the host accumulator/gauge, replay causal evidence through `TelemetryRecord`, and make only host-testable firmware safety corrections; do not introduce a second application or authorize outputs.

**Tech Stack:** Python 3, PySide6, SQLite, pytest, C11 host firmware tests, STM32 source-compatible headers, deterministic replay.

**Spec:** `docs/superpowers/specs/2026-11-30-real-stm32-live-phase-design.md`

## Global Constraints

- Discharge-positive current and charge-negative current remain unchanged.
- SOC requires battery identity, qualified usable capacity, and trusted initial state.
- Invalid, stale, replay, simulated, or estimated values retain explicit provenance.
- No charger, electronic-load, contactor, or battery energization.
- No claim of physical STM32, Raspberry Pi, calibration, or safety qualification without recorded hardware evidence.
- Missing E005 L021 owner commit and J13 fitv5f/fitv5g packages remain explicit blockers.

## Review Focus

- A bad CRC/sensor fault/E_STOP must not become a Pi integration endpoint — Task 1 tests invalid endpoint exclusion.
- A sequence/acquisition/timestamp gap must not bridge Ah/Wh or compare partial Pi totals to whole-run device totals — Task 1 tests gap segmentation and wrap-safe counters.
- Clearing `SS_ACCUM_INVALID` must not silently restore device totals mid-run — Task 1 tests latched validation state.
- Bare replay must preserve E_STOP and order-boundary behavior — Task 2 tests causal record replay and dashboard interruption.
- Recovery must not publish IDLE after a last-moment E-stop — Task 3 tests the final poll and host harness.

### Task 1: Fail-closed host accumulation and clock handling

**Files:**
- Modify: `desktop/services/charge_integration.py`
- Modify: `desktop/services/capacity_validation.py`
- Modify: `desktop/services/protocol_v2.py`
- Modify: `desktop/services/battery_intelligence.py`
- Test: `tests/test_protocol_v2_and_data.py`
- Test: `tests/test_telemetry_service.py`
- Test: `tests/test_analysis_telemetry.py`

**Interfaces:**
- `charge_integration.integrate(..., gap_s=...)` excludes intervals strictly longer than `gap_s` while retaining `long_gaps`.
- `AccumulatorTracker` accepts only qualified terminal samples as Pi endpoints, latches device-total invalidity until an explicit new baseline, and reports wrap-safe sequence/acquisition gaps.
- `FuelGaugeEngine` integrates an unwrapped forward device-time interval after valid uint32 clock wrap and never integrates a discontinuity.

- [ ] Write failing tests for invalid endpoints, long-gap exclusion, acquisition/sequence wrap, partial device totals, accumulator invalidity latch, timestamp jump, and gauge clock wrap.
- [ ] Run the focused tests and confirm each fails for the current behavior.
- [ ] Implement the smallest fail-closed changes without changing signed-current semantics.
- [ ] Run focused host tests, then the full Python suite.
- [ ] Commit `fix: close telemetry accumulation boundaries`.

### Task 2: Causal E_STOP replay and production dashboard interruption

**Files:**
- Modify: `desktop/services/telemetry_service.py`
- Modify: `desktop/services/telemetry_schema.py` only if explicit replay evidence is required
- Modify: `desktop/gui/tabs/dashboard_tab.py`
- Test: `tests/test_telemetry_service.py`
- Test: `tests/test_integration_wiring.py`

**Interfaces:**
- Full `TelemetryRecord` replay preserves event tuples and `breaks_continuity`.
- A replayed E_STOP record is rendered as a safety event and interrupts any active software test; it cannot advance simulated progression.
- Bare envelopes without causal wire evidence remain explicitly limited rather than being upgraded to a physical safety event.

- [ ] Write failing replay and dashboard-interruption tests.
- [ ] Run them red.
- [ ] Implement record-level causal handling and fail-closed UI interruption.
- [ ] Run targeted and full Python tests.
- [ ] Commit `fix: preserve replayed safety boundaries`.

### Task 3: Firmware recovery guard and bounded command input

**Files:**
- Modify: `Firmware/Core/Src/main.c`
- Test: `Firmware/Tests/test_live_telemetry.c`

**Interfaces:**
- ACK recovery performs a final E-stop poll after fresh evaluation and before publishing IDLE.
- Overlong UART command lines discard the complete line and cannot turn a trailing fragment into an ACK.

- [ ] Add failing host-harness cases for a re-trip during recovery and an overlong line ending in ACK.
- [ ] Run the firmware tests red.
- [ ] Implement the bounded input and final safety-priority check.
- [ ] Run `make -C Firmware/Tests run` and inspect compiler warnings.
- [ ] Commit `fix: harden firmware recovery boundaries`.

### Task 4: Production restart, report, and Pi operations evidence

**Files:**
- Modify: `desktop/db/database.py`, `desktop/db/migrations.py`, `desktop/gui/main_window.py`, and report/UI modules only where tests identify a concrete gap
- Create: `docs/rev3/RASPBERRY_PI5_DEPLOYMENT.md`
- Test: `tests/test_integration_wiring.py` and focused persistence/report tests

- [ ] Write failing tests for open-test recovery, report provenance/quality fields, and no-port/reconnect UI state.
- [ ] Run them red.
- [ ] Implement safe restart reconciliation and evidence-preserving report/export behavior.
- [ ] Document ARM64 packages, stable serial path, permissions, display/touch checks, WAL-safe backup/restore, and expected stale/unplug/reconnect states.
- [ ] Run full Python tests and the offscreen production boot check.
- [ ] Commit `docs: add Raspberry Pi operations evidence`.

### Task 5: Independent review and final qualification report

- [ ] Dispatch a fresh reviewer after implementation commits and inspect the actual diff.
- [ ] Run Python, firmware, package-import, UI boot, and `git diff --check` verification from the final commit.
- [ ] Record exact results, warning provenance, target-build availability, physical hardware availability, calibration identity, and safety blockers.
- [ ] Keep Rev.3 FAIL / UNRELEASED and actuation disabled.

## Explicit blockers

- No tracked target build project, linker script, startup files, or production CMSIS headers; `arm-none-eabi-gcc` is unavailable, so target firmware build cannot be claimed.
- No compatible physical STM32/Pi/battery bench is accessible in this environment.
- Command identity/retries require a versioned command-response contract; v1 currently accepts bare `ACK`.
- The three-tier current policy is internally inconsistent across reconstructed sources and has a 20 A measurement-representation constraint; it requires source/physical approval before production changes.
