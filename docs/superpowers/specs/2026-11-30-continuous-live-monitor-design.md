# Continuous Live Monitor Design

## Intent

Make the existing production PySide6 dashboard a continuously updating battery
monitor in every supported state. Valid telemetry must render while no test is
running, during charge/discharge/rest, and while a qualified test is active.
The same immutable samples must feed the estimator, charts, and SQLite raw
telemetry log.

## Goals

- Show live voltage, signed current, terminal power, temperature, hardware
  state, telemetry freshness/provenance, SOC quality/uncertainty, SOH when
  qualified, rates, Ah/Wh totals, ETA, rest/recovery, and test phase.
- Keep rest/idle monitoring active without an assumed zero current or
  voltage-only SOC.
- Add continuously updating analysis charts without interpolating across
  invalid/stale/gapped data.
- Keep REAL, REPLAY, SIMULATED, ESTIMATED, STALE, and UNAVAILABLE explicit.
- Demonstrate deterministic replay in the actual production dashboard.

## Non-goals and safety limits

- No second dashboard or second serial owner.
- No charger, load, contactor, ARM, or E-stop actuation changes.
- No new hardware pin, sensor, calibration, contactor, or safety claim.
- No physical STM32/Pi/calibration claim without target evidence.

## Current implementation findings

`DashboardTab.consume_telemetry` already accepts telemetry independently of the
test orchestrator and `TelemetryService` persists raw records continuously.
`FuelGaugeEngine` already supports signed current, rest, SOC gates, Ah/Wh, and
provenance. The missing production behavior is explicit state-duration and
hardware status presentation, separate charge/discharge live totals, and
charts for SOC/counters/recovery. The live path must also continue rendering
physical values when SOC is unavailable.

## Approach

Extend `FuelGaugeSnapshot` with actual accepted state elapsed time. Extend the
existing dashboard with a live-monitor status block, separate charge/discharge
cards, additional analysis plots, and explicit unavailable safety feedback.
Use `TelemetryEnvelope` as the sole source of hardware state and quality; when
ARM/contactor feedback is absent, display unavailable rather than infer it.
Use the existing `_plot_stream`/quality boundaries to clear or segment charts.
Do not modify the serial owner or test orchestrator semantics.

## Acceptance evidence

- Dashboard updates before `_start_test` is called.
- Valid charge, rest, discharge, and rest samples update the same live screen;
  current signs and estimator totals remain correct.
- Invalid/stale/disconnected samples clear live values and never extend charts.
- Battery selection resets live estimator/chart state.
- Deterministic production-dashboard replay demonstrates changing values,
  state duration, status/provenance, and communication recovery.
- Existing project Python and firmware suites remain green.

