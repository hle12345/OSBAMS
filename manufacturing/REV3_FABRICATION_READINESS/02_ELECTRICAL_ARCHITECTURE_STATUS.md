# Electrical architecture status

This is an evidence matrix, not an approval of a power design.

| Required function | Current evidence | Gate A status |
|---|---|---|
| Battery input, polarity, voltage/current envelope | Rev.2 documents describe a 30–42 V reference envelope and 44 V ceiling; Rev.3 operating envelope is not approved | BLOCKED |
| Load distribution and switching | Rev.3 proposal only; no authenticated native implementation | BLOCKED |
| Charging path and charger qualification | Disabled; no qualified Rev.3 path | BLOCKED |
| BMS authorization/inhibit | Contract requirement only; exact circuit and test evidence absent | BLOCKED |
| Hardware load/charge mutual exclusion | No Rev.3 schematic, independent arbitration, or fault test | BLOCKED |
| Break-before-make | No source-backed timing/relay/contactor implementation or test | BLOCKED |
| K1/K2/relay/contactor selection and drive | Rev.3 selection not authenticated; Rev.2 K1 coil path is reference only | BLOCKED |
| Coil domains and suppression | Rev.2 reference calculations exist; Rev.3 ratings and fault cases absent | BLOCKED |
| E-stop, dual trip latch, manual re-arm | Contract requirement; no independent Rev.3 hardware evidence | BLOCKED |
| Welded-contact detection and feedback | Proposal only; no qualified feedback mechanism or physical test | BLOCKED |
| Fuse coordination and fault interruption | Rev.3 envelope and fault current are not frozen | BLOCKED |
| Sensor disagreement/common-cause handling | Software contract exists; physical sensor topology is not qualified | BLOCKED |
| Pi 5 and power-carrier interfaces | Software deployment and protocol sources exist; hardware pin map is not authenticated | BLOCKED |
| STM32 measurement/control interfaces | Firmware host sources exist; exact Rev.3 PCB mapping is not source-backed | BLOCKED |
| INA228 versus INA238, two shunts, HO 50-S | Rev.3 contract marks these as proposed/TBD; no final device/topology decision | BLOCKED |

The design target may be evaluated only after the operating requirements are
frozen.  Firmware-only interlocks will not be accepted as substitutes for
independent hardware protection.
