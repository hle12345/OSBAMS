# PCB connector and pin assignments

No final Rev.3 connector/pin map is authenticated in the current workspace.
This contract therefore defines the evidence required before a pin becomes
authoritative; it does not invent assignments.

| Interface | Required record before approval |
|---|---|
| STM32 ADC/SPI/I2C/UART | MCU part, alternate-function table, net name, voltage domain, pull-ups, fault state |
| INA238 channel(s) | bus/shunt net, address/CS, alert line, conversion configuration, isolation boundary |
| Hall channel | sensor supply/return, signal scaling, ADC channel, zero/reference calibration |
| Shunt/Kelvin nets | force/sense separation, polarity, copper/current rating, test points |
| K1/K2/ARM/E-stop | coil/control net, feedback net, default state, independent hardwired path |
| External connectors | pin number, mating part, keying, touch-safe state, shield/return policy |

Session 3 may create preliminary KiCad proposals only under a visibly
unreleased revision.  A proposed pin map must not be used by firmware or
manufacturing until Sessions 2, 4, and 6 review it.

Known source gaps: exact J13 fitv5f and fitv5g packages remain missing; native
E005 L021 recovery is not proof of the historical owner commit.

