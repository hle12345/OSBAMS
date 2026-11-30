# OSBAMS Rev.3 implementation status

Updated: 2026-11-30

## Current baseline

The authenticated source is `hle12345/OSBAMS`, local branch
`codex/live-battery-intelligence`, based on `ad32a708d03b0f4f4768f638f0927112d7143d9a`.
The requested hashes `f0c2bbbd374e235a9e170ff5851bfe568c9c006a` and
`00372a88c87246da5dc0159624266c171c25e455` are not present in this repository.
The checkout is therefore treated as the Rev.2 host/simulator baseline, not as
proof that an earlier Rev.3 integration tree was recovered.

## Implemented in this increment

| Subsystem | Status | Evidence |
|---|---|---|
| Signed fuel-gauge integration | IMPLEMENTED / TESTED | `desktop/services/battery_intelligence.py` |
| Qualified-capacity/SOC gates | IMPLEMENTED / TESTED | SOC is `UNAVAILABLE` without capacity + trusted initial reference |
| Irregular timing and stale telemetry | IMPLEMENTED / TESTED | gaps are excluded and quality events are retained |
| Charge/discharge Ah and Wh | IMPLEMENTED / TESTED | signed current, zero-crossing split, separate totals |
| Remaining time and C-rate | IMPLEMENTED / TESTED | only when qualified capacity and recent valid rate exist |
| SOH calculation | IMPLEMENTED / TESTED | capacity-based result; grade gated on verified cycle evidence |
| Efficiency and loss accounting | IMPLEMENTED / TESTED | incomplete cycles remain provisional; losses are not called heat |
| PySide6 dashboard integration | IMPLEMENTED / TESTED | measured values, provenance, C-rate, ETA, and no voltage-only SOC |
| Telemetry provenance persistence | IMPLEMENTED / TESTED | raw protocol and derived-quality fields in `readings` |
| Physical validation | BLOCKED | no physical STM32/battery/instrument evidence is available here |
| Charger/load safety qualification | BLOCKED | existing Rev.2 instructions still prohibit release and automation |

## Verification run

- `QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests` — 240 passed.
- `make -C Firmware/Tests run` — all host firmware tests passed.
- Hardware validation — not performed.

The full test run may emit one third-party pytest deprecation warning. No
battery was energized and no charger or electronic-load output was enabled.
