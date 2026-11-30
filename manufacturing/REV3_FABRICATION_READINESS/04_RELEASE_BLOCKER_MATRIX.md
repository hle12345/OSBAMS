# Release-blocker closure matrix

| ID | Requirement | Current implementation | Concrete closure | Validation | Status | Reviewer |
|---|---|---|---|---|---|---|
| REV3-NATIVE-MISSING | Native Rev.3 schematic/PCB | No complete project found | Recover exact source or execute a reviewed redesign from frozen requirements | Source review, ERC/DRC, parity | BLOCKED | Main integration |
| KICAD-TOOLCHAIN-INCOMPATIBLE | Compatible KiCad validation | Local CLI 9.0.2 cannot load KiCad 10 files | Provide pinned KiCad 10.x and rerun all checks | Versioned command logs and reports | BLOCKED | Main integration |
| NGSPICE-UNAVAILABLE | Executable electrical safety analysis | No standalone ngspice; no Rev.3 decks | Provide simulator/models or approved bench-test dispositions | `.meas` assertions and result review | BLOCKED | Electrical/safety |
| SAFETY-HANDOFF-UNVERIFIED | Exact Session 2 handoff | Supplied path/commit unavailable | Obtain and verify exact commit/worktree; do not substitute local branch | Git object and clean-worktree receipt | BLOCKED | Independent reviewer |
| SOURCE-GAPS-J13-E005 | Source-authenticated board/harness lineage | Exact J13 packages and E005 owner lineage missing | Recover packages or approve new design inputs | SHA-256 manifest and source review | BLOCKED | Main integration |
| REV3-HARDWARE-QUALIFICATION | Independent protection and measurement evidence | Rev.3 topology and parts remain proposed/TBD | Freeze requirements, complete design, qualify ratings and fault responses | Review, simulation, first article, physical tests | BLOCKED | Electrical/safety |
| REV3-BOM-QUALIFICATION | Exact MPNs, lifecycle, alternatives, derating | Rev.2 BOM is not a Rev.3 BOM and contains unverified fields | Produce source-backed Rev.3 BOM and independent review | BOM audit and datasheet evidence | BLOCKED | Electrical/PCB |
| REV3-MANUFACTURING-OUTPUTS | Outputs match reviewed Rev.3 design | No Rev.3 Gerbers/drills/CPL | Generate only after Gate A design review | Hash manifest and CAM/DFM review | BLOCKED | Main integration |

No blocker is closed by changing a label.  Every closure must add the source,
test result, reviewer, and exact commit to the machine-readable evidence index.
