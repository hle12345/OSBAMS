# Initial cross-session interface freeze

Interface status: version `0.1-proposal`, frozen for parallel analysis only.
No row authorizes hardware, manufacturing, firmware pin use, energization, or
release. Session 6 independently reviews every row; Session 1 owns canonical
updates.

| From → to | Frozen initial interface | Evidence/change rule |
|---|---|---|
| Session 2 → Session 3 | Electrical topology; two-shunt/HO 50-S/INA238 proposal; K1/K2, E-stop, ARM, charger/load and control-power boundaries; connector/pin assignments only when source-backed | Contract 02 + 03; Session 3 may model only reviewed proposals and must keep PCB unreleased |
| Session 2 → Session 4 | Sensor electrical interfaces; measurement scaling and polarity; calibration identity/constants; hardware fault signals; safe output defaults | Contract 02 + 04; exact pins and target peripherals remain TBD until authenticated source/hardware evidence |
| Session 4 → Session 5 | Protocol v1/v2; CRC-16/CCITT-FALSE; uint32 sequence/device tick; separate receipt time; signed current; sensor-status/CRC semantics; device identity; `FAULT`/`E_STOP` and contactor feedback | Contract 05; protocol changes require golden vectors, host tests, firmware tests, and review by Sessions 1/4/5/6 |
| All → Session 1 | Full commit SHA, branch/worktree, changed files, tests and exact outcomes, requirements met, interface changes, dependencies, failures, integration candidate, and remaining blockers | No integration without a controlled receipt and affected-session review |

## Software-side frozen semantics

- Current is discharge-positive and charge-negative.
- A valid real frame requires supported protocol, valid CRC, valid sensor
  state, and accepted sequence/timestamp continuity.
- Invalid/stale/gapped/reconnected data may be logged as evidence but does not
  bridge an estimator or capacity-integration interval.
- `VERIFIED_MEASURED`, `ESTIMATED`, `SIMULATED`, `STALE`, and `UNAVAILABLE`
  remain distinct; nullable values stay unavailable when evidence is absent.
- There is one STM32 serial owner. No specialist may introduce a second serial
  connection or an actuation path.

