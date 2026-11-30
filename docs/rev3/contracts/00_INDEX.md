# OSBAMS Rev.3 shared engineering contracts

Status: coordination baseline, FAIL / UNRELEASED.  These contracts are the
single review surface for the six isolated workstreams.  They constrain
interfaces; they do not approve hardware, energization, procurement, or a
production release.

Common base: `29acef7c8a7b167ebea4925dcf9f459e2f99ea16`

## Contract set

| Contract | Owner | Affected sessions |
|---|---|---|
| [System requirements](01_SYSTEM_REQUIREMENTS.md) | Main integration | all |
| [Electrical and safety interfaces](02_ELECTRICAL_SAFETY_INTERFACES.md) | Electrical/safety | 2, 3, 4, 5, 6 |
| [PCB connector and pin assignments](03_PCB_PIN_ASSIGNMENTS.md) | KiCad/PCB | 2, 3, 4 |
| [STM32 sensor mapping](04_STM32_SENSOR_MAPPING.md) | STM32 firmware | 2, 3, 4, 5 |
| [Telemetry schema](05_TELEMETRY_SCHEMA.md) | Main integration + firmware/Pi | 1, 4, 5, 6 |
| [Battery-analysis definitions](06_BATTERY_ANALYSIS.md) | Pi/battery intelligence | 1, 5, 6 |
| [Verification and acceptance](07_VERIFICATION_ACCEPTANCE.md) | Independent verification | all |
| [BOM and component ownership](08_BOM_COMPONENT_OWNERSHIP.md) | Electrical + KiCad | 2, 3, 6 |
| [Fault coverage and release gates](09_FAULT_COVERAGE_RELEASE_GATES.md) | Independent verification | all |
| [Initial interface handoffs](10_INTERFACE_HANDOFFS.md) | Main integration | all |

## Change control

1. A workstream may edit its owned source paths and propose changes to these
   contracts in its own branch.
2. An interface change must include a version/change note, affected tests, and
   review acknowledgements from every affected session before integration.
3. Session 1 is the only session permitted to integrate reviewed branches into
   `codex/rev3-parallel-integration`.
4. Unknown hardware facts remain `TBD` or `UNAVAILABLE`; no session may infer
   a pin, rating, calibration, protection value, or battery-health value from
   an incomplete source package.

## Common source findings

- The accepted audit commit is
  `f705b854f0485882bcf54009c55e30a05b2a108b`; it is selectively used, not
  merged wholesale.
- Twenty native E005 L021 files were recovered, but the exact owner commit is
  not established.
- Exact J13 fitv5f and fitv5g source packages remain missing.
- The proposed two-shunt, HO 50-S Hall, and INA238 architecture is a design
  target pending source reconciliation, component qualification, and external
  safety review.
- The current host/firmware tests are host-side evidence. No target STM32
  linker/startup/CMSIS build or physical bench evidence is claimed.

