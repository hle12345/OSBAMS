# Parallel Telemetry, Battery Intelligence, and Firmware Design

## Status

Approved for implementation by the user's explicit request to proceed with
parallel telemetry, analysis/UI, firmware, and integration workstreams. This
design is an implementation contract, not a release claim. Rev.3 remains
FAIL/UNRELEASED until physical protection, hardware telemetry, and end-to-end
acceptance evidence are independently qualified.

## Intent

Turn the existing Rev.2-oriented application into one production PySide6
touchscreen fed by one validated telemetry pipeline. The pipeline must keep
authentic STM32 measurements distinguishable from deterministic replay and
simulation, while the battery intelligence layer produces only qualified
estimates. The charger, electronic load, and contactor remain disabled by
software and by this workstream.

## Shared contract

The host and firmware agree on a versioned data envelope before implementation:

* protocol identity and version;
* monotonically increasing device sequence and device uptime timestamp;
* voltage (mV), signed current (mA; discharge positive, charge negative), power
  (mW), temperature (0.1 °C), flags, controller state, and sensor validity;
* CRC validity and transport receipt time;
* optional MCU-integrated charge/energy counters, when firmware marks them
  valid;
* provenance (`real`, `replay`, `simulated`) and quality (`valid`, `stale`,
  `invalid`, `unavailable`).

Host receipt time is never substituted for device time in integration. Sequence
gaps, timestamp reversals, CRC failures, invalid sensor flags, reconnects, and
battery identity changes are explicit quality events. One service owns the STM32
serial port; the UI consumes immutable envelopes and cannot open the port.

## Workstream boundaries

### Agent A — real telemetry

Own serial transport, protocol parsing/encoding adapters, stream-health state,
reconnect behavior, envelope construction, and SQLite persistence of raw and
quality metadata. Agent A may modify `desktop/gui/serial_reader.py`,
`desktop/services/protocol.py`, `desktop/services/protocol_v2.py`, and the
telemetry persistence adapter plus focused tests. It must not edit the battery
estimator or dashboard layout.

### Agent B — battery intelligence and PySide6

Own estimator behavior, deterministic replay fixtures, dashboard presentation,
provenance/quality labels, and analysis tests. Agent B may modify
`desktop/services/battery_intelligence.py`, dashboard/analytics UI files, and
their tests. It must not open a serial port or duplicate the telemetry service.

### Agent C — STM32 firmware

Own firmware measurement acquisition, protocol fields, hardware-state and
sensor validity reporting, and host-test additions under `Firmware/`. Firmware
must implement only safe telemetry/state reporting; actuation paths stay
disabled. Protocol changes must be reflected in the shared contract and tested
against host parsing.

### Integration agent

Own the shared schema/tests, application wiring, conflict resolution, end-to-end
acceptance fixtures, and final verification. Integration has authority to edit
the explicitly shared contract and application composition files, but not to
silently weaken quality gates or safety interlocks.

## Chosen approach

First commit the shared contract, acceptance matrix, and isolated worktree
layout. Then run A, B, and C concurrently from that commit. Integrate their
commits into a dedicated integration worktree in dependency order: contract,
telemetry, analysis/UI, firmware, and application wiring. Run deterministic
charge → rest → discharge → rest acceptance tests before any hardware claim.

This keeps parallel development useful without allowing competing dashboards,
multiple serial owners, or incompatible protocol interpretations.

## Explicit non-goals and safety gates

This increment does not qualify the electrical protection architecture, perform
live load/charger/contactor actuation, fabricate hardware, or claim physical
STM32 validity without verified hardware evidence. Any unavailable or stale
measurement is shown as such. Voltage-only SOC is prohibited. Battery capacity,
initial SOC, calibration, and cycle history are qualified inputs, not guessed
defaults.

## Acceptance matrix

1. A valid CRC frame becomes one envelope with preserved signed current and
   device timestamp.
2. Bad CRC, malformed fields, invalid sensor flags, sequence gaps, timestamp
   reversal, disconnect, and reconnect are observable and cannot silently feed
   qualified estimates.
3. Only one serial owner exists, and UI construction uses injected telemetry.
4. SQLite rows preserve raw values, sequence, protocol version, CRC, flags,
   validity, source provenance, and derived snapshot provenance.
5. Deterministic charge → rest → discharge → rest replay verifies signed Ah/Wh,
   rest qualification, SOC gates, time estimates, and no negative discharge
   energy.
6. UI labels distinguish real, replay, simulated, stale, invalid, and
   unavailable; unsupported estimates show `N/A`.
7. Firmware host tests cover exact CRC/frame compatibility, sensor validity,
   state reporting, counter validity, and safe-disabled actuation.
8. Full Python tests, firmware host tests, and offscreen UI boot pass. Physical
   validation remains outstanding and keeps the release status FAIL.
