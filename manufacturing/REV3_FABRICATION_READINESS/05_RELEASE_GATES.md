# Release gates

## Gate A — controlled prototype PCB fabrication

**Current status: BLOCKED / NO-GO.**

Required before a Gate A recommendation can be considered:

- complete native Rev.3 schematic and PCB with project libraries;
- frozen requirements and source-backed electrical topology;
- qualified design inputs, exact component identities, and independent review;
- accepted circuit analysis for the retained and expanded fault cases;
- compatible KiCad ERC/DRC/parity, DFM, mechanical, thermal, and connector evidence;
- a manufacturing package generated from the exact reviewed design revision.

Gate A does not authorize battery connection, charging, load switching,
contactor energization, or final hardware release.

## Gate B — first-article commissioning

**Current status: BLOCKED by Gate A.**

Requires inspected fabricated/assembled hardware, calibrated instruments,
unpowered continuity/insulation checks, a reviewed fixture and procedure,
default-off verification, and explicit authorization for each subsequent test.

## Gate C — system energization and final hardware release

**Current status: BLOCKED by Gate B and physical safety qualification.**

Requires physical fault testing, protection and contactor verification,
calibrated measurement evidence, firmware/hardware compatibility, operator
safety review, and explicit independent authorization.
