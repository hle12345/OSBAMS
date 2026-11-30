# Safety-critical fault coverage and release gates

The safe state is de-energized, load/charger disabled, ARM not authorized,
and contactors open unless independently proven otherwise.

| Fault | Required response/evidence |
|---|---|
| E-stop asserted or re-trips during recovery | E_STOP priority; no IDLE/enable; hardware and host evidence |
| Sensor invalid/CRC failure | Log raw evidence, invalidate estimates, safe-state policy reviewed |
| Sequence/timestamp gap or stale stream | Break integration; reconnect boundary; no automatic test resume |
| Overcurrent/overtemperature/undervoltage | Policy-specific trip and feedback evidence; thresholds not silently changed |
| INA/Hall/shunt disagreement | Diagnostic fault, no fabricated value, independent cross-check |
| Host loss/serial unplug | MCU-independent safe state and reconnect evidence |
| Watchdog/brownout/reset | Default-off outputs, state/event record, recovery review |
| Contactor weld or feedback disagreement | Independent contact-separation detection and inhibit |
| Calibration identity missing/stale | Measurement quality review; no qualified health claim |

Release is blocked until every row has an owner, test procedure, observed
result, reviewer, and source evidence.  Rev.3 remains FAIL / UNRELEASED.

