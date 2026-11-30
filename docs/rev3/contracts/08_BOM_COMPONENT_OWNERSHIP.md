# BOM and component ownership

| Area | Owning session | Required evidence |
|---|---|---|
| Shunts, Hall sensor, INA238, protection, K1/K2 | 2 | datasheet, ratings, derating, sourcing status, independent review |
| Symbols, footprints, PCB placement/routing | 3 | native KiCad source, library provenance, ERC/DRC, mechanical review |
| MCU/connector/oscillator/protection components | 4 with 2/3 | authenticated target source, pin map, electrical limits, firmware test |
| Pi/serial/storage/display components | 5 | deployment package, permissions, performance, provenance tests |
| Verification instruments and fixtures | 6 | calibration/traceability and safe test procedure |

No purchase, fabrication, JLCPCB submission, or substitution is authorized by
this table.  Every proposed part must identify lifecycle/availability,
electrical/thermal limits, safety role, and the source of its selection.

