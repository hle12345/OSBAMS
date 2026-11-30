# OSBAMS Rev.3 implementation status

Updated: 2026-11-30

## Current baseline

The authenticated source is `hle12345/OSBAMS`. This increment is integrated on
the local branch `codex/rev3-parallel-integration`; it does not claim that the
requested historical Rev.3 hashes are present or that hardware has been
qualified.

## Implemented in this increment

| Subsystem | Status | Evidence |
|---|---|---|
| Signed fuel-gauge integration | IMPLEMENTED / TESTED | `desktop/services/battery_intelligence.py` |
| Qualified-capacity/SOC gates | IMPLEMENTED / TESTED | SOC is `UNAVAILABLE` without capacity + trusted initial reference |
| Irregular timing and stale telemetry | IMPLEMENTED / TESTED | gaps are excluded and quality events are retained |
| Charge/discharge Ah and Wh | IMPLEMENTED / TESTED | signed current, zero-crossing split, separate totals |
| Remaining time and C-rate | IMPLEMENTED / TESTED | only when qualified capacity and recent valid rate exist |
| SOH calculation | IMPLEMENTED / TESTED | nullable overall result requires qualified capacity + energy references and a verified completed cycle; measured capacity remains independent |
| Efficiency and loss accounting | IMPLEMENTED / TESTED | incomplete cycles remain provisional; losses are not called heat |
| PySide6 dashboard integration | IMPLEMENTED / TESTED | continuous charge/discharge/rest/fault display, state elapsed time, measured V/I/P/T, provenance, C-rate, ETA, directional Ah/Wh, SOC/recovery charts, and no voltage-only SOC |
| Telemetry provenance persistence | IMPLEMENTED / TESTED | raw protocol and derived-quality fields in `readings` |
| Versioned STM32 telemetry service | IMPLEMENTED / TESTED | strict v1/v2 parsing, CRC, sequence continuity, device/receipt timestamps, reconnect/backoff, sensor validity, stale boundaries, SQLite logging, and replay |
| Single serial owner | IMPLEMENTED / TESTED | `MainWindow` owns one `SerialReader`/`TelemetryService`; dashboard receives injected envelopes and never opens a serial port |
| Real-port composition | IMPLEMENTED / TESTED | set `OSBAMS_SERIAL_PORT` explicitly; real frames are marked `REAL`, while replay/simulation remain visibly distinct |
| Charge → rest → discharge → rest acceptance | IMPLEMENTED / TESTED | deterministic replay drives the integrated `TelemetryService` into `FuelGaugeEngine` with signed current, rest, Ah/Wh, and provenance assertions |
| Continuous production live workflow | IMPLEMENTED / TESTED | existing `DashboardTab` updates before any test, preserves measured residual rest current, clears stale live values, exposes unavailable hardware feedback, and resets counters/charts on battery identity change |
| Firmware telemetry and host tests | IMPLEMENTED / TESTED | protocol fields, aligned v1 flag map, sensor validity, signed power, INA228 calibration/decoding, E-stop naming, default-off actuation gate, contactor fail-safe host behavior, and recovery tests |
| Host accumulator qualification | IMPLEMENTED / TESTED | invalid samples break Pi integration, long gaps are excluded, sequence-invalid MCU counters are withheld, and accumulator invalidity is latched for the run |
| Device clock wrap | IMPLEMENTED / TESTED | one accepted uint32 millisecond wrap integrates modular elapsed time and keeps rest/history timing monotonic |
| Replay safety boundary | IMPLEMENTED / TESTED | bare E_STOP replay retains a hardware-fault event and interrupts an active dashboard run |
| Restart reconciliation | IMPLEMENTED / TESTED | orphaned tests are closed as interrupted with no fabricated capacity or SOH; the estimator starts fresh after restart |
| Evidence reporting | IMPLEMENTED / TESTED | PDF report includes persisted reading count, CRC/source-valid counts, quality labels, calibration identity, and explicit SOH unavailable state |
| Published audit handoff | RECEIVED / SELECTIVE | `Private@f705b854f0485882bcf54009c55e30a05b2a108b`; source findings were read without merging the audit branch |
| Physical validation | BLOCKED | no physical STM32/battery/instrument evidence is available here |
| Charger/load safety qualification | BLOCKED | existing Rev.2 instructions still prohibit release and automation |

## Verification run

- `QT_QPA_PLATFORM=offscreen PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q -p no:cacheprovider tests` — 421 passed, 1 third-party warning.
- The two published SOH regressions pass unchanged in the integration suite:
  missing energy reference leaves persisted/displayed SOH null, and selecting
  a new battery clears the prior SOH card.
- `make -C Firmware/Tests run` — all host firmware test binaries passed.
- Offscreen `MainWindow` boot smoke — passed with no serial port configured;
  telemetry remains unavailable and actuation controls remain disabled.
- Offscreen production boot smoke — reached the Qt event loop for the deliberate
  5-second timeout; no serial port was configured and no actuation was enabled.
- Hardware validation — not performed.

The full test run may emit one third-party pytest deprecation warning. A
repository-root pytest invocation also discovers optional KiCad `pcbnew` and
standalone-package modules; those are not part of the project `tests/` command.
No battery was energized and no charger or electronic-load output was enabled.

## Known qualification gaps

The implementation is ready to consume genuine frames when an explicitly
configured and independently verified STM32 link is available, but this run
does not prove field hardware behavior. Review follow-ups remain for a few
legacy rest/cycle qualification edge cases, current-trip debounce policy, and
the absence of a target STM32 build project/linker/startup in this workspace.
These are recorded as qualification work, not release evidence.
