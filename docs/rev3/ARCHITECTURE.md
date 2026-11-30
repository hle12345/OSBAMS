# Live battery intelligence architecture

```text
STM32 protocol-v1 sample
        |
        v
SerialReader / CRC + fault validity
        |
        v
snapshot_from_protocol()
        |
        v
FuelGaugeEngine  --->  CycleAccounting  --->  SQLite readings
        |                       |
        v                       v
PySide6 dashboard         efficiency / loss evidence
```

`FuelGaugeEngine` is bound to the selected `osbams_id`. It integrates the
single ordered telemetry stream using discharge-positive current:

```text
Q_remaining = Q_remaining_initial - integral(I dt) / 3600
```

The estimator refuses to provide SOC or C-rate until both a qualified usable
capacity and a trusted initial reference are present. A battery voltage is
never mapped directly to a percentage. CRC failures, sensor faults, stale
frames, timestamp reversals, sample gaps, power-channel disagreement, and
battery swaps are recorded as explicit quality events.

The dashboard labels values with measured/estimated/stale/unavailable
provenance. It retains the existing Rev.2 load orchestrator and does not add
any automatic charger or load output control.

SOH is separate from SOC. A capacity ratio may be calculated from a qualified
cycle/reference, but health grades require verified measurement quality,
defined temperature and C-rate conditions, and cycle evidence. Round-trip
efficiency is withheld until comparable cycle endpoints are established.
