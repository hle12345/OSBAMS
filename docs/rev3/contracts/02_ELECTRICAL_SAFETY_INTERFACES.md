# Electrical and safety interfaces

This is a proposal boundary, not a qualified design.

## Design target to reconcile

| Function | Proposed element | Contract status |
|---|---|---|
| Pack/load current cross-check | Two independent shunts | Proposed; values, placement, Kelvin routing, and ratings TBD |
| Galvanic/current trend channel | HO 50-S Hall sensor | Proposed; supply, scaling, bandwidth, isolation, and calibration TBD |
| High-side measurement | INA238 interfaces | Proposed; exact variant/register map and shunt compatibility TBD |
| Positive isolation/contactor path | K1/K2 | Proposed; contact separation, coil suppression, feedback, and fault behavior TBD |
| Emergency stop | Hardwired E-stop chain | Required safety boundary; independent qualification outstanding |
| Controller authorization | ARM interlock | Required default-off boundary; software must not be sole protection |
| Charger/load | Separate isolated interfaces | Disabled pending independent qualification |
| Control power | Protected low-voltage domain | Ratings, brownout behavior, and separation TBD |

## Rules

- No host command may energize the power path in this phase.
- Current-trip warning/debounce/immediate thresholds remain an explicit policy
  decision; do not silently change the existing `18500 mA` host-test value.
- Any proposed rating must cite a native source, datasheet, calculation, or
  independent measurement and identify its assumptions.
- Safety claims require fail-safe state, independent shutdown, feedback,
  brownout/restart, sensor-loss, and E-stop evidence.

