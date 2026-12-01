# Session 2 P0 clarification request

Status: **OPEN — implementation authorization remains blocked**

This request is tied to the exact Session 2 handoff `40b00334b599c9dbf8c8865953fff435785ac3b8` (tree `ed29a9511bd4a582baeb087a40cd18cd0b1bbb71`) and the current native Session 3 candidate `7d792d242025ddfda1f6812c3897d85d15b315b2`. It is a bounded engineering request, not an approval to fabricate, purchase, connect, energize, or release hardware.

## Required source-bound answers

Session 2 should answer each item with an exact source revision, manufacturer datasheet/section, and owner disposition. A `TBD`, catalog family, or logical truth-table row is not sufficient for native safety implementation.

1. **Energy boundary and ratings**
   - Authenticated pack, BMS, and charger identities; chemistry, series/parallel configuration, voltage/current limits, disabled-state behavior, foldback and reverse-feed behavior.
   - Prospective current and fault energy for battery-fed and charger-fed directions.
   - Exact `F_PACK`, `F_LOAD`, `F_CHG`, and `F_CHG_SRC` MPNs, holders, DC interrupt ratings, I²t/time-current evidence, and coordination with the selected wiring and interrupters.

2. **Interrupters and coil domains**
   - Exact `K1`, `K2`, `KCHG_A`, and `KCHG_B` MPNs, coil voltage/current, DC make/break curves for the real load and charger directions, weld/failure-to-open evidence, suppression parts, and derating.
   - Independent coil supplies/returns and the single-fault explanation for how one channel still interrupts after the other channel or its driver fails.

3. **Independent protection logic**
   - Exact trip-latch/supervisor circuit and MPNs, thresholds, latency, brownout/power-up state, reset isolation, and persistent post-trip behavior.
   - Exact hardware one-hot mode arbiter and break-before-make dead time. Firmware or Pi state is not an acceptable substitute.

4. **Proof and feedback**
   - Native circuits for `LOAD_OPEN_PROOF_A/B`, `CHG_OPEN_PROOF_A/B`, `K1/K2/KCHG_A/KCHG_B_WELD_CLEAR`, and feedback conditioning.
   - Each witness must be independent of the command echo, ordinary auxiliary contact, shared reference, and shared software authority; define open-wire, stale, false-open, and welded-contact thresholds.

5. **E-stop, ARM, reset and re-arm**
   - Exact switch/guard identities, poles, polarity, utilization ratings, conditioning/isolation, connector pins, and reset-safe states for `ESTOP_A/B`, `ARM_A/B`, `RESET_A/B`, `REQUEST_RELEASED`, and `MODE_TOKEN`.
   - Explain how held/replayed reset or request inputs and controller/Pi power loss remain fail-closed.

6. **Controller/protection interfaces**
   - Exact connector references and pin numbers, net names, voltage domains, pull-ups/pull-downs, isolation boundaries, default states, and authority for every signal crossing between controller, protection board, STM32 and Pi.
   - Reconcile these with the accepted firmware source before any Session 3 net is frozen.

7. **Measurement boundary**
   - For INA238/shunts, Hall sensing, pack voltage and temperature, provide exact device/MPN, supply/reference domain, address, shunt value/tolerance, input protection, calibration identity, and common-cause limitations.
   - `TEMP_A/B` and PANR-342 remain observational only until the separate electrical/firmware decision is accepted; this request does not retire TC74 or authorize PC0/PC1.

8. **Error-budget reconciliation — numerical sub-finding closed**
   - Session 2 successor `3b39d5ced3b91f0cd2d2ca3ab87939b34804ea02` now publishes the corrected generated table. Independent review `01a22f19-2fd8-7686-b936-477fd6a91172` matched the complete CSV, computed all eight corners for seven temperature rows, and exited 0. At 25 °C, `2047.50` nominal and `2020.80…2073.80` worst-case now agree with the stated `R_NTC = 10 kΩ ±2%`, `R_TOP = 10 kΩ ±0.1%`, `ADC_FS = 4095`, and independent `±5 LSB` assumptions.
   - This closes only the arithmetic/table discrepancy. Guard-threshold qualification, reference monitoring, full curve/B tolerance, resistor temperature coefficient, cable/ESD leakage, ADC settling, calibration, physical insulation, and all hardware/CAD gates remain open and must not be inferred from the corrected table.

## Session 3 work that is authorized now

Until the answers above are accepted, Session 3 may work only on the existing low-voltage interface candidate from `7d792d24`:

- preserve the source-bound schematics and provisional labels;
- resolve native KiCad representation/parity of already-defined interface nets and explicit no-connects without inventing a function or assigning an unapproved pin;
- rerun KiCad 10 ERC/DRC/netlist/parity and retain all warnings and provisional fields;
- maintain the candidate's explicit absence of battery, charger, contactor, relay, fuse, shunt and high-energy switching paths.

No `K1/K2/KCHG`, fuse, latch, arbiter, open-proof, weld-detection or charger-source circuit may be added until the corresponding answer above is source-bound and independently reviewed by Session 6.

## Gate

The current disposition is `BLOCKED / FAIL / UNRELEASED`. A completed response must be a new exact Session 2 source revision. Main then reconciles it against the native candidate and requests independent CAD/electrical review before any Gate A decision.
