# Validation evidence index

## Fresh checks performed in this worktree

| Check | Result | Interpretation |
|---|---|---|
| `kicad-cli version` | `9.0.2` | Incompatible with the committed KiCad 10 source |
| KiCad 9 `sch erc` on a clean copy of Rev.2 RC1 | Failed to load schematic, exit 3 | Not an ERC result |
| KiCad 9 `pcb drc --schematic-parity` on a clean copy of Rev.2 RC1 | Failed to load board, exit 3 | Not a DRC result |
| KiCad 9 schematic netlist export | Failed to load schematic, exit 3 | Not a parity result |
| `ngspice` executable discovery | Not installed | No fresh SPICE run possible |
| Native Rev.3 project discovery | None found | Gate A source blocker |

## Historical evidence retained but not promoted

The Rev.2 RC1 package contains KiCad 10.0.6 reports describing 0 ERC
violations, 0 DRC violations, 0 unconnected pads, and 0 netlist mismatches for
that Rev.2 candidate.  The package also records unresolved evidence, source,
stock, first-article, and fabrication gates.  These reports are useful
reference material but do not validate Rev.3.

The Rev.2 package contains Python protection calculations and reports, not a
complete executable Rev.3 SPICE deck with numerical `.meas` assertions.  Its
ESD and several component claims are explicitly conditional or unverified.

## Software evidence

The existing Python and firmware host suites remain the software integration
evidence.  The new fail-closed audit test passes locally; the complete suite
and firmware results must be recorded in the final integration receipt after
all branch changes are committed.
