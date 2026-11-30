# Continuous Live Monitor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the existing PySide6 production dashboard into a continuously updating monitor for charge, discharge, rest, test, and fault/disconnected states.

**Architecture:** Keep `TelemetryService` as the sole serial owner and feed the existing immutable `TelemetryEnvelope` into `FuelGaugeEngine` and `DashboardTab`. Add state-duration data to `FuelGaugeSnapshot`, then render live physical values independently from test eligibility while preserving all existing quality/provenance gates.

**Tech Stack:** Python 3.12, PySide6, pyqtgraph, SQLite, pytest, existing STM32 protocol v1/v2 reference implementation.

**Spec:** `docs/superpowers/specs/2026-11-30-continuous-live-monitor-design.md`

## Global Constraints

- Discharge current is positive; charge current is negative.
- One service owns STM32 serial acquisition.
- Valid real frames require supported protocol, CRC, sensor validity, and accepted continuity.
- Invalid/stale/unavailable values remain unavailable; no fabricated zero current, SOC, SOH, efficiency, or hardware feedback.
- REAL, REPLAY, SIMULATED, ESTIMATED, STALE, and UNAVAILABLE remain visibly distinct.
- Charger, load, contactor, and ARM actuation remain disabled.
- Hardware and safety gaps remain blockers; Rev.3 remains FAIL / UNRELEASED.

## Review Focus

- Valid telemetry before a test starts must update physical cards and charts — `tests/test_analysis_telemetry.py::test_dashboard_live_monitor_updates_without_active_test`.
- Rest samples with nonzero measurable residual current must not be rendered as assumed zero — `tests/test_analysis_telemetry.py::test_dashboard_rest_keeps_measured_residual_current`.
- Invalid/stale/disconnected samples must clear live values and stop chart growth — `tests/test_analysis_telemetry.py::test_dashboard_fault_does_not_present_last_sample_as_live`.
- Battery changes must reset state duration, counters, charts, and estimator identity — existing battery reset regression plus new live-monitor assertion.
- Missing ARM/contactor feedback must display unavailable, not a safe/energized inference — `tests/test_analysis_telemetry.py::test_dashboard_hardware_feedback_is_explicitly_unavailable`.

### Task 1: Expose qualified state elapsed time

**Files:**
- Modify: `desktop/services/battery_intelligence.py` (`FuelGaugeSnapshot`, `FuelGaugeEngine`)
- Test: `tests/test_analysis_telemetry.py`

**Interfaces:**
- Produces `FuelGaugeSnapshot.state_elapsed_s`, based on accepted device-time intervals and reset at continuity/source/battery boundaries.

- [x] Write failing tests for state elapsed time across charge→rest→discharge and for reset after a continuity boundary.
- [x] Run the focused tests and confirm the missing snapshot field/behavior fails.
- [x] Implement the minimal timeline-backed state-start tracking using the existing modular device-time handling.
- [x] Run focused battery-intelligence tests and confirm pass.
- [x] Integrated into the continuous-monitor checkpoint (state-duration change is covered by the final commit).

### Task 2: Render continuous live monitor status and counters

**Files:**
- Modify: `desktop/gui/tabs/dashboard_tab.py`
- Test: `tests/test_analysis_telemetry.py`, `tests/test_integration_wiring.py`

**Interfaces:**
- Consumes `TelemetryEnvelope` and `FuelGaugeSnapshot`.
- Produces live state/status labels, separate charged/discharged Ah/Wh cards, state elapsed display, and explicit hardware-feedback availability.

- [x] Write failing dashboard tests for updates without an active test, signed charge/discharge cards, rest residual current, fault clearing, state elapsed, and unavailable ARM/contactor feedback.
- [x] Run the focused Qt tests and confirm each fails for the missing UI behavior.
- [x] Implement the smallest dashboard changes without touching serial ownership or test start gates.
- [x] Run focused Qt tests and confirm pass.
- [x] Integrated into the continuous-monitor checkpoint (dashboard change is covered by the final commit).

### Task 3: Add analysis charts with quality boundaries

**Files:**
- Modify: `desktop/gui/tabs/dashboard_tab.py`
- Test: `tests/test_analysis_telemetry.py`

**Interfaces:**
- Consumes valid `FuelGaugeSnapshot` updates and existing `_plot_stream` boundaries.
- Produces SOC, charged/discharged Ah/Wh, and rest/recovery chart series without adding points for invalid/stale samples.

- [x] Write failing tests asserting live chart series grow for valid frames and remain unchanged after invalid/stale frames.
- [x] Run focused Qt tests and confirm red.
- [x] Add chart widgets/series and update them only on valid matched samples; clear on stream/battery boundaries.
- [x] Run focused dashboard and chart tests and confirm green.
- [x] Integrated into the continuous-monitor checkpoint (chart change is covered by the final commit).

### Task 4: Deterministic production workflow and evidence

**Files:**
- Modify: `tests/test_analysis_telemetry.py`, `tests/test_integration_wiring.py`, optionally `docs/rev3/RASPBERRY_PI5_DEPLOYMENT.md` and `docs/rev3/IMPLEMENTATION_STATUS.md`
- Create: no second application; use existing production `DashboardTab`

**Interfaces:**
- Uses existing replay envelopes and `TelemetryService.ingest_replay`.
- Produces automated charge→rest→discharge→rest→fault/reconnect evidence for the production screen.

- [x] Write a failing end-to-end dashboard test that feeds REST→CHARGING→REST→DISCHARGING→REST, verifies changing cards/plots, then feeds stale/recovery and battery swap.
- [x] Run the test red.
- [x] Implement only test harness/support needed to exercise the production dashboard.
- [x] Run the end-to-end test, project suite, firmware host suite, and offscreen boot.
- [x] Integrated into the continuous-monitor checkpoint (workflow evidence is covered by the final commit).

### Task 5: Independent review and final verification

**Files:**
- Review: all changes above; no production edits unless a new failing test requires a disjoint fix.

- [x] Review for fabricated values, accidental serial ownership, stale-value presentation, and chart interpolation across gaps.
- [x] Run `QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider tests`.
- [x] Run `make -C Firmware/Tests run`.
- [x] Run an offscreen production launcher smoke test and record the deliberate timeout.
- [x] Verify the implementation diff and report hardware/safety blockers explicitly.

