# OSBAMS Real STM32 Live Monitoring Phase Design

## Intent

Advance the existing OSBAMS integration from software-tested telemetry to a
production PySide6 monitor that can consume genuine, calibrated STM32 frames
when compatible hardware is connected. Preserve the current one-owner serial
architecture and keep all estimates visibly distinct from measured data.

## Goals

- Make accumulator, stale-data, timestamp, sensor-fault, and reconnection
  behavior fail-closed and provenance-preserving.
- Verify E_STOP replay visibility and inhibit software test progression.
- Exercise ACK identity, timeout, retry, duplicate, and late-response behavior
  without authorizing physical actuation.
- Reconcile current-trip reporting with the existing approved configuration;
  do not invent new electrical limits.
- Verify the complete production UI workflow, SQLite persistence, restart
  recovery, report generation, and Pi deployment instructions.
- Produce explicit protocol/build/calibration evidence and list physical gaps.

## Non-goals and anti-goals

- No charger, load, contactor, or battery energization.
- No claim of physical STM32 validation without accessible compatible hardware
  and an approved non-hazardous procedure.
- No replacement dashboard or parallel serial owner.
- No fabricated SOC, SOH, capacity, efficiency, safety state, or calibration.
- No silent adoption of the missing E005 L021 owner commit or J13 fitv5f/g
  source packages.

## Constraints

- Current is discharge-positive and charge-negative.
- Real telemetry requires valid CRC, ordered sequence/timestamp evidence,
  valid sensors, matched battery identity, and fresh host receipt state.
- SOC requires qualified capacity and trusted initial state; rest voltage alone
  cannot become a precise SOC.
- Invalid/stale/replayed/simulated values must retain explicit provenance.
- Rev.3 remains FAIL / UNRELEASED.

## Approach

Extend the existing `TelemetryService`, immutable `TelemetryEnvelope`,
`AccumulatorTracker`, firmware protocol/safety modules, `SerialReader`, and
production `DashboardTab` in place. Each behavior gets a failing regression
test before the smallest implementation change. Host-only firmware tests and
deterministic replay provide evidence where physical hardware is unavailable;
the report separates those results from physical qualification.

## Work units

1. Accumulator and replay quality: explicit invalidation boundaries, recovery
   requirements, and E_STOP/time-jump replay records.
2. Firmware safety-state timing: ACK correlation/late-response rejection and
   current-trip reporting using existing approved constants and state machine.
3. Production integration: end-to-end UI/database/report/restart checks,
   warning triage, and Raspberry Pi deployment documentation.
4. Independent electrical register: preserve source gaps and document the
   physical validation procedure without enabling outputs.

## Acceptance evidence

- Full Python suite and all firmware host binaries pass.
- New negative controls fail closed for each addressed defect.
- Production PySide6 boots and runs the deterministic
  charge → rest → discharge → rest → analysis workflow through one telemetry
  service and one battery identity.
- Real-port composition is source-compatible and marked `REAL`, but is marked
  BLOCKED if no compatible hardware is available.
- SQLite rows retain raw frames, quality, provenance, calibration identity, and
  battery identity.
- Updated documentation records exact source/build/test receipts and remaining
  hardware and safety blockers.
